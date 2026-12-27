# 3. Mức tiêu tốn token và chi phí

Token là đơn vị mà AI dùng để đọc và viết chữ. Nhà cung cấp tính tiền theo số token gửi vào và số token AI viết ra.

## Đơn giá

`gemini-3.1-flash-lite`, gói trả phí, xem ngày 27/12/2026 tại https://ai.google.dev/gemini-api/docs/pricing

| Loại | USD cho 1 triệu token |
|---|---|
| Token vào | 0,25 |
| Token vào đã được Google cache | 0,025 |
| Token ra (gồm cả token suy nghĩ) | 1,50 |

Gói miễn phí không thu tiền nhưng giới hạn số lượt gọi. Mọi con số tiền dưới đây là chi phí **nếu** dùng gói trả phí.

## Công thức

```
chi phí (USD) = (token vào x 0,25 + token ra x 1,50) / 1.000.000
```

Ví dụ một câu mới tự gõ, đã tối ưu: (2.010 x 0,25 + 407 x 1,50) / 1.000.000 = 0,0011 USD, khoảng **29 đồng**
với tỷ giá giả định 26.000đ/USD.

## Bảng đo

```
python -m tools.do_token
```

Trung bình cho một câu hỏi, sau khi tối ưu, đo ngày 27/12/2026:

| Loại câu hỏi | Lượt gọi AI | Token vào | Token ra | Chi phí | 1.000 câu |
|---|---|---|---|---|---|
| Câu mới, tự gõ | 2 | 2.010 | 407 | 28,94đ | khoảng 28.900đ |
| Câu nối tiếp (có lịch sử) | 2 | 2.210 | 402 | 30,06đ | khoảng 30.100đ |
| Bấm nút chọn nhanh | 1 | 1.349 | 310 | 20,87đ | khoảng 20.900đ |
| Hỏi kiến thức (RAG) | 2 | 1.139 | 506 | 27,15đ | khoảng 27.200đ |
| Hỏi lại câu đã hỏi | 0 | 0 | 0 | 0đ | 0đ |

### Đây là số ƯỚC TÍNH, chưa gọi Gemini thật

- Token vào được đếm bằng bộ tách từ của Google trên đúng nội dung sẽ gửi đi. Muốn ra đúng bảng này, cài thêm
  `pip install "google-genai[local-tokenizer]"`. Chưa cài thì công cụ ước lượng 2,8 ký tự = 1 token, số sẽ lệch một chút.
- Token ra lấy từ câu trả lời dựng sẵn, câu của Gemini có thể dài hoặc ngắn hơn.
- Chưa tính token suy nghĩ và phần schema JSON gửi kèm, nên **chi phí thật sẽ cao hơn**.

Khi đã có key, đo số thật bằng lệnh dưới. Lệnh này gọi Gemini gần 60 lần, mất vài phút và tốn lượt gọi trong ngày:

```
python -m tools.do_token --that
```

## Theo dõi khi web đang chạy

| Ở đâu | Thấy gì |
|---|---|
| Dưới mỗi câu trả lời | Số lượt gọi AI, số token, chi phí ước tính của câu đó |
| `http://127.0.0.1:8000/usage` | Tổng cộng từ lúc server khởi động, tách theo từng bước |
| `backend/logs/usage.jsonl` | Mỗi lần gọi AI một dòng, mở bằng Excel hoặc Python để vẽ biểu đồ |

Khi chạy thật, số token lấy từ chính phản hồi của nhà cung cấp. Nhật ký không ghi nội dung câu hỏi và không được đưa lên GitHub.
Chế độ thử nghiệm không gọi AI nên các số này bằng 0.

Đổi sang mô hình khác thì thêm đơn giá vào `PRICES` trong `backend/app/usage.py`. Chưa có đơn giá thì hệ thống chỉ báo số token,
không đoán số tiền.
