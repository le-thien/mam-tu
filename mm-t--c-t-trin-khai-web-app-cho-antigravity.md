# Mầm Từ — Đặc tả triển khai web app cho Antigravity

**Mục tiêu:** Người học nhập từ trên web, lưu những từ mình chọn, rồi mở Mầm Từ từ Màn hình chính iPhone 16 để học tiếp với cùng dữ liệu và tiến độ. Bản đầu phải triển khai đầy đủ OCR ảnh thật, học từ, luyện đọc BE/AE, Shadowing hằng ngày, đồng bộ và xuất Google Docs. Bản Canvas hiện có là tham chiếu giao diện và luồng thao tác, không phải mã sản xuất. Không dùng kết quả giả để báo hoàn thành tích hợp.

## 1. Phạm vi và nguyên tắc giao diện

- Giao diện tiếng Việt, sáng, gọn, điểm nhấn xanh. Không dùng banner, hình trang trí, khung iPhone mô phỏng hoặc nhãn demo trong bản sản xuất. Một hành động chính trên mỗi màn hình. Dùng thông báo ngắn tại nơi phát sinh lỗi.
- Desktop: điều hướng bên trái; nội dung chính giới hạn chiều rộng dễ đọc. Trong màn **Nhập từ**, đặt tiêu đề bên trái, ba nút **Dán ảnh · Chọn ảnh · Gõ từ** bên phải khi đủ chỗ. Trên iPhone, cho nhóm nút xuống hàng nếu cần; không cuộn ngang.
- iPhone 16: thiết kế mobile-first ở khoảng 390–430 px CSS, kiểm thử trên thiết bị thật. Dùng vùng chạm tối thiểu 44 × 44 px, ô nhập cỡ chữ từ 16 px, khoảng cách nhất quán, hỗ trợ vùng an toàn trên/dưới và bàn phím iOS. Thẻ từ tự xuống hàng; nút chính luôn với tới được và không bị bàn phím hoặc thanh điều hướng che.
- Điều hướng: **Nhập từ · Buổi học · Shadowing · Đồng bộ**. Màn Đồng bộ chỉ giữ trạng thái, thời điểm cập nhật gần nhất và **Thử lại** nếu lỗi; không hiện hướng dẫn cài đặt ở đây. Cung cấp hướng dẫn cài trong README hoặc khi người dùng cần.
- Màu không phải tín hiệu duy nhất: thêm chữ, biểu tượng, trạng thái focus, thông báo cho trình đọc màn hình; hỗ trợ điều khiển bằng bàn phím trên desktop.

## 2. Luồng nhập và lưu từ

1. **Dán ảnh:** hỗ trợ Ctrl+V/⌘V trên web và nút đọc clipboard nếu trình duyệt cấp quyền. Nếu không đọc được clipboard, chỉ rõ cách dùng phím tắt hoặc **Chọn ảnh**. **Chọn ảnh:** mở trình chọn ảnh hệ điều hành. **Gõ từ:** nhập từ/cụm từ thủ công, có thể nhập nhiều dòng và xem lại trước khi lưu.
2. Xác thực định dạng và kích thước ảnh, cho xem trước, chạy OCR thật. Trạng thái: đang nhận dạng, không tìm thấy từ, ảnh không mở được, mất mạng, thử lại. Người dùng luôn có thể nhập thủ công. Hỗ trợ định dạng phổ biến PNG/JPEG/WebP; với HEIC, chuyển đổi nếu hệ thống hỗ trợ, nếu không báo cách dùng ảnh JPG/PNG.
3. Tách **tất cả ứng viên từ vựng** theo thứ tự đọc; giữ cụm từ khi ảnh biểu diễn rõ một cụm. Với ảnh trắc nghiệm, lấy từ khóa và từ ở **mọi** đáp án, không chỉ đáp án đúng; bỏ câu dẫn, số câu, tên và phần giao diện không liên quan. Với ảnh không rõ cấu trúc, ưu tiên không bỏ sót: cho mở văn bản OCR gốc, bổ sung từ, sửa cách viết, gộp/tách ứng viên. Không đánh đồng OCR, suy luận cấu trúc ảnh và tra từ điển; xử lý chúng ở các bước riêng.
4. Hiển thị ứng viên thành **thẻ liền nhau, tự xuống hàng, mặc định chưa chọn**. Chạm để chọn/bỏ chọn, có dấu ✓, trạng thái được đọc bằng công nghệ hỗ trợ và số đếm **Đã chọn n/m**. Nút **Lưu vào buổi học** chỉ lưu các thẻ đã chọn. Không ghi từ rỗng; chuẩn hóa khoảng trắng và chữ hoa/thường để tránh trùng, giữ nguyên cách viết hiển thị phù hợp.
5. Từ mới vào buổi học của ngày theo múi giờ tài khoản, mặc định `Asia/Ho_Chi_Minh`; lưu ngày nghiệp vụ dạng `YYYY-MM-DD`, hiển thị `dd/mm/yyyy`. Nhiều lần nhập cùng ngày gom về một buổi. Nhập lại từ không được xóa tiến độ cũ. Sau khi lưu, mở buổi học vừa cập nhật.

