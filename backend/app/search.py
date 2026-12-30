"""Lớp TRUY VẤN: biến 'ý định' (do AI phân tích) thành SQL có tham số rồi chạy trên CSDL.

Nguyên tắc an toàn:
  * AI KHÔNG BAO GIỜ viết SQL. AI chỉ trả về JSON; mọi giá trị đều bị kiểm tra lại ở đây.
  * Tên cột/ chiều sắp xếp chỉ lấy từ danh sách trắng (whitelist) trong code.
  * Mọi giá trị người dùng đi vào SQL qua dấu '?' (tham số), không nối chuỗi.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field, replace

from . import cham_diem, chi_tiet

INTENTS = {"search", "compare", "stats", "knowledge", "out_of_scope", "clarify", "recap"}   # knowledge: xem rag.py; recap: tóm tắt cuộc trò chuyện

# ------------------------------------------------------------------ QUY TẮC NHU CẦU
# "Mức nên có" cho từng nhu cầu, dựa trên thông số để kiểm chứng được (theo proposal mục 7).
# NHÓM NÊN TỰ ĐIỀU CHỈNH các ngưỡng này và giải thích được vì sao chọn.
#
# Quy tắc chỉ là GỢI Ý, không được cãi lời khách:
#   * Khách nói rõ thông số nào (RAM 8GB, không cần card rời...) thì dùng đúng thông số đó, bỏ phần quy tắc tương ứng.
#   * Có quá ít máy đủ mức thì lấy thêm máy gần đạt (các bậc sau), mỗi máy ghi rõ điểm chưa đạt.
@dataclass(frozen=True)
class DieuKien:
    truong: str      # thông số được xét; khách tự nêu thông số này thì bỏ qua điều kiện
    mo_ta: str
    sql: str         # chuỗi cố định trong code, không bao giờ chứa chữ của người dùng
    thieu: str       # nói với khách khi máy không đạt


def _ram(n):
    return DieuKien("ram", f"RAM từ {n}GB", f"l.ram_gb >= {n}", f"RAM dưới {n}GB")


def _ssd(n):
    return DieuKien("ssd", f"SSD từ {n}GB", f"l.ssd_gb >= {n}", f"SSD dưới {n}GB")


def _nang(kg):
    return DieuKien("can_nang", f"nặng không quá {str(kg).replace('.', ',')} kg", f"l.can_nang_kg <= {kg}",
                    f"nặng hơn {str(kg).replace('.', ',')} kg")


_CARD = DieuKien("card", "có card đồ họa rời", "l.gpu_roi = 1", "không có card đồ họa rời")
_MAN_NET = DieuKien("man_net", "(màn hình độ phân giải ngang từ 2560px hoặc có card đồ họa rời)",
                    "(l.x_res >= 2560 OR l.gpu_roi = 1)", "màn hình dưới 2560px và không có card đồ họa rời")
_CPU_KHA = DieuKien("cpu", "CPU từ Core i5 hoặc Ryzen 5", "(" + " OR ".join(
    f"l.cpu LIKE '%{x}%'" for x in ("i5-", "i7-", "i9-", "Core 5 ", "Core 7 ", "Core 9 ", "Ultra ", "Ryzen 5", "Ryzen 7", "Ryzen 9",
                                    "Ryzen AI")) + ")", "CPU không thuộc nhóm từ Core i5 hoặc Ryzen 5 trở lên")
_WINDOWS = DieuKien("he_dieu_hanh", "chạy Windows", "l.he_dieu_hanh = 'Windows'", "không chạy Windows")

# bac[0] = mức nên có; các bậc sau = máy gần đạt, xếp dần xuống. bac_cuoi: điểm yếu cần nói thêm với máy ở bậc cuối
USE_CASE_RULES = {
    "lap_trinh": {"ten": "lập trình", "bac": [[_ram(16), _ssd(512)], [_ram(16), _ssd(256)], [_ram(8), _ssd(256)], [_ram(8), _WINDOWS]]},
    "gaming": {"ten": "chơi game", "bac": [[_CARD, _ram(16)], [_CARD, _ram(8)], [_CPU_KHA, _ram(16), _WINDOWS], [_CPU_KHA, _ram(8), _WINDOWS],
                                         [_ram(8), _WINDOWS]], "bac_cuoi": _CPU_KHA.thieu,
               "nhac": "Máy không có card rời hợp với game nhẹ; game nặng thì nên có card rời."},
    "do_hoa": {"ten": "đồ họa, thiết kế", "bac": [[_ram(16), _MAN_NET], [_ram(8), _MAN_NET], [_CPU_KHA, _ram(16), _WINDOWS],
                                                   [_CPU_KHA, _ram(8), _WINDOWS], [_ram(8), _WINDOWS]], "bac_cuoi": _CPU_KHA.thieu},
    "van_phong": {"ten": "học tập, văn phòng", "bac": [[_ram(8), _ssd(256)], [_ram(8)], [_ram(4)]]},
    "mong_nhe": {"ten": "mỏng nhẹ, mang đi nhiều", "bac": [[_nang(1.5), _ram(8)], [_nang(1.8), _ram(8)], [_nang(1.5)]]},
}
# Nhu cầu thêm từ v7. Để riêng để v0-v6 vẫn chạy y như lúc đo.
_NVIDIA = DieuKien("card", "có card rời NVIDIA", "(l.gpu_roi = 1 AND l.gpu LIKE '%NVIDIA%')", "không có card rời NVIDIA")
USE_CASE_MOI = {
    "ky_thuat_3d": {"ten": "kiến trúc, cơ khí, dựng 3D", "bac": [[_CARD, _ram(16), _ssd(512)], [_CARD, _ram(16)], [_CARD, _ram(8)],
                                                                 [_CPU_KHA, _ram(16), _WINDOWS], [_CPU_KHA, _ram(8), _WINDOWS]]},
    "ai_du_lieu": {"ten": "học máy, phân tích dữ liệu", "bac": [[_NVIDIA, _ram(16), _ssd(512)], [_NVIDIA, _ram(16)], [_NVIDIA, _ram(8)],
                                                                [_CPU_KHA, _ram(16), _WINDOWS], [_CPU_KHA, _ram(8), _WINDOWS]]},
}
NHU_CAU = {**USE_CASE_RULES, **USE_CASE_MOI}
MAY_TOI_THIEU = 3      # có ít hơn số mẫu này đủ mức thì lấy thêm máy gần đạt


def _bac(it: "Intent") -> list[list[DieuKien]]:
    """Các bậc điều kiện của nhu cầu, đã bỏ những thông số khách tự nêu."""
    khach_neu = {t for t, co in {
        "ram": it.ram_min is not None, "ssd": it.ssd_min_gb is not None, "can_nang": it.can_nang_max is not None,
        "card": it.gpu_roi is not None or it.gpu_keyword, "cpu": it.cpu_keyword, "he_dieu_hanh": it.he_dieu_hanh}.items() if co}
    return [[d for d in bac if d.truong not in khach_neu] for bac in NHU_CAU[it.use_case]["bac"]]


def _bac_sql(bac: list[DieuKien]) -> str:
    return "(" + (" AND ".join(d.sql for d in bac) or "1=1") + ")"


def mo_ta_nhu_cau(it: "Intent") -> str:
    """Mức nên có cho nhu cầu của khách, ví dụ 'có card đồ họa rời và RAM từ 16GB'."""
    return " và ".join(d.mo_ta for d in _bac(it)[0]) or "theo đúng cấu hình khách nêu"


def bo_dieu_kien_tu_them(it: "Intent", loi_khach: str, bo_loc_cu: dict | None = None) -> None:
    """AI hay chép quy tắc nhu cầu (card rời, RAM 16GB) thành điều kiện của khách. Khách không hề nói thì bỏ đi.
    Giá trị đã có trong bộ lọc của lượt trước thì tin được, vì lượt đó đã qua bước kiểm tra này."""
    if not it.use_case:
        return
    cu = bo_loc_cu or {}
    moi = lambda k: getattr(it, k) != cu.get(k)
    s, muc = loi_khach.lower(), {d.sql for bac in NHU_CAU[it.use_case]["bac"] for d in bac}
    co_so = lambda x: re.search(rf"(?<![\d.,]){re.escape(x)}(?!\d)", s) or re.search(rf"(?<![\d.,]){re.escape(x.replace('.', ','))}(?!\d)", s)
    if it.gpu_roi and moi("gpu_roi") and not re.search(r"card|vga|gpu|rời|\broi\b|rtx|gtx|nvidia", s):
        it.gpu_roi = None
    if it.ram_min and moi("ram_min") and f"l.ram_gb >= {it.ram_min}" in muc and not co_so(str(it.ram_min)):
        it.ram_min = None
    if it.ssd_min_gb and moi("ssd_min_gb") and f"l.ssd_gb >= {it.ssd_min_gb}" in muc and not co_so(str(it.ssd_min_gb)):
        it.ssd_min_gb = None
    if it.can_nang_max and moi("can_nang_max") and f"l.can_nang_kg <= {it.can_nang_max}" in muc and not co_so(f"{it.can_nang_max:g}"):
        it.can_nang_max = None


SORT_COLUMNS = {"gia": "l.gia_vnd", "can_nang": "l.can_nang_kg", "ram": "l.ram_gb"}
SORT_MOI = {**SORT_COLUMNS, "ssd": "l.ssd_gb", "man_hinh": "l.man_hinh_inch",          # thêm từ v7
            "pin": f"(SELECT pin_wh FROM {chi_tiet.BANG} WHERE laptop_id = l.id)",
            "tan_so_quet": f"(SELECT tan_so_quet_hz FROM {chi_tiet.BANG} WHERE laptop_id = l.id)"}
DANG_TIEN = "dang_tien"                        # không phải một cột: xếp bằng cham_diem.py
OS_MAP = {"windows": "Windows", "macos": "macOS", "mac": "macOS", "chrome os": "Chrome OS", "chromeos": "Chrome OS"}
FUZZY_STOP_TOKENS = {"laptop", "máy", "may", "tính", "chiếc", "dòng", "the", "series"}

SELECT_COLS = """l.id, h.ten_hang AS hang, l.ten_model, l.cpu, l.gpu, l.gpu_roi, l.ram_gb, l.ssd_gb,
    l.hdd_gb, l.loai_luu_tru, l.man_hinh_inch, l.do_phan_giai, l.cam_ung, l.he_dieu_hanh,
    l.can_nang_kg, l.gia_vnd, l.nguon_url"""
FROM_JOIN = "FROM laptop AS l JOIN hang AS h ON h.id = l.hang_id"

# ------------------------------------------------------------------ TÊN CARD ĐỒ HỌA VÀ CPU
# Tên card viết trong câu: "RTX 5060", "rtx5060 ti", "card 5060", "RTX 50 series", "GTX 1650", "MX330"
_GPU_IN_TEXT = re.compile(
    r"(?<!\w)(?:(?:nvidia|geforce|card|vga|gpu)\s+)*"
    r"(?:(?:rtx|gtx)\s*-?\s*(?:pro\s*)?\d{2,4}(?:xx)?|mx\s*\d{3}|[2-5]0[5-9]0)(?:\s*(?:ti|super)(?!\w))?(?:\s*series)?(?!\w)", re.I)
_GPU_NOISE = {"card", "vga", "gpu", "đồ", "họa", "hoạ", "rời", "màn", "hình", "laptop", "series", "dòng", "chip"}
_CPU_NOISE = {"cpu", "chip", "intel", "amd", "apple", "qualcomm", "dòng", "vi", "xử", "lý"}
_CHIP_BRANDS = {"nvidia": "gpu", "geforce": "gpu", "intel": "cpu", "amd": "cpu", "qualcomm": "cpu"}


def extract_gpu(text: str) -> tuple[str | None, str]:
    """Tách tên card khỏi câu: 'ASUS TUF rtx 5060' -> ('rtx 5060', 'ASUS TUF'). Không có thì (None, câu gốc)."""
    found = [re.sub(r"^(?:(?:card|vga|gpu)\s+)+", "", m.group(0).strip(), flags=re.I) for m in _GPU_IN_TEXT.finditer(text)]
    if not found:
        return None, text
    return " hoặc ".join(found), re.sub(r"\s+", " ", _GPU_IN_TEXT.sub(" ", text)).strip()


def _gpu_tokens(name: str) -> list[str]:
    s = re.sub(r"\b(rtx|gtx)\s*-?\s*(?=\d)", r"\1 ", name.lower())
    s = re.sub(r"(\d{4})\s*(ti|super)\b", r"\1 \2", s)                    # 5070ti -> 5070 ti
    s = re.sub(r"\bmx\s+(?=\d)", "mx", re.sub(r"\b\d+\s*gb\b", " ", s))    # bỏ dung lượng VRAM
    return [t for t in re.findall(r"[\w+.-]+", s) if t not in _GPU_NOISE]


def _gpu_clause(keyword: str):
    """So khớp theo TỪNG TỪ nguyên vẹn: 'nvidia rtx 5060' khớp 'NVIDIA GeForce RTX 5060 (Laptop)', '500' không khớp '5000'.
    Hỏi '5070' thì không lẫn '5070 Ti' vì đó là card khác."""
    col = "(' ' || LOWER(l.gpu) || ' ')"
    parts, params = [], []
    for name in re.split(r"\s*(?:,|/|\bhoặc\b|\bor\b)\s*", keyword, flags=re.I):
        toks = _gpu_tokens(name)
        sub = []
        for t in toks:
            sub.append(f"{col} LIKE ? ESCAPE '\\'")
            series = re.fullmatch(r"([1-5]0)(?:xx)?", t)
            if series:                                     # 'RTX 50 series' -> 5050, 5060...
                params.append(f"% {series[1]}__ %")
                sub.append(f"{col} NOT LIKE '% pro %'")
            else:
                params.append(_like(f" {t} "))
        if any(re.fullmatch(r"\d{4}", t) for t in toks) and "ti" not in toks:
            sub.append(f"{col} NOT LIKE '% ti %'")
        if sub:
            parts.append("(" + " AND ".join(sub) + ")")
    return "(" + " OR ".join(parts) + ")", params


def _cpu_text(s: str) -> str:
    return " ".join(t for t in s.lower().replace("-", " ").split() if t not in _CPU_NOISE)


# ------------------------------------------------------------------ Ý ĐỊNH
@dataclass
class Intent:
    intent: str = "search"
    hang: list = field(default_factory=list)
    unknown_brands: list = field(default_factory=list)
    model_keywords: list = field(default_factory=list)
    gia_min: int | None = None
    gia_max: int | None = None
    ram_min: int | None = None
    ssd_min_gb: int | None = None
    inch_min: float | None = None
    inch_max: float | None = None
    can_nang_max: float | None = None
    gpu_roi: bool | None = None
    cam_ung: bool | None = None
    he_dieu_hanh: str | None = None
    cpu_keyword: str | None = None
    gpu_keyword: str | None = None
    use_case: str | None = None
    sort_by: str | None = None
    sort_dir: str = "asc"
    limit: int = 8
    unsupported: list = field(default_factory=list)
    clarify_question: str | None = None
    noi_long: bool = False                       # quá ít máy đủ mức cho nhu cầu nên đã lấy thêm máy gần đạt (code đặt)
    may_khac: bool = False                       # khách muốn máy khác với các máy đã giới thiệu
    bo_qua: list = field(default_factory=list)   # tên mẫu đã giới thiệu; do code điền (may_khac.py), không lấy từ AI
    # --- từ v7 ---
    mo_rong: bool = False                        # bật các khả năng mới; v0-v6 luôn False
    hang_loai_tru: list = field(default_factory=list)
    man_net: str | None = None                   # "2K" | "4K"
    tam_nen: str | None = None                   # "OLED" | "IPS"
    tan_so_quet_min: int | None = None
    nang_cap_ram: bool | None = None
    den_ban_phim: bool | None = None
    cong: list = field(default_factory=list)
    tuong_tu: str | None = None                  # tìm máy giống model_keywords[0]: "ngang_gia" | "re_hon" | "manh_hon"
    so_luong_mua: int | None = None
    tong_ngan_sach: int | None = None
    cau_hoi_kien_thuc: str | None = None         # câu kiến thức viết lại cho đủ nghĩa, dùng để tìm trong kho tài liệu
    chi_tiet: list = field(default_factory=list) # nhóm thông số khách hỏi thêm; do code điền (chi_tiet.py)
    trong_ds: list = field(default_factory=list)  # chỉ tìm trong các mẫu vừa giới thiệu; do code điền (may_khac.py)
    khach_goi: str | None = None                 # "'máy thứ hai' là ..."; do code điền
    hoi_mua: bool = False                        # khách hỏi trả góp, tồn kho...; do code điền
    gia_tu_suy: bool | None = None               # khoảng giá do code đặt quanh máy gốc (tìm máy tương tự), không phải ngân sách của khách


def _num(x, lo, hi, as_int=False):
    """Chỉ nhận số hợp lệ trong khoảng [lo, hi]; còn lại bỏ (None)."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    if x != x or x < lo or x > hi:
        return None
    return int(round(x)) if as_int else float(x)


