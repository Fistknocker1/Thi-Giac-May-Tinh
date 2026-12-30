# 2. Sử dụng RAG

RAG (Retrieval-Augmented Generation) nghĩa là **tìm dữ liệu trước, rồi mới để AI viết câu trả lời dựa trên dữ liệu đó**.
AI không trả lời theo trí nhớ, nên giảm được việc bịa thông tin.

## Dự án có hai kiểu tìm kiếm

```
                          +-- hỏi về MÁY -------> SQL trên laptop.db (1.752 cấu hình) --+
Câu hỏi -> phân loại -----|                                                            |--> AI diễn đạt -> trả lời
                          +-- hỏi về KIẾN THỨC -> BM25 trên kho tài liệu (52 đoạn) ----+
                                     không tìm thấy gì -> câu trả lời cố định, không gọi AI diễn đạt
```

| | Hỏi về máy | Hỏi về kiến thức |
|---|---|---|
| Ví dụ | "Laptop dưới 20 triệu, RAM 16GB" | "Màn hình OLED khác gì IPS?" |
| Nguồn | `02_Data/laptop.db` | `02_Data/clean/kien_thuc/*.md` |
| Cách tìm | SQL có tham số | BM25 |
| Lý do | Giá và thông số phải chính xác, lọc được theo số | Nội dung là văn bản, cần tìm theo độ liên quan |

## Các bước của RAG trên tài liệu (`backend/app/rag.py`)

1. **Cắt đoạn (chunking):** mỗi mục `##` trong file `.md` là một đoạn trọn ý.
2. **Tách từ:** bỏ dấu, bỏ từ quá chung, lấy cả từ đơn và cặp từ liền nhau ("phan giai", "do hoa").
3. **Chấm điểm BM25:** đoạn chứa nhiều từ hiếm của câu hỏi thì điểm cao. Từ trong tiêu đề được tính nặng hơn.
4. **Lọc:** đoạn đứng đầu phải chứa ít nhất một nửa số từ có nghĩa của câu hỏi, nếu không thì coi như không tìm thấy.
5. **Đưa vào prompt:** tối đa 3 đoạn, kèm quy tắc chỉ dùng thông tin trong tài liệu (`prompts/knowledge_prompt_v2.md`).
6. **Ghi nguồn:** code tự thêm mã nguồn như `[KT05-2]`, không để AI tự ghi.

Đây là cấu hình từ v3 trở đi. Bản gốc v0 cắt đoạn 800 token và lấy 8 đoạn, xem `backend/app/phien_ban.py`.

## Vì sao dùng BM25, chưa dùng embedding?

Kho chỉ có 52 đoạn (v0 đến v6 dùng 37 đoạn đầu, KT01 đến KT09). BM25 chạy ngay trên máy chủ, không tốn token, không cần key và giải thích được vì sao một đoạn được chọn.
Điểm yếu là chỉ khớp theo mặt chữ: hỏi "machine learning" thì không tìm ra đoạn viết là "học máy".
Embedding (tìm theo nghĩa) xử lý được trường hợp này, là hướng mở rộng khi kho lớn hơn.

## Kết quả đo chất lượng tìm kiếm

```
python -m tools.danh_gia_rag
```

Đo ngày 27/12/2026:

| Chỉ số | Kết quả | Ý nghĩa |
|---|---|---|
| Hit@1 | 27/30 (90%) | Đoạn đúng đứng đầu |
| Hit@3 | 29/30 (97%) | Đoạn đúng nằm trong số đoạn gửi cho AI |
| Từ chối đúng | 7/8 (88%) | Câu ngoài kho thì không trả về đoạn nào |

Cần nói rõ khi báo cáo: 38 câu hỏi kiểm tra (`tests/rag_cau_hoi.json`) do AI soạn cùng lúc với kho tài liệu, nên kết quả có thể
đẹp hơn thực tế. Nhóm nên nhờ vài bạn khác tự viết thêm câu hỏi rồi đo lại. Phép đo này chỉ chấm bước tìm kiếm,
chưa chấm câu trả lời của Gemini.

## Thêm kiến thức mới

Tạo hoặc sửa file `.md` trong `02_Data/clean/kien_thuc/`, mỗi ý một mục `##`, phần đầu file giữ đủ metadata (`id`, `title`, `source_url`, `topic`, `year`, `updated_at`), rồi khởi động lại server.

**Việc của nhóm:** nội dung kho kiến thức do AI soạn nháp. Đầu mỗi file có link các trang để đối chiếu. Nhóm cần đọc lại, sửa rồi đổi dòng `trang_thai` trước khi nộp.
