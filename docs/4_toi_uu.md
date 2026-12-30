# 4. Tối ưu

Mục tiêu: giảm số lần gọi AI trước, rồi mới giảm số token của mỗi lần gọi. Code nằm ở `backend/app/toi_uu.py`.

## Các kỹ thuật đã làm

| Kỹ thuật | Cách làm | Vì sao an toàn |
|---|---|---|
| Lối tắt | Câu do nút chọn nhanh ghép ra có khuôn cố định, code tự đọc, bỏ bước `phan_tich` | Chỉ nhận khi cả câu khớp khuôn. Khách sửa một chữ là quay về dùng AI |
| Lối tắt "mẫu khác" | Khách chỉ xin máy khác thì code dùng lại điều kiện cũ và bỏ các mẫu đã giới thiệu, bỏ bước `phan_tich` | Có thêm điều kiện mới (hãng, giá...) là quay về dùng AI |
| Bộ nhớ đệm | Câu đã trả lời thì trả lại kết quả cũ, giữ tối đa 300 câu trong 24 giờ | Khóa gồm cả lịch sử chat và thời điểm sửa CSDL. Câu trả lời lúc AI lỗi không được lưu |
| Rút gọn dữ liệu | Gửi AI 5 máy đầu, bỏ các trường thừa, JSON không khoảng trắng | Giao diện vẫn hiện đủ bảng vì bảng lấy từ CSDL |
| Rút gọn lịch sử | Mỗi lượt cũ thành một dòng ghi nhớ do code viết, không gọi thêm AI | Số liệu lấy từ CSDL, giữ được cả lượt đầu tiên |
| Prompt ngắn | Bản v2 của ba prompt, giới hạn câu trả lời khoảng 80 từ | Giữ đủ các quy tắc an toàn; cần đo độ chính xác trước khi kết luận |
| Chia đoạn, top-k | Đoạn theo mục thay cho 800 token, lấy 3 đoạn thay cho 8 | Ngưỡng liên quan bỏ các đoạn kém |

Đã có sẵn từ trước: không có dữ liệu thì không gọi AI diễn đạt, chặn câu moi prompt trước khi gọi AI, giới hạn độ dài câu hỏi
và câu trả lời, dùng mô hình rẻ với mức suy luận thấp. RAG chỉ gửi tối đa 3 đoạn thay vì cả kho.

## Kết quả trước và sau

Cùng bộ câu hỏi, cùng cách đếm, trung bình cho một câu (ước tính, xem điều kiện đo ở [tài liệu 3](3_token_chi_phi.md)):

| Loại câu hỏi | Lượt gọi AI | Token vào | Chi phí | Giảm tổng token |
|---|---|---|---|---|
| Câu mới, tự gõ | 2 -> 2 | 4.318 -> 2.218 | 44,25đ -> 30,60đ | 44% |
| Câu nối tiếp (có lịch sử) | 2 -> 2 | 4.900 -> 2.418 | 47,86đ -> 31,73đ | 47% |
| Bấm nút chọn nhanh | 2 -> 1 | 4.366 -> 1.388 | 46,98đ -> 21,13đ | 65% |
| Hỏi kiến thức (RAG) | 2 -> 2 | 4.010 -> 1.308 | 46,12đ -> 28,56đ | 60% |
| Hỏi lại câu đã hỏi | 2 -> 0 | 4.218 -> 0 | 46,90đ -> 0đ | 100% |

"Trước" là bản v0, "sau" là bản v6 kèm lối tắt và bộ nhớ đệm. Bảng này là **ước tính và chưa có độ chính xác**, nên không dùng
làm kết quả tối ưu trong báo cáo. Kết quả chính thức phải đo bằng 30 câu, xem [danh_gia/README.md](../danh_gia/README.md).

Không nên gộp thành một con số "giảm X%" chung, vì nó phụ thuộc vào tỷ lệ từng loại câu hỏi của người dùng thật.

Tự kiểm chứng: đặt `TOI_UU=0` trong `backend/.env` để chạy như bản gốc v0, `TOI_UU=1` để bật lại. Đặt `PHIEN_BAN=v3` để dùng riêng một phiên bản.

## Bản v7: đổi token lấy khả năng tư vấn

v7 không phải một bước giảm token. Nó bật các khả năng mới bằng một công tắc `mo_rong`, còn v0 đến v6 giữ nguyên để số đo cũ vẫn lặp lại được.

| Nhóm | v7 làm thêm |
|---|---|
| Hiểu câu hỏi | "Máy thứ hai", "trong mấy máy đó", loại trừ hãng, giá trung bình, máy tương tự, mua nhiều máy, gõ sai tên máy, tần số quét, cổng, khe RAM, câu vừa hỏi kiến thức vừa tìm máy |
| Trả lời | Xếp máy theo nhu cầu và nói lý do, chỉ ra điều kiện cần nới khi không có máy, đính chính khi khách nói sai về một máy |
| An toàn | Kiểm số tiền trong câu của AI, dự phòng khi AI lỗi, mỗi lần gọi AI chờ tối đa 9 giây, chào hỏi không gọi AI |
| Kho kiến thức | 52 đoạn thay cho 37 đoạn |

Token vào trung bình một câu trên 30 câu kiểm thử (ước lượng bằng số ký tự, AI giả lập, tắt bộ nhớ đệm): v0 3.957, v6 2.062, v7 2.823.
Tức là v7 tốn hơn v6 khoảng 37% nhưng vẫn ít hơn v0 khoảng 29%. **Độ chính xác của v7 với Gemini thật chưa đo.**

## Chưa làm

- **Giới hạn tần suất** cho mỗi người dùng, để một người không dùng hết lượt gọi.
- **Context caching của Gemini:** prompt của dự án khá ngắn, và Google yêu cầu độ dài tối thiểu tùy mô hình, nên chưa dựa vào nó.
- **Bộ nhớ đệm lưu lâu dài:** hiện nằm trong RAM, khởi động lại server là mất.
- **Đo độ chính xác của từng phiên bản:** cần key và hai người chấm.