def _clean_text(s, max_len):
    if not isinstance(s, str):
        return None
    s = re.sub(r"\s+", " ", s).strip(" \"'.,;:!?()[]")
    return s[:max_len] if s else None


def _clean_sentence(s, max_len):
    """Làm sạch câu văn: gộp khoảng trắng, giữ nguyên dấu câu (khác _clean_text dùng cho từ khóa)."""
    if not isinstance(s, str):
        return None
    s = re.sub(r"\s+", " ", s).strip()
    return s[:max_len] if s else None


def normalize_intent(raw: dict, brands: list[str], mo_rong: bool = False) -> Intent:
    """Kiểm tra & làm sạch JSON do AI trả về. Giá trị lạ -> bỏ, không bao giờ tin tuyệt đối."""
    raw = raw if isinstance(raw, dict) else {}
    it = Intent(mo_rong=mo_rong)
    it.intent = raw.get("intent") if raw.get("intent") in INTENTS else "out_of_scope"

    by_lower = {b.lower(): b for b in brands}
    for name in (raw.get("hang") or [])[:6]:
        key = _clean_text(name, 40)
        if not key:
            continue
        if key.lower() in by_lower:
            if by_lower[key.lower()] not in it.hang:
                it.hang.append(by_lower[key.lower()])
        else:
            it.unknown_brands.append(key)

    for kw in (raw.get("model_keywords") or [])[:3]:
        kw = _clean_text(kw, 80)
        if kw:
            it.model_keywords.append(kw)

    it.gia_min = _num(raw.get("gia_min"), 0, 1_000_000_000, as_int=True)
    it.gia_max = _num(raw.get("gia_max"), 1, 1_000_000_000, as_int=True)
    if it.gia_min is not None and it.gia_max is not None and it.gia_min > it.gia_max:
        it.gia_min, it.gia_max = it.gia_max, it.gia_min
    it.ram_min = _num(raw.get("ram_min"), 1, 1024, as_int=True)
    it.ssd_min_gb = _num(raw.get("ssd_min_gb"), 1, 100_000, as_int=True)
    it.inch_min = _num(raw.get("inch_min"), 5, 25)
    it.inch_max = _num(raw.get("inch_max"), 5, 25)
    if it.inch_min is not None and it.inch_max is not None:
        if it.inch_min > it.inch_max:
            it.inch_min, it.inch_max = it.inch_max, it.inch_min
        if it.inch_min == it.inch_max:  # "14 inch" -> chấp nhận 13.7-14.3
            it.inch_min, it.inch_max = round(it.inch_min - 0.3, 2), round(it.inch_max + 0.3, 2)
    it.can_nang_max = _num(raw.get("can_nang_max"), 0.1, 20)
    it.gpu_roi = raw.get("gpu_roi") if isinstance(raw.get("gpu_roi"), bool) else None
    it.cam_ung = raw.get("cam_ung") if isinstance(raw.get("cam_ung"), bool) else None

    hdh = _clean_text(raw.get("he_dieu_hanh"), 20)
    it.he_dieu_hanh = OS_MAP.get(hdh.lower()) if hdh else None
    it.cpu_keyword = _clean_text(raw.get("cpu_keyword"), 40)
    it.gpu_keyword = _clean_text(raw.get("gpu_keyword"), 60)
    it.use_case = raw.get("use_case") if raw.get("use_case") in (NHU_CAU if mo_rong else USE_CASE_RULES) else None
    it.sort_by = raw.get("sort_by") if raw.get("sort_by") in ({*SORT_MOI, DANG_TIEN} if mo_rong else SORT_COLUMNS) else None
    it.sort_dir = "desc" if raw.get("sort_dir") == "desc" else "asc"
    lim = _num(raw.get("limit"), 1, 10, as_int=True)
    # Không ghi số lượng: gợi ý theo nhu cầu lấy 6 máy, liệt kê/lọc lấy 8 máy, để khách có nhiều lựa chọn.
    # Lời đáp chỉ nêu vài máy nổi bật; giao diện hiện đủ các máy trong bảng so sánh.
    it.limit = lim or (6 if it.use_case else 8)

    for u in (raw.get("unsupported") or [])[:5]:
        u = _clean_text(u, 40)
        if u:
            it.unsupported.append(u)
    it.clarify_question = _clean_sentence(raw.get("clarify_question"), 300)
    it.may_khac = raw.get("may_khac") is True
    _sap_xep_lai_linh_kien(it)
    if mo_rong:
        _them_truong_moi(it, raw, by_lower)
    return it


