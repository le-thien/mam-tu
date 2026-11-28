"""Máy chủ HTTP/API cùng miền cho Mầm Từ (phục vụ cả REST API có kiểm soát quyền sở hữu & tĩnh PWA)."""

from __future__ import annotations

import base64
import hmac
import hashlib
import json
import mimetypes
import traceback
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from backend.auth import (
    generate_session_tokens,
    hash_password,
    validate_email,
    verify_password,
)
from backend.candidate_extractor import extract_vocabulary_candidates
from backend.config import AppConfig, ROOT_DIR
from backend.db import MamTuDB, local_date_for_tz
from backend.adapters.dictionary_adapter import lookup_term_dictionary
from backend.adapters.gdocs_adapter import (
    GoogleDocsError,
    build_google_oauth_url,
    create_google_doc,
    ensure_fresh_google_access_token,
    exchange_google_code,
    format_lesson_export_text,
    share_google_doc_viewer,
)
from backend.adapters.ocr_adapter import OcrError, run_gemini_ocr, validate_and_normalize_image
from backend.adapters.shadowing_adapter import generate_daily_shadowing_content
from backend.adapters.speech_adapter import SpeechError, assess_speech

FRONTEND_DIR = ROOT_DIR / "frontend"
SESSION_COOKIE_NAME = "mamtu_sid"


