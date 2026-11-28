"""Adapter OCR ảnh thật (Mục 2.1, 2.2) — Xác thực ảnh bằng Pillow & gọi Gemini Vision API thật.

Không dùng kết quả giả. Xử lý rõ các trạng thái:
- Ảnh hỏng / không mở được (`INVALID_IMAGE`)
- Định dạng HEIC chưa chuyển đổi (`UNSUPPORTED_HEIC`)
- Ảnh quá lớn (`IMAGE_TOO_LARGE`)
- Thiếu khóa cấu hình OCR (`OCR_PROVIDER_NOT_CONFIGURED`)
- Mất mạng / lỗi dịch vụ (`OCR_NETWORK_ERROR`, `OCR_PROVIDER_ERROR`)
"""

from __future__ import annotations

import base64
import io
import requests
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_BYTES = 12 * 1024 * 1024  # 12 MB
SUPPORTED_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}


class OcrError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _is_heic_bytes(data: bytes) -> bool:
    if len(data) < 16:
        return False
    header = data[4:16].lower()
    return any(tag in header for tag in (b"ftypheic", b"ftypheix", b"ftyphevc", b"ftypmif1", b"ftypmsf1"))


def validate_and_normalize_image(image_bytes: bytes, filename: str = "") -> tuple[bytes, str, tuple[int, int]]:
    if not image_bytes:
        raise OcrError("EMPTY_IMAGE", "File ảnh trống. Vui lòng chọn hoặc dán một ảnh hợp lệ.", 400)

    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise OcrError(
            "IMAGE_TOO_LARGE",
            "Ảnh vượt quá giới hạn 12 MB. Vui lòng cắt nhỏ hoặc chọn ảnh nhẹ hơn.",
            413,
        )

    lower_name = (filename or "").lower()
    if _is_heic_bytes(image_bytes) or lower_name.endswith((".heic", ".heif")):
        # Thử mở nếu hệ thống có decoder HEIC, nếu không thì hướng dẫn đổi sang JPG/PNG
        try:
            with Image.open(io.BytesIO(image_bytes)) as im:
                rgb = im.convert("RGB")
                buf = io.BytesIO()
                rgb.save(buf, format="JPEG", quality=92)
                return buf.getvalue(), "image/jpeg", rgb.size
        except Exception:
            raise OcrError(
                "UNSUPPORTED_HEIC",
                "Định dạng ảnh HEIC không mở trực tiếp được trên máy chủ hiện tại. "
                "Trên iPhone, bạn có thể chụp màn hình (PNG) hoặc vào Cài đặt → Camera → Định dạng → Tương thích nhất (JPG/PNG) rồi chọn lại ảnh.",
                415,
            )

    try:
        with Image.open(io.BytesIO(image_bytes)) as im:
            im.verify()
        with Image.open(io.BytesIO(image_bytes)) as im2:
            fmt = (im2.format or "").upper()
            width, height = im2.size
            if width < 12 or height < 12:
                raise OcrError("IMAGE_TOO_SMALL", "Ảnh quá nhỏ để nhận dạng chữ.", 400)
            if fmt not in SUPPORTED_FORMATS:
                # Chuyển các định dạng ảnh tĩnh khác (như BMP/TIFF) về PNG an toàn
                rgb = im2.convert("RGB")
                out = io.BytesIO()
                rgb.save(out, format="PNG")
                return out.getvalue(), "image/png", (width, height)
            # Nén nhẹ nếu ảnh chụp màn hình quá lớn (> 2200px) để tăng tốc OCR trên di động
            if max(width, height) > 2200:
                im2.thumbnail((2200, 2200))
                out = io.BytesIO()
                save_fmt = "JPEG" if fmt == "JPEG" else "PNG"
                if save_fmt == "JPEG":
                    im2.convert("RGB").save(out, format="JPEG", quality=90)
                else:
                    im2.save(out, format="PNG")
                return out.getvalue(), SUPPORTED_FORMATS[save_fmt], im2.size
            return image_bytes, SUPPORTED_FORMATS[fmt], (width, height)
    except OcrError:
        raise
    except (UnidentifiedImageError, OSError, ValueError):
        raise OcrError(
            "INVALID_IMAGE",
            "Không mở được file ảnh (file bị hỏng hoặc không phải định dạng ảnh PNG/JPEG/WebP). Bạn có thể thử ảnh khác hoặc gõ từ thủ công.",
            400,
        )


def run_gemini_ocr(image_bytes: bytes, mime_type: str, api_key: str, model: str = "gemini-2.5-flash") -> str:
    """Gọi Gemini Vision API thật để trích xuất nguyên văn chữ trong ảnh (chỉ làm nhiệm vụ OCR)."""
    if not api_key:
        raise OcrError(
            "OCR_PROVIDER_NOT_CONFIGURED",
            "Máy chủ chưa cấu hình GEMINI_API_KEY để chạy OCR thật. Vui lòng thêm GEMINI_API_KEY vào file .env hoặc dùng chế độ Gõ từ.",
            503,
        )

    b64_data = base64.b64encode(image_bytes).decode("ascii")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    prompt = (
        "Extract ALL visible text from this image verbatim in reading order (top to bottom, left to right). "
        "If a single button, card, or multiple-choice option wraps across two lines inside the same visual box, "
        "join that option onto one line separated by a space; keep separate options, stems, and headings on separate lines. "
        "Do not translate, summarize, explain, or add markdown code fences. "
        "If there is no readable text at all, return an empty string."
    )

    gen_cfg: dict = {
        "temperature": 0.0,
        "maxOutputTokens": 4096,
    }
    if "2.5" in (model or ""):
        gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type, "data": b64_data}},
                ]
            }
        ],
        "generationConfig": gen_cfg,
    }

    try:
        resp = requests.post(url, json=payload, timeout=25)
    except requests.ConnectionError:
        raise OcrError(
            "OCR_NETWORK_ERROR",
            "Không kết nối được dịch vụ nhận dạng ảnh do mất mạng. Vui lòng kiểm tra kết nối hoặc nhập từ thủ công.",
            503,
        )
    except requests.Timeout:
        raise OcrError(
            "OCR_TIMEOUT",
            "Dịch vụ nhận dạng ảnh phản hồi quá thời gian chờ. Vui lòng bấm Thử lại hoặc nhập từ thủ công.",
            504,
        )
    except requests.RequestException:
        raise OcrError(
            "OCR_NETWORK_ERROR",
            "Lỗi kết nối khi nhận dạng ảnh. Vui lòng thử lại sau.",
            503,
        )

    if resp.status_code != 200:
        raise OcrError(
            "OCR_PROVIDER_ERROR",
            f"Dịch vụ OCR trả về mã lỗi {resp.status_code}. Vui lòng kiểm tra khóa API hoặc thử lại.",
            502,
        )

    data = resp.json()
    parts = (
        data.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [])
    )
    raw_text = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
    return raw_text

