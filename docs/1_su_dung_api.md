# 1. Sử dụng API

Dự án vừa **gọi** API của Google, vừa **cung cấp** API cho giao diện web.

## API mà dự án gọi: Google Gemini

- Mô hình mặc định: `gemini-3.1-flash-lite`, đổi được bằng `GEMINI_MODEL` trong `backend/.env`.
- Gọi qua thư viện `openai`, trỏ tới địa chỉ tương thích OpenAI của Gemini. Nhờ vậy đổi sang OpenAI chỉ cần sửa `.env`.
- Key chỉ nằm ở máy chủ. Trình duyệt không bao giờ nhận key.

Một câu hỏi thông thường gọi AI hai lần, mỗi lần một việc:

| Bước | Hàm | Gửi đi | Nhận về |
|---|---|---|---|
| `phan_tich` | `llm.parse_intent` | Câu hỏi và ghi nhớ các lượt trước | JSON theo schema cố định (hãng, giá, RAM, nhu cầu...) |
| `dien_dat` | `llm.compose_answer` | Các máy tìm được trong CSDL | Câu trả lời tiếng Việt |
| `kien_thuc` | `llm.compose_knowledge` | Các đoạn tài liệu tìm được | Câu trả lời tiếng Việt (thay cho `dien_dat`) |
| `tom_tat` | `llm.compose_recap` | Ghi nhớ các lượt trước | Bản tóm tắt cuộc trò chuyện (thay cho `dien_dat`) |

AI không viết SQL. Code kiểm tra từng trường JSON rồi tự dựng câu SQL có tham số.

### Xử lý khi API lỗi

| Tình huống | Hệ thống làm gì |
|---|---|
| Hết lượt gọi (429), sai key, mất mạng ở bước `phan_tich` | Trả lỗi 503 kèm lời nhắn dễ hiểu |
| Lỗi ở bước `dien_dat` hoặc `kien_thuc` | Vẫn trả lời bằng câu dựng sẵn từ dữ liệu |
| Gemini từ chối một tham số | Bỏ tham số đó, thử lại và ghi nhớ |
| Chưa có key | Chạy chế độ thử nghiệm (`mock`), không gọi AI |

## API mà dự án cung cấp: FastAPI

| Method | Đường dẫn | Việc |
|---|---|---|
| POST | `/chat` | Gửi câu hỏi, nhận câu trả lời, bảng máy, nguồn, số token |
| GET | `/usage` | Tổng token và chi phí ước tính từ lúc server khởi động |
| GET | `/health` | Trạng thái server và chế độ AI |
| GET | `/history/{session_id}` | Lịch sử của một phiên chat |

Xem và thử trực tiếp tại `http://127.0.0.1:8000/docs` khi server đang chạy.

## Giới hạn hiện tại

- Chưa giới hạn số câu hỏi mỗi phút của một người dùng. Nên làm việc này trước khi đưa web cho nhiều người dùng.
- Gói miễn phí của Gemini cho phép Google dùng nội dung gửi lên để cải thiện sản phẩm. Không nhập thông tin cá nhân.
