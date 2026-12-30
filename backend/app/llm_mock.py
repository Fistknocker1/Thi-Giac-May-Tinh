"""CHẾ ĐỘ GIẢ LẬP (chỉ để chạy thử khi chưa có API key và để test tự động).

Thay cho AI thật, file này phân tích câu hỏi bằng quy tắc đơn giản (regex). Nó KHÔNG thông minh bằng AI thật:
chỉ hiểu các kiểu câu hỏi trong 15 câu mẫu. Khi có OPENAI_API_KEY, hệ thống tự dùng AI thật.
"""
from __future__ import annotations

import re

from . import rag
from .may_khac import hoi_may_khac
from .search import extract_gpu

OUT_OF_SCOPE_WORDS = ["cổ phiếu", "chứng khoán", "thời tiết", "bitcoin", "tỷ giá", "bóng đá", "xổ số", "nấu ăn"]
LAPTOP_WORDS = ["laptop", "máy", "hãng", "ram", "ssd", "cpu", "gpu", "card", "màn hình", "inch", "pin",
                "nặng", "nhẹ", "giá", "chromebook", "macbook", "ultrabook", "cấu hình", "thông số", "dòng"]
USE_CASE_WORDS = [
    ("lap_trinh", ["lập trình", "code", "coding", "máy ảo", "dev"]),
    ("gaming", ["gaming", "chơi game", "game"]),
    ("do_hoa", ["đồ họa", "thiết kế", "photoshop", "render", "dựng video"]),
    ("van_phong", ["văn phòng", "word", "excel", "học online"]),
]
KNOWLEDGE_PATTERNS = re.compile(r"là gì|khác (?:gì|nhau)|có đủ|có cần|bao nhiêu là đủ|có nên|nghĩa là")
NUM = r"(\d+(?:[.,]\d+)?)"


def _f(s: str) -> float:
    return float(s.replace(",", "."))


def _blank() -> dict:
    return {
        "intent": "search", "hang": [], "model_keywords": [], "gia_min": None, "gia_max": None,
        "ram_min": None, "ssd_min_gb": None, "inch_min": None, "inch_max": None, "can_nang_max": None,
        "gpu_roi": None, "cam_ung": None, "he_dieu_hanh": None, "cpu_keyword": None, "gpu_keyword": None, "use_case": None,
        "sort_by": None, "sort_dir": None, "limit": None, "unsupported": [], "clarify_question": None, "may_khac": None,
    }


def _strip_generic(s: str) -> str:
    s = re.sub(r"^(?:laptop|máy tính|máy)\s+", "", s.strip(), flags=re.I)
    return s.strip(" ?.,!")


def _find_model_in_db(words: list[str], con) -> str | None:
    """Tìm cụm từ dài nhất (>=2 từ) trong câu hỏi mà trùng một phần tên model trong CSDL."""
    for n in range(min(6, len(words)), 1, -1):
        for i in range(len(words) - n + 1):
            phrase = " ".join(words[i:i + n])
            esc = phrase.replace("%", "").replace("_", "")
            if con.execute("SELECT 1 FROM laptop WHERE LOWER(ten_model) LIKE ? LIMIT 1", (f"%{esc}%",)).fetchone():
                return phrase
    return None


