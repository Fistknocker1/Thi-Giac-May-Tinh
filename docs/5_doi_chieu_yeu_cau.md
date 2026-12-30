# 5. Đối chiếu với yêu cầu của thầy

Theo file "Hướng dẫn đồ án Chatbot RAG với dữ liệu tự thu thập". Cập nhật ngày 27/12/2026.

## Checklist nộp bài

| Yêu cầu | Trạng thái | Ở đâu |
|---|---|---|
| Thư mục `raw/` và `clean/` có metadata | Có | `02_Data/raw/`, `02_Data/clean/` |
| Bảng thống kê dữ liệu | Có | `02_Data/clean/THONG_KE.md` |
| Phạm vi một câu và 10-15 chủ đề con | Có, 12 chủ đề | `02_Data/clean/THONG_KE.md` |
| 30 câu kiểm thử, đáp án chuẩn, id nguồn, viết trước khi chạy | Có, **chờ nhóm duyệt** | `danh_gia/testset_v1.json` |
| Ít nhất 4 lần tối ưu, mỗi lần một yếu tố | Có 6 lần (v1 đến v6), **chưa đo**. v7 mở rộng khả năng, không tính là lần giảm token | `backend/app/phien_ban.py` |
| `log.csv` của mọi phiên bản | **Chưa có, cần key** | `python -m tools.chay_danh_gia` |
| Hai người chấm độc lập | **Chưa làm** | `python -m tools.cham_diem tao` |
| Bảng tổng hợp phiên bản và biểu đồ | **Chưa có, cần điểm chấm** | `python -m tools.tong_hop` |
| Bảng 30 câu của bản tốt nhất, có cột nguyên nhân | **Chưa có, cần điểm chấm** | Tự tạo cùng lệnh trên |
| Đoạn kết luận và báo cáo tối đa 10 trang | **Nhóm viết** | Khung: [6_khung_bao_cao.md](6_khung_bao_cao.md) |

## Quy định khi đo

| Quy định | Cách dự án đáp ứng |
|---|---|
| Cùng 30 câu, cùng thứ tự, cùng mô hình | Công cụ từ chối chạy nếu đề hoặc mô hình khác với `log.csv` đang có |
| temperature = 0 | Đặt sẵn khi đo; cột `temperature` trong log ghi lại nếu Gemini từ chối tham số này |
| Câu 1-20 mỗi câu một phiên, câu 21-30 chung một phiên | Có. Phiên 21-30 bị đứt thì chạy lại từ câu 21 |
| Token lấy từ API, có thời gian truy xuất và tổng thời gian | Có. Thời gian lấy trung bình 3 lần chạy |
| Trả lời kèm nguồn | Code tự ghi: `LT...` là máy trong CSDL, `KT...` là mục trong kho kiến thức |
| Không có dữ liệu thì nói không có | Có. Không tìm được gì thì không gọi AI viết câu trả lời |

## Khác với hướng dẫn, cần giải thích khi báo cáo

- **RAG có hai nguồn.** Câu hỏi về máy dùng SQL vì giá phải chính xác; câu hỏi kiến thức dùng BM25 trên tài liệu.
  Vì vậy thay đổi về chunk và top-k (v2, v3) chỉ tác động lên các câu kiến thức: 7, 9, 13, 14, 16, 18, 27.
- **Chưa dùng embedding**, vì kho chỉ có 52 đoạn. Lý do và nhược điểm ghi ở [2_rag.md](2_rag.md).
- **Cách cắt 800 token:** không tài liệu nào dài tới 800 token nên ở v0 mỗi tài liệu là một đoạn.
- **Tóm tắt lịch sử** do code viết từ dữ liệu, không gọi thêm AI như gợi ý của thầy. Nhờ vậy không tốn token để tóm tắt.
- **Phép cộng trừ** (chênh giá, còn dư, tổng tiền) do code tính, AI chỉ đọc lại.

## Dữ liệu còn yếu ở đâu

- 1.552 máy đợt 15/11/2026 chỉ có link chung `cellphones.com.vn`, chưa có link từng sản phẩm. 200 máy đợt 27/12/2026 có đủ link.
- `raw/Final.xlsx` là file đã qua một lần làm sạch. Nếu nhóm còn file thu thập ban đầu thì nên bỏ thêm vào `raw/`.
- 15 tài liệu kiến thức do AI soạn nháp, kèm link các trang để đối chiếu. Nhóm cần đọc, sửa, rồi đổi dòng `trang_thai` ở đầu file.
