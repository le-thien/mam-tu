"""Adapter Xuất kết quả thật ra Google Docs & chia sẻ riêng tư qua Google Drive API (Mục 6).

Đảm bảo:
- OAuth 2.0 với quyền tối thiểu: `openid email https://www.googleapis.com/auth/documents https://www.googleapis.com/auth/drive.file`
- Không lưu hay trả access_token / refresh_token xuống frontend.
- Giữ tài liệu riêng tư (KHÔNG bật public), chỉ cấp quyền `reader` cho đúng địa chỉ Gmail người nhận đã xác nhận.
- Nếu tạo tài liệu thành công nhưng bước chia sẻ bị lỗi (VD: chính sách Workspace chặn chia sẻ ngoài tổ chức),
  giữ `doc_id` với trạng thái `created_share_failed` để thử lại chia sẻ mà không tạo tài liệu trùng.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
import requests

GOOGLE_SCOPES = "openid email https://www.googleapis.com/auth/documents https://www.googleapis.com/auth/drive.file"


class GoogleDocsError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def build_google_oauth_url(client_id: str, redirect_uri: str, state_token: str) -> str:
    if not client_id or not redirect_uri:
        raise GoogleDocsError(
            "GOOGLE_OAUTH_NOT_CONFIGURED",
            "Máy chủ chưa cấu hình GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET để kết nối Google Docs.",
            503,
        )
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": GOOGLE_SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "state": state_token,
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"


def exchange_google_code(code: str, client_id: str, client_secret: str, redirect_uri: str) -> dict:
    try:
        resp = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=15,
        )
    except requests.RequestException:
        raise GoogleDocsError("GOOGLE_NETWORK_ERROR", "Mất kết nối khi xác thực với Google.", 503)

    if resp.status_code != 200:
        raise GoogleDocsError("GOOGLE_TOKEN_EXCHANGE_FAILED", "Không đổi được mã xác thực Google OAuth.", 400)

    tok = resp.json()
    access_token = tok.get("access_token") or ""
    refresh_token = tok.get("refresh_token")
    expires_in = int(tok.get("expires_in") or 3600)
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=expires_in - 60)).isoformat()

    # Lấy email của tài khoản Google tạo tài liệu
    u_resp = requests.get(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=10,
    )
    google_email = u_resp.json().get("email", "Tài khoản Google đã kết nối") if u_resp.status_code == 200 else "Google Account"

    return {
        "google_email": google_email,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_at": expires_at,
        "scopes": tok.get("scope") or GOOGLE_SCOPES,
    }


def ensure_fresh_google_access_token(token_row: dict, client_id: str, client_secret: str) -> tuple[str, str | None]:
    now_iso = datetime.now(timezone.utc).isoformat()
    if token_row.get("expires_at") and token_row["expires_at"] > now_iso:
        return token_row["access_token"], None

    refresh_token = token_row.get("refresh_token")
    if not refresh_token:
        raise GoogleDocsError(
            "GOOGLE_REAUTH_REQUIRED",
            "Phiên kết nối Google đã hết hạn. Vui lòng kết nối lại tài khoản Google để xuất tài liệu.",
            401,
        )

    try:
        resp = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=12,
        )
    except requests.RequestException:
        raise GoogleDocsError("GOOGLE_NETWORK_ERROR", "Không kết nối được máy chủ Google để làm mới phiên.", 503)

    if resp.status_code != 200:
        raise GoogleDocsError("GOOGLE_REAUTH_REQUIRED", "Quyền truy cập Google đã bị thu hồi hoặc hết hạn. Vui lòng kết nối lại.", 401)

    data = resp.json()
    new_access = data["access_token"]
    new_exp = (datetime.now(timezone.utc) + timedelta(seconds=int(data.get("expires_in") or 3600) - 60)).isoformat()
    return new_access, new_exp


def format_lesson_export_text(lesson: dict, accent: str = "en-US") -> str:
    """Định dạng nội dung xuất Google Docs đúng bố cục Sổ từ vựng (Mục 6.3)."""
    lines: list[str] = []
    lines.append(f"MẦM TỪ — KẾT QUẢ BUỔI HỌC NGÀY {lesson['display_date']}")
    lines.append(
        f"Tổng số mục từ: {lesson['total_items']} | Hoàn thành 3 lượt nhớ lại: {lesson['completed_items']}/{lesson['total_items']}"
    )
    lines.append("-" * 56)
    lines.append("")

    def _format_entry(w: dict, indent: str = "") -> None:
        ipa = w["ipa_gb"] if accent == "en-GB" and w.get("ipa_gb") else (w.get("ipa_us") or w.get("ipa_gb") or "")
        ipa_part = f" {ipa}" if ipa else ""
        vi_part = w.get("meaning_vi") or "(chưa cập nhật nghĩa tiếng Việt)"
        en_part = f" ({w['meaning_en']})" if w.get("meaning_en") else ""
        pos_part = f" [{w['pos']}]" if w.get("pos") else ""
        lines.append(f"{indent}• {w['term']}{pos_part}{ipa_part}: {vi_part}{en_part}")

        for ex in (w.get("examples") or [])[:2]:
            lines.append(f"{indent}  {ex}")

        round_status = (
            f"Đã hoàn thành 3/3 lượt (Ôn ngày {w['next_review_display']})"
            if w.get("completed_round", 0) >= 3
            else f"Tiến độ nhớ lại: {w.get('completed_round', 0)}/3 lượt (Sai: {w.get('wrong_count', 0)} lần)"
        )
        pron_hist = w.get("pronunciation_history") or []
        if pron_hist:
            latest = pron_hist[0]
            kind_lbl = "Điểm phát âm" if latest["score_type"] == "pronunciation" else "% khớp văn bản"
            mode_lbl = "Đọc câu" if latest["mode"] == "sentence" else "Đọc từ"
            pron_summary = f" | {mode_lbl} ({latest['locale']}): {latest['score']}% ({kind_lbl})"
        else:
            pron_summary = ""
        lines.append(f"{indent}  [{round_status}{pron_summary}]")
        lines.append("")

    for root_w in lesson.get("words") or []:
        _format_entry(root_w, indent="")
        for wf in root_w.get("word_forms") or []:
            _format_entry(wf, indent="    ")

    return "\n".join(lines).strip() + "\n"


def create_google_doc(access_token: str, title: str, body_text: str) -> tuple[str, str]:
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    try:
        create_res = requests.post(
            "https://docs.googleapis.com/v1/documents",
            headers=headers,
            json={"title": title},
            timeout=18,
        )
    except requests.RequestException:
        raise GoogleDocsError("DOCS_NETWORK_ERROR", "Mất kết nối khi tạo tài liệu trên Google Docs.", 503)

    if create_res.status_code not in (200, 201):
        raise GoogleDocsError(
            "DOCS_CREATE_FAILED",
            f"Google Docs API từ chối tạo tài liệu (mã {create_res.status_code}). Vui lòng kiểm tra quyền Google Docs API.",
            502,
        )

    doc_id = create_res.json().get("documentId") or ""
    if not doc_id:
        raise GoogleDocsError("DOCS_CREATE_FAILED", "Không nhận được mã tài liệu từ Google Docs.", 502)

    if body_text:
        try:
            upd_res = requests.post(
                f"https://docs.googleapis.com/v1/documents/{doc_id}:batchUpdate",
                headers=headers,
                json={
                    "requests": [
                        {
                            "insertText": {
                                "location": {"index": 1},
                                "text": body_text,
                            }
                        }
                    ]
                },
                timeout=18,
            )
            if upd_res.status_code != 200:
                raise GoogleDocsError(
                    "DOCS_WRITE_FAILED",
                    f"Đã tạo file nhưng ghi nội dung lỗi (mã {upd_res.status_code}).",
                    502,
                )
        except GoogleDocsError:
            raise
        except requests.RequestException:
            raise GoogleDocsError("DOCS_NETWORK_ERROR", "Mất mạng khi ghi nội dung vào Google Docs.", 503)

    doc_url = f"https://docs.google.com/document/d/{doc_id}/edit"
    return doc_id, doc_url


def share_google_doc_viewer(access_token: str, doc_id: str, recipient_email: str) -> None:
    """Cấp quyền Người xem (reader) riêng tư cho đúng địa chỉ email đã xác nhận (KHÔNG mở public)."""
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    try:
        resp = requests.post(
            f"https://www.googleapis.com/drive/v3/files/{doc_id}/permissions",
            params={"sendNotificationEmail": "true"},
            headers=headers,
            json={
                "type": "user",
                "role": "reader",
                "emailAddress": recipient_email,
            },
            timeout=15,
        )
    except requests.RequestException:
        raise GoogleDocsError(
            "DRIVE_SHARE_NETWORK_ERROR",
            "Đã tạo Google Docs thành công nhưng mất kết nối khi cấp quyền người xem. Bạn có thể bấm Thử lại chia sẻ.",
            503,
        )

    if resp.status_code not in (200, 201):
        detail = ""
        try:
            detail = resp.json().get("error", {}).get("message", "")
        except Exception:
            pass
        msg = (
            "Đã tạo Google Docs nhưng chưa chia sẻ được quyền xem cho email này "
            "(có thể email chưa gắn với tài khoản Google hoặc chính sách Google Workspace chặn chia sẻ ngoài tổ chức)."
        )
        if detail:
            msg += f" Chi tiết từ Google: {detail[:120]}"
        raise GoogleDocsError("DRIVE_SHARE_FAILED", msg, 422)