# Mục AI bảo "CSDL chưa có" nhưng bảng laptop có thật
_CO_TRONG_BANG = re.compile(r"ngày (?:ghi nhận|thu thập|cập nhật)|thời điểm|(?<!\w)link|đường dẫn|cân nặng|trọng lượng|màn hình|(?<!\w)ram(?!\w)|ssd|"
                            r"ổ cứng|(?<!\w)cpu|chip|card|gpu|cảm ứng|hệ điều hành|^giá$|giá (?:hiện tại|bán|tham khảo|trung bình|thấp nhất|cao nhất)|"
                            r"(?:thay đổi|biến động|chênh lệch|khác biệt|mức tăng)(?: về)? giá|giá (?:thay đổi|chênh lệch|tăng thêm)", re.I)
_THEO_THOI_GIAN = re.compile(r"tương lai|năm sau|sắp tới|dự đoán|theo thời gian|lịch sử|trước đây|(?:tháng|năm|tuần) (?:trước|ngoái|qua)", re.I)
_HOI_MUA = re.compile(r"trả góp|khuyến mãi|giảm giá|ưu đãi|quà tặng|tồn kho|còn hàng|hết hàng|giao hàng|ship|mua ở đâu|nơi (?:mua|bán)|"
                      r"chỗ (?:mua|bán)|địa điểm|cửa hàng|đặt hàng|thanh toán", re.I)


def _chuan_gb(n: int | None) -> int | None:
    """AI hay đổi 2TB thành 2048GB trong khi CSDL ghi 2000GB. Đưa về cách ghi của CSDL."""
    return n // 1024 * 1000 if n and n >= 1024 and n % 1024 == 0 else n


def _them_truong_moi(it: Intent, raw: dict, by_lower: dict) -> None:
    it.ssd_min_gb = _chuan_gb(it.ssd_min_gb)
    for name in (raw.get("hang_loai_tru") or [])[:8]:
        b = by_lower.get((_clean_text(name, 40) or "").lower())
        if b and b not in it.hang_loai_tru:
            it.hang_loai_tru.append(b)
    it.hang = [h for h in it.hang if h not in it.hang_loai_tru]
    it.man_net = raw.get("man_net") if raw.get("man_net") in ("2K", "4K") else None
    it.tam_nen = raw.get("tam_nen") if raw.get("tam_nen") in ("OLED", "IPS") else None
    it.tan_so_quet_min = _num(raw.get("tan_so_quet_min"), 30, 600, as_int=True)
    it.nang_cap_ram = True if raw.get("nang_cap_ram") is True else None
    it.den_ban_phim = True if raw.get("den_ban_phim") is True else None
    it.cong = [c for c in dict.fromkeys(raw.get("cong") or []) if isinstance(c, str) and c in chi_tiet.CONG][:4]
    it.tuong_tu = raw.get("tuong_tu") if raw.get("tuong_tu") in ("ngang_gia", "re_hon", "manh_hon") and it.model_keywords else None
    it.cau_hoi_kien_thuc = _clean_sentence(raw.get("cau_hoi_kien_thuc"), 200)
    it.so_luong_mua = _num(raw.get("so_luong_mua"), 2, 1000, as_int=True)
    it.tong_ngan_sach = _num(raw.get("tong_ngan_sach"), 1_000_000, 1_000_000_000_000, as_int=True) if it.so_luong_mua else None
    if it.tong_ngan_sach:                         # code chia tiền, AI không tự tính
        it.gia_max = it.tong_ngan_sach // it.so_luong_mua
    it.hoi_mua = any(_HOI_MUA.search(u) for u in it.unsupported)
    it.unsupported = [u for u in it.unsupported if not _HOI_MUA.search(u) and not chi_tiet.tra_loi_duoc(u)
                      and (_THEO_THOI_GIAN.search(u) or not _CO_TRONG_BANG.search(u))]
    if it.intent != "compare" and it.model_keywords:   # hỏi đích danh một máy: các ô này là điều khách HỎI, không phải để lọc
        it.tan_so_quet_min = it.nang_cap_ram = it.den_ban_phim = it.tam_nen = it.man_net = None
        it.cong = []
        if not it.tuong_tu and it.sort_by not in SORT_COLUMNS:
            it.sort_by = None


def _loc_them(it: Intent) -> list[tuple[str, str, str]]:
    """(tên trường, mô tả, SQL) của các điều kiện chỉ có ở bảng thong_so_them. SQL là chuỗi cố định trong code hoặc số đã kiểm tra."""
    out = []
    if it.tan_so_quet_min:
        out.append(("tan_so_quet_min", f"tần số quét từ {int(it.tan_so_quet_min)}Hz", f"tan_so_quet_hz >= {int(it.tan_so_quet_min)}"))
    if it.tam_nen == "OLED":
        out.append(("tam_nen", "màn hình OLED", "tam_nen LIKE '%OLED%'"))
    if it.nang_cap_ram:
        out.append(("nang_cap_ram", "nâng cấp được RAM", "nang_cap_ram = 1"))
    if it.den_ban_phim:
        out.append(("den_ban_phim", "có đèn bàn phím", chi_tiet.SQL_DEN_PHIM))
    if it.cong:
        out.append(("cong", "có cổng " + ", ".join(it.cong), " AND ".join(chi_tiet.sql_cong(c) for c in it.cong)))
    return out


