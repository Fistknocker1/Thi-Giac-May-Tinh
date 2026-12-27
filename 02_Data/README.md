# Dữ liệu

| Thư mục, file | Nội dung |
|---|---|
| `raw/` | Dữ liệu gốc, không sửa: Excel của nhóm, bản ghi gốc 200 máy, nội dung các trang dùng để đối chiếu |
| `raw/nguon.csv` | Danh sách nguồn: link, ngày lấy, dùng cho tài liệu nào |
| `clean/kien_thuc/` | 9 tài liệu kiến thức, đầu file có metadata |
| `clean/laptop.csv`, `clean/metadata.csv` | 1.752 máy và danh mục tài liệu, kèm metadata |
| `clean/THONG_KE.md` | Bảng thống kê dữ liệu cho báo cáo |
| `bo_sung/` | Các đợt thêm máy, chỉ thêm, không sửa máy cũ |
| `laptop.db` | CSDL chatbot dùng, tạo bằng `python load_data.py` |

`raw/web/`, `raw/*.json` và `Final.xlsx` chỉ nằm trên máy, không đưa lên GitHub. Khi nộp bài nhớ nén kèm.
Sửa dữ liệu xong thì chạy `python -m tools.thong_ke_du_lieu` trong thư mục `backend` để cập nhật `clean/`.
