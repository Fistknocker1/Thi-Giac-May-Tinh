"""Đọc câu hỏi bằng QUY TẮC, không dùng AI. Có hai việc:

  1. doc_nhanh(): câu đơn giản mà MỌI chữ đều hiểu được ("laptop Dell dưới 20 triệu RAM 16GB") -> khỏi gọi AI cho bước phân tích.
     Còn sót dù chỉ một chữ lạ thì trả None và để AI đọc.
  2. phan_tich(): dự phòng khi AI lỗi hoặc chưa có key. Kém AI thật nhưng hơn là báo lỗi cho khách.
"""
from __future__ import annotations

import difflib
import re
import unicodedata

from . import llm_mock, rag
from .guard import _fold
from .llm_mock import _f, _find_model_in_db
from .may_khac import hoi_may_khac, trong_danh_sach
from .search import FROM_JOIN, _model_clause, _tu_vung, extract_gpu

SO = r"(\d+(?:[.,]\d+)?)"
TIEN = r"\s*(?:triệu|trieu|tr|củ|m)(?!\w)"
NHU_CAU_CHU = [
    ("ky_thuat_3d", r"kiến trúc|xây dựng|cơ khí|auto\s?cad|revit|solidworks|sketchup|blender|3ds?\s?max|dựng 3d|làm 3d|đồ họa 3d|vẽ 3d|lumion"),
    ("ai_du_lieu", r"học máy|machine learning|deep learning|trí tuệ nhân tạo|học ai|làm ai|train(?:ing)? model|khoa học dữ liệu|data science|phân tích dữ liệu|data analyst"),
    ("lap_trinh", r"lập trình|coding|code|máy ảo|dev|cntt|công nghệ thông tin|sinh viên it|(?:dân|ngành|học) it"),
    ("gaming", r"chơi game|gaming|game|liên minh|lol|valorant|csgo|pubg|gta|genshin|esport"),
    ("do_hoa", r"đồ họa|đồ hoạ|thiết kế|photoshop|illustrator|premiere|dựng video|edit video|chỉnh ảnh|làm phim|render"),
    ("mong_nhe", r"mỏng nhẹ|mỏng, nhẹ|nhẹ mỏng|dễ mang|hay di chuyển|mang đi nhiều|đi công tác"),
    ("van_phong", r"văn phòng|word|excel|học online|học tập|đi học|kế toán|lướt web|xem phim|học sinh|giáo viên"),
]
_KHONG_DAU = {
    "duoi": "dưới", "tren": "trên", "trieu": "triệu", "re nhat": "rẻ nhất", "nhe nhat": "nhẹ nhất", "re hon": "rẻ hơn", "nhe hon": "nhẹ hơn",
    "choi game": "chơi game", "lap trinh": "lập trình", "van phong": "văn phòng", "do hoa": "đồ họa", "thiet ke": "thiết kế", "so sanh": "so sánh",
    "bao nhieu": "bao nhiêu", "man hinh": "màn hình", "card roi": "card rời", "may nao": "máy nào", "may": "máy", "gia": "giá", "tu": "từ", "den": "đến",
    "khoang": "khoảng", "tam": "tầm", "ngan sach": "ngân sách", "tuong tu": "tương tự", "giong": "giống", "mong nhe": "mỏng nhẹ", "hoc tap": "học tập",
    "la gi": "là gì", "khac gi": "khác gì", "co": "có", "khong": "không", "nang": "nặng", "nhe": "nhẹ", "hang": "hãng", "dong": "dòng", "voi": "với",
    "va": "và", "cong": "cổng", "bao hanh": "bảo hành", "nang cap": "nâng cấp", "tong tien": "tổng tiền", "thi sao": "thì sao", "con": "còn", "re": "rẻ"}


def _co_dau(s: str) -> bool:
    return "đ" in s.lower() or any(unicodedata.combining(c) for c in unicodedata.normalize("NFD", s))


def them_dau(s: str) -> str:
    """'lap dell duoi 20tr' -> 'lap dell dưới 20tr'. Chỉ làm khi cả câu không có dấu nào."""
    s = unicodedata.normalize("NFC", s)
    if _co_dau(s):
        return s
    for k in sorted(_KHONG_DAU, key=len, reverse=True):
        s = re.sub(rf"(?<!\w){k}(?!\w)", _KHONG_DAU[k], s, flags=re.I)
    return s