def _sap_xep_lai_linh_kien(it: Intent) -> None:
    """AI đôi khi để tên card, tên hãng chip nhầm ô (tên máy, hãng, mục chưa hỗ trợ). Chuyển về đúng ô,
    nếu không hệ thống sẽ đi tìm một MÁY tên 'RTX 5060' rồi báo không có."""
    gpus = []
    if it.intent != "compare":
        kept = []
        for kw in it.model_keywords:
            gpu, rest = extract_gpu(kw)
            if gpu:
                gpus.append(gpu)
            if rest and (not gpu or _clean_text(rest, 80).lower() not in _GPU_NOISE):
                kept.append(rest)
        it.model_keywords = kept
    kept = []
    for u in it.unsupported:
        gpu, _ = extract_gpu(u)
        if gpu:
            gpus.append(gpu)
        else:
            kept.append(u)
    it.unsupported = kept
    if gpus and not it.gpu_keyword:
        it.gpu_keyword = " hoặc ".join(dict.fromkeys(gpus))
    for b in list(it.unknown_brands):
        kind = _CHIP_BRANDS.get(b.lower())
        if kind:
            it.unknown_brands.remove(b)
            if kind == "gpu":
                it.gpu_keyword = it.gpu_keyword or b
            else:
                it.cpu_keyword = it.cpu_keyword or b
    if it.gpu_keyword and not _gpu_tokens(it.gpu_keyword):   # chỉ còn "card đồ họa": không phải tên card
        it.gpu_keyword = None


def has_constraints(it: Intent) -> bool:
    return bool(
        it.hang or it.unknown_brands or it.model_keywords or it.use_case or it.cpu_keyword or it.gpu_keyword
        or it.he_dieu_hanh or any(v is not None for v in (
            it.gia_min, it.gia_max, it.ram_min, it.ssd_min_gb, it.inch_min, it.inch_max,
            it.can_nang_max, it.gpu_roi, it.cam_ung))
        or it.hang_loai_tru or it.man_net or it.tam_nen or it.tan_so_quet_min or it.nang_cap_ram or it.den_ban_phim or it.cong
        or (it.mo_rong and it.sort_by) or it.trong_ds
    )


# ------------------------------------------------------------------ MÔ TẢ BỘ LỌC (tiếng Việt)
def _trieu(v: int) -> str:
    x = v / 1_000_000
    return f"{int(x)} triệu" if x == int(x) else f"{x:.1f}".replace(".", ",") + " triệu"


def fmt_gia(v) -> str | None:
    return None if v is None else f"{int(v):,}".replace(",", ".") + "đ"


def describe_filters(it: Intent) -> str:
    p = []
    if it.trong_ds:
        p.append(f"trong {len(it.trong_ds)} mẫu vừa giới thiệu")
    if it.model_keywords:
        p.append("model: " + ", ".join(it.model_keywords))
    if it.hang:
        p.append("hãng " + " hoặc ".join(it.hang))
    if it.unknown_brands:
        p.append("hãng " + ", ".join(it.unknown_brands))
    if it.hang_loai_tru:
        p.append("trừ hãng " + ", ".join(it.hang_loai_tru))
    if it.gia_min is not None and it.gia_max is not None:
        p.append(f"giá từ {_trieu(it.gia_min)} đến {_trieu(it.gia_max)}")
    elif it.gia_max is not None:
        p.append(f"giá dưới {_trieu(it.gia_max)}")
    elif it.gia_min is not None:
        p.append(f"giá từ {_trieu(it.gia_min)} trở lên")
    if it.ram_min:
        p.append(f"RAM từ {it.ram_min}GB")
    if it.ssd_min_gb:
        p.append(f"SSD từ {cham_diem.dung_luong(it.ssd_min_gb) if it.mo_rong else f'{it.ssd_min_gb}GB'}")
    if it.inch_min is not None or it.inch_max is not None:
        p.append(f"màn hình {it.inch_min or ''}-{it.inch_max or ''} inch".replace("--", "-"))
    if it.can_nang_max is not None:
        p.append(f"nặng dưới {str(it.can_nang_max).replace('.', ',')} kg")
    if it.gpu_roi is not None:
        p.append("có card đồ họa rời" if it.gpu_roi else "không có card rời")
    if it.cam_ung is not None:
        p.append("có cảm ứng" if it.cam_ung else "không cảm ứng")
    if it.man_net:
        p.append(f"màn hình từ {it.man_net}")
    if it.tam_nen == "IPS":
        p.append("màn hình IPS")
    p += [mo_ta for _, mo_ta, _ in _loc_them(it)]
    if it.he_dieu_hanh:
        p.append(f"hệ điều hành {it.he_dieu_hanh}")
    if it.cpu_keyword:
        p.append(f"CPU chứa '{it.cpu_keyword}'")
    if it.gpu_keyword:
        p.append(f"card đồ họa {it.gpu_keyword}")
    if it.use_case:
        ten = NHU_CAU[it.use_case]["ten"]
        # hỏi đích danh một máy, hoặc đã nới: nhu cầu chỉ để xếp hạng và nhắc, không phải điều kiện lọc
        p.append(f"ưu tiên {ten}" if it.noi_long or it.model_keywords else f"nhu cầu {ten} ({mo_ta_nhu_cau(it)})")
    return ", ".join(p) if p else "không có điều kiện cụ thể"


# ------------------------------------------------------------------ XÂY SQL
def _like(s: str) -> str:
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _filter_clauses(it: Intent, nhu_cau: bool = True):
    where, params = [], []
    if it.hang:
        where.append("h.ten_hang IN (%s)" % ",".join("?" * len(it.hang)))
        params += it.hang
    if it.gia_min is not None:
        where.append("l.gia_vnd >= ?"); params.append(it.gia_min)
    if it.gia_max is not None:
        where.append("l.gia_vnd <= ?"); params.append(it.gia_max)
    if it.ram_min is not None:
        where.append("l.ram_gb >= ?"); params.append(it.ram_min)
    if it.ssd_min_gb is not None:
        where.append("l.ssd_gb >= ?"); params.append(it.ssd_min_gb)
    if it.inch_min is not None:
        where.append("l.man_hinh_inch >= ?"); params.append(it.inch_min)
    if it.inch_max is not None:
        where.append("l.man_hinh_inch <= ?"); params.append(it.inch_max)
    if it.can_nang_max is not None:
        where.append("l.can_nang_kg IS NOT NULL AND l.can_nang_kg <= ?"); params.append(it.can_nang_max)
    if it.gpu_roi is not None:
        where.append("l.gpu_roi = ?"); params.append(1 if it.gpu_roi else 0)
    if it.cam_ung is not None:
        where.append("l.cam_ung = ?"); params.append(1 if it.cam_ung else 0)
    if it.he_dieu_hanh:
        where.append("l.he_dieu_hanh = ?"); params.append(it.he_dieu_hanh)
    if it.cpu_keyword:
        # bỏ gạch nối ở cả hai phía để 'i7 13620H' khớp 'i7-13620H'; bỏ tên hãng chip để 'Intel i5' khớp 'Intel Core i5'
        where.append("(' ' || REPLACE(LOWER(l.cpu), '-', ' ')) LIKE ? ESCAPE '\\'")
        params.append(_like(" " + (_cpu_text(it.cpu_keyword) or it.cpu_keyword.lower())))
    if it.gpu_keyword:
        c, cp = _gpu_clause(it.gpu_keyword)
        where.append(c); params += cp
    if it.hang_loai_tru:
        where.append("h.ten_hang NOT IN (%s)" % ",".join("?" * len(it.hang_loai_tru)))
        params += it.hang_loai_tru
    if it.man_net:
        where.append("l.x_res >= ?"); params.append(3840 if it.man_net == "4K" else 2560)
    if it.tam_nen == "IPS":
        where.append("l.ips = 1")
    where += [f"l.id IN (SELECT laptop_id FROM {chi_tiet.BANG} WHERE {sql})" for _, _, sql in _loc_them(it)]
    if it.use_case and nhu_cau:
        where.append(_bac_sql(_bac(it)[0]))
    return where, params


def _model_clause(keywords: list[str], mode: str):
    """mode='exact': đúng cả tên. 'phrase': tên model chứa nguyên cụm. 'tokens': mỗi từ phải xuất hiện (ở tên model hoặc hãng)."""
    parts, params = [], []
    for kw in keywords:
        kw = kw.lower()
        if mode == "exact":
            parts.append("LOWER(l.ten_model) = ?")
            params.append(kw)
        elif mode == "phrase":
            parts.append("LOWER(l.ten_model) LIKE ? ESCAPE '\\'")
            params.append(_like(kw))
        else:
            toks = [t for t in kw.split() if t not in FUZZY_STOP_TOKENS] or kw.split()
            sub = []
            for t in toks:
                sub.append("(LOWER(l.ten_model) LIKE ? ESCAPE '\\' OR LOWER(h.ten_hang) LIKE ? ESCAPE '\\')")
                params += [_like(t), _like(t)]
            parts.append("(" + " AND ".join(sub) + ")")
    return "(" + " OR ".join(parts) + ")", params