### Ảnh nghiệm thu mẫu

Ảnh câu hỏi về **robust** phải hiện đúng 13 thẻ: `robust`, `light`, `soft`, `thin`, `average`, `ordinary`, `common`, `strong`, `healthy`, `vigorous`, `weak`, `fragile`, `delicate`. Không đưa số `28/60` hoặc câu dẫn vào danh sách. Nếu chỉ chọn `robust` và `fragile`, buổi học chỉ thêm 2 từ. Dùng ảnh mẫu được cấp quyền với nội dung tương đương và thêm ảnh khác để chứng minh không hard-code kết quả.

## 3. Sổ từ vựng và Học từ

**Buổi học → ngày → từ → Học từ hoặc Luyện đọc.** Danh sách ngày mới nhất trước. Hiển thị từ chính trước, sau đó là các dạng từ; bỏ tiêu đề “Các dạng từ liên quan”. Nút **Luyện** cùng hàng bên phải cho cả từ chính và mỗi dạng từ; tiến độ từng mục tách riêng.

Định dạng từ chính và dạng từ: `từ /IPA/: nghĩa tiếng Việt (giải nghĩa tiếng Anh)`; câu ví dụ nằm ở dòng dưới. Không lặp nhãn “IPA”, “Nghĩa”, “Ví dụ”. Nếu có dữ liệu BE/AE, ghi đúng IPA theo giọng đang chọn trong phần Luyện đọc. Ưu tiên nội dung Oxford khi có nguồn được cấp quyền; nếu không, sử dụng từ điển có giấy phép phù hợp, ghi nguồn và không gắn nhãn “Oxford”. Nghĩa tiếng Việt có thể biên soạn hoặc dịch, nhưng không được trình bày như bản dịch chính thức của Oxford. Không tạo giả IPA hoặc câu ví dụ khi thiếu dữ liệu; cho nhập/sửa thủ công và dùng trạng thái thiếu nội dung rõ ràng.

### Phương án Học từ: nhớ lại trong 3 lượt

Đây là phương án triển khai đề xuất thay cho gõ lặp 5–10 lần liên tục. Áp dụng cho cả từ chính và dạng từ.

| Lượt | Màn hình hiển thị | Cách hoàn thành |
|---|---|---|
| 1 · Nhớ từ | Nghĩa tiếng Việt đã học, không hiện từ tiếng Anh | Gõ một từ/cụm từ và bấm **Kiểm tra** hoặc Enter. |
| 2 · Dùng trong câu | Một câu có chỗ trống đúng vị trí của từ, ví dụ *The glass is ____.* | Điền đúng từ mục tiêu; nếu thiếu câu ví dụ thì dùng bài nhớ từ qua nghĩa. |
| 3 · Nhớ lại | Nghĩa tiếng Việt; không hiển thị đáp án | Đưa vào hàng chờ sau 2–3 mục khác nếu có đủ; nếu ít mục, đưa xuống cuối và cho ôn lại sau thay vì bắt trả lời ngay. |