# ------------------------------------------------------------------ 1. ĐỌC NHANH
_DEM_NHANH = set("""laptop lap máy tính notebook mình tôi tớ em anh chị cần muốn mua tìm kiếm cho với có nào những các mẫu gợi ý tư vấn giúp nên chọn
    thì là ạ à nhé nha nhá shop bạn ơi hãy và dòng chiếc con cái một để dùng giá trong tầm khoảng loại xin xem hỏi hộ đi hiện tại đang ngân sách cấu hình
    sinh viên làm việc phù hợp hợp gì ở mức""".split())


def _an(rx: str, s: str):
    """Tìm rồi xóa đoạn vừa hiểu khỏi câu. Trả về (kết quả khớp, câu còn lại)."""
    m = re.search(rx, s, re.I)
    return m, (s[:m.start()] + " | " + s[m.end():]) if m else s


def doc_nhanh(message: str, brands: list[str]) -> dict | None:
    s = them_dau(message).lower()
    if re.search(r"là gì|nghĩa là", s):
        return None
    ra: dict = {"intent": "search"}
    m, s = _an(rf"(?<!\w)từ\s*{SO}(?:{TIEN})?\s*(?:đến|tới|-)\s*{SO}{TIEN}", s)
    if m:
        ra["gia_min"], ra["gia_max"] = int(_f(m[1]) * 1e6), int(_f(m[2]) * 1e6)
    else:
        m, s = _an(rf"(?<!\w)(?:dưới|tối đa|không quá|ngân sách|tầm|khoảng|tầm giá)\s*{SO}{TIEN}", s)
        if m:
            ra["gia_max"] = int(_f(m[1]) * 1e6)
        m, s = _an(rf"(?<!\w)(?:trên|từ|tối thiểu)\s*{SO}{TIEN}(?:\s*trở lên)?", s)
        if m:
            ra["gia_min"] = int(_f(m[1]) * 1e6)
        if len(ra) == 1:                          # "laptop văn phòng 15 triệu"
            m, s = _an(rf"(?<!\w){SO}{TIEN}", s)
            if m:
                ra["gia_max"] = int(_f(m[1]) * 1e6)
    m, s = _an(rf"(?<!\w)(?:ram\s*(?:từ\s*)?{SO}\s*(?:gb|g)?|{SO}\s*(?:gb|g)\s*ram)(?!\w)(?:\s*trở lên)?", s)
    if m:
        ra["ram_min"] = int(_f(m[1] or m[2]))
    m, s = _an(rf"(?<!\w)ssd\s*(?:từ\s*)?{SO}\s*(gb|g|tb|t)?(?!\w)(?:\s*trở lên)?", s)
    if m:
        ra["ssd_min_gb"] = int(_f(m[1]) * (1000 if (m[2] or "").startswith("t") else 1))
    m, s = _an(rf"(?<!\w)(?:màn hình\s*)?{SO}\s*inch(?!\w)", s)
    if m:
        ra["inch_min"] = ra["inch_max"] = _f(m[1])
    gpu, s = extract_gpu(s)
    if gpu:
        ra["gpu_keyword"] = gpu
    m, s = _an(r"(?<!\w)card\s*(?:đồ họa\s*)?rời(?!\w)", s)
    if m:
        ra["gpu_roi"] = True
    for uc, rx in NHU_CAU_CHU:
        m, s = _an(rf"(?<!\w)(?:{rx})(?!\w)", s)
        if m:
            if "use_case" in ra:
                return None                       # hai nhu cầu cùng lúc: để AI cân nhắc
            ra["use_case"] = uc
    for rx, cot in ((r"(?:giá\s*)?rẻ nhất", "gia"), (r"nhẹ nhất", "can_nang")):
        m, s = _an(rf"(?<!\w){rx}(?!\w)", s)
        if m:
            ra.update(sort_by=cot, sort_dir="asc", limit=3)
    ra["hang"] = []
    for b in brands:
        m, s = _an(rf"(?<!\w){re.escape(b.lower())}(?!\w)", s)
        if m:
            ra["hang"].append(b)
    con_lai = re.findall(r"\w+", s)
    if any(t not in _DEM_NHANH for t in con_lai):
        return None
    return ra if ra["hang"] or len(ra) > 2 else None