def _kieu_khop(con, kws: list[str], mo_rong: bool) -> str:
    """Khách nêu đúng cả tên máy có thật ('Lenovo Slim 7') thì lấy đúng máy đó, đừng lẫn sang 'Lenovo Slim 7i'."""
    if mo_rong and len(kws) == 1 and con.execute("SELECT 1 FROM laptop WHERE LOWER(ten_model) = ? LIMIT 1", (kws[0].lower(),)).fetchone():
        return "exact"
    return "phrase"


def _order_by(it: Intent) -> str:
    sort_by, direction = it.sort_by, it.sort_dir
    if sort_by == DANG_TIEN:                          # thứ tự thật do cham_diem.py xếp lại sau
        sort_by = None
    if sort_by is None:
        # Gợi ý theo nhu cầu + ngân sách: ưu tiên máy gần ngân sách nhất (thường mạnh nhất trong tầm giá)
        sort_by, direction = ("gia", "desc") if (it.use_case and it.gia_max is not None) else ("gia", "asc")
    col = SORT_MOI[sort_by]                          # whitelist (v0-v6 chỉ nhận được 3 cột trong SORT_COLUMNS)
    d = "DESC" if direction == "desc" else "ASC"     # whitelist
    return f"{col} IS NULL, {col} {d}, l.gia_vnd ASC, l.id ASC"


# ------------------------------------------------------------------ CHẠY TRUY VẤN
@dataclass
class SearchResult:
    kind: str
    rows: list = field(default_factory=list)
    total: int | None = None
    total_models: int | None = None
    fuzzy: bool = False
    notes: list = field(default_factory=list)
    cach_xep: str | None = None                     # v7: máy được xếp theo gì
    noi: list = field(default_factory=list)         # v7: bỏ điều kiện nào thì có máy
    goi_y: dict | None = None                       # máy rẻ nhất đủ mức cho nhu cầu nhưng vượt ngân sách
    da_het: bool = False                           # có máy phù hợp nhưng khách đã xem hết
    tinh_san: list = field(default_factory=list)   # phép cộng, trừ do CODE làm; AI chỉ đọc lại


def present_row(r: sqlite3.Row, mo_rong: bool = False) -> dict:
    """Chuyển 1 dòng CSDL thành dict gọn, dễ đọc, kèm các chuỗi đã định dạng sẵn."""
    storage, gb = [], cham_diem.dung_luong if mo_rong else lambda n: f"{n}GB"
    if r["ssd_gb"]:
        storage.append(f"SSD {gb(r['ssd_gb'])}")
    if r["hdd_gb"]:
        storage.append(f"{gb(r['hdd_gb'])} (không phải SSD)")
    screen = f"{r['man_hinh_inch']:g} inch" if r["man_hinh_inch"] else None
    if screen and r["do_phan_giai"]:
        screen += f", {r['do_phan_giai']}"
    return {
        "id": r["id"], "hang": r["hang"], "ten_model": r["ten_model"],
        "cpu": r["cpu"], "gpu": r["gpu"], "card_roi": "Có" if r["gpu_roi"] else "Không",
        "ram_gb": r["ram_gb"], "o_cung": " + ".join(storage) or None, "man_hinh": screen,
        "cam_ung": "Có" if r["cam_ung"] else "Không", "he_dieu_hanh": r["he_dieu_hanh"],
        "can_nang_kg": r["can_nang_kg"], "gia_vnd": r["gia_vnd"], "gia_hien_thi": fmt_gia(r["gia_vnd"]),
        "link": r["nguon_url"] if re.match(r"https?://[^/]+/.+", r["nguon_url"] or "") else None,
    }


def _run_search(con, it: Intent, res: SearchResult) -> None:
    if it.mo_rong and it.tuong_tu:
        return _tim_tuong_tu(con, it, res)
    _tim(con, it, res)
    co_gia = it.gia_min is not None or it.gia_max is not None
    if it.model_keywords and co_gia and not res.rows:
        # Hỏi đích danh một máy mà không bản nào vừa tiền: vẫn báo giá thật, đừng nói là không có máy
        thu = SearchResult(kind=res.kind)
        _tim(con, replace(it, gia_min=None, gia_max=None), thu)
        if thu.rows and not thu.fuzzy:
            res.rows, res.total, res.total_models = thu.rows, thu.total, thu.total_models
            res.notes.append("Máy khách hỏi có trong CSDL nhưng KHÔNG bản nào nằm trong khoảng giá khách nêu; "
                             "các dòng dưới là giá thật của máy đó.")
    if it.mo_rong and it.model_keywords and (not res.rows or res.fuzzy):
        _bo_dieu_kien_sai(con, it, res)
    if it.mo_rong and it.model_keywords and not res.rows:
        _sua_loi_go(con, it, res)
    if it.mo_rong and not it.model_keywords and not res.rows and not res.da_het:
        _goi_y_noi(con, it, res)
    if it.mo_rong and len(it.model_keywords) == 1 and res.rows and not res.fuzzy and _kieu_khop(con, it.model_keywords, True) == "exact":
        c, cp = _model_clause(it.model_keywords, "phrase")
        khac = [r[0] for r in con.execute(f"SELECT DISTINCT l.ten_model {FROM_JOIN} WHERE {c} AND LOWER(l.ten_model) <> ? ORDER BY l.ten_model LIMIT 4",
                                          [*cp, it.model_keywords[0].lower()])]
        if khac:
            res.notes.append("CSDL còn các mẫu có tên gần giống: " + ", ".join(khac[:3]) + ("..." if len(khac) > 3 else ""))
    if it.mo_rong and it.so_luong_mua and res.rows:
        _mua_nhieu(it, res)
    if it.model_keywords and it.gia_max is not None and not res.fuzzy:
        for r in res.rows:
            du = it.gia_max - r["gia_vnd"]
            r["so_voi_ngan_sach"] = f"đủ tiền, dư {fmt_gia(du)}" if du >= 0 else f"thiếu {fmt_gia(-du)}"


def _tim(con, it: Intent, res: SearchResult) -> None:
    kws = it.model_keywords
    bac = _bac(it) if it.use_case else []            # hỏi đích danh một máy: chỉ dùng để nhắc điểm chưa đạt, không lọc
    base_where, base_params = _filter_clauses(it, nhu_cau=False)
    if it.trong_ds:
        base_where.append("l.ten_model IN (%s)" % ",".join("?" * len(it.trong_ds)))
        base_params += it.trong_ds
    modes = [_kieu_khop(con, kws, it.mo_rong), "tokens"] if kws else [None]

    def dem(sql, params):
        return con.execute(f"SELECT COUNT(*), COUNT(DISTINCT l.ten_model) {FROM_JOIN} WHERE {sql}", params).fetchone()

    for mode in modes:
        where, params = list(base_where), list(base_params)
        if kws:
            c, cp = _model_clause(kws, mode)
            where.append(c); params += cp
        if it.sort_by in ("can_nang", "pin", "tan_so_quet"):
            where.append(f"{SORT_MOI[it.sort_by]} IS NOT NULL")
        chung = " AND ".join(where) or "1=1"
        where_sql = f"{chung} AND {_bac_sql(bac[0])}" if bac and not kws else chung
        total, models = dem(where_sql, params)
        if total:
            break

    bo_qua, bo_params = "", []
    if it.bo_qua:                         # khách xin mẫu khác: bỏ theo TÊN để không đưa lại máy cũ ở cấu hình khác
        bo_qua = " AND l.ten_model NOT IN (%s)" % ",".join("?" * len(it.bo_qua))
        bo_params = list(it.bo_qua)

    du_muc, hang_bac = models, ""
    if bac and not kws and dem(where_sql + bo_qua, params + bo_params)[1] < min(MAY_TOI_THIEU, it.limit):
        for k in range(2, len(bac) + 1):  # chỉ xuống tới bậc vừa đủ máy, để số "có N cấu hình" không gộp cả máy quá yếu
            rong = f"{chung} AND ({' OR '.join(_bac_sql(b) for b in bac[:k])})"
            if dem(rong + bo_qua, params + bo_params)[1] >= it.limit:
                break
        t2, m2 = dem(rong, params)
        if m2 > models:                   # có máy gần đạt để giới thiệu thêm
            it.noi_long, where_sql, total, models = True, rong, t2, m2
            hang_bac = "CASE " + " ".join(f"WHEN {_bac_sql(b)} THEN {i}" for i, b in enumerate(bac)) + " END"

    res.total, res.total_models = total, models
    res.fuzzy = bool(kws) and mode == "tokens" and total > 0
    if total:
        con_lai = models
        if it.bo_qua:
            where_sql, params = where_sql + bo_qua, params + bo_params
            con_lai = dem(where_sql, params)[1]
            res.da_het = con_lai == 0
            if con_lai < models:
                res.notes.append(f"Đã bỏ qua {models - con_lai} mẫu giới thiệu trước đó, các máy dưới đây đều là mẫu khác"
                                 + (" và là những mẫu cuối cùng còn phù hợp." if con_lai <= it.limit else "."))
        xep_diem = it.mo_rong and not kws and it.sort_by in (None, DANG_TIEN)
        fetch = it.limit if kws else total if it.bo_qua or it.noi_long or xep_diem else min(it.limit * 8, 80)
        dat = "".join(f", {d.sql} AS dat{i}" for i, d in enumerate(bac[0])) if bac else ""
        dat += f", {hang_bac or 0} AS bac, l.x_res"
        cur = con.execute(
            f"SELECT {SELECT_COLS}{dat} {FROM_JOIN} WHERE {where_sql} ORDER BY {hang_bac + ', ' if hang_bac else ''}{_order_by(it)} LIMIT ?", params + [fetch])
        seen = set()
        if xep_diem:
            cur = _xep_theo_diem(cur.fetchall(), it)
            res.cach_xep = cham_diem.cach_xep(it.use_case, it.gia_max is not None and it.sort_by != DANG_TIEN)
        for r in cur:
            if not kws:                   # liệt kê/gợi ý: mỗi model chỉ lấy 1 cấu hình tốt nhất
                if r["ten_model"] in seen:
                    continue
                seen.add(r["ten_model"])
            d = present_row(r, it.mo_rong)
            if xep_diem and (ly_do := cham_diem.ly_do(r, it.use_case, None if it.gia_tu_suy else it.gia_max)):
                d["ly_do"] = ly_do
            chua = [x.thieu if r[f"dat{i}"] is not None else f"chưa có dữ liệu để biết có đạt mức '{x.mo_ta}'"
                    for i, x in enumerate(bac[0]) if not r[f"dat{i}"]] if bac else []
            if it.noi_long and r["bac"] == len(bac) - 1 and "bac_cuoi" in NHU_CAU[it.use_case]:
                chua.append(NHU_CAU[it.use_case]["bac_cuoi"])
            if chua:
                d["chua_dat"] = ", ".join(chua)
            res.rows.append(d)
            if len(res.rows) >= it.limit:
                break
    if bac and not kws and (it.noi_long or not total):
        _ghi_chu_nhu_cau(con, it, res, du_muc)


