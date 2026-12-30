# Backend — Chatbot tư vấn laptop

Luồng xử lý một tin nhắn:

```
Tin nhắn -> guard (chặn moi prompt/key) -> AI #1 phân tích thành JSON -> kiểm tra lại JSON (search.py)
         -> hỏi về máy: SQL có tham số trên CSDL chỉ-đọc   -> AI #2 diễn đạt từ dữ liệu -> trả lời
         -> hỏi kiến thức: tìm đoạn tài liệu (rag.py)      -> AI #2 diễn đạt từ tài liệu -> trả lời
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

Thêm máy mới mà không đụng dữ liệu cũ: đặt file CSV vào `02_Data/bo_sung/` rồi chạy `python them_du_lieu.py` trong 02_Data.

## Chạy thử

```bash
python -m tests.smoke_test            # kiểm tra nhanh, chế độ mock, không tốn tiền
uvicorn app.main:app --reload         # bật server
```

Mở http://127.0.0.1:8000/docs, chọn `POST /chat` -> "Try it out" -> nhập
`{"message": "Laptop dưới 20 triệu, RAM từ 16GB có những mẫu nào?"}` -> Execute.

## Dùng AI thật (Google Gemini)

1. Vào https://aistudio.google.com/apikey, đăng nhập tài khoản Google và bấm tạo API key (gói miễn phí không cần thẻ).
2. Trong `.env`, dán liền sau dấu `=`: `GEMINI_API_KEY=...` (không ngoặc kép, không dấu cách). Để trống `LLM_MODE=`. Lưu file bằng Ctrl+S.
3. Tắt server (Ctrl+C) rồi chạy lại. `GET /health` phải báo `"llm_mode": "gemini"`.
4. Mô hình mặc định là `gemini-3.1-flash-lite`. Xem danh sách mô hình mà KHÓA CỦA BẠN gọi được (không in ra khóa):
   ```
   python -m tools.list_models
   ```
   Chọn một tên trong danh sách và dán vào `GEMINI_MODEL=` trong `.env`.
5. Mỗi câu hỏi mới tốn **2 lượt gọi AI** (phân tích câu hỏi, rồi diễn đạt kết quả); câu từ nút chọn nhanh tốn 1, câu hỏi lại tốn 0. Gói miễn phí có giới hạn số lượt mỗi phút và mỗi ngày
   (xem ở trang Rate limits trong AI Studio). Gặp lỗi 429 trên giao diện nghĩa là vượt giới hạn: chờ một lúc rồi gửi lại.
6. Ở gói miễn phí, Google có thể dùng nội dung gửi lên để cải thiện sản phẩm của họ. Không nhập thông tin cá nhân vào chatbot khi demo.
7. Thích nghi tự động: nếu Gemini từ chối một tham số hay kiểu định dạng JSON, `llm.py` tự bỏ bớt và thử lại, rồi nhớ cho các lần sau.
   Muốn xem nó đã làm gì thì đọc các dòng `WARNING chatbot.llm` trong terminal.

Muốn dùng OpenAI thay thế: điền `OPENAI_API_KEY=` và đặt `LLM_MODE=openai`. Có cả hai khóa mà để trống `LLM_MODE` thì hệ thống ưu tiên Gemini.

## Giao diện (frontend)

Giao diện nằm ở `laptop-chatbot/frontend/` (HTML, CSS, JavaScript thuần, không cần cài Node).
Backend phục vụ luôn thư mục này, nên chỉ cần chạy một server rồi mở http://127.0.0.1:8000/

- Đừng bấm đúp vào `index.html` để mở: trình duyệt sẽ không gọi được API.
- Nếu muốn dùng Live Server (cổng 5500), mở `http://127.0.0.1:5500/?api=http://127.0.0.1:8000`.
- Sửa câu hỏi mẫu: mảng `SAMPLE_QUESTIONS` ở đầu `frontend/app.js`. Sửa màu, font: khối `:root` đầu `style.css`.
- Sau khi sửa file giao diện, nhấn Ctrl+F5 để trình duyệt tải bản mới.
- Quy tắc an toàn: mọi chữ hiển thị đều đi qua `textContent`, không dùng `innerHTML`.

## API contract

| Method | Đường dẫn | Mô tả |
|---|---|---|
| GET | `/health` | Kiểm tra server, chế độ AI, số laptop trong CSDL |
| POST | `/chat` | Body: `{"message": "...", "session_id": "tùy chọn"}` |
| GET | `/history/{session_id}` | Lịch sử hội thoại của phiên |
| GET | `/usage` | Tổng token và chi phí ước tính từ lúc server khởi động |

`/chat` trả về: `session_id`, `reply`, `intent` (search / compare / stats / knowledge / clarify / recap / xa_giao / out_of_scope /
blocked / no_result), `results` (danh sách máy), `tong_so_phu_hop`, `nguon`, `ngay_thu_thap`,
`tai_lieu` (nguồn trong kho kiến thức), `su_dung` (token và chi phí ước tính của câu hỏi), `goi_y` (câu hỏi tiếp theo để khách bấm).
Lỗi: 422 (tin nhắn rỗng/quá dài), 503 (AI không phản hồi), 500 (lỗi máy chủ, không lộ chi tiết).