def parse_intent(message: str, brands: list[str], con) -> dict:
    out = _blank()
    m = message.lower()

    if any(w in m for w in OUT_OF_SCOPE_WORDS):
        out["intent"] = "out_of_scope"
        return out
    if "tóm tắt" in m:
        out["intent"] = "recap"
        return out
    found_brands = [b for b in brands if re.search(rf"(?<!\w){re.escape(b.lower())}(?!\w)", m)]
    if KNOWLEDGE_PATTERNS.search(m) and not found_brands and "triệu" not in m and rag.search(message):
        out["intent"] = "knowledge"
        return out
    gpu, m_khong_gpu = extract_gpu(m)
    out["may_khac"] = hoi_may_khac(message)
    if not found_brands and not gpu and not out["may_khac"] and not any(w in m for w in LAPTOP_WORDS):
        out["intent"] = "out_of_scope"
        return out
    out["hang"] = found_brands

    # --- so sánh
    if "so sánh" in m:
        text = re.split(r"so sánh", message, flags=re.I, maxsplit=1)[1]
        text = re.split(r"\s+về\s+", text, maxsplit=1)[0]
        parts = [_strip_generic(p) for p in re.split(r"\s+(?:và|với|vs|hay)\s+", text)]
        out["intent"] = "compare"
        out["model_keywords"] = [p for p in parts if p][:3]
        out["hang"] = []
        if re.search(r"(?<!\w)pin(?!\w)", m):
            out["unsupported"] = ["pin"]
        return out

    # --- thống kê theo hãng
    if "hãng nào" in m and "nhiều" in m:
        out["intent"] = "stats"
        out["hang"] = []

    # --- giá
    rng = re.search(rf"từ\s*{NUM}\s*(?:triệu|tr)?\s*(?:đến|tới|-)\s*{NUM}\s*(?:triệu|tr)\b", m)
    if rng:
        out["gia_min"], out["gia_max"] = int(_f(rng[1]) * 1e6), int(_f(rng[2]) * 1e6)
    else:
        mx = re.search(rf"(?:dưới|tối đa|không quá|ngân sách|tầm|khoảng)\s*{NUM}\s*(?:triệu|tr)\b", m)
        mn = re.search(rf"(?:trên|từ|tối thiểu)\s*{NUM}\s*(?:triệu|tr)\b", m)
        if mx:
            out["gia_max"] = int(_f(mx[1]) * 1e6)
        if mn:
            out["gia_min"] = int(_f(mn[1]) * 1e6)

    # --- cấu hình
    ram = re.search(rf"ram\s*(?:từ\s*)?{NUM}\s*gb", m) or re.search(rf"{NUM}\s*gb\s*ram", m)
    if ram:
        out["ram_min"] = int(_f(ram[1]))
    ssd = re.search(rf"ssd\s*(?:từ\s*)?{NUM}\s*(gb|tb)", m)
    if ssd:
        out["ssd_min_gb"] = int(_f(ssd[1]) * (1000 if ssd[2] == "tb" else 1))
    inch = re.search(rf"{NUM}\s*inch", m)
    if inch:
        out["inch_min"] = out["inch_max"] = _f(inch[1])
    kg = re.search(rf"(?:dưới|không quá|tối đa)\s*{NUM}\s*kg", m)
    if kg:
        out["can_nang_max"] = _f(kg[1])
    if re.search(r"card\s*(?:đồ họa\s*)?rời", m):
        out["gpu_roi"] = True
    out["gpu_keyword"] = gpu
    cpu = re.search(r"(?<!\w)(?:core\s+)?(?:i[3579](?:[- ]\d{4,5}[a-z]*)?|ultra\s+x?[579]|ryzen\s+(?:ai\s+)?[3579])(?!\w)", m)
    if cpu:
        out["cpu_keyword"] = cpu[0]
    if re.search(r"(?<!\w)pin(?!\w)", m):
        out["unsupported"] = ["pin"]

    # --- nhu cầu & xếp hạng
    if "nhẹ nhất" in m:
        out["sort_by"], out["sort_dir"], out["limit"] = "can_nang", "asc", 3
    elif "rẻ nhất" in m:
        out["sort_by"], out["sort_dir"], out["limit"] = "gia", "asc", 3
    elif "đắt nhất" in m:
        out["sort_by"], out["sort_dir"], out["limit"] = "gia", "desc", 3
    elif "nhẹ" in m:
        out["use_case"] = "mong_nhe"
    m_uc = re.sub(r"card\s*(?:đồ họa|rời)", " ", m)  # 'card đồ họa' là thông số, không phải nhu cầu
    for uc, words in USE_CASE_WORDS:
        if any(w in m_uc for w in words):
            out["use_case"], out["limit"] = uc, 6
            break

    # --- tên model cụ thể
    if out["intent"] == "search":
        words = re.findall(r"[\w+\-\"']+", m_khong_gpu.replace(cpu[0], " ") if cpu else m_khong_gpu)
        phrase = _find_model_in_db(words, con)
        if phrase:
            out["model_keywords"] = [phrase]
            out["hang"] = []
        else:
            ask = re.search(r"(.+?)\s+giá\s+bao\s+nhiêu", message, flags=re.I)
            if ask and not gpu:
                out["model_keywords"] = [_strip_generic(ask[1])]
                out["hang"] = []
        if not out["model_keywords"] and out["hang"] and "dòng" in m:
            out["limit"] = 10
    return out