def _xep_theo_diem(rows: list, it: Intent) -> list:
    """Máy đủ mức đứng trước, trong cùng bậc thì điểm cao đứng trước. Khách không chọn hãng thì mỗi hãng tối đa 2 mẫu ở đợt đầu."""
    dang_tien = it.sort_by == DANG_TIEN
    rows = sorted(rows, key=lambda r: (r["bac"], -cham_diem.diem(r, it.use_case, it.gia_max, dang_tien), r["gia_vnd"], r["id"]))
    if it.hang or it.noi_long:
        return rows
    dau, sau, dem_hang, seen = [], [], {}, set()
    for r in rows:
        moi = r["ten_model"] not in seen
        seen.add(r["ten_model"])
        if moi and dem_hang.get(r["hang"], 0) < 2:
            dem_hang[r["hang"]] = dem_hang.get(r["hang"], 0) + 1
            dau.append(r)
        else:
            sau.append(r)
    return dau + sau


# Trường điều kiện -> (mô tả lấy từ describe_filters, cách đọc giá trị thật của máy)
_THAT = {
    "gpu_keyword": lambda r: r["gpu"], "gpu_roi": lambda r: ("card rời " if r["card_roi"] == "Có" else "card tích hợp ") + (r["gpu"] or ""),
    "cpu_keyword": lambda r: r["cpu"], "ram_min": lambda r: f"RAM {r['ram_gb']}GB", "ssd_min_gb": lambda r: r["o_cung"],
    "inch": lambda r: r["man_hinh"], "can_nang_max": lambda r: f"{_so(r['can_nang_kg'])} kg" if r["can_nang_kg"] else None,
    "cam_ung": lambda r: "có cảm ứng" if r["cam_ung"] == "Có" else "không cảm ứng", "he_dieu_hanh": lambda r: r["he_dieu_hanh"],
    "gia": lambda r: r["gia_hien_thi"], "hang": lambda r: r["hang"],
}
_TRUONG = {"gia": {"gia_min": None, "gia_max": None}, "inch": {"inch_min": None, "inch_max": None}, "hang": {"hang": []},
           "hang_loai_tru": {"hang_loai_tru": []}, "cong": {"cong": []},
           **{k: {k: None} for k in ("ram_min", "ssd_min_gb", "can_nang_max", "gpu_roi", "cam_ung", "he_dieu_hanh", "cpu_keyword", "gpu_keyword",
                                     "use_case", "man_net", "tam_nen", "tan_so_quet_min", "nang_cap_ram", "den_ban_phim")}}


def _dang_dat(it: Intent) -> list[str]:
    """Tên các nhóm điều kiện khách đang đặt."""
    return [k for k, bo in _TRUONG.items() if any(getattr(it, f) not in (None, []) for f in bo)]


def _chi_giu(it: Intent, giu: str | None) -> Intent:
    """Bản sao của `it` chỉ giữ một nhóm điều kiện (None = bỏ hết), vẫn giữ tên máy."""
    return replace(it, **{f: v for k, bo in _TRUONG.items() if k != giu for f, v in bo.items()})


def _bo_dieu_kien_sai(con, it: Intent, res: SearchResult) -> None:
    """Khách nói sai về một máy có thật ('Zenbook 14 có RTX 5060 đúng không'): đưa dữ liệu thật và nói rõ chỗ không đúng."""
    dat = [k for k in _dang_dat(it) if k not in ("use_case", "hang_loai_tru")]
    if not dat:
        return
    thu = SearchResult(kind=res.kind)
    _tim(con, _chi_giu(it, None), thu)
    if not thu.rows or thu.fuzzy:
        return
    res.rows, res.total, res.total_models, res.fuzzy = thu.rows, thu.total, thu.total_models, False
    sai = []
    for k in dat:
        mot = SearchResult(kind=res.kind)
        rieng = _chi_giu(it, k)
        _tim(con, rieng, mot)
        if not mot.rows or mot.fuzzy:
            that = "; ".join(dict.fromkeys(filter(None, (_THAT[k](r) for r in thu.rows)))) if k in _THAT else ""
            mo_ta = describe_filters(replace(rieng, model_keywords=[]))
            sai.append(f"Không bản nào của máy này đúng với '{mo_ta}'" + (f", dữ liệu thật là: {that}" if that else ""))
    res.notes += sai or ["Không bản nào của máy này có đủ tất cả điều kiện khách nêu cùng lúc; các dòng dưới là những bản đang có"]


def _tu_vung(con) -> dict:
    """Mọi từ xuất hiện trong tên máy và tên hãng, để đoán lỗi gõ."""
    tu: dict = {}
    for ten, hang in con.execute(f"SELECT DISTINCT l.ten_model, h.ten_hang {FROM_JOIN}"):
        for t in re.findall(r"[a-z]{4,}", f"{ten} {hang}".lower()):
            tu[t] = tu.get(t, 0) + 1
    return tu


def _sua_loi_go(con, it: Intent, res: SearchResult) -> None:
    """'thinkpat x1 cacbon' -> 'thinkpad x1 carbon'. Chỉ sửa từ chữ cái, số giữ nguyên; kết quả luôn ghi rõ là đoán."""
    import difflib
    tu, moi = _tu_vung(con), []
    for kw in it.model_keywords:
        ra = []
        for t in kw.lower().split():
            if re.fullmatch(r"[a-z]{4,}", t) and t not in tu:
                gan = difflib.get_close_matches(t, tu, n=1, cutoff=0.8)
                if not gan:
                    return
                t = gan[0]
            ra.append(t)
        moi.append(" ".join(ra))
    if moi == [k.lower() for k in it.model_keywords]:
        return
    thu = SearchResult(kind=res.kind)
    _tim(con, replace(_chi_giu(it, None), model_keywords=moi), thu)
    if thu.rows:
        res.rows, res.total, res.total_models, res.fuzzy = thu.rows, thu.total, thu.total_models, thu.fuzzy
        res.notes.append(f"Khách gõ '{', '.join(it.model_keywords)}', hệ thống hiểu là '{', '.join(moi)}'")
        it.model_keywords = moi


def _goi_y_noi(con, it: Intent, res: SearchResult) -> None:
    """Không có máy nào: thử bỏ từng điều kiện để chỉ ra điều kiện nào đang chặn."""
    ra = []
    for k in _dang_dat(it):
        thu = SearchResult(kind=res.kind)
        _tim(con, replace(it, bo_qua=[], **_TRUONG[k]), thu)
        if thu.total and thu.rows:
            bo = describe_filters(replace(_chi_giu(it, k), model_keywords=[]))
            vi_du = min(thu.rows, key=lambda r: r["gia_vnd"])
            ra.append((k == "use_case", -thu.total_models, f"bỏ điều kiện '{bo}' thì có {thu.total_models} mẫu, ví dụ {vi_du['ten_model']} giá {vi_du['gia_hien_thi']}"))
    res.noi = [x for _, _, x in sorted(ra)[:2]]