- Trước khi bắt đầu, phải có đủ dữ liệu để hỏi: nếu chưa có nghĩa và câu phù hợp, cho bổ sung nghĩa hoặc quay lại xem từ, không tạo câu hỏi vô nghĩa. Trong lượt kiểm tra, ẩn phần sổ có thể lộ đáp án. Chỉ hiện một câu hỏi, một ô nhập, **Kiểm tra** và tiến độ **Lượt n/3**. Không có nút Gợi ý, bộ chọn số lần gõ hoặc nút Luyện lại đặt cạnh nút chính khi đang làm bài.
- Mỗi lần bấm chỉ chấm một đáp án. Ô trống, từ bị gõ lặp, từ sai và đúng đều phải có phản hồi ngay tại ô. Đáp án sai hiện cách viết đúng rồi ẩn khi bấm **Thử lại**; sai không tính lượt và không xóa lượt đã hoàn thành. Chặn đếm trùng khi nhấn Enter và chạm nút liên tiếp. Chấp nhận khác biệt viết hoa/thường, khoảng trắng thừa; không tự chấp nhận lỗi chính tả.
- Hàng chờ ưu tiên mục hay sai; lưu lượt đã đạt, số lần sai và ngày ôn tiếp. Hoàn thành lượt 3 thì mặc định đưa vào danh sách **Ôn ngày mai** theo múi giờ tài khoản, không coi đã thuộc vĩnh viễn. Mở lại cùng tài khoản trên thiết bị khác phải tiếp tục đúng tiến độ. Nếu triển khai sau một phiên bản đã có số lượt gõ cũ, giữ dữ liệu gốc; không quy đổi thành lượt nhớ lại đã hoàn thành nếu chưa có bằng chứng.

## 4. Luyện đọc: BE/AE và điểm phát âm

- Hiện **từ (IPA)** ở đầu phần luyện đọc, giữ khi đổi chế độ. Có hai chế độ: **Đọc từ** và **Đọc trong câu**. Chế độ câu có **Đổi câu ví dụ**, làm nổi từ mục tiêu, nghe và chấm toàn câu; với câu đã chấm, hiển thị thêm kết quả của từ mục tiêu nếu dịch vụ trả dữ liệu theo từ. Khi chưa có câu khác, giải thích và vô hiệu hóa nút đổi.
- **Nghe mẫu** có lựa chọn **BE `en-GB` / AE `en-US`**, lưu lựa chọn tài khoản. Với từ riêng lẻ, ưu tiên bản ghi người thật theo giọng, từ nguồn có quyền sử dụng. Chỉ ghi “Oxford” khi đã xác minh nguồn và quyền dùng. Với câu hoặc mục chưa có bản ghi, dùng dịch vụ TTS chất lượng cao, gắn nhãn giọng tổng hợp; nếu mất dịch vụ, cho dùng giọng thiết bị đúng locale với thông báo rõ. Không âm thầm đổi sang giọng khác. Kiểm tra bằng tai chất lượng AE trên iPhone 16, không chỉ dựa vào tên giọng.
- **Đọc thử:** chỉ xin quyền micro sau thao tác của người học. Cho dừng/hủy, báo trạng thái đang thu và đang chấm. Dùng dịch vụ đánh giá phát âm có hỗ trợ locale yêu cầu và văn bản mẫu; lưu điểm 0–100 theo chế độ, locale và câu cụ thể. Nếu chỉ dùng nhận dạng chữ, gắn nhãn riêng **% khớp văn bản**, không thay thế điểm phát âm. Không giả định dịch vụ hỗ trợ cả hai locale: xác minh trước khi chọn; nếu thiếu một giọng thì nêu rõ chưa đạt yêu cầu cho giọng đó.
- Màu đề xuất: **xanh ≥90%**, **vàng 60–89%**, **đỏ <60%**; kèm nhãn chữ. Khi dịch vụ cung cấp điểm theo từ, đánh dấu phần đọc chưa tốt trong câu; không tô từ dựa vào dữ liệu suy đoán. Có trạng thái quyền micro bị từ chối, lỗi mạng, không nghe rõ, hết thời gian và thử lại. Dừng thu/phát khi rời màn hình. Không lưu bản ghi âm mặc định; lưu điểm và dữ liệu phản hồi tối thiểu, thông báo nếu âm thanh được xử lý bởi bên thứ ba.