# ------------------------------------------------------------------ 2. DỰ PHÒNG KHI AI LỖI
_CHI_MAY = re.compile(r"(?<!\w)(?:máy|con|mẫu|em|chiếc|cái|laptop) (?:đó|này|ấy|kia|đấy|trên)(?!\w)|(?<!\w)(?:của )?nó(?!\w)", re.I)
_THU_TU = re.compile(r"(?<!\w)(?:máy|con|mẫu|chiếc|cái) (?:thứ |số )?(đầu tiên|đầu|nhất|1|hai|2|ba|3|tư|bốn|4|năm|5|sáu|6|cuối cùng|cuối)(?!\w)(?!\s*(?:triệu|tr|máy|mẫu))", re.I)
_SO_THU_TU = {"đầu tiên": 0, "đầu": 0, "nhất": 0, "1": 0, "hai": 1, "2": 1, "ba": 2, "3": 2, "tư": 3, "bốn": 3, "4": 3, "năm": 4, "5": 4,
              "sáu": 5, "6": 5, "cuối": -1, "cuối cùng": -1}
_HAI_MAY = re.compile(r"(?:hai|2|ba|3) (?:máy|con|mẫu|cái|em) (?:này|đó|đầu|trên|kia|ấy)|(?:máy|con|cái|em) nào (?:nhẹ|rẻ|mạnh|nặng|đắt|tốt|ngon|đáng mua|bền|hợp)", re.I)
_CON = r"(?:hdmi|lan|thunderbolt|usb-?c|type-?c|usb-?a)"


_HOI_KT = re.compile(r"là gì|nghĩa là|khác (?:gì|nhau)|có (?:nên|cần|đủ)|đủ (?:dùng )?không|thế nào|ra sao|vì sao|tại sao|làm sao|bao nhiêu là|cách |thì sao|(?:nên|cần) .*(?:gì|nào|mấy)", re.I)
_NHO_TIM = re.compile(r"(?<!\w)(?:gợi ý|tìm|tư vấn|giới thiệu|đề xuất|kiếm|cho xem)(?!\w)", re.I)
_MAY_THU = re.compile(r"(?<!\w)(?:máy|con|mẫu|chiếc|cái) (?:thứ|số) (nhất|1|hai|2|ba|3|tư|bốn|4|năm|5|sáu|6)(?!\w)(?!\s*(?:mình|em|tôi|tớ|anh|chị|bạn)?\s*hỏi)", re.I)


def may_thu_may(message: str, tt: dict) -> tuple[str, str] | None:
    """'máy thứ hai nặng bao nhiêu' -> ('máy thứ hai', tên máy thứ hai trong danh sách gần nhất)."""
    m, ds = _MAY_THU.search(unicodedata.normalize("NFC", message)), tt.get("danh_sach") or []
    i = _SO_THU_TU[m[1].lower()] if m else 99
    return (m[0].lower(), ds[i]) if i < len(ds) else None


def _tach_hai_y(cau: str) -> tuple[str, str] | None:
    """'RAM 8GB có đủ không, tiện gợi ý máy 16GB dưới 15 triệu' -> (phần hỏi kiến thức, phần nhờ tìm máy)."""
    phan = [p.strip() for p in re.split(r"[,;.?!]\s+|(?<!\w)(?:nhân tiện|tiện thể|tiện|rồi|đồng thời)(?!\w)", cau) if p.strip()]
    hoi = [p for p in phan if _HOI_KT.search(p) and not _NHO_TIM.search(p) and rag.search(p)]
    tim = [p for p in phan if p not in hoi]
    return (hoi[0], ", ".join(tim)) if len(hoi) == 1 and _NHO_TIM.search(" ".join(tim)) else None


def _ten_vua_xem(tt: dict) -> list[str]:
    return list(dict.fromkeys(tt.get("vua_xem") or tt.get("da_xem", [])[-1:]))


