# Mầm Từ — Ứng dụng Web Học Từ Vựng & Shadowing Hằng Ngày

Ứng dụng web sản xuất **Mầm Từ** cho phép người học nhập từ qua ảnh OCR thật hoặc gõ tay trên máy tính/điện thoại, lưu các từ đã chọn vào buổi học theo ngày (`Asia/Ho_Chi_Minh`), ôn nhớ lại trong 3 lượt, luyện đọc **BE (`en-GB`) / AE (`en-US`)**, luyện **Shadowing hội thoại đời sống hằng ngày**, đồng bộ qua tài khoản và xuất kết quả riêng tư sang **Google Docs**.

---

## 1. Chạy trên máy Local (macOS / Linux)

Yêu cầu: **Python 3.11+** cùng hai gói `pillow` và `requests` (đã có sẵn trên máy của bạn).

1. Sao chép tệp cấu hình mẫu và điền khóa API của bạn:
   ```bash
   cp .env.example .env
   ```
   Mở tệp `.env` và điền:
   - `GEMINI_API_KEY=<khóa_gemini_của_bạn>` *(kích hoạt OCR ảnh thật, tạo bài Shadowing hằng ngày bằng Gemini và chép lời audio)*
   - `SESSION_SECRET=<chuỗi_bí_mật_ngẫu_nhiên>`
   - *(Tuỳ chọn)* `AZURE_SPEECH_KEY` & `AZURE_SPEECH_REGION` để chấm điểm phát âm `0–100` theo âm vị từng từ cho cả `en-GB` và `en-US`.
   - *(Tuỳ chọn)* `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` để bật xuất tài liệu Google Docs thật qua OAuth.

2. Khởi chạy ứng dụng:
   ```bash
   python3 run.py
   ```
   Mở trình duyệt tại: `http://localhost:8080`

3. Chạy bộ kiểm thử nghiệm thu tự động:
   ```bash
   python3 -m unittest discover -s tests -t . -p "test_*.py" -v
   ```

---

## 2. Cơ sở dữ liệu & Triển khai HTTPS Sản Xuất

- **Migration PostgreSQL**: Toàn bộ bảng, khóa ngoại, chỉ mục chống trùng và chính sách phân quyền **Row-Level Security (RLS)** nằm tại `migrations/001_init_mam_tu.sql`. Chạy tệp này trên PostgreSQL / Supabase SQL Editor khi triển khai staging hoặc production.
- **Triển khai HTTPS (Docker — Render / Fly.io / Cloud Run / Railway)**:
  1. Kho mã đã có sẵn `Dockerfile` chạy máy chủ cùng miền cho cả Frontend PWA và Backend API.
  2. Khai báo các biến môi trường trong `.env.example` trên dịch vụ hosting (tuyệt đối không commit tệp `.env` chứa khóa thật).
  3. Đặt `APP_BASE_URL=https://<ten-mien-cua-ban>` để cookie phiên tự động bật cờ bảo mật `Secure; HttpOnly; SameSite=Lax`.

---

## 3. Hướng dẫn cài Mầm Từ lên Màn hình chính iPhone 16 từ Safari

> *Lưu ý: Tính năng PWA yêu cầu truy cập qua đường dẫn **HTTPS** (hoặc `localhost` khi gỡ lỗi).*

1. Mở đường dẫn HTTPS của **Mầm Từ** bằng trình duyệt **Safari** trên iPhone 16.
2. Chạm nút **Chia sẻ (Share)** ở thanh công cụ dưới cùng của Safari.
3. Cuộn xuống chọn **Thêm vào Màn hình chính (Add to Home Screen)**.
4. Nếu Safari hiển thị tùy chọn **Mở dưới dạng ứng dụng web (Open as Web App)**, hãy gạt bật tùy chọn này rồi chạm **Thêm (Add)** ở góc trên bên phải.
5. Mở biểu tượng **Mầm Từ** ngoài Màn hình chính và đăng nhập cùng tài khoản đã dùng trên máy tính để đồng bộ sổ từ, lượt học và bài Shadowing hằng ngày.
   - Khi iPhone mất mạng: các buổi học và bài Shadowing đã tải vẫn xem được; từ gõ tay và lượt học được lưu vào hàng chờ **IndexedDB** (*Chờ đồng bộ*) và tự động gửi lên máy chủ ngay khi mở lại ứng dụng có mạng.
