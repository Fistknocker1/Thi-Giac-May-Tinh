# 6. Khung báo cáo (tối đa 10 trang)

Chỗ nào ghi `[...]` là nhóm điền sau khi có số đo thật. Đừng điền số ước lượng vào phần kết quả.

1. **Giới thiệu (0,5 trang).** Phạm vi một câu, người dùng là ai. Lấy ở `02_Data/clean/THONG_KE.md`.
2. **Dữ liệu (1,5 trang).** Nguồn (`02_Data/raw/nguon.csv`), các bước làm sạch, metadata, bảng thống kê, hạn chế.
3. **Hệ thống (1 trang).** Sơ đồ luồng, vì sao dùng SQL cho máy và BM25 cho kiến thức. Lấy ở `docs/2_rag.md`.
4. **Các phiên bản (2 trang).** Mỗi phiên bản một đoạn: vấn đề, đổi gì, vì sao kỳ vọng tốt hơn, kết quả `[...]`. Bản nào kém đi vẫn giữ và nêu nguyên nhân.
5. **Kết quả (3 trang).** Bảng tổng hợp, 4 biểu đồ. Dưới mỗi biểu đồ viết 1-2 câu: thấy gì, vì sao.
6. **30 câu hỏi (1,5 trang).** Độ chính xác theo mức dễ / trung bình / khó `[...]`, tỷ lệ hai người chấm giống nhau `[...]`, phân tích các câu sai theo bốn nguyên nhân.
   Bảng 30 câu đầy đủ để ở file kèm theo.
7. **Kết luận (0,5 trang).** Mẫu:
   > Nhóm chọn [phiên bản] vì độ chính xác đạt [..]%, kém bản cao nhất [..] điểm, trong khi token giảm [..]% và thời gian giảm [..]% so với v0.
   > Đánh đổi: [..]. Nếu có thêm thời gian, nhóm sẽ [..], vì phần lớn câu sai là do [nguyên nhân].

## Nộp 5 thứ

1. Bộ dữ liệu: thư mục `02_Data` (gồm cả `raw/`, thư mục này không có đủ trên GitHub nên phải nén từ máy).
2. Mã nguồn: `backend`, `frontend`. **Xóa `backend/.env` khỏi bản nén** vì có API key.
3. File log: `danh_gia/log.csv` và `danh_gia/log_cham.csv`.
4. Bảng tổng hợp: `danh_gia/bang_phien_ban.csv` và thư mục `danh_gia/bieu_do`.
5. Báo cáo.
