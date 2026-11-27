"""Chỉ dùng cho kiểm thử tự động (Mục 2 & Mục 7.2):
Sinh ảnh PNG hợp lệ có bản quyền tự tạo mô phỏng câu hỏi trắc nghiệm `robust` (13 từ + số câu 28/60 + câu dẫn),
ảnh từ vựng thứ hai khác nội dung, và mẫu file lỗi / HEIC để kiểm thử xử lý lỗi OCR.
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def generate_test_fixtures() -> dict[str, Path]:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Ảnh câu hỏi mẫu về `robust` (nội dung tương đương được tự tạo phục vụ kiểm thử OCR-01)
    img1 = Image.new("RGB", (820, 520), (255, 255, 255))
    d1 = ImageDraw.Draw(img1)
    lines_robust = [
        "28/60",
        'Choose the words related to or contrasting with "robust":',
        "A. light, soft, thin",
        "B. average, ordinary, common",
        "C. strong, healthy, vigorous",
        "D. weak, fragile, delicate",
        "Next",
    ]
    y = 36
    for ln in lines_robust:
        d1.text((40, y), ln, fill=(17, 24, 39))
        y += 58
    p_robust = FIXTURES_DIR / "robust_question.png"
    img1.save(p_robust, format="PNG")

    # 2. Ảnh thứ hai hoàn toàn khác nội dung (chứng minh không hard-code)
    img2 = Image.new("RGB", (820, 460), (255, 255, 255))
    d2 = ImageDraw.Draw(img2)
    lines_second = [
        "14/40",
        'What is the closest meaning to the phrase "make up one\'s mind"?',
        "A. decide, resolve",
        "B. hesitate, postpone",
        "C. ignore, overlook",
        "Submit",
    ]
    y = 36
    for ln in lines_second:
        d2.text((40, y), ln, fill=(17, 24, 39))
        y += 58
    p_second = FIXTURES_DIR / "second_question.png"
    img2.save(p_second, format="PNG")

    # 3. File ảnh bị hỏng
    p_corrupt = FIXTURES_DIR / "corrupted.png"
    p_corrupt.write_bytes(b"not-a-valid-image-binary-stream")

    # 4. File mang header HEIC để kiểm thử thông báo hướng dẫn JPG/PNG
    p_heic = FIXTURES_DIR / "photo_iphone.heic"
    p_heic.write_bytes(b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic")

    return {
        "robust": p_robust,
        "second": p_second,
        "corrupt": p_corrupt,
        "heic": p_heic,
    }


if __name__ == "__main__":
    paths = generate_test_fixtures()
    for k, p in paths.items():
        print(f"{k}: {p}")

