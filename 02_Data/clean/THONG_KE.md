# Thống kê dữ liệu

**Phạm vi:** Chatbot trả lời câu hỏi về giá tham khảo, cấu hình, so sánh và cách chọn laptop bán ở Việt Nam, dành cho sinh viên và người mua phổ thông.

File này do `python -m tools.thong_ke_du_lieu` tạo, đừng sửa tay.

| Mục | Số liệu |
|---|---|
| Tài liệu kiến thức | 15 |
| Bản ghi laptop (mỗi máy một bản ghi) | 1.752 |
| Số chunk kiến thức (cắt theo mục ##) | 52, trung bình 90 token |
| Tổng token kiến thức | 4.662 |
| Tổng token bản ghi laptop | 88.701 |
| Cách đếm token | ƯỚC LƯỢNG 2,8 ký tự = 1 token |
| Câu kiểm thử có đáp án trong dữ liệu | 28/28 câu cần dữ liệu (2 câu còn lại cố ý hỏi điều không có để kiểm tra chatbot không bịa) |
| Máy có link nguồn riêng từng sản phẩm | 200/1.752 |

## 15 chủ đề con

| Chủ đề | Số tài liệu hoặc bản ghi | Số chunk |
|---|---|---|
| RAM (KT01) | 1 | 5 |
| CPU (KT02) | 1 | 5 |
| Card đồ họa (KT03) | 1 | 4 |
| Màn hình (KT04, KT14) | 2 | 8 |
| Ổ cứng (KT05) | 1 | 4 |
| Pin, cân nặng, tản nhiệt (KT06) | 1 | 4 |
| Hệ điều hành (KT07) | 1 | 3 |
| Cấu hình theo nhu cầu (KT08, KT13) | 2 | 6 |
| Kinh nghiệm mua (KT09) | 1 | 3 |
| Nâng cấp máy (KT10) | 1 | 3 |
| Cổng kết nối (KT11) | 1 | 3 |
| Bảo quản (KT12, KT15) | 2 | 4 |
| Laptop phổ thông | 681 | truy vấn SQL, không cắt chunk |
| Laptop có card rời | 557 | truy vấn SQL, không cắt chunk |
| Laptop mỏng nhẹ (từ 1,5 kg trở xuống) | 514 | truy vấn SQL, không cắt chunk |