## 4A. Shadowing hằng ngày — hội thoại tiếng Anh đời sống

**Shadowing → Hôm nay → 1. Nghe và gõ lại → 2. Shadowing → 3. Xem điểm phát âm từng từ.** Mỗi ngày hệ thống tự đề xuất **một chủ đề đời sống với một chuỗi câu tiếng Anh nối tiếp nhau**; mặc định khoảng 10 câu và có thể nhiều hơn nếu tình huống cần, kể cả khi người học không nhập từ mới. Bộ câu thuộc ngày theo múi giờ tài khoản, mặc định `Asia/Ho_Chi_Minh`, và đồng nhất trên desktop và iPhone. Nếu người học bỏ lỡ một ngày, không tự tạo bài bù hoặc thông báo đẩy.

### Nội dung theo chủ đề

- Đặt **tên bài bằng tiếng Anh**, ví dụ **A Quick Bite Before the Meeting**. Luân phiên các chủ đề đời sống như hỏi đường, mua sắm hoặc đặt lịch. Các câu nối thành một tình huống có trình tự, ví dụ rủ đi ăn → chọn quán và lấy bàn → gọi món → thanh toán và quay lại văn phòng. Bài mẫu có **14 câu**; không cố định số câu. Mỗi câu có bản dịch tiếng Việt tự nhiên và ngữ cảnh ngắn nếu cần.
- Ưu tiên câu hội thoại **11–18 từ**; có thể lên đến **19–25 từ** nếu vẫn tự nhiên và chia được thành cụm dễ nghe. Ví dụ: **“I haven't made up my mind yet about what to order.”** — “Mình vẫn chưa quyết định gọi món gì.” **“Why don't we grab a quick bite before the meeting starts?”** — “Hay mình ăn nhanh chút gì trước khi cuộc họp bắt đầu nhé?”
- Khi tạo bài mới, ưu tiên dùng lại một số từ hoặc dạng từ đã lưu trong **Buổi học** nếu hợp ngữ cảnh; không ép dùng mọi từ. Nhãn **Từ ôn lại** chỉ hiện sau khi mở đáp án. Nếu không có từ phù hợp, vẫn tạo bài tự nhiên.
- Mỗi ngày chỉ tạo **một bài đã chốt cho mỗi người học**, với khóa duy nhất `(user_id, local_date)`. Mở lại, làm mới trang, đổi thiết bị hoặc lưu thêm từ không đổi nội dung, số câu hay thứ tự của bài đã chốt. Tạo bài khi người học mở lần đầu nếu chưa có; cho xem lại bài cũ và tiếp tục từ câu chưa hoàn thành.

### Trải nghiệm trên iPhone 16

Bố cục một cột, không khung mô phỏng điện thoại. Trên cùng là **tên bài tiếng Anh**, **Câu i/N** và dãy ô tiến độ tự xuống dòng: xám nếu chưa kiểm tra phần gõ, xanh nếu khớp hết, đỏ nếu còn lệch; viền xanh lam đánh dấu câu hiện tại. Kèm nhãn trạng thái cho công nghệ hỗ trợ. Bên dưới là **Nghe**, **BE/AE**, nút bật/tắt **Chậm** và nút câu trước/sau. Giữ giọng và tốc độ khi đổi bước. Mỗi màn chỉ tập trung vào một câu; không cuộn ngang.