def phan_tich(message: str, brands: list[str], con, tt: dict | None = None) -> dict:
    """Trả về JSON cùng dạng với AI. `tt` là trạng thái cuộc trò chuyện (may_khac.py) để hiểu 'máy đó', 'rẻ hơn nữa'."""
    tt = tt or {"da_xem": [], "bo_loc": None}
    cau = them_dau(message)
    if hai_y := _tach_hai_y(cau):
        out = phan_tich(hai_y[1], brands, con, tt)
        if out["intent"] == "search":
            return {**out, "cau_hoi_kien_thuc": hai_y[0]}
    out = llm_mock.parse_intent(cau, brands, con)
    if out["intent"] in ("search", "out_of_scope") and not (out["model_keywords"] and _co_that(con, out["model_keywords"][0])) and (dung := _ten_go_sai(cau, con)):
        out["intent"], out["model_keywords"] = "search", [dung]
    m = cau.lower()
    out["model_keywords"] = [g[0] if (g := re.search(re.escape(k), cau, re.I)) else k for k in out["model_keywords"]]
    vua_xem = _ten_vua_xem(tt)
    co_ten = bool(out["model_keywords"]) and _co_that(con, out["model_keywords"][0])
    if out["intent"] == "recap":
        return out

    # --- nhu cầu, giá viết gọn, các tiêu chí mới
    m_uc = re.sub(r"card\s*(?:đồ họa|đồ hoạ|rời)", " ", m)
    for ten in out["model_keywords"]:                 # chữ "Gaming" trong tên "Acer Gaming Aspire 7" không phải nhu cầu
        m_uc = m_uc.replace(ten.lower(), " ")
    if co_ten and not re.search(r"gaming|game", m_uc) and out["use_case"] == "gaming":
        out["use_case"] = None
    hai_ten = _cac_ten(cau, con)
    if len(hai_ten) >= 2 and out["intent"] in ("search", "compare"):
        return {**llm_mock._blank(), "intent": "compare", "model_keywords": hai_ten[:3],
                "use_case": next((u for u, rx in NHU_CAU_CHU if re.search(rf"(?<!\w)(?:{rx})(?!\w)", re.sub("|".join(re.escape(t.lower()) for t in hai_ten), " ", m))), None)}
    uc = next((u for u, rx in NHU_CAU_CHU if re.search(rf"(?<!\w)(?:{rx})(?!\w)", m_uc)), None)
    if uc and out["intent"] != "knowledge":
        out["use_case"] = uc
        if out["intent"] == "out_of_scope":
            out["intent"] = "search"
    n_may = re.search(r"(?<![\d.,])(\d{1,3})\s*(?:máy|cái|chiếc|bộ|con)(?!\w)", m)
    tien = re.search(rf"(?<!\w){SO}{TIEN}", m)
    if n_may and tien and re.search(r"tổng|mua", m) and int(n_may[1]) > 1:
        out["so_luong_mua"] = int(n_may[1])
        if "tổng" in m or "ngân sách" in m:
            out["tong_ngan_sach"], out["gia_max"] = int(_f(tien[1]) * 1e6), None
    elif tien and out["gia_max"] is None and out["gia_min"] is None and out["intent"] != "knowledge":
        out["gia_max"] = int(_f(tien[1]) * 1e6)
        if out["intent"] == "out_of_scope":
            out["intent"] = "search"
    loai = [b for b in brands if re.search(rf"(?:không|đừng|trừ|ngoài|ghét|chê|bỏ)(?:\s+(?:lấy|thích|muốn|mua|chọn|phải|ra|hãng|máy|của|dùng|hp|dell|asus|acer|msi|lenovo|với|và|hay|,))*\s+{re.escape(b.lower())}(?!\w)", m)]
    if loai:
        out["hang_loai_tru"], out["hang"] = loai, [b for b in out["hang"] if b not in loai]
    if out["ram_min"] is None and not co_ten and (ram := re.search(
            r"(?<!\w)(?:máy|laptop|lap|bản|loại)\s*(8|12|16|24|32|64)\s*(?:gb|g)(?!\w)", m)):        # "máy 16GB" là nói RAM
        out["ram_min"] = int(ram[1])
    hz = re.search(r"(\d{2,3})\s*hz", m)
    out["tan_so_quet_min"] = int(hz[1]) if hz else None
    out["tam_nen"] = "OLED" if "oled" in m else "IPS" if re.search(r"(?<!\w)ips(?!\w)", m) else None
    out["man_net"] = "4K" if re.search(r"(?<!\w)4k(?!\w)", m) else "2K" if re.search(r"(?<!\w)(?:2k|2[.,]8k|3k|qhd|wqhd)(?!\w)", m) else None
    out["nang_cap_ram"] = True if re.search(r"nâng cấp (?:được )?ram|ram nâng cấp|(?:gắn|lắp) thêm ram", m) else None
    out["den_ban_phim"] = True if re.search(r"(?:đèn|led)[\w ]{0,5}(?:bàn )?phím|phím (?:có )?(?:đèn|led)", m) else None
    ten_cong = {"hdmi": "HDMI", "lan": "LAN", "thunderbolt": "Thunderbolt", "usb-c": "USB-C", "usbc": "USB-C", "type-c": "USB-C", "typec": "USB-C", "usb-a": "USB-A", "usba": "USB-A"}
    out["cong"] = list(dict.fromkeys(ten_cong[x] for x in re.findall(rf"(?<!\w){_CON}(?!\w)", m)))
    if re.search(r"đáng (?:tiền|mua|giá)|p/p|ngon bổ rẻ|ngon nhất|hiệu năng trên giá", m):
        out["sort_by"] = "dang_tien"
    if re.search(r"pin (?:trâu|lâu|tốt|khỏe|khoẻ|lớn|to|nhiều)", m):
        out["sort_by"], out["sort_dir"] = "pin", "desc"

    if trong_danh_sach(cau, tt):                      # pipeline sẽ tự giới hạn vào danh sách đó
        return {**out, "intent": "search", "model_keywords": [], "limit": None}

    # --- tương tự, thống kê
    tuong_tu = re.search(r"tương tự|giống (?:như )?|thay thế", m)
    if tuong_tu and not re.search(r"giống nhau", m):
        ten = _ten_trong_cau(re.split(r"tương tự|giống (?:như )?|thay thế(?: cho)?", cau, maxsplit=1, flags=re.I)[1], con) or (vua_xem[0] if vua_xem else None)
        if ten:
            return {**llm_mock._blank(), "model_keywords": [ten], "gia_max": out["gia_max"], "use_case": out["use_case"],
                    "tuong_tu": "re_hon" if re.search(r"rẻ|mềm", m) else "manh_hon" if re.search(r"mạnh|xịn|cao cấp", m) else "ngang_gia"}
    if re.search(r"(?:giá )?trung bình|bao nhiêu (?:máy|mẫu|chiếc|con|cấu hình|hãng)|mấy (?:máy|mẫu|hãng)|thống kê", m) and not co_ten:
        out.update(intent="stats", model_keywords=[], sort_by=None)
        return out

    # --- câu nối tiếp
    if out["intent"] == "compare":
        phan = [_ten_trong_cau(p, con) or p for p in out["model_keywords"]]
        out["model_keywords"] = phan
        if vua_xem and (len(phan) < 2 or all(not _co_that(con, p) for p in phan)):
            out["model_keywords"] = (phan + vua_xem if phan and _co_that(con, phan[0]) else _hai_may(tt))[:2]
        return out
    if not co_ten:
        if _HAI_MAY.search(m) and len(_hai_may(tt)) == 2 and not out["hang"] and out["gia_max"] is None:
            return {**out, "intent": "compare", "model_keywords": _hai_may(tt), "sort_by": None, "limit": None}
        thu, ds = _THU_TU.search(m), vua_xem
        chi = _CHI_MAY.search(m)
        if vua_xem and (thu or chi) and not hoi_may_khac(message):
            i = _SO_THU_TU[thu[1].lower()] if thu else 0
            if thu and tt.get("danh_sach"):
                ds = tt["danh_sach"]
            if -len(ds) <= i < len(ds):
                return {**llm_mock._blank(), "model_keywords": [ds[i]], "gia_max": out["gia_max"], "cpu_keyword": out["cpu_keyword"]}
        if tt.get("bo_loc") and (re.search(r"(?<!\w)(?:rẻ|mềm|thấp) hơn|(?<!\w)(?:còn|thế|vậy|nếu|đổi|giảm|tăng|thêm|bỏ|lấy|chỉ)(?!\w)", m) or len(m.split()) <= 4):
            _noi_bo_loc(out, tt["bo_loc"], m)
    elif out["intent"] == "search":
        out["hang"] = []

    # --- câu kiến thức mà bộ quy tắc cũ bỏ sót
    if out["intent"] in ("search", "out_of_scope") and not co_ten and not out["hang"] and out["gia_max"] is None and not _co_dieu_kien_so(out) \
            and _HOI_KT.search(m) \
            and rag.search(message):
        return {**llm_mock._blank(), "intent": "knowledge"}
    return out


