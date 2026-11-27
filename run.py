#!/usr/bin/env python3
"""Điểm khởi chạy ứng dụng web Mầm Từ (Backend API + PWA cùng miền)."""

from __future__ import annotations

from backend.api_server import create_app_server


def main() -> None:
    httpd, _, cfg = create_app_server()
    print(f"🌱 Mầm Từ đang chạy tại {cfg.app_base_url} (môi trường: {cfg.app_env})")
    caps = cfg.provider_capabilities()
    print(f"   - OCR ảnh thật (Gemini): {'Sẵn sàng' if caps['ocr']['configured'] else 'Chưa cấu hình GEMINI_API_KEY'}")
    print(f"   - Shadowing hằng ngày: {'Gemini + Kho dự phòng' if caps['shadowing']['gemini_enabled'] else 'Kho dự phòng biên tập (curated)'}")
    print(f"   - Chấm phát âm BE/AE: {caps['pronunciation']['provider']}")
    print(f"   - Xuất Google Docs OAuth: {'Sẵn sàng' if caps['google_docs']['oauth_configured'] else 'Chưa cấu hình GOOGLE_CLIENT_ID'}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng máy chủ Mầm Từ.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()