1. **Nghe và gõ lại.** Ẩn câu gốc và bản dịch. Dưới hàng điều khiển nghe là ô nhập nhiều dòng; dưới ô nhập là **Kiểm tra · Gợi ý 1 từ · Xem đáp án · Bỏ qua**, trong đó **Bỏ qua** luôn cạnh **Xem đáp án**, kể cả khi cả cặp phải xuống hàng. **Gợi ý 1 từ** tiết lộ từng từ kèm vị trí, không làm lộ cả câu. **Bỏ qua** chuyển sang câu sau mà không tính hoàn thành.
   - Ban đầu, vùng đối chiếu chỉ hiện dấu `*` theo độ dài từng từ. Khi bấm **Kiểm tra**, căn theo thứ tự câu mẫu để hiện từ đúng ở đúng vị trí; từ sai hoặc thiếu vẫn hiện một dấu `*` cho mỗi chữ cái hoặc chữ số, ví dụ `two` → `***`, `three` → `*****`. Không hiện ô thống kê kiểu “1 từ đúng vị trí…”. Nếu ô nhập trống, nhắc nhập ngay tại ô, không hiện thống kê. Bỏ qua khác biệt về chữ hoa, dấu câu và khoảng trắng; chấp nhận dạng rút gọn tương đương như *haven’t / have not*.
   - **Xem đáp án** mở câu đầy đủ và nghĩa tiếng Việt, rồi cho sang bước 2 dù chưa gõ đúng hết. Kết quả gõ không phải điểm phát âm.
2. **Shadowing.** Hiện nguyên câu, có thể ngắt theo cụm nghĩa để dễ bắt nhịp. Người học bấm **Nghe lại** và nói đuổi theo, rồi bấm **Nói lại để chấm** để đọc cả câu một mình. Dừng tiếng mẫu trước khi bật micro; báo đang thu, đang chấm và cho **Dừng** hoặc **Hủy**.
3. **Xem % phát âm từng từ.** Giữ nguyên thứ tự câu; hiển thị % dưới từng từ có kết quả từ dịch vụ chấm phát âm cho giọng đã chọn. Dùng màu xanh ≥90%, vàng 60–89%, đỏ <60%, kèm nhãn chữ. Dùng **Bỏ sót** khi dịch vụ xác định được và **Chưa chấm** khi thiếu dữ liệu; không tự gán 0%. Nếu chỉ có bản chép lời, hiển thị **% khớp văn bản** riêng, không gán % phát âm cho từng từ. Cho **Luyện lại** hoặc **Câu tiếp theo**.

**Tiến độ nói n/N:** `N` là số câu thực tế của bài; `n` đếm mỗi câu một lần khi có lượt nói được xử lý thành công. Nghe, gõ, xem đáp án, bỏ qua hoặc hủy thu không tăng số đếm. Lưu lượt nói gần nhất và điểm tốt nhất theo từng loại, không trộn điểm phát âm với % khớp văn bản.

### Tích hợp Gemini và phương án dự phòng

- Dùng **Gemini API qua backend** để đề xuất chủ đề và sinh bộ câu theo cấu trúc đã kiểm tra. Kiểm tra tên bài tiếng Anh, số câu thực tế khớp danh sách, thứ tự liền mạch, không trùng, có nghĩa Việt và phù hợp chủ đề trước khi ghi DB. Nếu gọi lỗi, vượt hạn mức hoặc đầu ra không hợp lệ sau một lần thử lại, lấy bộ từ thư viện dự phòng đã biên tập; không thay bộ đã lưu. Dùng cache và giới hạn tốc độ để tránh gọi lại hoặc tốn phí khi mở app nhiều lần.
- **Gemini có thể hỗ trợ phân tích bản ghi** nếu model tích hợp thực tế hỗ trợ audio và đã được kiểm thử. Có thể dùng để chép lời hoặc gợi ý nhận xét; với % khớp văn bản, tính theo thuật toán đối chiếu từ giữa bản chép và câu mẫu. Không dùng số % do mô hình tự nêu làm điểm phát âm có kiểm chứng. Nếu cần chấm phát âm chuẩn theo BE/AE hoặc theo từng từ, dùng adapter chấm phát âm tại mục 4. Kiểm chứng model, định dạng audio, độ trễ, chi phí và chính sách dữ liệu trước khi chốt nhà cung cấp; không yêu cầu Gemini làm nguồn phát giọng nếu chưa kiểm chứng chất lượng.
- Bảo mật: giữ khóa Gemini ở máy chủ, không nhúng vào PWA; chỉ gửi âm thanh sau khi người học chủ động thu và được thông báo về xử lý bên thứ ba. Không lưu âm thanh thô mặc định. Khi offline có thể xem bài đã tải và nghe mẫu nếu âm thanh có sẵn; báo rõ nếu chưa thể chấm. Đồng bộ tiến độ, không đồng bộ bản ghi thô.

