"""Các phiên bản v0 -> v6 dùng để đo hiệu quả tối ưu. MỖI PHIÊN BẢN CHỈ ĐỔI MỘT YẾU TỐ so với bản liền trước.
v7 không phải bước giảm token: nó mở rộng khả năng tư vấn (prompt dài hơn), bật tất cả bằng một công tắc `mo_rong`.

Chọn phiên bản cho trang web bằng PHIEN_BAN trong backend/.env. Công cụ đo (tools/chay_danh_gia.py) chạy tất cả.
"""
from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class KyThuat:
    ma: str
    thay_doi: str                 # một câu: phiên bản này đổi gì
    ly_do: str                    # vì sao kỳ vọng nó có ích
    prompt: str = "v1"            # v1 = prompt dài, v2 = prompt rút gọn, v3 = v2 + các khả năng mới (thư mục prompts/)
    max_ra_may: int = 700         # giới hạn token câu trả lời về máy
    max_ra_kien_thuc: int = 500   # giới hạn token câu trả lời kiến thức
    doan: str | int = 800         # "muc" = cắt theo mục ##; số = cắt theo số token
    top_k: int = 8                # số đoạn kiến thức đưa vào prompt
    nguong: bool = False          # bỏ đoạn kém liên quan
    gon_du_lieu: bool = False     # chỉ gửi AI các máy và các trường cần dùng
    mo_rong: bool = False         # v7: xếp hạng theo nhu cầu, thông số thêm, máy tương tự, xã giao, dự phòng khi AI lỗi...
    lich_su: str = "day_du"       # day_du | cua_so (3 lượt gần nhất) | ghi_nho (mỗi lượt cũ thành 1 dòng do code viết)


_v0 = KyThuat("v0", "Bản gốc: prompt dài, đoạn 800 token, top-k 8, gửi đủ dữ liệu và toàn bộ lịch sử",
              "Mốc để so sánh")
_v1 = replace(_v0, ma="v1", prompt="v2", max_ra_may=350, max_ra_kien_thuc=250,
              thay_doi="Rút gọn prompt hệ thống và giới hạn độ dài câu trả lời",
              ly_do="Prompt hệ thống được gửi lại ở mọi câu hỏi nên cắt một lần là giảm ở tất cả các câu")
_v2 = replace(_v1, ma="v2", doan="muc", thay_doi="Chia đoạn tài liệu 800 token -> theo từng mục ##",
              ly_do="Mỗi mục trả lời trọn một ý, đoạn ngắn nên ít chữ thừa hơn")
_v3 = replace(_v2, ma="v3", top_k=3, nguong=True, thay_doi="Lấy ít đoạn hơn: top-k 8 -> 3, thêm ngưỡng liên quan",
              ly_do="Đáp án thường nằm trong vài đoạn đầu, các đoạn sau chủ yếu gây nhiễu")
_v4 = replace(_v3, ma="v4", gon_du_lieu=True, thay_doi="Rút gọn dữ liệu máy gửi cho AI (tối đa 5 máy khi liệt kê, bỏ trường thừa)",
              ly_do="Câu trả lời chỉ nêu tối đa 5 máy, giao diện vẫn hiện đủ bảng")
_v5 = replace(_v4, ma="v5", lich_su="cua_so", thay_doi="Lịch sử: gửi toàn bộ -> chỉ 3 lượt gần nhất",
              ly_do="Lịch sử dài dần theo cuộc trò chuyện, câu sau tốn hơn câu trước")
_v6 = replace(_v5, ma="v6", lich_su="ghi_nho", thay_doi="Lịch sử: 3 lượt gần nhất -> ghi nhớ mỗi lượt một dòng do code viết",
              ly_do="Giữ được điều kiện và số liệu của các lượt đầu mà không cần gọi thêm AI để tóm tắt")

_v7 = replace(_v6, ma="v7", prompt="v3", mo_rong=True, max_ra_may=450,
              thay_doi="Mở rộng khả năng tư vấn: xếp hạng theo nhu cầu, thông số thêm, máy tương tự, sửa điều khách nói sai, dự phòng khi AI lỗi",
              ly_do="Sửa các câu v6 trả lời sai và trả lời được nhiều kiểu câu hơn; đổi lại prompt dài hơn v6")

PHIEN_BAN = {k.ma: k for k in (_v0, _v1, _v2, _v3, _v4, _v5, _v6, _v7)}
MAC_DINH = "v7"
