# Báo Cáo Bàn Giao Kỹ Thuật, Nhà Cung Cấp & Kiểm Thử Nghiệm Thu — Mầm Từ

Tài liệu này tổng hợp kiến trúc, nhà cung cấp dịch vụ, yêu cầu giấy phép / quyền OAuth và trạng thái kiểm thử trung thực theo **Mục 5, 7.6 & 8** của đặc tả.

---

## 1. Nhà cung cấp dịch vụ, Giới hạn, Chi phí & Giấy phép

| Nghiệp vụ | Adapter mã nguồn | Nhà cung cấp tích hợp | Quyền / Giấy phép & Giới hạn |
|---|---|---|---|
| **OCR ảnh thật** | `backend/adapters/ocr_adapter.py` | **Google Gemini Vision API** (`GEMINI_API_KEY` ở máy chủ) + xác thực ảnh bằng `Pillow` | Hỗ trợ PNG/JPEG/WebP tối đa 12 MB; phát hiện HEIC để hướng dẫn chuyển JPG/PNG. Chi phí theo bảng giá Gemini Flash (có gói miễn phí giới hạn RPM). Tách riêng hoàn toàn khỏi bước lọc ứng viên (`backend/candidate_extractor.py`). |
| **Từ điển & Bản ghi từ** | `backend/adapters/dictionary_adapter.py` | Mặc định: **Free Dictionary API / Wiktionary**; Tuỳ chọn có giấy phép: **Oxford Dictionaries API** (`OXFORD_APP_ID`, `OXFORD_APP_KEY`) | Wiktionary phân phối theo giấy phép **CC BY-SA 3.0** (ghi rõ nguồn trên giao diện, tuyệt đối không gắn nhãn "Oxford" khi chưa xác minh khóa Oxford). Nghĩa tiếng Việt được ghi chú rõ là bản dịch/biên soạn hỗ trợ. Không tạo giả IPA hoặc câu ví dụ khi thiếu. |
| **Chấm phát âm BE/AE (`0–100`)** | `backend/adapters/speech_adapter.py` | Chuẩn âm vị từng từ: **Azure AI Speech Pronunciation Assessment** (`AZURE_SPEECH_KEY`, hỗ trợ cả `en-GB` & `en-US`). Dự phòng chép lời: **Gemini Audio STT** / Web Speech STT | Azure Speech có gói miễn phí 5 giờ audio/tháng, trả điểm `0–100` toàn câu & từng từ kèm trạng thái `Omission` (*Bỏ sót*). Khi chưa cấu hình `AZURE_SPEECH_KEY`, hệ thống chỉ tính và gắn nhãn riêng **`% khớp văn bản`**, tuyệt đối không mạo danh điểm phát âm. |
| **Shadowing hằng ngày** | `backend/adapters/shadowing_adapter.py` | **Google Gemini API** (kiểm định cấu trúc JSON ở server) + **Thư viện biên tập dự phòng (`curated`)** | Khóa duy nhất `(user_id, local_date)` theo `Asia/Ho_Chi_Minh`. Gọi tối đa 1 lần + 1 lần thử lại khi tạo bài mới trong ngày; nếu lỗi hoặc chưa điền khóa thì chốt bài từ thư viện dự phòng (bao gồm bài mẫu 14 câu *A Quick Bite Before the Meeting*). |
| **Xuất Google Docs riêng tư** | `backend/adapters/gdocs_adapter.py` | **Google OAuth 2.0 + Google Docs API v1 + Google Drive API v3** | Scopes tối thiểu: `openid`, `email`, `https://www.googleapis.com/auth/documents`, `https://www.googleapis.com/auth/drive.file` (`drive.file` chỉ truy cập đúng tệp do Mầm Từ tạo, không đọc Drive cá nhân). Giữ tài liệu riêng tư, chỉ cấp quyền `reader` cho Gmail đã xác nhận. Token lưu riêng ở bảng `google_oauth_tokens` phía server. |

---

## 2. Báo cáo Kiểm thử Nghiệm thu (Mục 8 & Mục 4A)

