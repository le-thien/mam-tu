"""Bộ kiểm thử nghiệm thu tự động cho Mầm Từ (Mục 8: UI-01, OCR-01, SAVE-01, STUDY-01, VOICE-01, SYNC-01, DOCS-01, SHAD-01, SHAD-02)."""

from __future__ import annotations

import base64
from http import cookies
from http.client import HTTPResponse
import io
import json
import os
import re
import socket
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from backend.api_server import create_app_server
from backend.candidate_extractor import extract_vocabulary_candidates
from backend.config import AppConfig, ROOT_DIR
from backend.db import MamTuDB
from backend.adapters.ocr_adapter import OcrError, validate_and_normalize_image
from backend.adapters.speech_adapter import compute_transcript_match_score
from tests.generate_fixtures import generate_test_fixtures


class _TestResponse:
    def __init__(self, status_code: int, body_bytes: bytes, headers: dict[str, str]):
        self.status_code = status_code
        self.content = body_bytes
        self.text = body_bytes.decode("utf-8", errors="replace")
        self.headers = headers

    def json(self):
        return json.loads(self.text)


class _LocalHttpTestSession:
    """Gửi yêu cầu HTTP/1.1 thật qua socketpair tới MamTuHandler (chạy được cả trong môi trường khóa TCP sandbox)."""

    def __init__(self, httpd):
        self.httpd = httpd
        self.headers: dict[str, str] = {}
        self.cookies: dict[str, str] = {}

    def _request(self, method: str, url: str, json_body=None) -> _TestResponse:
        path = url.split("://", 1)[-1]
        path = "/" + path.split("/", 1)[1] if "/" in path else "/"
        body_bytes = json.dumps(json_body, ensure_ascii=False).encode("utf-8") if json_body is not None else b""

        req_lines = [f"{method} {path} HTTP/1.1", "Host: localhost"]
        hdrs = dict(self.headers)
        if json_body is not None:
            hdrs["Content-Type"] = "application/json; charset=utf-8"
            hdrs["Content-Length"] = str(len(body_bytes))
        if self.cookies:
            hdrs["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        for k, v in hdrs.items():
            req_lines.append(f"{k}: {v}")
        raw_req = ("\r\n".join(req_lines) + "\r\n\r\n").encode("utf-8") + body_bytes

        c_sock, s_sock = socket.socketpair()
        try:
            def _serve_once():
                try:
                    self.httpd.RequestHandlerClass(s_sock, ("127.0.0.1", 0), self.httpd)
                finally:
                    try:
                        s_sock.close()
                    except Exception:
                        pass

            worker = threading.Thread(target=_serve_once, daemon=True)
            worker.start()
            c_sock.sendall(raw_req)
            c_sock.shutdown(socket.SHUT_WR)

            resp = HTTPResponse(c_sock)
            resp.begin()
            resp_body = resp.read()
            worker.join(timeout=5)
            resp_headers = {}
            for hk, hv in resp.getheaders():
                resp_headers[hk] = hv
                if hk.lower() == "set-cookie":
                    jar = cookies.SimpleCookie()
                    jar.load(hv)
                    for morsel_key, morsel in jar.items():
                        if morsel["max-age"] == "0" or not morsel.value:
                            self.cookies.pop(morsel_key, None)
                        else:
                            self.cookies[morsel_key] = morsel.value
            return _TestResponse(resp.status, resp_body, resp_headers)
        finally:
            c_sock.close()
            try:
                s_sock.close()
            except Exception:
                pass

    def get(self, url: str, **kwargs) -> _TestResponse:
        return self._request("GET", url)

    def post(self, url: str, json=None, **kwargs) -> _TestResponse:
        return self._request("POST", url, json_body=json)


class MamTuAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixtures = generate_test_fixtures()
        cls.tmp_dir = tempfile.TemporaryDirectory()
        db_path = os.path.join(cls.tmp_dir.name, "test_mam_tu.sqlite3")

        cls.cfg = AppConfig(
            app_env="test",
            port=0,  # Cấp cổng trống tự động
            app_base_url="http://127.0.0.1",
            session_secret="test-secret-key-for-mam-tu-acceptance-suite",
            sqlite_path=db_path,
            database_url="",
            gemini_api_key="",
            gemini_ocr_model="gemini-2.5-flash",
            gemini_shadowing_model="gemini-2.5-flash",
            gemini_audio_model="gemini-2.5-flash",
            dictionary_provider="freedictionary",
            oxford_app_id="",
            oxford_app_key="",
            azure_speech_key="",
            azure_speech_region="southeastasia",
            google_client_id="test-google-client-id",
            google_client_secret="test-google-client-secret",
            google_redirect_uri="http://127.0.0.1/api/google/oauth/callback",
        )
        cls.httpd, cls.db, _ = create_app_server(config=cls.cfg)
        port = cls.httpd.server_address[1]
        cls.base_url = f"http://127.0.0.1:{port}"
        cls.server_thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.server_thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp_dir.cleanup()

    def _make_session(self) -> _LocalHttpTestSession:
        return _LocalHttpTestSession(self.httpd)

    def _register_client(self, email: str, password: str = "secret123") -> tuple[_LocalHttpTestSession, str, dict]:
        sess = self._make_session()
        res = sess.post(
            f"{self.base_url}/api/auth/register",
            json={"email": email, "password": password, "timezone": "Asia/Ho_Chi_Minh"},
            timeout=5,
        )
        self.assertEqual(res.status_code, 201, res.text)
        data = res.json()
        csrf = data["csrf_token"]
        sess.headers.update({"X-CSRF-Token": csrf})
        return sess, csrf, data["learner"]

    # ==================== UI-01: GIAO DIỆN, TRỢ NĂNG & BÀN PHÍM ====================

    def test_ui_01_layout_and_accessibility_invariants(self) -> None:
        html = (ROOT_DIR / "frontend" / "index.html").read_text(encoding="utf-8")
        css = (ROOT_DIR / "frontend" / "styles" / "mam-tu.css").read_text(encoding="utf-8")
        app_js = (ROOT_DIR / "frontend" / "js" / "app.js").read_text(encoding="utf-8")

        # Kiểm tra đúng 4 mục điều hướng: Nhập từ · Buổi học · Shadowing · Đồng bộ
        routes = re.findall(r'class="nav-link"[^>]*>([^<]+)<', html)
        self.assertEqual(routes, ["Nhập từ", "Buổi học", "Shadowing", "Đồng bộ"])

        # Kiểm tra vùng chạm >= 44px, cỡ chữ ô nhập >= 16px, không cuộn ngang
        self.assertIn("min-height: 44px", css)
        self.assertIn("min-width: 44px", css)
        self.assertIn("font-size: 16px", css)
        self.assertIn("overflow-x: hidden", css)

        # Kiểm tra màn Đồng bộ KHÔNG chứa hướng dẫn cài đặt Safari
        sync_section = html.split('id="screen-sync"', 1)[1].split("</section>", 1)[0]
        self.assertNotIn("Thêm vào Màn hình chính", sync_section)
        self.assertNotIn("Safari", sync_section)

        # Kiểm tra Sổ từ KHÔNG render tiêu đề "Các dạng từ liên quan"
        app_js_no_comments = re.sub(r"//.*", "", app_js)
        self.assertNotIn("Các dạng từ liên quan", html)
        self.assertNotIn("Các dạng từ liên quan", app_js_no_comments)

        # Kiểm tra nút Bỏ qua luôn đi sát cạnh Xem đáp án trong .pair-keep-together
        self.assertRegex(
            html,
            r'class="pair-keep-together">\s*<button id="btn-shad-reveal"[^>]*>Xem đáp án</button>\s*<button id="btn-shad-skip"[^>]*>Bỏ qua</button>',
        )

        # Kiểm tra mọi ID gọi qua $('...') trong app.js đều tồn tại trong index.html
        html_ids = set(re.findall(r'id="([^"]+)"', html))
        js_ids = set(re.findall(r"\$\('([^']+)'\)", app_js))
        missing = js_ids - html_ids
        self.assertEqual(missing, set(), f"Thiếu ID trong HTML: {missing}")

    # ==================== OCR-01: TÁCH 13 THẺ ROBUST & ẢNH KHÁC / ẢNH LỖI ====================

    def test_ocr_01_robust_13_cards_and_image_errors(self) -> None:
        # 1. Xác thực ảnh hợp lệ PNG
        raw_png = self.fixtures["robust"].read_bytes()
        norm_bytes, mime, dims = validate_and_normalize_image(raw_png, "robust_question.png")
        self.assertEqual(mime, "image/png")
        self.assertGreater(dims[0], 100)

        # 2. Xử lý ảnh hỏng & HEIC rõ ràng
        with self.assertRaises(OcrError) as ctx_corrupt:
            validate_and_normalize_image(self.fixtures["corrupt"].read_bytes(), "corrupted.png")
        self.assertEqual(ctx_corrupt.exception.code, "INVALID_IMAGE")

        with self.assertRaises(OcrError) as ctx_heic:
            validate_and_normalize_image(self.fixtures["heic"].read_bytes(), "photo_iphone.heic")
        self.assertEqual(ctx_heic.exception.code, "UNSUPPORTED_HEIC")

        # 3. Kiểm tra tách đúng 13 thẻ từ nội dung câu hỏi `robust` (bỏ 28/60, câu dẫn, nút Next; mặc định chưa chọn)
        robust_ocr_text = (
            "28/60\n"
            'Choose the words related to or contrasting with "robust":\n'
            "A. light, soft, thin\n"
            "B. average, ordinary, common\n"
            "C. strong, healthy, vigorous\n"
            "D. weak, fragile, delicate\n"
            "Next"
        )
        res_robust = extract_vocabulary_candidates(robust_ocr_text)
        expected_13 = [
            "robust",
            "light",
            "soft",
            "thin",
            "average",
            "ordinary",
            "common",
            "strong",
            "healthy",
            "vigorous",
            "weak",
            "fragile",
            "delicate",
        ]
        self.assertEqual([c["term"] for c in res_robust["candidates"]], expected_13)
        self.assertTrue(all(c["selected"] is False for c in res_robust["candidates"]))

        # 4. Kiểm tra với ảnh/văn bản thứ hai khác hẳn nội dung để chứng minh không hard-code
        second_ocr_text = (
            "14/40\n"
            'What is the closest meaning to the phrase "make up one\'s mind"?\n'
            "A. decide, resolve\n"
            "B. hesitate, postpone\n"
            "C. ignore, overlook\n"
            "Submit"
        )
        res_second = extract_vocabulary_candidates(second_ocr_text)
        self.assertEqual(
            [c["term"] for c in res_second["candidates"]],
            ["make up one's mind", "decide", "resolve", "hesitate", "postpone", "ignore", "overlook"],
        )

    # ==================== SAVE-01: CHỈ LƯU TỪ CHỌN, CHỐNG NHÂN BẢN & MÚI GIỜ NỬA ĐÊM ====================

    def test_save_01_selected_only_idempotency_and_midnight_timezone(self) -> None:
        _, _, learner = self._register_client("save01@example.com")
        uid = learner["user_id"]

        # Thời điểm 2026-11-26 17:30 UTC tương ứng 2026-11-27 00:30 giờ Asia/Ho_Chi_Minh (sau nửa đêm!)
        near_midnight_utc = datetime(2026, 11, 26, 17, 30, 0, tzinfo=timezone.utc)
        selected_two = [
            {"term": "robust", "pos": "adjective", "meaning_vi": "mạnh mẽ, bền bỉ", "examples": ["They built a robust system."]},
            {"term": "fragile", "pos": "adjective", "meaning_vi": "mỏng manh, dễ vỡ", "examples": ["The glass is fragile."]},
        ]

        first_save = self.db.save_words_to_lesson(
            user_id=uid,
            items=selected_two,
            operation_id="op-save-robust-fragile-1",
            now_utc=near_midnight_utc,
        )
        # Gửi lại lần 2 cùng operation_id -> không nhân bản
        second_save = self.db.save_words_to_lesson(
            user_id=uid,
            items=selected_two,
            operation_id="op-save-robust-fragile-1",
            now_utc=near_midnight_utc,
        )

        self.assertEqual(first_save["local_date"], "2026-11-27")
        self.assertEqual(first_save["display_date"], "27/11/2026")
        self.assertEqual(len(second_save["lesson"]["words"]), 2)
        self.assertEqual([w["term"] for w in second_save["lesson"]["words"]], ["robust", "fragile"])

    # ==================== STUDY-01: 3 LƯỢT NHỚ LẠI, TỪ CHÍNH & DẠNG TỪ ĐỘC LẬP ====================

    def test_study_01_three_rounds_validation_and_independent_word_forms(self) -> None:
        sess, _, _ = self._register_client("study01@example.com")

        # Lưu 1 từ chính kèm 1 dạng từ liên quan trực tiếp vào DB
        uid = sess.get(f"{self.base_url}/api/auth/session").json()["learner"]["user_id"]
        saved = self.db.save_words_to_lesson(
            user_id=uid,
            items=[
                {
                    "term": "fragile",
                    "pos": "adjective",
                    "meaning_vi": "dễ vỡ",
                    "meaning_en": "easily broken",
                    "examples": ["The glass is fragile."],
                    "word_forms": [
                        {
                            "term": "fragility",
                            "pos": "noun",
                            "meaning_vi": "sự mỏng manh",
                            "meaning_en": "the quality of being easily broken",
                            "examples": ["The fragility of the vase worried her."],
                        }
                    ],
                }
            ],
            operation_id="op-init-study01",
            now_utc=datetime(2026, 11, 27, 3, 0, 0, tzinfo=timezone.utc),
        )
        root_word = saved["lesson"]["words"][0]
        form_word = root_word["word_forms"][0]

        # 1. Thử trống -> báo lỗi EMPTY_ANSWER
        r_empty = sess.post(
            f"{self.base_url}/api/study/attempt",
            json={"lesson_word_id": root_word["id"], "round": 1, "typed_text": "   ", "operation_id": "op-st-empty"},
        )
        self.assertEqual(r_empty.status_code, 400)
        self.assertEqual(r_empty.json()["error"]["code"], "EMPTY_ANSWER")

        # 2. Thử gõ lặp từ ("fragile fragile") -> báo lỗi DUPLICATE_TYPING
        r_dup = sess.post(
            f"{self.base_url}/api/study/attempt",
            json={"lesson_word_id": root_word["id"], "round": 1, "typed_text": "fragile fragile", "operation_id": "op-st-dup"},
        )
        self.assertEqual(r_dup.status_code, 400)
        self.assertEqual(r_dup.json()["error"]["code"], "DUPLICATE_TYPING")

        # 3. Gõ sai ở Lượt 1 -> không tăng lượt, tăng wrong_count
        r_wrong = sess.post(
            f"{self.base_url}/api/study/attempt",
            json={"lesson_word_id": root_word["id"], "round": 1, "typed_text": "fragil", "operation_id": "op-st-wrong1"},
        )
        self.assertEqual(r_wrong.status_code, 200)
        self.assertEqual(r_wrong.json()["outcome"], "wrong")
        self.assertEqual(r_wrong.json()["word"]["completed_round"], 0)
        self.assertEqual(r_wrong.json()["word"]["wrong_count"], 1)

        # 4. Hoàn thành 3 lượt cho từ chính (bao gồm gửi lặp cùng operation_id để kiểm tra chống cộng điểm 2 lần)
        for rnd in (1, 2, 3):
            op_id = f"op-st-ok-{rnd}"
            r_ok = sess.post(
                f"{self.base_url}/api/study/attempt",
                json={"lesson_word_id": root_word["id"], "round": rnd, "typed_text": "  FRAGILE ", "operation_id": op_id},
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.json()["word"]["completed_round"], rnd)
            # Gửi trùng cùng operation_id
            r_replay = sess.post(
                f"{self.base_url}/api/study/attempt",
                json={"lesson_word_id": root_word["id"], "round": rnd, "typed_text": "fragile", "operation_id": op_id},
            )
            self.assertTrue(r_replay.json()["idempotent_replay"])

        # Hoàn thành lượt 3 -> có ngày Ôn ngày mai, trong khi dạng từ `fragility` vẫn giữ tiến độ độc lập = 0!
        lesson_after = sess.get(f"{self.base_url}/api/lessons/{saved['lesson']['id']}").json()["lesson"]
        self.assertIsNotNone(lesson_after["words"][0]["next_review_date"])
        self.assertEqual(lesson_after["words"][0]["word_forms"][0]["id"], form_word["id"])
        self.assertEqual(lesson_after["words"][0]["word_forms"][0]["completed_round"], 0)

    # ==================== VOICE-01: GIỌNG BE/AE & TÁCH BIỆT % KHỚP VĂN BẢN ====================

    def test_voice_01_accent_persistence_and_honest_scoring(self) -> None:
        sess, _, _ = self._register_client("voice01@example.com")
        uid = sess.get(f"{self.base_url}/api/auth/session").json()["learner"]["user_id"]

        # Đổi giọng sang BE en-GB và kiểm tra lưu theo tài khoản
        pref_res = sess.post(f"{self.base_url}/api/learner/preferences", json={"preferred_accent": "en-GB"})
        self.assertEqual(pref_res.status_code, 200)
        self.assertEqual(pref_res.json()["learner"]["preferred_accent"], "en-GB")

        saved = self.db.save_words_to_lesson(
            user_id=uid,
            items=[{"term": "robust", "pos": "adjective", "meaning_vi": "bền vững", "examples": ["It is a robust plan."]}],
            operation_id="op-voice-word",
        )
        word_id = saved["lesson"]["words"][0]["id"]

        # Chấm qua bản chép lời -> bắt buộc gắn nhãn `transcript_match` (% khớp văn bản), KHÔNG mạo danh `pronunciation`
        assess_res = sess.post(
            f"{self.base_url}/api/pronunciation/assess",
            json={
                "lesson_word_id": word_id,
                "mode": "sentence",
                "locale": "en-GB",
                "reference_text": "It is a robust plan.",
                "target_word": "robust",
                "client_transcript": "it's a robust plan",
                "operation_id": "op-voice-att-1",
            },
        )
        self.assertEqual(assess_res.status_code, 200)
        body = assess_res.json()
        self.assertEqual(body["score_type"], "transcript_match")
        self.assertEqual(body["score"], 100.0)
        self.assertEqual(body["feedback"]["words"], [])

    # ==================== SHAD-01 & SHAD-02: SHADOWING HẰNG NGÀY 14 CÂU ====================

    def test_shad_01_and_02_daily_consistency_and_contractions(self) -> None:
        sess_desktop, _, _ = self._register_client("shad@example.com", "secret123")

        # Đăng nhập cùng tài khoản trên phiên thứ hai (mô phỏng iPhone Màn hình chính)
        sess_iphone = self._make_session()
        login_res = sess_iphone.post(
            f"{self.base_url}/api/auth/login",
            json={"email": "shad@example.com", "password": "secret123"},
        )
        sess_iphone.headers.update({"X-CSRF-Token": login_res.json()["csrf_token"]})

        # SHAD-01: Desktop và iPhone mở cùng ngày -> nhận đúng cùng bài mẫu 14 câu "A Quick Bite Before the Meeting"
        d_set = sess_desktop.get(f"{self.base_url}/api/shadowing/today").json()["shadowing_set"]
        i_set = sess_iphone.get(f"{self.base_url}/api/shadowing/today").json()["shadowing_set"]

        self.assertEqual(d_set["id"], i_set["id"])
        self.assertEqual(d_set["title_en"], "A Quick Bite Before the Meeting")
        self.assertEqual(d_set["total_sentences"], 14)
        self.assertEqual([s["text_en"] for s in d_set["sentences"]], [s["text_en"] for s in i_set["sentences"]])

        # Kiểm tra bài mẫu có cả câu 11-18 từ VÀ câu 19-25 từ cho SHAD-02
        word_counts = [len(s["text_en"].split()) for s in d_set["sentences"]]
        self.assertTrue(any(11 <= c <= 18 for c in word_counts))
        self.assertTrue(any(19 <= c <= 25 for c in word_counts))

        # Kiểm tra chấp nhận dạng rút gọn tương đương ("I have not made up my mind..." == "I haven't made up my mind...")
        m_score = compute_transcript_match_score(
            "I haven't made up my mind yet about what to order.",
            "I have not made up my mind yet about what to order",
        )
        self.assertEqual(m_score["score"], 100.0)

        # Kiểm tra tiến độ nói n/N: gõ hoặc mở đáp án KHÔNG tăng spoken_completed_count; nói thành công tăng đúng 1 lần/câu
        first_sent = d_set["sentences"][0]
        after_reveal = sess_iphone.post(
            f"{self.base_url}/api/shadowing/typing",
            json={"sentence_id": first_sent["id"], "typing_status": "matched", "answer_revealed": True},
        ).json()["shadowing_set"]
        self.assertEqual(after_reveal["spoken_completed_count"], 0)

        after_speak_1 = sess_iphone.post(
            f"{self.base_url}/api/shadowing/assess",
            json={
                "sentence_id": first_sent["id"],
                "locale": "en-US",
                "reference_text": first_sent["text_en"],
                "client_transcript": first_sent["text_en"],
                "operation_id": "op-shad-speak-1",
            },
        ).json()["shadowing_set"]
        self.assertEqual(after_speak_1["spoken_completed_count"], 1)

        # Nói lại cùng câu đó lần 2 -> spoken_completed_count vẫn là 1 (mỗi câu tính tối đa 1 lần)
        after_speak_2 = sess_iphone.post(
            f"{self.base_url}/api/shadowing/assess",
            json={
                "sentence_id": first_sent["id"],
                "locale": "en-US",
                "reference_text": first_sent["text_en"],
                "client_transcript": first_sent["text_en"],
                "operation_id": "op-shad-speak-2",
            },
        ).json()["shadowing_set"]
        self.assertEqual(after_speak_2["spoken_completed_count"], 1)

        # Desktop mở lại thấy ngay tiến độ từ iPhone
        d_refreshed = sess_desktop.get(f"{self.base_url}/api/shadowing/today").json()["shadowing_set"]
        self.assertEqual(d_refreshed["spoken_completed_count"], 1)

    # ==================== SYNC-01: ĐỒNG BỘ 2 THIẾT BỊ & CÔ LẬP QUYỀN TÀI KHOẢN ====================

    def test_sync_01_cross_device_and_account_isolation(self) -> None:
        sess_a, _, _ = self._register_client("alice@example.com")
        sess_b, _, _ = self._register_client("bob@example.com")

        with patch("backend.api_server.lookup_term_dictionary") as mock_dict:
            mock_dict.return_value = {
                "term": "vigorous",
                "pos": "adjective",
                "ipa_gb": "/ˈvɪɡ.ər.əs/",
                "ipa_us": "/ˈvɪɡ.ɚ.əs/",
                "meaning_vi": "sôi nổi, mạnh mẽ",
                "meaning_en": "strong, healthy, and full of energy",
                "examples": ["Take vigorous exercise daily."],
                "audio_gb_url": "",
                "audio_us_url": "",
                "source_name": "Free Dictionary API / Wiktionary",
                "license_note": "CC BY-SA 3.0",
                "word_forms": [],
            }
            save_res = sess_a.post(
                f"{self.base_url}/api/lessons/save-words",
                json={"terms": ["vigorous"], "operation_id": "op-sync-alice-1"},
            )
            self.assertEqual(save_res.status_code, 200)
            alice_lesson_id = save_res.json()["lesson"]["id"]
            alice_word_id = save_res.json()["lesson"]["words"][0]["id"]

        # Tài khoản khác (Bob) cố đọc hoặc ghi vào buổi học của Alice -> bị chặn hoàn toàn (404)
        bob_read = sess_b.get(f"{self.base_url}/api/lessons/{alice_lesson_id}")
        self.assertEqual(bob_read.status_code, 404)

        bob_mutate = sess_b.post(
            f"{self.base_url}/api/study/attempt",
            json={"lesson_word_id": alice_word_id, "round": 1, "typed_text": "vigorous", "operation_id": "op-bob-hack"},
        )
        self.assertEqual(bob_mutate.status_code, 404)
        self.assertEqual(sess_b.get(f"{self.base_url}/api/lessons").json()["lessons"], [])

    # ==================== DOCS-01: XEM TRƯỚC, RIÊNG TƯ & LỖI CHIA SẺ KHÔNG TẠO TRÙNG ====================

    def test_docs_01_export_preview_and_partial_share_failure_no_duplicate_doc(self) -> None:
        sess, _, learner = self._register_client("exporter@example.com")
        uid = learner["user_id"]

        saved = self.db.save_words_to_lesson(
            user_id=uid,
            items=[{"term": "delicate", "pos": "adjective", "meaning_vi": "tinh xảo, mong manh", "examples": ["Delicate glass wings."]}],
            operation_id="op-docs-init",
        )
        lesson_id = saved["lesson"]["id"]

        # 1. Xem trước nội dung
        prev = sess.post(f"{self.base_url}/api/exports/preview", json={"lesson_id": lesson_id})
        self.assertEqual(prev.status_code, 200)
        self.assertIn("delicate", prev.json()["preview_text"])

        # 2. Gắn token OAuth mẫu ở phía server (đảm bảo API session KHÔNG lộ access_token ra client)
        self.db.save_google_token(
            user_id=uid,
            google_email="teacher@gmail.com",
            access_token="server-secret-google-token",
            refresh_token="server-secret-refresh",
            expires_at="2099-01-01T00:00:00+00:00",
            scopes="openid email https://www.googleapis.com/auth/documents https://www.googleapis.com/auth/drive.file",
        )
        sess_info = sess.get(f"{self.base_url}/api/auth/session").json()
        self.assertNotIn("server-secret-google-token", json.dumps(sess_info))
        self.assertEqual(sess_info["learner"]["google_connected_email"], "teacher@gmail.com")

        # 3. Mô phỏng tạo Google Doc thành công lần 1 nhưng chia sẻ Drive lỗi -> lần 2 thử lại chia sẻ KHÔNG gọi tạo Doc mới!
        from backend.adapters.gdocs_adapter import GoogleDocsError

        with patch("backend.api_server.create_google_doc") as mock_create, patch(
            "backend.api_server.share_google_doc_viewer"
        ) as mock_share:
            mock_create.return_value = ("gdoc-real-123", "https://docs.google.com/document/d/gdoc-real-123/edit")
            mock_share.side_effect = GoogleDocsError("DRIVE_SHARE_FAILED", "Chính sách tổ chức chặn chia sẻ ngoài miền.", 422)

            r1 = sess.post(
                f"{self.base_url}/api/exports/google-docs",
                json={
                    "lesson_id": lesson_id,
                    "recipient_email": "student@gmail.com",
                    "confirmed": True,
                    "operation_id": "op-exp-try-1",
                },
            )
            self.assertEqual(r1.status_code, 207)
            self.assertEqual(r1.json()["export"]["doc_id"], "gdoc-real-123")
            self.assertEqual(mock_create.call_count, 1)

            # Lần 2: Sửa lỗi chia sẻ -> thử lại -> create_google_doc KHÔNG được gọi thêm lần nào!
            mock_share.side_effect = None
            r2 = sess.post(
                f"{self.base_url}/api/exports/google-docs",
                json={
                    "lesson_id": lesson_id,
                    "recipient_email": "student@gmail.com",
                    "confirmed": True,
                    "operation_id": "op-exp-try-2",
                },
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()["export"]["status"], "completed")
            self.assertEqual(r2.json()["export"]["doc_id"], "gdoc-real-123")
            self.assertEqual(mock_create.call_count, 1)

    def test_sync_api_keys_config_and_lessons_back_to_import(self) -> None:
        sess, _, _ = self._register_client("apikeys@example.com")

        # 1. Lưu khóa GEMINI_API_KEY và một khóa bất kỳ CUSTOM_PROVIDER_KEY từ màn Đồng bộ
        r_gem = sess.post(
            f"{self.base_url}/api/settings/api-keys",
            json={"key_name": "GEMINI_API_KEY", "key_value": "AIzaSyTestSecretKey9876"},
        )
        self.assertEqual(r_gem.status_code, 200)
        self.assertTrue(r_gem.json()["capabilities"]["ocr"]["configured"])
        # Đảm bảo phản hồi chỉ trả bản che (masked), KHÔNG lộ khóa gốc xuống trình duyệt
        self.assertNotIn("AIzaSyTestSecretKey9876", r_gem.text)
        self.assertIn("AIza••••9876", r_gem.text)

        r_any = sess.post(
            f"{self.base_url}/api/settings/api-keys",
            json={"key_name": "MY_CUSTOM_API_KEY", "key_value": "sk-custom-abcdef1234"},
        )
        self.assertEqual(r_any.status_code, 200)
        self.assertIn("MY_CUSTOM_API_KEY", r_any.text)
        self.assertNotIn("sk-custom-abcdef1234", r_any.text)

        # Khôi phục gemini_api_key rỗng cho môi trường test
        sess.post(f"{self.base_url}/api/settings/api-keys", json={"key_name": "GEMINI_API_KEY", "key_value": ""})

    def test_wrapped_ocr_options_and_refresh_relookup_delete_word(self) -> None:
        # 1. Đáp án bị ngắt dòng trong nút bấm ("Only the Milky\nWay", "Only stars and\ngalaxies")
        wrapped_ocr = (
            "Which objects belong to our solar system?\n"
            "Only the Milky\n"
            "Way\n"
            "Only stars and\n"
            "galaxies\n"
            "Earth, Sun, and planets"
        )
        extracted = extract_vocabulary_candidates(wrapped_ocr)
        terms = [c["term"] for c in extracted["candidates"]]
        self.assertEqual(terms, ["milky way", "stars", "galaxies", "earth", "sun", "planets"])
        self.assertNotIn("only the milky", terms)
        self.assertNotIn("only stars and", terms)

        # 2. Kiểm tra Làm mới nghĩa cả buổi, Tra lại từ điển từng từ (kèm sửa tên từ) và Xóa mục từ thừa
        sess, _, _ = self._register_client("fixmeaning@example.com")
        r_save = sess.post(
            f"{self.base_url}/api/lessons/save-words",
            json={
                "terms": [
                    {"term": "only the milky", "meaning_vi": "Dải Ng"},
                    {"term": "only stars and", "meaning_vi": "Chỉ có"},
                    {"term": "earth", "meaning_vi": "Hành"},
                ],
                "skip_dictionary": True,
                "operation_id": "op-broken-seed-1",
            },
        )
        self.assertEqual(r_save.status_code, 200)
        lesson = r_save.json()["lesson"]
        words_by_term = {w["term"]: w for w in lesson["words"]}

        # Xóa mảnh từ thừa "only stars and"
        r_del = sess.post(
            f"{self.base_url}/api/words/delete",
            json={"word_id": words_by_term["only stars and"]["id"]},
        )
        self.assertEqual(r_del.status_code, 200)
        self.assertEqual(len(r_del.json()["lessons"][0]["words"]), 2)

        with patch("backend.api_server.lookup_term_dictionary") as mock_lookup:
            def _fake_lookup(term: str, **kwargs):
                if term.lower() == "milky way":
                    return {
                        "term": "Milky Way",
                        "pos": "proper noun",
                        "ipa_gb": "/ˌmɪlki ˈweɪ/",
                        "ipa_us": "/ˌmɪlki ˈweɪ/",
                        "meaning_vi": "dải Ngân Hà",
                        "meaning_en": "The galaxy that contains our Solar System.",
                        "examples": ["The Milky Way stretches across the night sky."],
                        "audio_gb_url": "",
                        "audio_us_url": "",
                        "source_name": "Free Dictionary API / Wiktionary",
                        "license_note": "Wiktionary CC BY-SA 3.0",
                        "word_forms": [],
                    }
                return {
                    "term": "earth",
                    "pos": "noun",
                    "ipa_gb": "/ɜːθ/",
                    "ipa_us": "/ɝːθ/",
                    "meaning_vi": "Trái Đất",
                    "meaning_en": "The third planet from the Sun.",
                    "examples": ["The Earth revolves around the Sun."],
                    "audio_gb_url": "",
                    "audio_us_url": "",
                    "source_name": "Free Dictionary API / Wiktionary",
                    "license_note": "Wiktionary CC BY-SA 3.0",
                    "word_forms": [],
                }

            mock_lookup.side_effect = _fake_lookup

            # Đổi "only the milky" -> "Milky Way" và bấm Tra lại từ điển
            r_relookup = sess.post(
                f"{self.base_url}/api/words/relookup",
                json={"word_id": words_by_term["only the milky"]["id"], "term": "Milky Way"},
            )
            self.assertEqual(r_relookup.status_code, 200)
            self.assertEqual(r_relookup.json()["word"]["meaning_vi"], "dải Ngân Hà")

            # Bấm Làm mới nghĩa toàn bộ buổi học -> "earth: Hành" được cập nhật thành "Trái Đất" + IPA + ví dụ
            r_refresh = sess.post(
                f"{self.base_url}/api/lessons/refresh-dictionary",
                json={"lesson_id": lesson["id"]},
            )
            self.assertEqual(r_refresh.status_code, 200)
            refreshed_words = {w["term"].lower(): w for w in r_refresh.json()["lesson"]["words"]}
            self.assertEqual(refreshed_words["earth"]["meaning_vi"], "Trái Đất")
            self.assertEqual(refreshed_words["earth"]["ipa_us"], "/ɝːθ/")
            self.assertEqual(len(refreshed_words["earth"]["examples"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
