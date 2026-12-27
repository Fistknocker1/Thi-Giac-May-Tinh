# Thống kê dữ liệu

**Phạm vi:** Chatbot trả lời câu hỏi về giá tham khảo, cấu hình, so sánh và cách chọn laptop bán ở Việt Nam, dành cho sinh viên và người mua phổ thông.

File này do `python -m tools.thong_ke_du_lieu` tạo, đừng sửa tay.

| Mục | Số liệu |
|---|---|
| Tài liệu kiến thức | 9 |
| Bản ghi laptop (mỗi máy một bản ghi) | 1.752 |
| Số chunk kiến thức (cắt theo mục ##) | 37, trung bình 70 token |
| Tổng token kiến thức | 2.574 |
| Tổng token bản ghi laptop | 149.715 |
| Cách đếm token | bộ tách từ của Google cho gemini-3.1-flash-lite |
| Câu kiểm thử có đáp án trong dữ liệu | 28/28 câu cần dữ liệu (2 câu còn lại cố ý hỏi điều không có để kiểm tra chatbot không bịa) |
| Máy có link nguồn riêng từng sản phẩm | 200/1.752 |

## 12 chủ đề con

| Chủ đề | Số tài liệu hoặc bản ghi | Số chunk |
|---|---|---|
| RAM (KT01) | 1 | 5 |
| CPU (KT02) | 1 | 5 |
| Card đồ họa (KT03) | 1 | 4 |
| Màn hình (KT04) | 1 | 5 |
| Ổ cứng (KT05) | 1 | 4 |
| Pin, cân nặng, tản nhiệt (KT06) | 1 | 4 |
| Hệ điều hành (KT07) | 1 | 3 |
| Cấu hình theo nhu cầu (KT08) | 1 | 4 |
| Kinh nghiệm mua (KT09) | 1 | 3 |
| Laptop phổ thông | 681 | truy vấn SQL, không cắt chunk |
| Laptop có card rời | 557 | truy vấn SQL, không cắt chunk |
| Laptop mỏng nhẹ (từ 1,5 kg trở xuống) | 514 | truy vấn SQL, không cắt chunk |
