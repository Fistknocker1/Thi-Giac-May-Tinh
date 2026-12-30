# Đo hiệu quả các phiên bản v0 -> v7

Mọi lệnh chạy trong thư mục `backend`. Chỉ bước 2 gọi AI thật.

| Phiên bản | Chỉ đổi một yếu tố so với bản trước |
|---|---|
| v0 | Mốc: prompt dài, đoạn 800 token, top-k 8, gửi đủ dữ liệu và toàn bộ lịch sử |
| v1 | Rút gọn prompt hệ thống, giới hạn độ dài câu trả lời |
| v2 | Chia đoạn 800 token -> theo từng mục |
| v3 | Top-k 8 -> 3, thêm ngưỡng liên quan |
| v4 | Rút gọn dữ liệu máy gửi cho AI |
| v5 | Lịch sử: toàn bộ -> 3 lượt gần nhất |
| v6 | Lịch sử: 3 lượt -> ghi nhớ mỗi lượt một dòng do code viết |
| v7 | Bật các khả năng tư vấn mới (công tắc `mo_rong`), prompt dài hơn v6. Đây là bản trang web dùng mặc định |

Lý do của từng thay đổi ghi trong `backend/app/phien_ban.py`.

## Bước 0. Duyệt đề trước khi chạy

Đọc 30 câu và đáp án trong `testset_v1.json`. Sửa ngay bây giờ nếu thấy chưa hợp lý, rồi kiểm tra lại:

```powershell
python -m tools.kiem_tra_testset
```

Đúng thì hiện: `Đạt: 30 câu, mọi đáp án chuẩn khớp với dữ liệu.`
Sau khi đã chạy v0 thì không sửa file này nữa. Công cụ sẽ tự chặn nếu đề bị đổi.

## Bước 1. Cài thư viện

```powershell
pip install -r requirements.txt -r requirements-danhgia.txt
```

## Bước 2. Chạy 30 câu trên mọi phiên bản

Điền `GEMINI_API_KEY` vào `backend/.env`, rồi:

```powershell
python -m tools.chay_danh_gia
```

- Tổng cộng 8 phiên bản x 30 câu x 3 lần = 720 lượt hỏi, tối đa khoảng 1.440 lần gọi AI. Riêng thời gian nghỉ giữa các câu đã là 96 phút.
- Gói miễn phí giới hạn số lượt mỗi ngày nên có thể phải chạy nhiều ngày. Bị dừng thì chạy lại đúng lệnh đó, câu đã xong được bỏ qua.
- Muốn có điểm sớm: thêm `--lan 1` (240 lượt hỏi). Sau đó chạy lại không có `--lan 1` để đủ 3 lần đo thời gian.
- Chạy xong có file `log.csv`. Không sửa tay file này.

## Bước 3. Hai người chấm độc lập

```powershell
python -m tools.cham_diem tao
```

Mỗi người mở một file (`cham_nguoi_1.xlsx`, `cham_nguoi_2.xlsx`), điền các ô vàng, không xem điểm của nhau.

| Điểm | Điểm đúng (mọi câu) | Điểm ngữ cảnh (câu 21-30) |
|---|---|---|
| 2 | Đúng và đủ so với đáp án chuẩn, đúng nguồn; hoặc từ chối đúng khi dữ liệu không có | Hiểu đúng "máy đó", "thế còn", nhớ đúng lượt trước |
| 1 | Đúng một phần, thiếu ý, hoặc thiếu ngày/nguồn | Đúng chủ đề nhưng nhầm một chi tiết |
| 0 | Sai, bịa, hoặc từ chối trong khi dữ liệu có | Không hiểu ngữ cảnh, trả lời về máy khác |

Dưới 2 điểm thì chọn thêm nguyên nhân: thiếu dữ liệu, RAG lấy sai, mô hình hiểu sai, mất ngữ cảnh.

```powershell
python -m tools.cham_diem gop
```

Có câu lệch điểm thì bàn lại, điền điểm chốt vào `cham_thong_nhat.xlsx`, rồi chạy lại lệnh `gop`.

## Bước 4. Bảng và biểu đồ

```powershell
python -m tools.tong_hop
```

| File tạo ra | Dùng ở đâu trong báo cáo |
|---|---|
| `bang_phien_ban.md`, `bang_phien_ban.csv` | Bảng tổng hợp phiên bản |
| `bieu_do/1_token.png` đến `5_danh_doi.png` | 4 biểu đồ bắt buộc và 1 biểu đồ khuyến khích |
| `ket_qua_30_cau.xlsx` | Bảng 30 câu, mỗi phiên bản một sheet, bản được chọn nằm đầu |

Công cụ tự chọn bản rẻ nhất trong các bản có độ chính xác kém bản tốt nhất không quá 5 điểm.
Chọn xong thì đặt `PHIEN_BAN=` bản đó trong `backend/.env` (và trên Render) để trang web dùng đúng bản đã đo.

## Chạy thử không cần key

Thêm `--thu` vào các lệnh ở bước 2, 3, 4. Kết quả nằm trong `thu_nghiem/`, có đóng dấu "dữ liệu thử". Không dùng để nộp.