### Dữ liệu và nghiệm thu Shadowing

- `shadowing_set`: người học, ngày, chủ đề, nguồn (`gemini` hoặc `curated`), phiên bản; duy nhất theo người học và ngày. `shadowing_sentence`: bộ câu, vị trí 1–N theo số câu của bài, tiếng Anh, nghĩa Việt, ngữ cảnh, tham chiếu audio theo locale nếu có. `shadowing_attempt`: câu, người học, giọng, loại điểm, điểm, phản hồi, thời gian và `operation_id` chống ghi trùng. Ghi kết quả và tiến độ cùng nguyên tắc phân quyền, đồng bộ ở mục 5.
- **SHAD-01:** mở bài ngày hôm nay trên desktop và iPhone 16: cùng tên bài tiếng Anh, cùng số câu thực tế và cùng thứ tự; thử cả bài 14 câu. Ngày mới có bài mới; làm mới trang không tạo trùng. Mô phỏng Gemini lỗi phải mở được bài dự phòng.
- **SHAD-02:** trên iPhone 16, thử một câu khoảng 11–18 từ và một câu 19–25 từ. Bước 1 ẩn câu đầy đủ, phát mẫu BE/AE, mở gợi ý từng từ; khi kiểm tra, từ đúng hiện đúng vị trí, từ sai hoặc thiếu hiện dấu `*` đúng độ dài và không có ô thống kê. **Bỏ qua** nằm cạnh **Xem đáp án** và không cộng tiến độ. Chỉ mở đáp án đầy đủ khi người học chọn **Xem đáp án**. Bước 2 hiện nguyên câu, nghe lại được và dừng mẫu trước khi thu. Bước 3 hiển thị % phát âm theo từng từ khi dịch vụ trả dữ liệu, phân biệt **Bỏ sót** với **Chưa chấm**; bản chép lời không được biến thành điểm phát âm. Từ chối micro hoặc mất mạng không làm mất bài. Lượt nói xử lý thành công tăng tiến độ đúng một lần cho mỗi câu và đồng bộ sang thiết bị còn lại.

## 5. Kiến trúc và mô hình dữ liệu

**Kiến trúc đề xuất:** TypeScript, web app responsive (ví dụ Next.js), backend cùng miền hoặc API có cấu hình bảo mật rõ ràng; PostgreSQL cho dữ liệu và hệ thống xác thực quản lý phiên. Hosted HTTPS; IndexedDB cho bộ nhớ đệm/hàng chờ phía thiết bị. Có thể thay stack theo repo nhưng giữ nguyên tiêu chí nghiệm thu. Dùng adapter riêng cho OCR, từ điển, audio/TTS, chấm phát âm, xuất Docs; cấu hình qua biến môi trường phía máy chủ; ghi rõ nhà cung cấp, chi phí, giới hạn và yêu cầu giấy phép khi bàn giao.

| Thực thể | Khóa và dữ liệu cần thiết |
|---|---|
| Người học | `user_id`, `timezone`, `preferred_accent`; không lưu token Google trong dữ liệu phía client. |
| Buổi học | `id`, `user_id`, `local_date`, `created_at`, `updated_at`; duy nhất `(user_id, local_date)`. |
| Mục từ | `id`, `lesson_id`, `term`, `normalized_term`, `parent_id` hoặc liên kết dạng từ, nghĩa VI/EN, IPA theo locale, ví dụ, nguồn và quyền dữ liệu; chống trùng trong cùng buổi theo khóa phù hợp với quan hệ từ chính/dạng từ. |
| Lượt học | `id`, `user_id`, `lesson_word_id`, `round`, `outcome`, `attempted_at`, `operation_id`; tiến độ và `next_review_at` tính từ dữ liệu đã lưu. |
| Lượt đọc | `id`, `lesson_word_id`, `mode`, `locale`, `example_id` hoặc phiên bản câu, `score`, `score_type`, phản hồi có cấu trúc, thời điểm. |
| Lần xuất | `id`, `user_id`, `lesson_id`, `status`, `doc_id`, `created_at`; chỉ lưu email đích nếu thật sự cần, không ghi vào log công khai. |