def _mua_nhieu(it: Intent, res: SearchResult) -> None:
    n = it.so_luong_mua
    if it.tong_ngan_sach:
        res.tinh_san.append(f"Tổng {fmt_gia(it.tong_ngan_sach)} chia cho {n} máy: mỗi máy tối đa {fmt_gia(it.gia_max)}")
    for r in res.rows:
        r[f"tien_mua_{n}_may"] = fmt_gia(n * r["gia_vnd"])


def chenh_cac_ban(rows: list[dict]) -> list[str]:
    """Một máy có nhiều bản: chênh lệch giá giữa hai bản liền nhau, do code trừ. ['RAM 32GB đắt hơn RAM 16GB 4.100.000đ', ...]"""
    if not 2 <= len(rows) <= 6 or len({r["ten_model"] for r in rows}) != 1:
        return []
    cot = {"CPU": lambda r: r["cpu"], "card": lambda r: r["gpu"], "RAM": lambda r: f"RAM {r['ram_gb']}GB", "ổ cứng": lambda r: r["o_cung"] or ""}
    khac = [f for f in cot.values() if len({f(r) for r in rows}) > 1]
    ds = sorted(rows, key=lambda r: r["gia_vnd"])
    nhan = [", ".join(filter(None, (f(r) for f in khac))) for r in ds]
    if len(set(nhan)) != len(ds):
        return []
    return [f"Bản {b} đắt hơn bản {a} {fmt_gia(y['gia_vnd'] - x['gia_vnd'])}" for a, b, x, y in zip(nhan, nhan[1:], ds, ds[1:]) if y["gia_vnd"] > x["gia_vnd"]]


def _tim_tuong_tu(con, it: Intent, res: SearchResult) -> None:
    """Tìm máy giống một máy khách nêu: cùng kiểu card, màn hình chênh tối đa 1 inch, giá quanh máy gốc."""
    ten = it.model_keywords[0]
    goc = SearchResult(kind=res.kind)
    _tim(con, Intent(mo_rong=True, model_keywords=[ten], sort_by="gia"), goc)
    if not goc.rows or goc.fuzzy:
        res.notes.append(f"Không có đúng máy '{ten}' trong CSDL nên chưa tìm được máy tương tự")
        return
    g = con.execute("SELECT id, gia_vnd, gpu_roi, ram_gb, man_hinh_inch FROM laptop WHERE id = ?", (goc.rows[0]["id"],)).fetchone()
    thap, cao, ram = {"ngang_gia": (.8, 1.15, 1), "re_hon": (.55, .97, 0), "manh_hon": (.97, 1.4, 1)}[it.tuong_tu]
    it.model_keywords, it.hang = [], [] if it.hang == [goc.rows[0]["hang"]] else it.hang
    it.gia_tu_suy = it.gia_max is None or None
    it.gia_max = it.gia_max or int(g["gia_vnd"] * cao)
    it.gia_min = it.gia_min or min(int(g["gia_vnd"] * thap), it.gia_max)
    it.gpu_roi = bool(g["gpu_roi"]) if it.gpu_roi is None else it.gpu_roi
    if it.ram_min is None:
        it.ram_min = g["ram_gb"] if ram else min(g["ram_gb"], 8)
    if g["man_hinh_inch"] and it.inch_min is None and it.inch_max is None:
        it.inch_min, it.inch_max = round(g["man_hinh_inch"] - 1, 1), round(g["man_hinh_inch"] + 1, 1)
    it.bo_qua = list(dict.fromkeys([*it.bo_qua, *(r["ten_model"] for r in goc.rows)]))
    _tim(con, it, res)
    if not res.rows:
        it.ram_min = None
        _tim(con, it, res)
    m = goc.rows[0]
    res.notes = [f"Máy gốc: {m['ten_model']} (bản rẻ nhất: {m['cpu']}, RAM {m['ram_gb']}GB, {m['o_cung']}, giá {m['gia_hien_thi']})",
                 f"Máy tương tự ở đây nghĩa là: {describe_filters(replace(it, use_case=None))}"]


def _ghi_chu_nhu_cau(con, it: Intent, res: SearchResult, du_muc: int) -> None:
    """Nói thẳng vì sao máy chưa thật hợp nhu cầu, và cần thêm bao nhiêu tiền để có máy đủ mức."""
    luat = NHU_CAU[it.use_case]
    muc = f"mức nên có cho {luat['ten']} ({mo_ta_nhu_cau(it)})"
    if res.rows:
        dat = sum("chua_dat" not in r for r in res.rows)
        if dat:
            res.notes.append(f"Chỉ {dat} mẫu dưới đây đủ {muc}; các máy còn lại là lựa chọn gần nhất trong điều kiện khách nêu.")
        elif du_muc:
            res.notes.append(f"Đã hết mẫu đủ {muc}; các máy dưới đây là lựa chọn gần nhất trong điều kiện khách nêu.")
        else:
            res.notes.append(f"Không có máy nào trong điều kiện khách nêu đủ {muc}; các máy dưới đây là lựa chọn gần nhất.")
        if luat.get("nhac") and any(_CARD.thieu in r.get("chua_dat", "") for r in res.rows):
            res.notes.append(luat["nhac"])
    if it.gia_max is None or it.bo_qua:
        return
    where, params = _filter_clauses(replace(it, gia_min=None, gia_max=None))
    r = con.execute(f"SELECT {SELECT_COLS} {FROM_JOIN} WHERE {' AND '.join(where)} AND l.gia_vnd > ? "
                    "ORDER BY l.gia_vnd, l.id LIMIT 1", params + [it.gia_max]).fetchone()
    if r and not (it.mo_rong and res.rows and r["gia_vnd"] > 1.5 * it.gia_max):   # đã có máy để xem thì đừng rủ thêm quá nửa ngân sách
        m = res.goi_y = present_row(r, it.mo_rong)
        card = f"card {m['gpu']}, " if m["card_roi"] == "Có" else ""
        res.notes.append(f"Nếu thêm {fmt_gia(m['gia_vnd'] - it.gia_max)} thì có {m['ten_model']} đủ mức nên có: "
                         f"{m['cpu']}, {card}RAM {m['ram_gb']}GB, giá {m['gia_hien_thi']}.")


def _run_compare(con, it: Intent, res: SearchResult) -> None:
    re_nhat = []
    for kw in it.model_keywords[:3]:
        found, fuzzy = [], False
        for mode in (_kieu_khop(con, [kw], it.mo_rong), "tokens"):
            c, cp = _model_clause([kw], mode)
            cur = con.execute(
                f"SELECT {SELECT_COLS} {FROM_JOIN} WHERE {c} ORDER BY l.gia_vnd ASC, l.id ASC LIMIT 3", cp)
            found = cur.fetchall()
            if found:
                fuzzy = mode == "tokens"
                break
        if not found:
            res.notes.append(f"Không tìm thấy model '{kw}' trong CSDL.")
            continue
        if fuzzy:
            res.fuzzy = True
            res.notes.append(f"Không có đúng model '{kw}', các dòng dưới nhãn này chỉ là model gần giống.")
        for r in found:
            d = present_row(r, it.mo_rong)
            d["yeu_cau"] = kw
            res.rows.append(d)
            if r is found[0] and not fuzzy:
                re_nhat.append(d)
    res.total = len(res.rows)
    if len(re_nhat) == 2:
        res.tinh_san = _chenh_lech(*re_nhat)
    if it.mo_rong and len(re_nhat) >= 2:
        _so_sanh_them(con, it, res, re_nhat)


