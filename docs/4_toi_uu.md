# 4. Tối ưu

Mục tiêu: giảm số lần gọi AI trước, rồi mới giảm số token của mỗi lần gọi. Code nằm ở `backend/app/toi_uu.py`.

## Các kỹ thuật đã làm

| Kỹ thuật | Cách làm | Vì sao an toàn |
|---|---|---|
| Lối tắt | Câu do nút chọn nhanh ghép ra có khuôn cố định, code tự đọc, bỏ bước `phan_tich` | Chỉ nhận khi cả câu khớp khuôn. Khách sửa một chữ là quay về dùng AI |
| Bộ nhớ đệm | Câu đã trả lời thì trả lại kết quả cũ, giữ tối đa 300 câu trong 24 giờ | Khóa gồm cả lịch sử chat và thời điểm sửa CSDL. Câu trả lời lúc AI lỗi không được lưu |
| Rút gọn dữ liệu | Gửi AI 5 máy đầu, bỏ các trường thừa, JSON không khoảng trắng | Giao diện vẫn hiện đủ bảng vì bảng lấy từ CSDL |
| Rút gọn lịch sử | Câu trả lời cũ của chatbot chỉ gửi 160 ký tự đầu | Điều kiện lọc nằm trong câu hỏi của khách, phần đó giữ nguyên |

Đã có sẵn từ trước: không có dữ liệu thì không gọi AI diễn đạt, chặn câu moi prompt trước khi gọi AI, giới hạn độ dài câu hỏi
và câu trả lời, dùng mô hình rẻ với mức suy luận thấp. RAG chỉ gửi tối đa 3 đoạn thay vì cả kho.

## Kết quả trước và sau

Cùng bộ câu hỏi, cùng cách đếm, trung bình cho một câu (ước tính, xem điều kiện đo ở [tài liệu 3](3_token_chi_phi.md)):

| Loại câu hỏi | Lượt gọi AI | Token vào | Chi phí | Giảm tổng token |
|---|---|---|---|---|
| Câu mới, tự gõ | 2 -> 2 | 3.588 -> 2.997 | 37,60đ -> 33,76đ | 15% |
| Câu nối tiếp (có lịch sử) | 2 -> 2 | 4.158 -> 3.203 | 41,71đ -> 35,50đ | 21% |
| Bấm nút chọn nhanh | 2 -> 1 | 3.643 -> 1.817 | 40,49đ -> 22,71đ | 49% |
| Hỏi kiến thức (RAG) | 2 -> 2 | 1.791 -> 1.791 | 20,22đ -> 20,22đ | 0% |
| Hỏi lại câu đã hỏi | 2 -> 0 | 2.852 -> 0 | 30,10đ -> 0đ | 100% |

Không nên gộp thành một con số "giảm X%" chung, vì nó phụ thuộc vào tỷ lệ từng loại câu hỏi của người dùng thật.
Câu kiến thức không giảm vì chỉ hưởng lợi khi được hỏi lại.

Tự kiểm chứng: đặt `TOI_UU=0` trong `backend/.env` để tắt cả bốn kỹ thuật, `TOI_UU=1` để bật lại.

## Chưa làm

- **Giới hạn tần suất** cho mỗi người dùng, để một người không dùng hết lượt gọi.
- **Context caching của Gemini:** prompt của dự án khá ngắn, và Google yêu cầu độ dài tối thiểu tùy mô hình, nên chưa dựa vào nó.
- **Bộ nhớ đệm lưu lâu dài:** hiện nằm trong RAM, khởi động lại server là mất.
- **Rút ngắn `intent_prompt_v1.md`:** đây là phần tốn token vào nhiều nhất, nhưng cần có key để kiểm tra AI vẫn phân loại đúng.