def _co_dieu_kien_so(o: dict) -> bool:
    return any(o.get(k) for k in ("gpu_keyword", "ram_min", "inch_min", "can_nang_max")) and not o.get("use_case")


def _co_that(con, ten: str) -> bool:
    c, p = _model_clause([ten], "phrase")
    return con.execute(f"SELECT 1 {FROM_JOIN} WHERE {c} LIMIT 1", p).fetchone() is not None


def _ten_trong_cau(cau: str, con) -> str | None:
    """Tên máy dài nhất trong câu có thật trong CSDL."""
    tu = re.findall(r"[\w+\-.\"']+", cau.lower())
    ten = _find_model_in_db([t.strip(".") for t in tu], con)
    if not ten or not re.search(r"[a-z]", _fold(ten)):
        return None
    goc = re.search(re.escape(ten), cau, re.I)        # giữ chữ hoa như khách gõ: "MacBook Neo 13", không phải "macbook neo 13"
    return goc[0] if goc else ten


def _cac_ten(cau: str, con) -> list[str]:
    """Mọi tên máy có thật trong câu, tách ở 'và', 'với', 'hay', dấu phẩy: 'một MacBook Neo 13 và một Aspire 7'."""
    ra = []
    for phan in re.split(r"(?<!\w)(?:và|với|hay|hoặc|vs)(?!\w)|[,;:]", cau, flags=re.I):
        ten = _ten_trong_cau(phan, con)
        if ten and len(ten.split()) >= 2 and ten not in ra:
            ra.append(ten)
    return ra


