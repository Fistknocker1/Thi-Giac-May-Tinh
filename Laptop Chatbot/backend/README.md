# Backend — Chatbot tư vấn laptop

Luồng xử lý một tin nhắn:

```
Tin nhắn -> guard (chặn moi prompt/key) -> AI #1 phân tích thành JSON -> kiểm tra lại JSON (search.py)
         -> SQL có tham số trên CSDL chỉ-đọc -> AI #2 diễn đạt từ dữ liệu -> trả lời
```

## Cài đặt (làm 1 lần)

Trong thư mục `laptop-chatbot/backend`:

```bash
python -m venv .venv
# Windows (PowerShell):  .venv\Scripts\Activate.ps1      Windows (cmd): .venv\Scripts\activate.bat
# macOS/Linux:           source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
```

Điều kiện: đã có `laptop-chatbot/02_Data/laptop.db` (chạy `python load_data.py` trong 02_Data).

## Chạy thử

```bash
python -m tests.smoke_test            # kiểm tra nhanh, chế độ mock, không tốn tiền
uvicorn app.main:app --reload         # bật server
```

Mở http://127.0.0.1:8000/docs, chọn `POST /chat` -> "Try it out" -> nhập
`{"message": "Laptop dưới 20 triệu, RAM từ 16GB có những mẫu nào?"}` -> Execute.

## Dùng AI thật

1. Tạo API key trên https://platform.openai.com/api-keys (cần nạp tiền tối thiểu cho tài khoản API).
2. Dán vào `.env`: `OPENAI_API_KEY=sk-...` (không có dấu cách, không có ngoặc kép). Khởi động lại server.
3. Kiểm tra `GET /health` thấy `"llm_mode": "openai"`.
4. Nếu báo lỗi mô hình, đổi `OPENAI_MODEL` trong `.env` sang mô hình đang có trong tài khoản của bạn.

## API contract

| Method | Đường dẫn | Mô tả |
|---|---|---|
| GET | `/health` | Kiểm tra server, chế độ AI, số laptop trong CSDL |
| POST | `/chat` | Body: `{"message": "...", "session_id": "tùy chọn"}` |
| GET | `/history/{session_id}` | Lịch sử hội thoại của phiên |

`/chat` trả về: `session_id`, `reply`, `intent` (search / compare / stats / clarify / out_of_scope /
blocked / no_result), `results` (danh sách máy), `tong_so_phu_hop`, `nguon`, `ngay_thu_thap`.
Lỗi: 422 (tin nhắn rỗng/quá dài), 503 (AI không phản hồi), 500 (lỗi máy chủ, không lộ chi tiết).

## Cấu trúc

| File | Vai trò |
|---|---|
| `app/main.py` | Các endpoint FastAPI, kiểm tra đầu vào, CORS |
| `app/pipeline.py` | Điều phối toàn bộ luồng, câu từ chối dựng sẵn, câu trả lời dự phòng |
| `app/guard.py` | Chặn tin nhắn cố moi prompt / API key |
| `app/llm.py` | Gọi OpenAI (phân tích ý định + diễn đạt) |
| `app/llm_mock.py` | AI giả lập bằng regex, chỉ để chạy thử/test |
| `app/search.py` | Kiểm tra JSON của AI, xây SQL có tham số, quy tắc "nhu cầu" |
| `app/db.py` | Kết nối CSDL chỉ-đọc |
| `app/sessions.py` | Lịch sử hội thoại trong bộ nhớ |
| `prompts/` | `intent_prompt_v1.md`, `system_prompt_v1.md` (prompt có version) |

## Quyết định thiết kế (để giải thích khi vấn đáp)

- **AI không viết SQL.** AI chỉ điền JSON; `search.py` kiểm tra từng trường rồi tự dựng SQL có tham số.
- **CSDL mở chế độ chỉ-đọc** (`mode=ro`): dù có lỗi ở nơi khác cũng không xóa/sửa được dữ liệu.
- **Không có dữ liệu thì không gọi AI diễn đạt**: trả câu dựng sẵn, nên không thể bịa.
- **Cột `nhan_xet` không gửi cho AI**: giảm token, giảm rủi ro prompt injection từ văn bản bên ngoài.
- **"Dưới X" được hiểu là nhỏ hơn hoặc bằng X** (ngân sách). Ví dụ máy đúng 20.000.000đ vẫn nằm trong "dưới 20 triệu".
- **Nhu cầu (lập trình, gaming...)** là các quy tắc dựa trên thông số, nằm ở `USE_CASE_RULES` trong `search.py`.
  Nhóm cần tự chỉnh ngưỡng và giải thích được lý do.
- **Chưa làm** (dành cho Tuần 8): giới hạn tần suất (rate limiting), ghi log ra file, ước tính chi phí token.