### A. Đã kiểm thử tự động & xác minh chạy thật trên máy (`tests/test_acceptance.py`)
- **`UI-01` (Bố cục, vùng chạm, bàn phím, trợ năng)**: **ĐẠT** — Đã xác minh vùng chạm `>= 44×44 px`, ô nhập `font-size: 16px`, `overflow-x: hidden`, xử lý `visualViewport` đẩy vùng đệm khi bật bàn phím ảo iOS, đúng 4 mục điều hướng `Nhập từ · Buổi học · Shadowing · Đồng bộ`, màn Đồng bộ không chứa hướng dẫn cài đặt, cặp nút `Xem đáp án · Bỏ qua` luôn gắn liền trong `.pair-keep-together`.
- **`OCR-01` (Tách ứng viên `robust` 13 thẻ & xử lý ảnh lỗi)**: **ĐẠT (Bước xác thực ảnh & tách ứng viên)** — Ảnh/văn bản mẫu câu hỏi `robust` trả đúng 13 thẻ (`robust`, `light`, `soft`, `thin`, `average`, `ordinary`, `common`, `strong`, `healthy`, `vigorous`, `weak`, `fragile`, `delicate`) mặc định chưa chọn, loại bỏ `28/60`, câu dẫn và nút `Next`; văn bản câu hỏi thứ hai trả kết quả động theo nội dung thật; file hỏng trả `INVALID_IMAGE`, file HEIC trả `UNSUPPORTED_HEIC`. *(Lưu ý: Bước gọi mạng tới Gemini Vision yêu cầu điền `GEMINI_API_KEY` của bạn vào `.env` khi chạy thực tế).*
- **`SAVE-01` (Lưu thẻ đã chọn, chống nhân bản & múi giờ nửa đêm)**: **ĐẠT** — Chỉ lưu đúng 2 từ đã chọn (`robust`, `fragile`), gửi lặp cùng `operation_id` không tạo bản ghi trùng, mốc `2026-11-26 17:30 UTC` (`00:30` giờ Việt Nam) gom đúng vào ngày `2026-11-27` (`27/11/2026`), nhập lại từ không xóa tiến độ cũ.
- **`STUDY-01` (Học nhớ lại 3 lượt cho từ chính & dạng từ)**: **ĐẠT** — Phản hồi đầy đủ cho ô trống (`EMPTY_ANSWER`), gõ lặp từ (`DUPLICATE_TYPING`), trả lời sai không cộng lượt và không xóa lượt cũ, xếp giãn cách Lượt 3 sau các mục khác, tiến độ từ chính (`fragile`) và dạng từ (`fragility`) lưu hoàn toàn độc lập, hoàn tất Lượt 3 chuyển sang `Ôn ngày mai`.
- **`VOICE-01` (Giọng BE/AE & minh bạch loại điểm)**: **ĐẠT (Logic backend & đối chiếu)** — Lưu `preferred_accent` (`en-GB` / `en-US`) theo tài khoản, giữ `từ (IPA)` khi đổi chế độ, không âm thầm đổi sang giọng khác nếu thiết bị thiếu giọng locale yêu cầu, tách biệt rõ `pronunciation` và `transcript_match` (`% khớp văn bản`).
- **`SHAD-01` & `SHAD-02` (Shadowing hằng ngày 14 câu, dấu `*` & đồng bộ tiến độ nói)**: **ĐẠT** — Desktop và iPhone nhận cùng bài `A Quick Bite Before the Meeting` (14 câu, có cả câu 11–18 từ và câu 19–25 từ), F5 không tạo trùng, chấp nhận rút gọn tương đương (`haven't` = `have not`), ẩn nhãn `Từ ôn lại` trước khi mở đáp án, `spoken_completed_count` chỉ tăng đúng 1 lần/câu khi có lượt nói thành công.
- **`SYNC-01` (Đồng bộ hai phiên & cô lập tài khoản)**: **ĐẠT** — Phiên thứ hai cùng tài khoản đọc đúng dữ liệu và tiến độ; gửi lặp `operation_id` từ hàng chờ chỉ ghi 1 lần; tài khoản khác bị chặn truy cập/ghi (`404 NOT_FOUND`).
- **`DOCS-01` (Xem trước, riêng tư & phục hồi lỗi chia sẻ một phần)**: **ĐẠT (Luồng điều phối & chống tạo file trùng)** — Đảm bảo không lộ Google token xuống client; khi tạo Docs thành công nhưng bước chia sẻ Drive lỗi (`207created_share_failed`), giữ nguyên `doc_id` và bấm *Thử lại chia sẻ* không tạo tài liệu trùng.

### B. Các hạng mục cần khóa dịch vụ thật (`.env`) & thiết bị vật lý để nghiệm thu đầu-cuối (End-to-End)
1. **OCR ảnh thật & Sinh bài mới qua Gemini**: Cần điền `GEMINI_API_KEY` bạn đã có vào tệp `.env` trên máy chủ.
2. **Chấm điểm phát âm âm vị `0–100` theo từng từ cho BE/AE**: Hiện chưa có `AZURE_SPEECH_KEY` trong môi trường nên hệ thống báo rõ và dùng chế độ `% khớp văn bản`. Khi điền `AZURE_SPEECH_KEY` + `AZURE_SPEECH_REGION`, hệ thống kích hoạt chấm phát âm từng từ `0–100` cho cả `en-GB` và `en-US`.
3. **Tạo & Chia sẻ Google Docs thật trên Google Cloud**: Cần cấu hình OAuth Client (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, bật *Google Docs API* và *Google Drive API* trên Google Cloud Console) và xác nhận tài khoản thử nghiệm trước khi gửi quyền xem thật.
4. **Kiểm tra vật lý trên iPhone 16 thật**: Sau khi deploy lên tên miền HTTPS, cần kiểm tra trực tiếp bằng tai chất lượng phát âm AE/BE, quyền micro Safari Standalone và cảm giác gõ bàn phím trên thiết bị iPhone 16 thật.