- Định nghĩa request/response, xác thực đầu vào và mã lỗi cho các nghiệp vụ: nhận dạng ảnh, tạo/cập nhật buổi học, lấy sổ, ghi lượt học, chấm đọc, đồng bộ thay đổi, xuất Docs. Tất cả thao tác phải kiểm tra quyền sở hữu ở backend. Dùng khóa thao tác để gửi lại không thêm trùng và không cộng điểm hai lần. Lỗi provider phải có thông báo và cách phục hồi, không hiển thị stack trace.
- Máy chủ là nguồn dữ liệu chính; không dùng `localStorage` làm cơ chế đồng bộ. Dùng phiên cùng một tài khoản trên desktop và iPhone, không yêu cầu chuyển dữ liệu bằng QR/file. Đồng bộ khi mở lại app, quay về foreground, mạng trở lại và sau khi lưu. Kiểm tra nhất quán khi hai thiết bị cùng thêm từ hoặc luyện cùng lúc; hợp nhất các lượt bằng ID, không ghi đè toàn bộ buổi học theo lần ghi cuối.
- Khi offline: mở các buổi đã tải, ghi lượt học và từ nhập tay vào hàng chờ; báo **Chờ đồng bộ**, gửi lại khi có mạng. Các chức năng cần dịch vụ như OCR qua máy chủ, chấm đọc hoặc xuất Docs báo cần mạng. Nếu chưa đồng bộ lên máy chủ, không báo đã đồng bộ. Tách dữ liệu cache theo tài khoản và dọn dữ liệu nhạy cảm khi đăng xuất, có cảnh báo nếu còn thao tác chờ gửi.

## 6. PWA trên iPhone 16 và xuất Google Docs

### Cài từ Safari

Cung cấp manifest có tên/biểu tượng, `start_url` và chế độ `standalone`; thêm biểu tượng phù hợp iOS và service worker cho app shell. Bản chạy qua HTTPS. Hướng dẫn: mở URL bằng Safari → **Chia sẻ → Thêm vào Màn hình chính** → bật tùy chọn mở như ứng dụng web nếu Safari hiển thị → **Thêm**. Kiểm tra mở từ biểu tượng, phiên đăng nhập trong phiên bản Màn hình chính, vùng an toàn, offline, upload và micro trên iPhone thật. Không hứa đồng bộ nền liên tục khi iOS đóng app; đồng bộ ngay khi app hoạt động lại.

### Xuất kết quả thật

1. **Buổi học → Xuất kết quả → chọn ngày → nhập Gmail người học → xem trước → xác nhận xuất.** Hiện rõ tài khoản Google sẽ tạo tài liệu và email sẽ được cấp quyền xem. Nhập Gmail chỉ để chỉ định người nhận, không thay thế đăng nhập hoặc quyền truy cập Google.
2. Dùng OAuth Google với quyền tối thiểu phù hợp với luồng đã kiểm thử, Google Docs API để tạo/ghi nội dung và Google Drive API để cấp quyền **người xem** cho Gmail đã xác nhận. Giữ tài liệu riêng tư, không bật chia sẻ công khai; chỉ tạo hoặc cấp quyền sau thao tác xác nhận trong màn xuất. Bảo vệ token, không nhúng khóa vào mã frontend. Kiểm thử chính sách Google Workspace có thể chặn chia sẻ ngoài tổ chức.
3. Định dạng tài liệu: ngày buổi học, số từ, từng từ và dạng từ theo bố cục sổ, tiến độ học, điểm đọc từ/câu và giọng nếu có. Trả về nút **Mở Google Docs** sau khi tạo thành công. Nếu tạo thành công nhưng chia sẻ lỗi, báo riêng hai trạng thái, giữ ID tài liệu và cho thử lại chia sẻ mà không tạo tài liệu trùng. Không xuất các buổi khác hoặc dữ liệu giọng nói thô.

## 7. Trình tự triển khai và bàn giao