def _so_sanh_them(con, it: Intent, res: SearchResult, re_nhat: list[dict]) -> None:
    """Thêm phần so ba máy và chỉ ra máy hợp nhu cầu hơn, theo đúng quy tắc trong NHU_CAU."""
    if len(re_nhat) > 2:
        res.tinh_san.append("Bản rẻ nhất: " + ", ".join(f"{r['yeu_cau']} {r['gia_hien_thi']}" for r in re_nhat))
        res.tinh_san.append(f"Rẻ nhất là {min(re_nhat, key=lambda r: r['gia_vnd'])['yeu_cau']}")
        co_can = [r for r in re_nhat if r["can_nang_kg"]]
        if len(co_can) == len(re_nhat):
            nhe = min(co_can, key=lambda r: r["can_nang_kg"])
            res.tinh_san.append(f"Nhẹ nhất là {nhe['yeu_cau']} ({_so(nhe['can_nang_kg'])} kg)")
    ts = {r["yeu_cau"]: cham_diem.tung_phan(con.execute(f"SELECT {SELECT_COLS}, l.x_res {FROM_JOIN} WHERE l.id = ?", (r["id"],)).fetchone()) for r in re_nhat}
    for phan, ten in (("cpu", "CPU thuộc dòng cao hơn"), ("gpu", "Card đồ họa mạnh hơn"), ("ram", "RAM nhiều hơn"), ("man", "Màn hình nét hơn")):
        thu = sorted(ts, key=lambda k: -ts[k][phan])
        if ts[thu[0]][phan] - ts[thu[1]][phan] > .08:
            res.tinh_san.append(f"{ten} (bản rẻ nhất): {thu[0]}")
    if not it.use_case:
        return
    muc, dat = _bac(replace(it, model_keywords=[]))[0], []
    for r in re_nhat:
        c, cp = _model_clause([r["yeu_cau"]], _kieu_khop(con, [r["yeu_cau"]], True))
        dk = " AND ".join(d.sql for d in muc) or "1=1"
        m = con.execute(f"SELECT {SELECT_COLS} {FROM_JOIN} WHERE {c} AND {dk} ORDER BY l.gia_vnd LIMIT 1", cp).fetchone()
        if m:
            dat.append(r["yeu_cau"])
            res.tinh_san.append(f"{r['yeu_cau']} đạt mức nên có cho {NHU_CAU[it.use_case]['ten']} từ bản giá {fmt_gia(m['gia_vnd'])}")
        else:
            res.tinh_san.append(f"{r['yeu_cau']} chưa đạt mức nên có cho {NHU_CAU[it.use_case]['ten']}: {_diem_thieu(con, r['id'], muc, c, cp)}")
    trong = cham_diem.TRONG_SO[it.use_case]
    chon = max(dat or ts, key=lambda k: sum(w * ts[k][p] for p, w in trong.items()))
    res.tinh_san.append(f"Hợp hơn cho {NHU_CAU[it.use_case]['ten']} theo quy tắc của hệ thống: {chon}"
                        + ("" if dat else " (dù chưa máy nào đạt đủ mức nên có)"))


def _diem_thieu(con, id_re_nhat: int, muc: list, dk_model: str, params: list) -> str:
    """Nói rõ điểm nào MỌI bản đều thiếu, điểm nào chỉ bản rẻ nhất thiếu, để AI không gán thiếu sót của một bản cho cả dòng máy."""
    cot = ", ".join(d.sql for d in muc)
    ban = {r[0]: r[1:] for r in map(tuple, con.execute(f"SELECT l.id, {cot} {FROM_JOIN} WHERE {dk_model}", params))}
    if len(ban) == 1:
        return ", ".join(d.thieu if x is not None else f"chưa có dữ liệu về {d.mo_ta}" for d, x in zip(muc, ban[id_re_nhat]) if not x)
    chung = [d.thieu for i, d in enumerate(muc) if all(x[i] == 0 for x in ban.values())]
    rieng = [d.thieu for d, x in zip(muc, ban[id_re_nhat]) if x == 0 and d.thieu not in chung]
    y = [f"cả {len(ban)} bản: {', '.join(chung)}" if chung else "không bản nào đạt đủ mọi mức cùng lúc"]
    return "; ".join(y + ([f"riêng bản rẻ nhất còn: {', '.join(rieng)}"] if rieng else []))


def _so(x: float) -> str:
    return f"{round(x, 2):g}".replace(".", ",")


def _chenh_lech(a: dict, b: dict) -> list[str]:
    """So hai bản RẺ NHẤT của hai máy. Code tính để AI không phải tự cộng trừ."""
    ta, tb = a["yeu_cau"], b["yeu_cau"]
    out = [f"Bản rẻ nhất: {ta} {a['gia_hien_thi']}, {tb} {b['gia_hien_thi']}"]
    d = a["gia_vnd"] - b["gia_vnd"]
    out.append("Hai bản này bằng giá" if d == 0 else f"{tb if d > 0 else ta} rẻ hơn {fmt_gia(abs(d))}")
    out.append(f"Mua cả hai bản này hết {fmt_gia(a['gia_vnd'] + b['gia_vnd'])}")
    if a["can_nang_kg"] and b["can_nang_kg"]:
        k = a["can_nang_kg"] - b["can_nang_kg"]
        nang = f"{ta} {_so(a['can_nang_kg'])} kg, {tb} {_so(b['can_nang_kg'])} kg"
        out.append(f"Cân nặng: {nang}, " + ("bằng nhau" if abs(k) < 0.005 else f"{tb if k > 0 else ta} nhẹ hơn {_so(abs(k))} kg"))
    return out


def _run_stats(con, it: Intent, res: SearchResult) -> None:
    where, params = _filter_clauses(it)
    where_sql = " AND ".join(where) or "1=1"
    if it.mo_rong:
        return _thong_ke_gia(con, where, params, it, res)
    cur = con.execute(
        f"SELECT h.ten_hang AS hang, COUNT(*) AS so_mau {FROM_JOIN} WHERE {where_sql} "
        "GROUP BY h.ten_hang ORDER BY so_mau DESC, h.ten_hang LIMIT 10", params)
    res.rows = [{"hang": r["hang"], "so_mau": r["so_mau"]} for r in cur]
    res.total = sum(r["so_mau"] for r in res.rows)


def _thong_ke_gia(con, where: list, params: list, it: Intent, res: SearchResult) -> None:
    """Đếm máy và tính giá thấp nhất, trung bình, cao nhất theo hãng. Số do SQL tính, AI chỉ đọc lại."""
    if it.model_keywords:
        c, cp = _model_clause(it.model_keywords, "phrase")
        where.append(c); params += cp
    where_sql = " AND ".join(where) or "1=1"
    so = "COUNT(*) AS n, COUNT(DISTINCT l.ten_model) AS m, MIN(l.gia_vnd) AS thap, AVG(l.gia_vnd) AS tb, MAX(l.gia_vnd) AS cao"
    tron = lambda v: fmt_gia(round(v / 10_000) * 10_000)
    cur = con.execute(f"SELECT h.ten_hang AS hang, {so} {FROM_JOIN} WHERE {where_sql} GROUP BY h.ten_hang ORDER BY n DESC, h.ten_hang", params)
    ds = [{"hang": r["hang"], "so_mau": r["n"], "gia_thap_nhat": fmt_gia(r["thap"]), "gia_trung_binh": tron(r["tb"]), "gia_cao_nhat": fmt_gia(r["cao"])} for r in cur]
    res.total = sum(r["so_mau"] for r in ds)
    res.rows = ds[:10]
    if not ds:
        return _goi_y_noi(con, it, res)
    r = con.execute(f"SELECT {so} {FROM_JOIN} WHERE {where_sql}", params).fetchone()
    res.tinh_san = [f"Tổng cộng {r['n']} cấu hình thuộc {r['m']} mẫu máy của {len(ds)} hãng",
                    f"Giá thấp nhất {fmt_gia(r['thap'])}, trung bình khoảng {tron(r['tb'])}, cao nhất {fmt_gia(r['cao'])}"]


def _kiem_bang_them(con, it: Intent, res: SearchResult) -> None:
    """Báo trước là tiêu chí này chỉ có dữ liệu cho một phần số máy. CSDL chưa có bảng thêm thì bỏ các tiêu chí đó."""
    can = [mo_ta for _, mo_ta, _ in _loc_them(it)] + ([{"pin": "dung lượng pin", "tan_so_quet": "tần số quét"}[it.sort_by]] if it.sort_by in ("pin", "tan_so_quet") else [])
    if not can:
        return
    n = chi_tiet.so_may(con)
    if n:
        tong = con.execute("SELECT COUNT(*) FROM laptop").fetchone()[0]
        res.notes.append(f"Tiêu chí {', '.join(can)} mới có dữ liệu cho {n} trên {tong} cấu hình nên chỉ tìm trong số đó")
        if it.sort_by == "pin":
            res.notes.append("Xếp theo dung lượng pin (Wh); số giờ dùng thật còn tùy độ sáng màn hình và việc đang làm")
    else:
        it.unsupported += can
        it.tan_so_quet_min = it.nang_cap_ram = it.den_ban_phim = None
        it.cong, it.tam_nen = [], None if it.tam_nen == "OLED" else it.tam_nen
        it.sort_by = None if it.sort_by in ("pin", "tan_so_quet") else it.sort_by


def run_intent(con: sqlite3.Connection, it: Intent) -> SearchResult:
    res = SearchResult(kind=it.intent)
    if it.mo_rong and it.intent in ("search", "stats"):
        _kiem_bang_them(con, it, res)
    if it.unknown_brands:
        res.notes.append("Hãng không có trong CSDL: " + ", ".join(it.unknown_brands) + ".")
        if not it.hang:
            return res                     # chỉ hỏi hãng không tồn tại -> không có kết quả
    if it.intent == "compare":
        _run_compare(con, it, res)
    elif it.intent == "stats":
        _run_stats(con, it, res)
    else:
        _run_search(con, it, res)
    if it.mo_rong and it.chi_tiet and it.intent != "stats":
        # hỏi "có cổng HDMI không" khi đang xem danh sách thì chỉ cần cho các máy đầu bảng
        chi_tiet.gan(con, res.rows if it.model_keywords or it.intent == "compare" else res.rows[:5], it.chi_tiet)
    return res