def _ten_go_sai(cau: str, con) -> str | None:
    """'Thinkpat X1 cacbon' -> 'thinkpad x1 carbon'. Chỉ nhận khi câu sửa xong có tên máy thật chứa đúng từ vừa sửa."""
    tu, sua, moi = _tu_vung(con), [], cau
    for t in set(re.findall(r"(?<![\w])[a-z]{6,}(?![\w])", cau.lower())):
        if t not in tu and (gan := difflib.get_close_matches(t, tu, n=1, cutoff=0.83)):
            sua.append(gan[0])
            moi = re.sub(rf"(?<!\w){t}(?!\w)", gan[0], moi, flags=re.I)
    ten = _ten_trong_cau(moi, con) if sua else None
    return ten if ten and any(s in ten.lower() for s in sua) else None


def _hai_may(tt: dict) -> list[str]:
    vua = _ten_vua_xem(tt)
    if len(vua) >= 2:
        return vua[:2]
    if len(tt.get("danh_sach") or []) >= 2:
        return tt["danh_sach"][:2]
    truoc = [t for t in tt.get("da_xem", []) if t not in vua]
    return (truoc[-1:] + vua)[:2]


def _noi_bo_loc(out: dict, cu: dict, m: str) -> None:
    """Giữ điều kiện của lượt trước, chỉ thay phần khách vừa nói."""
    if out["intent"] not in ("search", "out_of_scope"):
        return
    if out["intent"] == "out_of_scope" and not re.search(r"hơn|giảm|tăng|bỏ|thêm|đổi|thì sao", m):
        return
    out["intent"] = "search"
    doi_hang = bool(out["hang"])
    for k, v in cu.items():
        if k == "limit" or v in (None, []) or (k == "hang" and doi_hang):
            continue
        if out.get(k) in (None, [], False):
            out[k] = list(v) if isinstance(v, list) else v
    if re.search(r"(?<!\w)(?:rẻ|mềm|thấp) hơn", m) and cu.get("gia_max") and out["gia_max"] == cu["gia_max"]:
        out["gia_max"] = int(cu["gia_max"] * .8)
        if out.get("gia_min") and out["gia_min"] >= out["gia_max"]:
            out["gia_min"] = None
