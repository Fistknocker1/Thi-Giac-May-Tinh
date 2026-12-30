# Dữ liệu

| Thư mục, file | Nội dung |
|---|---|
| `raw/` | Dữ liệu gốc, không sửa: Excel của nhóm, bản ghi gốc 200 máy, nội dung các trang dùng để đối chiếu |
| `raw/nguon.csv` | Danh sách nguồn: link, ngày lấy, dùng cho tài liệu nào |
| `clean/kien_thuc/` | 15 tài liệu kiến thức, đầu file có metadata. KT10 đến KT15 thêm ngày 30/12/2026, chỉ bản v7 dùng |
| `clean/laptop.csv`, `clean/metadata.csv` | 1.752 máy và danh mục tài liệu, kèm metadata |
| `clean/THONG_KE.md` | Bảng thống kê dữ liệu cho báo cáo |
| `bo_sung/` | Các đợt thêm máy, chỉ thêm, không sửa máy cũ |
| `clean/thong_so_them.csv` | Thông số thêm của 200 máy đời mới: pin, cổng, tần số quét, khe RAM, bảo hành... |
| `laptop.db` | CSDL chatbot dùng, tạo bằng `python load_data.py` |

`laptop.db` có 3 bảng: `hang`, `laptop` và `thong_so_them`. Bảng `thong_so_them` là bảng riêng, nối với `laptop` bằng `laptop_id`,
do `python them_thong_so.py` tạo. Script này không sửa hai bảng cũ và tự hủy nếu thấy dữ liệu cũ bị đổi.
1.552 máy của nhóm chưa có thông số thêm, chatbot sẽ trả lời "chưa có dữ liệu".

Trong `raw/nguon.csv`, dòng nào ghi "chỉ đọc trên web" là trang được đọc trực tiếp, không lưu bản chụp.
`raw/web/`, `raw/*.json` và `Final.xlsx` chỉ nằm trên máy, không đưa lên GitHub. Khi nộp bài nhớ nén kèm.
Sửa dữ liệu xong thì chạy `python -m tools.thong_ke_du_lieu` trong thư mục `backend` để cập nhật `clean/`.