1. **Dựng nền:** kiểm tra repo hiện có, thiết lập cấu hình dev/staging, tạo database và migration, xác thực và phân quyền; dựng điều hướng responsive và các trạng thái trống/lỗi.
2. **Nhập từ và sổ:** nối OCR thật, tách ứng viên, hoàn thiện thẻ chọn và khóa chống trùng, lưu theo ngày, nối nguồn từ điển có quyền dùng. Thêm fixture chỉ dùng cho kiểm thử.
3. **Học và đọc:** triển khai hàng chờ 3 lượt cùng tiến độ từng từ/dạng từ; nối audio BE/AE và chấm phát âm thật; kiểm thử lỗi quyền micro và trường hợp dịch vụ không trả điểm. Triển khai Shadowing, bài theo ngày với số câu linh hoạt, adapter Gemini, thư viện dự phòng và đồng bộ tiến độ riêng từng câu.
4. **PWA và sync:** manifest, biểu tượng, offline cache/hàng chờ; kiểm tra luồng Desktop → lưu → iPhone mở và iPhone → luyện → Desktop thấy tiến độ. Dùng hai thiết bị thật để nghiệm thu.
5. **Google Docs:** cấu hình dự án Google/OAuth, tạo nội dung và chia sẻ riêng tư; kiểm thử tài khoản nhận đúng/sai và lỗi một phần. Không gửi tài liệu thử tới địa chỉ người dùng thật nếu họ chưa xác nhận.
6. **Bàn giao:** mã nguồn, migration, `.env.example` không chứa secret, README chạy local và deploy HTTPS, tài liệu quyền OAuth/nhà cung cấp, hướng dẫn cài iPhone và báo cáo test. Nêu rõ phần nào đã chạy thật, phần nào chưa chạy vì thiếu credential, thiết bị hoặc giấy phép. Thứ tự trên là thứ tự làm, không phải cắt bớt phạm vi bản đầu.

## 8. Tiêu chí nghiệm thu tối thiểu

| Mã | Thao tác | Kết quả đạt |
|---|---|---|
| UI-01 | Mở desktop và iPhone 16, bật bàn phím lúc học | Không cuộn ngang, không che nút chính; điều hướng và thẻ chọn dùng được bằng chạm/bàn phím. |
| OCR-01 | Dán ảnh `robust` và thử thêm một ảnh khác | Ảnh mẫu hiện đủ 13 thẻ, không chọn sẵn; ảnh khác trả kết quả theo nội dung thật; xử lý được ảnh lỗi. |
| SAVE-01 | Chọn 2 thẻ, lưu hai lần, kiểm tra ngày gần nửa đêm | Chỉ lưu từ đã chọn, không nhân bản do gửi lại; đúng nhóm ngày và định dạng. |
| STUDY-01 | Kiểm tra từ chính và một dạng từ; thử trống, gõ từ lặp, sai rồi đúng | Mọi lần bấm đều có phản hồi; không cộng lượt sai; xếp lượt nhớ lại sau mục khác nếu có và lưu độc lập cho từng từ. |
| VOICE-01 | Nghe BE/AE, đổi câu, đọc từ và câu trên iPhone | Audio đúng giọng được chọn hoặc báo không có; học từ giữ đúng IPA; điểm đọc thật có % và màu. Từ chối micro không làm treo giao diện. |
| SYNC-01 | Lưu trên desktop, mở app đã cài trên iPhone; luyện offline rồi kết nối lại | Thấy cùng từ và tiến độ; hàng chờ được gửi đúng một lần, dữ liệu không mất; tài khoản khác không đọc được. |
| DOCS-01 | Chọn một ngày, nhập Gmail, xác nhận với tài khoản thử | Tạo Google Docs thật, đúng nội dung, đúng người xem, không công khai. Lỗi chia sẻ không tạo tài liệu trùng. |

**Điều kiện hoàn thành:** tất cả ca trên và hai ca SHAD-01/SHAD-02 ở mục 4A đạt hoặc được báo rõ là chưa đạt với nguyên nhân xác minh được. Không dùng bảng điểm mô phỏng, dữ liệu OCR hard-code, nút xuất chỉ xem trước hoặc lưu riêng trên mỗi thiết bị để thay cho chức năng thật.