class ApiException(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def create_app_server(config: AppConfig | None = None, db: MamTuDB | None = None) -> tuple[ThreadingHTTPServer, MamTuDB, AppConfig]:
    cfg = config or AppConfig.from_env()
    database = db or MamTuDB(cfg.sqlite_path)

    class MamTuHandler(BaseHTTPRequestHandler):
        server_version = "MamTuServer/1.0"

        def log_message(self, fmt: str, *args: Any) -> None:
            # Không ghi email người nhận hoặc dữ liệu nhạy cảm ra log công khai
            if cfg.app_env != "test":
                super().log_message(fmt, *args)

        # ==================== TIỆN ÍCH PHẢN HỒI & XÁC THỰC ====================

        def _send_json(self, status: int, payload: dict, extra_headers: dict[str, str] | None = None) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _send_error_json(self, status: int, code: str, message: str) -> None:
            self._send_json(status, {"ok": False, "error": {"code": code, "message": message}})

        def _read_json_body(self, max_bytes: int = 18 * 1024 * 1024) -> dict:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            if length > max_bytes:
                raise ApiException("PAYLOAD_TOO_LARGE", "Dữ liệu gửi lên vượt quá giới hạn cho phép.", 413)
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("JSON root must be object")
                return data
            except Exception:
                raise ApiException("INVALID_JSON", "Dữ liệu yêu cầu không đúng định dạng JSON.", 400)

        def _get_session_id(self) -> str:
            raw_cookie = self.headers.get("Cookie") or ""
            if raw_cookie:
                jar = cookies.SimpleCookie()
                try:
                    jar.load(raw_cookie)
                    if SESSION_COOKIE_NAME in jar:
                        return jar[SESSION_COOKIE_NAME].value
                except Exception:
                    pass
            # Hỗ trợ header Authorization Bearer cho kiểm thử tự động nếu cần
            auth_hdr = self.headers.get("Authorization") or ""
            if auth_hdr.startswith("Bearer "):
                return auth_hdr[7:].strip()
            return ""

        def _require_auth(self, check_csrf: bool = False) -> dict:
            sid = self._get_session_id()
            user = database.get_session_user(sid)
            if not user:
                raise ApiException("UNAUTHORIZED", "Vui lòng đăng nhập để tiếp tục và đồng bộ dữ liệu.", 401)
            if check_csrf and self.headers.get("Cookie"):
                csrf_hdr = (self.headers.get("X-CSRF-Token") or "").strip()
                if not csrf_hdr or not hmac.compare_digest(csrf_hdr, user["csrf_token"]):
                    raise ApiException("INVALID_CSRF", "Phiên bảo mật không khớp. Vui lòng tải lại trang.", 403)
            return user

        def _make_session_cookie(self, session_id: str, clear: bool = False) -> str:
            secure_flag = "; Secure" if cfg.app_base_url.startswith("https://") else ""
            if clear:
                return f"{SESSION_COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax{secure_flag}"
            return f"{SESSION_COOKIE_NAME}={session_id}; Path=/; Max-Age=2592000; HttpOnly; SameSite=Lax{secure_flag}"

        def _sign_oauth_state(self, user_id: str) -> str:
            sig = hmac.new(cfg.session_secret.encode("utf-8"), user_id.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
            return f"{user_id}.{sig}"

        def _verify_oauth_state(self, state_str: str) -> str:
            if "." not in (state_str or ""):
                raise ApiException("INVALID_OAUTH_STATE", "Trạng thái xác thực Google không hợp lệ.", 400)
            uid, sig = state_str.split(".", 1)
            expected = hmac.new(cfg.session_secret.encode("utf-8"), uid.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
            if not hmac.compare_digest(sig, expected):
                raise ApiException("INVALID_OAUTH_STATE", "Chữ ký trạng thái OAuth không khớp.", 400)
            return uid

        # ==================== ĐỊNH TUYẾN HTTP ====================

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                if path.startswith("/api/"):
                    self._handle_api_get(path, parse_qs(parsed.query))
                else:
                    self._serve_static(path)
            except ApiException as exc:
                self._send_error_json(exc.status, exc.code, exc.message)
            except LookupError as exc:
                self._send_error_json(404, "NOT_FOUND", str(exc))
            except Exception:
                if cfg.app_env == "development":
                    traceback.print_exc()
                self._send_error_json(500, "INTERNAL_ERROR", "Đã xảy ra lỗi xử lý trên máy chủ. Vui lòng thử lại.")

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                if not path.startswith("/api/"):
                    raise ApiException("METHOD_NOT_ALLOWED", "Đường dẫn không hỗ trợ POST.", 405)
                self._handle_api_post(path)
            except ApiException as exc:
                self._send_error_json(exc.status, exc.code, exc.message)
            except LookupError as exc:
                self._send_error_json(404, "NOT_FOUND", str(exc))
            except ValueError as exc:
                msg = str(exc)
                if ":" in msg and msg.split(":", 1)[0].isupper():
                    code, detail = msg.split(":", 1)
                    self._send_error_json(400, code, detail)
                else:
                    self._send_error_json(400, "VALIDATION_ERROR", msg)
            except Exception:
                if cfg.app_env == "development":
                    traceback.print_exc()
                self._send_error_json(500, "INTERNAL_ERROR", "Đã xảy ra lỗi xử lý trên máy chủ. Vui lòng thử lại.")

        # ==================== XỬ LÝ GET API ====================

        def _handle_api_get(self, path: str, query: dict[str, list[str]]) -> None:
            if path == "/api/health":
                self._send_json(200, {"ok": True, "capabilities": cfg.provider_capabilities()})
                return

            if path == "/api/auth/session":
                sid = self._get_session_id()
                user = database.get_session_user(sid)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "authenticated": bool(user),
                        "learner": (
                            {
                                "user_id": user["user_id"],
                                "email": user["email"],
                                "timezone": user["timezone"],
                                "preferred_accent": user["preferred_accent"],
                                "google_connected_email": user["google_connected_email"],
                            }
                            if user
                            else None
                        ),
                        "csrf_token": user["csrf_token"] if user else None,
                        "capabilities": cfg.provider_capabilities(),
                        "server_time": MamTuDB._now_iso(),
                    },
                )
                return

            if path == "/api/google/oauth/callback":
                code = (query.get("code") or [""])[0]
                state_param = (query.get("state") or [""])[0]
                err_param = (query.get("error") or [""])[0]
                if err_param or not code:
                    self._redirect_html("/?google_oauth=cancelled")
                    return
                uid = self._verify_oauth_state(state_param)
                try:
                    tok = exchange_google_code(
                        code=code,
                        client_id=cfg.google_client_id,
                        client_secret=cfg.google_client_secret,
                        redirect_uri=cfg.google_redirect_uri,
                    )
                    database.save_google_token(
                        user_id=uid,
                        google_email=tok["google_email"],
                        access_token=tok["access_token"],
                        refresh_token=tok["refresh_token"],
                        expires_at=tok["expires_at"],
                        scopes=tok["scopes"],
                    )
                    self._redirect_html("/?google_oauth=connected")
                except GoogleDocsError:
                    self._redirect_html("/?google_oauth=error")
                return

            user = self._require_auth(check_csrf=False)
            uid = user["user_id"]

            if path == "/api/lessons":
                lessons = database.list_lessons(uid)
                self._send_json(200, {"ok": True, "lessons": lessons, "synced_at": MamTuDB._now_iso()})
                return

            if path.startswith("/api/lessons/"):
                lesson_id = path.split("/api/lessons/", 1)[1].strip("/")
                detail = database.get_lesson(uid, lesson_id)
                if not detail:
                    raise LookupError("Không tìm thấy buổi học.")
                self._send_json(200, {"ok": True, "lesson": detail})
                return

            if path == "/api/shadowing/today":
                requested_date = (query.get("date") or [""])[0].strip()
                target_date = requested_date or local_date_for_tz(user["timezone"])
                existing_set = database.get_shadowing_set_by_date(uid, target_date)
                if not existing_set:
                    # Nếu xem ngày cũ chưa từng mở -> không tạo bài bù lùi ngày!
                    today_date = local_date_for_tz(user["timezone"])
                    if target_date != today_date:
                        raise LookupError("Không có bài Shadowing cho ngày đã chọn (không tự tạo bài bù).")
                    learned_terms = database.get_recent_learned_terms(uid, limit=15)
                    history = database.list_shadowing_history(uid, limit=10)
                    recent_titles = [h["title_en"] for h in history]
                    generated = generate_daily_shadowing_content(
                        local_date=target_date,
                        learned_terms=learned_terms,
                        recent_titles=recent_titles,
                        gemini_api_key=cfg.gemini_api_key,
                        model=cfg.gemini_shadowing_model,
                    )
                    existing_set = database.create_locked_shadowing_set(
                        user_id=uid,
                        local_date=target_date,
                        title_en=generated["title_en"],
                        topic=generated["topic"],
                        source=generated["source"],
                        sentences=generated["sentences"],
                    )
                history_list = database.list_shadowing_history(uid, limit=14)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "shadowing_set": existing_set,
                        "history": history_list,
                        "synced_at": MamTuDB._now_iso(),
                    },
                )
                return

            if path == "/api/google/oauth/start":
                state_str = self._sign_oauth_state(uid)
                try:
                    auth_url = build_google_oauth_url(
                        client_id=cfg.google_client_id,
                        redirect_uri=cfg.google_redirect_uri,
                        state_token=state_str,
                    )
                except GoogleDocsError as gerr:
                    raise ApiException(gerr.code, gerr.message, gerr.status_code)
                self._send_json(200, {"ok": True, "auth_url": auth_url})
                return

            if path == "/api/settings/api-keys":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "keys": cfg.masked_keys_summary(),
                        "azure_region": cfg.azure_speech_region,
                        "capabilities": cfg.provider_capabilities(),
                    },
                )
                return

            raise ApiException("NOT_FOUND", "Không tìm thấy API yêu cầu.", 404)

        def _redirect_html(self, target: str) -> None:
            self.send_response(302)
            self.send_header("Location", target)
            self.end_headers()

        # ==================== XỬ LÝ POST API ====================

        def _handle_api_post(self, path: str) -> None:
            if path == "/api/auth/register":
                body = self._read_json_body()
                email = validate_email(body.get("email", ""))
                pw_hash = hash_password(body.get("password", ""))
                tz = (body.get("timezone") or "Asia/Ho_Chi_Minh").strip()
                learner = database.create_learner(email=email, password_hash=pw_hash, tz=tz)
                sid, csrf, exp = generate_session_tokens()
                database.create_session(learner["user_id"], sid, csrf, exp)
                self._send_json(
                    201,
                    {
                        "ok": True,
                        "learner": learner,
                        "csrf_token": csrf,
                        "session_token": sid,
                        "capabilities": cfg.provider_capabilities(),
                    },
                    extra_headers={"Set-Cookie": self._make_session_cookie(sid)},
                )
                return

            if path == "/api/auth/login":
                body = self._read_json_body()
                email = validate_email(body.get("email", ""))
                row = database.get_learner_by_email(email)
                if not row or not verify_password(body.get("password", ""), row["password_hash"]):
                    raise ApiException("INVALID_CREDENTIALS", "Email hoặc mật khẩu không đúng.", 401)
                sid, csrf, exp = generate_session_tokens()
                database.create_session(row["user_id"], sid, csrf, exp)
                learner = database.get_learner_public(row["user_id"])
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "learner": learner,
                        "csrf_token": csrf,
                        "session_token": sid,
                        "capabilities": cfg.provider_capabilities(),
                    },
                    extra_headers={"Set-Cookie": self._make_session_cookie(sid)},
                )
                return

            if path == "/api/auth/logout":
                sid = self._get_session_id()
                database.delete_session(sid)
                self._send_json(
                    200,
                    {"ok": True},
                    extra_headers={"Set-Cookie": self._make_session_cookie("", clear=True)},
                )
                return

            user = self._require_auth(check_csrf=True)
            uid = user["user_id"]

            if path == "/api/learner/preferences":
                body = self._read_json_body()
                updated = database.update_learner_prefs(
                    uid,
                    preferred_accent=body.get("preferred_accent"),
                    tz=body.get("timezone"),
                )
                self._send_json(200, {"ok": True, "learner": updated})
                return

            if path == "/api/ocr/extract":
                body = self._read_json_body()
                b64_img = (body.get("image_base64") or "").strip()
                filename = (body.get("filename") or "").strip()
                if "," in b64_img and b64_img.startswith("data:"):
                    b64_img = b64_img.split(",", 1)[1]
                try:
                    raw_bytes = base64.b64decode(b64_img, validate=False)
                except Exception:
                    raise ApiException("INVALID_IMAGE", "Dữ liệu ảnh gửi lên bị lỗi.", 400)

                try:
                    norm_bytes, mime, dims = validate_and_normalize_image(raw_bytes, filename=filename)
                    raw_ocr_text = run_gemini_ocr(
                        image_bytes=norm_bytes,
                        mime_type=mime,
                        api_key=cfg.gemini_api_key,
                        model=cfg.gemini_ocr_model,
                    )
                except OcrError as oerr:
                    raise ApiException(oerr.code, oerr.message, oerr.status_code)

                extracted = extract_vocabulary_candidates(raw_ocr_text)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "raw_ocr_text": raw_ocr_text,
                        "image_size": {"width": dims[0], "height": dims[1]},
                        "extraction_mode": extracted["mode"],
                        "candidates": extracted["candidates"],
                    },
                )
                return

            if path == "/api/candidates/parse-text":
                body = self._read_json_body()
                raw_text = str(body.get("text") or "")
                extracted = extract_vocabulary_candidates(raw_text)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "extraction_mode": extracted["mode"],
                        "candidates": extracted["candidates"],
                    },
                )
                return

            if path == "/api/lessons/save-words":
                body = self._read_json_body()
                selected_terms = body.get("terms") or []
                operation_id = (body.get("operation_id") or "").strip()
                skip_dictionary = bool(body.get("skip_dictionary", False))
                if not isinstance(selected_terms, list) or not selected_terms:
                    raise ApiException("EMPTY_SELECTION", "Vui lòng chọn ít nhất một thẻ từ để lưu vào buổi học.", 400)

                enriched_items: list[dict] = []
                for entry in selected_terms:
                    if isinstance(entry, str):
                        term_str = entry.strip()
                        manual_overrides = {}
                    elif isinstance(entry, dict):
                        term_str = str(entry.get("term") or "").strip()
                        manual_overrides = entry
                    else:
                        continue
                    if not term_str:
                        continue

                    if skip_dictionary:
                        dict_info = {
                            "term": term_str,
                            "pos": manual_overrides.get("pos", ""),
                            "ipa_gb": manual_overrides.get("ipa_gb", ""),
                            "ipa_us": manual_overrides.get("ipa_us", ""),
                            "meaning_vi": manual_overrides.get("meaning_vi", ""),
                            "meaning_en": manual_overrides.get("meaning_en", ""),
                            "examples": manual_overrides.get("examples", []),
                            "source_name": "manual",
                            "license_note": "Nhập thủ công (chờ tra cứu khi trực tuyến).",
                            "word_forms": [],
                        }
                    else:
                        dict_info = lookup_term_dictionary(
                            term=term_str,
                            gemini_api_key=cfg.gemini_api_key,
                            oxford_app_id=cfg.oxford_app_id,
                            oxford_app_key=cfg.oxford_app_key,
                        )
                        for k in ("meaning_vi", "meaning_en", "ipa_gb", "ipa_us", "pos"):
                            if manual_overrides.get(k):
                                dict_info[k] = manual_overrides[k]
                    enriched_items.append(dict_info)

                if not enriched_items:
                    raise ApiException("EMPTY_SELECTION", "Không có từ hợp lệ nào để lưu.", 400)

                saved = database.save_words_to_lesson(
                    user_id=uid,
                    items=enriched_items,
                    operation_id=operation_id,
                )
                self._send_json(200, {"ok": True, **saved, "synced_at": MamTuDB._now_iso()})
                return

            if path == "/api/words/update":
                body = self._read_json_body()
                word_id = (body.get("word_id") or "").strip()
                updated = database.update_word_content(
                    user_id=uid,
                    word_id=word_id,
                    term=body.get("term"),
                    meaning_vi=body.get("meaning_vi"),
                    meaning_en=body.get("meaning_en"),
                    ipa_gb=body.get("ipa_gb"),
                    ipa_us=body.get("ipa_us"),
                    examples=body.get("examples"),
                )
                self._send_json(200, {"ok": True, "word": updated})
                return

            if path == "/api/words/relookup":
                body = self._read_json_body()
                word_id = (body.get("word_id") or "").strip()
                lessons_all = database.list_lessons(uid)
                found_word = None
                for ls in lessons_all:
                    for rw in ls.get("words") or []:
                        if rw["id"] == word_id:
                            found_word = rw
                            break
                        for wf in rw.get("word_forms") or []:
                            if wf["id"] == word_id:
                                found_word = wf
                                break
                if not found_word:
                    raise LookupError("Không tìm thấy mục từ.")
                target_term = (body.get("term") or found_word["term"] or "").strip()
                dict_info = lookup_term_dictionary(
                    term=target_term,
                    gemini_api_key=cfg.gemini_api_key,
                    oxford_app_id=cfg.oxford_app_id,
                    oxford_app_key=cfg.oxford_app_key,
                )
                updated = database.update_word_content(
                    user_id=uid,
                    word_id=word_id,
                    term=target_term,
                    pos=dict_info.get("pos") or found_word.get("pos"),
                    meaning_vi=dict_info.get("meaning_vi") or found_word.get("meaning_vi"),
                    meaning_en=dict_info.get("meaning_en") or found_word.get("meaning_en"),
                    ipa_gb=dict_info.get("ipa_gb") or found_word.get("ipa_gb"),
                    ipa_us=dict_info.get("ipa_us") or found_word.get("ipa_us"),
                    examples=dict_info.get("examples") or found_word.get("examples"),
                    audio_gb_url=dict_info.get("audio_gb_url") or found_word.get("audio_gb_url"),
                    audio_us_url=dict_info.get("audio_us_url") or found_word.get("audio_us_url"),
                    source_name=dict_info.get("source_name"),
                    license_note=dict_info.get("license_note"),
                )
                self._send_json(200, {"ok": True, "word": updated, "synced_at": MamTuDB._now_iso()})
                return

            if path == "/api/words/delete":
                body = self._read_json_body()
                word_id = (body.get("word_id") or "").strip()
                remaining = database.delete_word(user_id=uid, word_id=word_id)
                self._send_json(200, {"ok": True, "lessons": remaining, "synced_at": MamTuDB._now_iso()})
                return

            if path == "/api/lessons/refresh-dictionary":
                body = self._read_json_body()
                lesson_id = (body.get("lesson_id") or "").strip()
                detail = database.get_lesson(uid, lesson_id)
                if not detail:
                    raise LookupError("Không tìm thấy buổi học.")
                flat_words = []
                for rw in detail.get("words") or []:
                    flat_words.append(rw)
                    flat_words.extend(rw.get("word_forms") or [])
                for w_item in flat_words:
                    d_info = lookup_term_dictionary(
                        term=w_item["term"],
                        gemini_api_key=cfg.gemini_api_key,
                        oxford_app_id=cfg.oxford_app_id,
                        oxford_app_key=cfg.oxford_app_key,
                    )
                    database.update_word_content(
                        user_id=uid,
                        word_id=w_item["id"],
                        pos=d_info.get("pos") or w_item.get("pos"),
                        meaning_vi=d_info.get("meaning_vi") or w_item.get("meaning_vi"),
                        meaning_en=d_info.get("meaning_en") or w_item.get("meaning_en"),
                        ipa_gb=d_info.get("ipa_gb") or w_item.get("ipa_gb"),
                        ipa_us=d_info.get("ipa_us") or w_item.get("ipa_us"),
                        examples=d_info.get("examples") or w_item.get("examples"),
                        audio_gb_url=d_info.get("audio_gb_url") or w_item.get("audio_gb_url"),
                        audio_us_url=d_info.get("audio_us_url") or w_item.get("audio_us_url"),
                        source_name=d_info.get("source_name"),
                        license_note=d_info.get("license_note"),
                    )
                refreshed = database.get_lesson(uid, lesson_id)
                self._send_json(200, {"ok": True, "lesson": refreshed, "synced_at": MamTuDB._now_iso()})
                return

            if path == "/api/study/attempt":
                body = self._read_json_body()
                res = database.record_study_attempt(
                    user_id=uid,
                    lesson_word_id=str(body.get("lesson_word_id") or ""),
                    round_num=int(body.get("round") or 1),
                    typed_text=str(body.get("typed_text") or ""),
                    operation_id=str(body.get("operation_id") or ""),
                )
                self._send_json(200, {"ok": True, **res, "synced_at": MamTuDB._now_iso()})
                return

            if path == "/api/pronunciation/assess":
                body = self._read_json_body()
                lesson_word_id = str(body.get("lesson_word_id") or "").strip()
                mode = str(body.get("mode") or "word").strip()
                locale = str(body.get("locale") or user["preferred_accent"]).strip()
                reference_text = str(body.get("reference_text") or "").strip()
                target_word = str(body.get("target_word") or "").strip()
                operation_id = str(body.get("operation_id") or "").strip()
                client_transcript = str(body.get("client_transcript") or "").strip()

                b64_audio = (body.get("audio_base64") or "").strip()
                mime_type = (body.get("mime_type") or "audio/webm").strip()
                audio_bytes = None
                if b64_audio:
                    if "," in b64_audio and b64_audio.startswith("data:"):
                        b64_audio = b64_audio.split(",", 1)[1]
                    audio_bytes = base64.b64decode(b64_audio)

                try:
                    assessed = assess_speech(
                        audio_bytes=audio_bytes,
                        mime_type=mime_type,
                        reference_text=reference_text,
                        locale=locale,
                        target_word=target_word,
                        azure_key=cfg.azure_speech_key,
                        azure_region=cfg.azure_speech_region,
                        gemini_api_key=cfg.gemini_api_key,
                        gemini_audio_model=cfg.gemini_audio_model,
                        client_transcript=client_transcript,
                    )
                except SpeechError as serr:
                    raise ApiException(serr.code, serr.message, serr.status_code)

                saved = database.record_pronunciation_attempt(
                    user_id=uid,
                    lesson_word_id=lesson_word_id,
                    mode=mode,
                    locale=locale,
                    example_text=reference_text if mode == "sentence" else "",
                    score=assessed["score"],
                    score_type=assessed["score_type"],
                    feedback=assessed["feedback"],
                    operation_id=operation_id,
                )
                self._send_json(200, {"ok": True, **saved, "provider": assessed["provider"]})
                return

            if path == "/api/shadowing/typing":
                body = self._read_json_body()
                updated_set = database.update_shadowing_sentence_progress(
                    user_id=uid,
                    sentence_id=str(body.get("sentence_id") or ""),
                    typing_status=body.get("typing_status"),
                    answer_revealed=body.get("answer_revealed"),
                )
                self._send_json(200, {"ok": True, "shadowing_set": updated_set, "synced_at": MamTuDB._now_iso()})
                return

            if path == "/api/shadowing/assess":
                body = self._read_json_body()
                sentence_id = str(body.get("sentence_id") or "").strip()
                locale = str(body.get("locale") or user["preferred_accent"]).strip()
                reference_text = str(body.get("reference_text") or "").strip()
                operation_id = str(body.get("operation_id") or "").strip()
                client_transcript = str(body.get("client_transcript") or "").strip()

                b64_audio = (body.get("audio_base64") or "").strip()
                mime_type = (body.get("mime_type") or "audio/webm").strip()
                audio_bytes = None
                if b64_audio:
                    if "," in b64_audio and b64_audio.startswith("data:"):
                        b64_audio = b64_audio.split(",", 1)[1]
                    audio_bytes = base64.b64decode(b64_audio)

                try:
                    assessed = assess_speech(
                        audio_bytes=audio_bytes,
                        mime_type=mime_type,
                        reference_text=reference_text,
                        locale=locale,
                        azure_key=cfg.azure_speech_key,
                        azure_region=cfg.azure_speech_region,
                        gemini_api_key=cfg.gemini_api_key,
                        gemini_audio_model=cfg.gemini_audio_model,
                        client_transcript=client_transcript,
                    )
                except SpeechError as serr:
                    raise ApiException(serr.code, serr.message, serr.status_code)

                updated_set = database.record_shadowing_attempt(
                    user_id=uid,
                    sentence_id=sentence_id,
                    locale=locale,
                    score_type=assessed["score_type"],
                    score=assessed["score"],
                    feedback=assessed["feedback"],
                    operation_id=operation_id,
                )
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "attempt": {
                            "score": assessed["score"],
                            "score_type": assessed["score_type"],
                            "locale": locale,
                            "feedback": assessed["feedback"],
                        },
                        "shadowing_set": updated_set,
                        "synced_at": MamTuDB._now_iso(),
                    },
                )
                return

            if path == "/api/exports/preview":
                body = self._read_json_body()
                lesson_id = str(body.get("lesson_id") or "").strip()
                lesson = database.get_lesson(uid, lesson_id)
                if not lesson:
                    raise LookupError("Không tìm thấy buổi học để xem trước.")
                preview_text = format_lesson_export_text(lesson, accent=user["preferred_accent"])
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "title": f"Mầm Từ — Sổ buổi học ngày {lesson['display_date']}",
                        "preview_text": preview_text,
                        "creator_google_email": user["google_connected_email"],
                        "oauth_configured": bool(cfg.google_client_id and cfg.google_client_secret),
                    },
                )
                return

            if path == "/api/exports/google-docs":
                body = self._read_json_body()
                lesson_id = str(body.get("lesson_id") or "").strip()
                recipient_email = validate_email(body.get("recipient_email") or "")
                operation_id = str(body.get("operation_id") or "").strip()
                confirmed = bool(body.get("confirmed", False))

                if not confirmed:
                    raise ApiException("CONFIRMATION_REQUIRED", "Vui lòng xác nhận xuất sau khi xem trước nội dung.", 400)

                lesson = database.get_lesson(uid, lesson_id)
                if not lesson:
                    raise LookupError("Không tìm thấy buổi học cần xuất.")

                token_row = database.get_google_token_server_only(uid)
                if not token_row:
                    raise ApiException(
                        "GOOGLE_NOT_CONNECTED",
                        "Chưa kết nối tài khoản Google tạo tài liệu. Vui lòng bấm Kết nối Google trước khi xuất.",
                        401,
                    )

                try:
                    access_token, refreshed_exp = ensure_fresh_google_access_token(
                        token_row, cfg.google_client_id, cfg.google_client_secret
                    )
                    if refreshed_exp:
                        database.save_google_token(
                            user_id=uid,
                            google_email=token_row["google_email"],
                            access_token=access_token,
                            refresh_token=token_row.get("refresh_token"),
                            expires_at=refreshed_exp,
                            scopes=token_row["scopes"],
                        )
                except GoogleDocsError as gerr:
                    raise ApiException(gerr.code, gerr.message, gerr.status_code)

                export_rec = database.get_or_init_doc_export(
                    user_id=uid,
                    lesson_id=lesson_id,
                    recipient_email=recipient_email,
                    creator_email=token_row["google_email"],
                    operation_id=operation_id,
                )

                if export_rec["status"] == "completed" and export_rec["doc_url"]:
                    self._send_json(200, {"ok": True, "export": export_rec})
                    return

                doc_id = export_rec["doc_id"]
                doc_url = export_rec["doc_url"]

                # Bước 1: Tạo Google Docs nếu chưa có doc_id (nếu thử lại sau lỗi chia sẻ thì bỏ qua bước này để không tạo file trùng!)
                if not doc_id:
                    title = f"Mầm Từ — Sổ buổi học ngày {lesson['display_date']}"
                    doc_body = format_lesson_export_text(lesson, accent=user["preferred_accent"])
                    try:
                        doc_id, doc_url = create_google_doc(access_token, title, doc_body)
                        export_rec = database.update_doc_export(
                            export_id=export_rec["id"],
                            user_id=uid,
                            status="created_share_failed",
                            doc_id=doc_id,
                            doc_url=doc_url,
                        )
                    except GoogleDocsError as gerr:
                        database.update_doc_export(
                            export_id=export_rec["id"],
                            user_id=uid,
                            status="failed",
                            error_code=gerr.code,
                            error_message=gerr.message,
                        )
                        raise ApiException(gerr.code, gerr.message, gerr.status_code)

                # Bước 2: Cấp quyền Người xem riêng tư cho Gmail người nhận
                try:
                    share_google_doc_viewer(access_token, doc_id, recipient_email)
                    final_rec = database.update_doc_export(
                        export_id=export_rec["id"],
                        user_id=uid,
                        status="completed",
                        doc_id=doc_id,
                        doc_url=doc_url,
                    )
                    self._send_json(200, {"ok": True, "export": final_rec})
                except GoogleDocsError as share_err:
                    partial_rec = database.update_doc_export(
                        export_id=export_rec["id"],
                        user_id=uid,
                        status="created_share_failed",
                        doc_id=doc_id,
                        doc_url=doc_url,
                        error_code=share_err.code,
                        error_message=share_err.message,
                    )
                    self._send_json(
                        207,
                        {
                            "ok": False,
                            "partial_success": True,
                            "export": partial_rec,
                            "error": {"code": share_err.code, "message": share_err.message},
                        },
                    )
                return

            if path == "/api/settings/api-keys":
                body = self._read_json_body()
                key_name = str(body.get("key_name") or "").strip()
                key_value = str(body.get("key_value") or "").strip()
                extra_fields = body.get("extra_fields") if isinstance(body.get("extra_fields"), dict) else {}
                if not key_name:
                    raise ApiException("VALIDATION_ERROR", "Vui lòng chọn hoặc nhập tên khóa API.", 400)
                cfg.update_runtime_keys(key_name=key_name, key_value=key_value, extra_fields=extra_fields)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "keys": cfg.masked_keys_summary(),
                        "azure_region": cfg.azure_speech_region,
                        "capabilities": cfg.provider_capabilities(),
                    },
                )
                return

            raise ApiException("NOT_FOUND", "Không tìm thấy API yêu cầu.", 404)

        # ==================== PHỤC VỤ FILE TĨNH PWA ====================

        def _serve_static(self, raw_path: str) -> None:
            rel = raw_path.lstrip("/") or "index.html"
            target = (FRONTEND_DIR / rel).resolve()
            if not str(target).startswith(str(FRONTEND_DIR.resolve())) or not target.is_file():
                target = FRONTEND_DIR / "index.html"

            ctype, _ = mimetypes.guess_type(str(target))
            if target.name == "manifest.json":
                ctype = "application/manifest+json; charset=utf-8"
            elif target.suffix == ".js":
                ctype = "application/javascript; charset=utf-8"
            elif target.suffix == ".css":
                ctype = "text/css; charset=utf-8"
            elif target.suffix == ".html":
                ctype = "text/html; charset=utf-8"

            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            if target.name in ("sw.js", "index.html"):
                self.send_header("Cache-Control", "no-cache")
            else:
                self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(data)

    httpd = ThreadingHTTPServer(("0.0.0.0", cfg.port), MamTuHandler)
    return httpd, database, cfg