## Cấu trúc

| File | Vai trò |
|---|---|
| `app/main.py` | Các endpoint FastAPI, kiểm tra đầu vào, CORS |
| `app/pipeline.py` | Điều phối toàn bộ luồng, câu từ chối dựng sẵn, câu trả lời dự phòng |
| `app/guard.py` | Chặn tin nhắn cố moi prompt / API key |
| `app/llm.py` | Gọi Gemini/OpenAI (phân tích ý định + diễn đạt), tự thích nghi tham số |
| `app/llm_mock.py` | AI giả lập bằng regex, chỉ để chạy thử/test |
| `app/search.py` | Kiểm tra JSON của AI, xây SQL có tham số, quy tắc "nhu cầu" |
| `tools/list_models.py` | Liệt kê mô hình mà khóa API gọi được |
| `app/rag.py` | Tìm đoạn kiến thức liên quan trong `02_Data/clean/kien_thuc/` |
| `app/usage.py` | Đếm token, tính chi phí, ghi nhật ký |
| `app/may_khac.py` | Nhớ các máy đã giới thiệu để không đưa lại khi khách xin mẫu khác |
| `app/toi_uu.py` | Các kỹ thuật giảm token |
| `app/phien_ban.py` | Cấu hình các phiên bản v0 đến v7 (v7 là mặc định) |
| `app/doc_luat.py` | Đọc câu hỏi bằng quy tắc: câu đơn giản khỏi gọi AI, và dự phòng khi AI lỗi |
| `app/cham_diem.py` | Xếp hạng máy theo nhu cầu, kèm lý do lấy từ thông số thật |
| `app/chi_tiet.py` | Thông số thêm: cổng, pin, tần số quét, khe RAM, bảo hành... |
| `app/goi_y.py` | Soạn 2-3 câu hỏi gợi ý dưới mỗi câu trả lời |
| `app/xa_giao.py` | Chào hỏi, cảm ơn, "bạn làm được gì": trả lời ngay, không gọi AI |
| `tools/chay_danh_gia.py`, `tools/cham_diem.py`, `tools/tong_hop.py` | Chạy 30 câu, chấm điểm, vẽ biểu đồ (xem `danh_gia/README.md`) |
| `tools/thong_ke_du_lieu.py` | Xuất `02_Data/clean/` và bảng thống kê dữ liệu |
| `tools/do_token.py` | Đo token trước và sau tối ưu |
| `tools/danh_gia_rag.py` | Đo chất lượng tìm kiếm của RAG |
| `app/db.py` | Kết nối CSDL chỉ-đọc |
| `app/sessions.py` | Lịch sử hội thoại trong bộ nhớ |
| `prompts/` | Prompt có version: `*_v1.md` là bản dài (chỉ v0 dùng), `*_v2.md` là bản rút gọn (v1-v6), `*_v3.md` thêm các khả năng mới (v7), `recap_prompt_v1.md` để tóm tắt |

## Quyết định thiết kế (để giải thích khi vấn đáp)

- **AI không viết SQL.** AI chỉ điền JSON; `search.py` kiểm tra từng trường rồi tự dựng SQL có tham số.
- **CSDL mở chế độ chỉ-đọc** (`mode=ro`): dù có lỗi ở nơi khác cũng không xóa/sửa được dữ liệu.
- **Không có dữ liệu thì không gọi AI diễn đạt**: trả câu dựng sẵn, nên không thể bịa.
- **Cột `nhan_xet` không gửi cho AI**: giảm token, giảm rủi ro prompt injection từ văn bản bên ngoài.
- **"Dưới X" được hiểu là nhỏ hơn hoặc bằng X** (ngân sách). Ví dụ máy đúng 20.000.000đ vẫn nằm trong "dưới 20 triệu".
- **Nhu cầu (lập trình, gaming...)** là các quy tắc dựa trên thông số, nằm ở `USE_CASE_RULES` trong `search.py`.
  Quy tắc chỉ là mức nên có, không cãi lời khách: khách nói rõ RAM 8GB thì dùng 8GB; ít hơn 3 mẫu đủ mức thì lấy thêm máy
  gần đạt, ghi rõ điểm chưa đạt và cần thêm bao nhiêu tiền để có máy đủ mức.
  Nhóm cần tự chỉnh ngưỡng và giải thích được lý do.
- **Xếp hạng máy (v7):** mỗi nhu cầu có bộ trọng số riêng cho CPU, card, RAM, SSD, màn hình, cân nặng (`TRONG_SO` trong `cham_diem.py`).
  Bậc CPU và card suy từ tên dòng, không phải điểm đo hiệu năng. Nhóm cần tự chỉnh trọng số và giải thích được.
- **Kiểm giá trước khi trả lời (v7):** câu của AI có số tiền không nằm trong dữ liệu thì bỏ, dùng câu do code dựng.
- **AI lỗi ở bước phân tích (v7):** bộ quy tắc đọc câu hỏi thay. Quy tắc cũng không hiểu thì mới báo lỗi 503.
- **Chưa làm:** giới hạn tần suất (rate limiting). Token, chi phí, RAG và tối ưu: xem thư mục `docs/`.
