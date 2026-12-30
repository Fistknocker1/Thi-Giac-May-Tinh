"""Gợi ý 2-3 câu hỏi tiếp theo để khách bấm, giống một nhân viên tư vấn biết hỏi thêm. Do CODE soạn, không gọi AI.

Chỉ gợi ý câu mà hệ thống chắc chắn trả lời được: tên máy lấy từ kết quả vừa hiện, câu kiến thức lấy từ tiêu đề trong kho tài liệu.
"""
from __future__ import annotations

import re

from . import rag
from .search import NHU_CAU

MAC_DINH = ["Laptop đáng tiền nhất dưới 20 triệu", "Mình cần laptop để lập trình, giá từ 15 đến 20 triệu. Nên chọn máy nào?", "Laptop chơi game cần cấu hình thế nào?"]
_HOI_NHU_CAU = {"gaming": "Laptop chơi game cần cấu hình thế nào?", "lap_trinh": "Lập trình có cần card đồ họa rời không?",
                "do_hoa": "Làm đồ họa cần để ý gì ở màn hình?", "mong_nhe": "Thời lượng pin phụ thuộc vào đâu?",
                "van_phong": "SSD 256GB hay 512GB là đủ?", "ai_du_lieu": "Học máy, AI thì nên chọn card nào?",
                "ky_thuat_3d": "Học kiến trúc, chạy Revit cần cấu hình thế nào?"}
_CHU_NHU_CAU = {"gaming": "chơi game", "lap_trinh": "lập trình", "do_hoa": "làm đồ họa", "van_phong": "học tập, văn phòng"}


def ngan(ten: str) -> str:
    """'Lenovo Yoga 7i 2-in-1 Aura Edition (16", Gen 11)' -> bỏ phần trong ngoặc cho câu gợi ý gọn."""
    return re.sub(r"\s*\([^)]*\)", "", ten).strip()


def goi_y(kind: str, rows: list[dict], it=None, tai_lieu: list[dict] | None = None, co_them: set = frozenset()) -> list[str]:
    """co_them: mã các máy có thông số thêm (cổng, khe RAM...). Máy không có thì đừng gợi ý câu sẽ trả lời 'chưa có dữ liệu'."""
    ten = list(dict.fromkeys(r["ten_model"] for r in rows if r.get("ten_model")))
    co_kho = {c.muc for c in rag.load_chunks()}
    if kind == "compare" and len(ten) >= 2:
        a, b = ngan(ten[0]), ngan(ten[-1])
        da_hoi = it.use_case if it else None
        ra = [f"So sánh {a} với {b} để {_CHU_NHU_CAU[u]}" for u in ("lap_trinh", "do_hoa") if u != da_hoi][:1]
        ra.append(f"Có máy nào tương tự {a} mà rẻ hơn không?")
        ra += [f"{ngan(r['ten_model'])} có những cổng kết nối nào?" for r in rows if r.get("id") in co_them][:1]
    elif kind == "search" and it is not None and it.model_keywords:
        a = ngan(ten[0])
        ra = [f"Có máy nào tương tự {a} mà rẻ hơn không?", f"Có máy nào tương tự {a} mà mạnh hơn không?"]
        if rows[0].get("id") in co_them:
            hoi = {"khe_ram": "có nâng cấp RAM được không?", "cong": "có những cổng kết nối nào?", "bao_hanh": "bảo hành bao lâu?"}
            ra[1:] = [f"{a} {c}" for k, c in hoi.items() if k not in it.chi_tiet][:2]
    elif kind == "search" and ten:
        ra = [f"So sánh {ngan(ten[0])} với {ngan(ten[1])}"] if len(ten) > 1 else []
        ra.append("Cho mình xem mẫu khác")
        if it is not None and it.use_case in _HOI_NHU_CAU and _HOI_NHU_CAU[it.use_case] in co_kho:
            ra.append(_HOI_NHU_CAU[it.use_case])
        elif it is not None and it.gia_max is None:
            ra.append("Laptop đáng tiền nhất dưới 20 triệu")
        else:
            ra.append("Nên ưu tiên thông số nào khi ngân sách hạn chế?")
    elif kind == "stats":
        h = rows[0]["hang"] if rows else None
        ra = [f"Laptop {h} đáng tiền nhất dưới 20 triệu", f"Laptop {h} nhẹ nhất"] if h else list(MAC_DINH[:2])
    elif kind == "knowledge" and tai_lieu:
        dang_doc = {d["muc"] for d in tai_lieu}
        ra = [c.muc for c in rag.load_chunks() if c.tai_lieu == tai_lieu[0]["tai_lieu"] and c.muc not in dang_doc and c.muc.endswith("?")][:2]
        ra.append(MAC_DINH[0])
    elif kind in ("blocked", "invalid", "recap"):
        return []
    else:
        ra = list(MAC_DINH)
    return [x for x in dict.fromkeys(ra) if len(x) <= 160][:3]


def kiem_tra() -> list[str]:
    """Dùng trong test: câu kiến thức gợi ý phải có thật trong kho."""
    co = {c.muc for c in rag.load_chunks()}
    return [q for q in _HOI_NHU_CAU.values() if q not in co] + [u for u in _HOI_NHU_CAU if u not in NHU_CAU]
