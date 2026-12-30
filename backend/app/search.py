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
MAY_TOI_THIEU = 3      # có ít hơn số mẫu này đủ mức thì lấy thêm máy gần đạt


def _bac(it: "Intent") -> list[list[DieuKien]]:
    """Các bậc điều kiện của nhu cầu, đã bỏ những thông số khách tự nêu."""
    khach_neu = {t for t, co in {
        "ram": it.ram_min is not None, "ssd": it.ssd_min_gb is not None, "can_nang": it.can_nang_max is not None,
        "card": it.gpu_roi is not None or it.gpu_keyword, "cpu": it.cpu_keyword, "he_dieu_hanh": it.he_dieu_hanh}.items() if co}
    return [[d for d in bac if d.truong not in khach_neu] for bac in USE_CASE_RULES[it.use_case]["bac"]]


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
    s, muc = loi_khach.lower(), {d.sql for bac in USE_CASE_RULES[it.use_case]["bac"] for d in bac}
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


def normalize_intent(raw: dict, brands: list[str]) -> Intent:
    """Kiểm tra & làm sạch JSON do AI trả về. Giá trị lạ -> bỏ, không bao giờ tin tuyệt đối."""
    raw = raw if isinstance(raw, dict) else {}
    it = Intent()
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
    it.use_case = raw.get("use_case") if raw.get("use_case") in USE_CASE_RULES else None
    it.sort_by = raw.get("sort_by") if raw.get("sort_by") in SORT_COLUMNS else None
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
    return it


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
    )


# ------------------------------------------------------------------ MÔ TẢ BỘ LỌC (tiếng Việt)
def _trieu(v: int) -> str:
    x = v / 1_000_000
    return f"{int(x)} triệu" if x == int(x) else f"{x:.1f}".replace(".", ",") + " triệu"


def fmt_gia(v) -> str | None:
    return None if v is None else f"{int(v):,}".replace(",", ".") + "đ"


def describe_filters(it: Intent) -> str:
    p = []
    if it.model_keywords:
        p.append("model: " + ", ".join(it.model_keywords))
    if it.hang:
        p.append("hãng " + " hoặc ".join(it.hang))
    if it.unknown_brands:
        p.append("hãng " + ", ".join(it.unknown_brands))
    if it.gia_min is not None and it.gia_max is not None:
        p.append(f"giá từ {_trieu(it.gia_min)} đến {_trieu(it.gia_max)}")
    elif it.gia_max is not None:
        p.append(f"giá dưới {_trieu(it.gia_max)}")
    elif it.gia_min is not None:
        p.append(f"giá từ {_trieu(it.gia_min)} trở lên")
    if it.ram_min:
        p.append(f"RAM từ {it.ram_min}GB")
    if it.ssd_min_gb:
        p.append(f"SSD từ {it.ssd_min_gb}GB")
    if it.inch_min is not None or it.inch_max is not None:
        p.append(f"màn hình {it.inch_min or ''}-{it.inch_max or ''} inch".replace("--", "-"))
    if it.can_nang_max is not None:
        p.append(f"nặng dưới {str(it.can_nang_max).replace('.', ',')} kg")
    if it.gpu_roi is not None:
        p.append("có card đồ họa rời" if it.gpu_roi else "không có card rời")
    if it.cam_ung is not None:
        p.append("có cảm ứng" if it.cam_ung else "không cảm ứng")
    if it.he_dieu_hanh:
        p.append(f"hệ điều hành {it.he_dieu_hanh}")
    if it.cpu_keyword:
        p.append(f"CPU chứa '{it.cpu_keyword}'")
    if it.gpu_keyword:
        p.append(f"card đồ họa {it.gpu_keyword}")
    if it.use_case:
        ten = USE_CASE_RULES[it.use_case]["ten"]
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
    if it.use_case and nhu_cau:
        where.append(_bac_sql(_bac(it)[0]))
    return where, params


def _model_clause(keywords: list[str], mode: str):
    """mode='phrase': tên model chứa nguyên cụm. mode='tokens': mỗi từ phải xuất hiện (ở tên model hoặc hãng)."""
    parts, params = [], []
    for kw in keywords:
        kw = kw.lower()
        if mode == "phrase":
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


def _order_by(it: Intent) -> str:
    sort_by, direction = it.sort_by, it.sort_dir
    if sort_by is None:
        # Gợi ý theo nhu cầu + ngân sách: ưu tiên máy gần ngân sách nhất (thường mạnh nhất trong tầm giá)
        sort_by, direction = ("gia", "desc") if (it.use_case and it.gia_max is not None) else ("gia", "asc")
    col = SORT_COLUMNS[sort_by]                      # whitelist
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
    goi_y: dict | None = None                       # máy rẻ nhất đủ mức cho nhu cầu nhưng vượt ngân sách
    da_het: bool = False                           # có máy phù hợp nhưng khách đã xem hết
    tinh_san: list = field(default_factory=list)   # phép cộng, trừ do CODE làm; AI chỉ đọc lại


def present_row(r: sqlite3.Row) -> dict:
    """Chuyển 1 dòng CSDL thành dict gọn, dễ đọc, kèm các chuỗi đã định dạng sẵn."""
    storage = []
    if r["ssd_gb"]:
        storage.append(f"SSD {r['ssd_gb']}GB")
    if r["hdd_gb"]:
        storage.append(f"{r['hdd_gb']}GB (không phải SSD)")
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
    if it.model_keywords and it.gia_max is not None and not res.fuzzy:
        for r in res.rows:
            du = it.gia_max - r["gia_vnd"]
            r["so_voi_ngan_sach"] = f"đủ tiền, dư {fmt_gia(du)}" if du >= 0 else f"thiếu {fmt_gia(-du)}"


def _tim(con, it: Intent, res: SearchResult) -> None:
    kws = it.model_keywords
    bac = _bac(it) if it.use_case else []            # hỏi đích danh một máy: chỉ dùng để nhắc điểm chưa đạt, không lọc
    base_where, base_params = _filter_clauses(it, nhu_cau=False)
    modes = ["phrase", "tokens"] if kws else [None]

    def dem(sql, params):
        return con.execute(f"SELECT COUNT(*), COUNT(DISTINCT l.ten_model) {FROM_JOIN} WHERE {sql}", params).fetchone()

    for mode in modes:
        where, params = list(base_where), list(base_params)
        if kws:
            c, cp = _model_clause(kws, mode)
            where.append(c); params += cp
        if it.sort_by == "can_nang":
            where.append("l.can_nang_kg IS NOT NULL")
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
        fetch = it.limit if kws else total if it.bo_qua or it.noi_long else min(it.limit * 8, 80)
        dat = "".join(f", {d.sql} AS dat{i}" for i, d in enumerate(bac[0])) if bac else ""
        dat += f", {hang_bac or 0} AS bac"
        cur = con.execute(
            f"SELECT {SELECT_COLS}{dat} {FROM_JOIN} WHERE {where_sql} ORDER BY {hang_bac + ', ' if hang_bac else ''}{_order_by(it)} LIMIT ?", params + [fetch])
        seen = set()
        for r in cur:
            if not kws:                   # liệt kê/gợi ý: mỗi model chỉ lấy 1 cấu hình tốt nhất
                if r["ten_model"] in seen:
                    continue
                seen.add(r["ten_model"])
            d = present_row(r)
            chua = [x.thieu if r[f"dat{i}"] is not None else f"chưa có dữ liệu để biết có đạt mức '{x.mo_ta}'"
                    for i, x in enumerate(bac[0]) if not r[f"dat{i}"]] if bac else []
            if it.noi_long and r["bac"] == len(bac) - 1 and "bac_cuoi" in USE_CASE_RULES[it.use_case]:
                chua.append(USE_CASE_RULES[it.use_case]["bac_cuoi"])
            if chua:
                d["chua_dat"] = ", ".join(chua)
            res.rows.append(d)
            if len(res.rows) >= it.limit:
                break
    if bac and not kws and (it.noi_long or not total):
        _ghi_chu_nhu_cau(con, it, res, du_muc)


def _ghi_chu_nhu_cau(con, it: Intent, res: SearchResult, du_muc: int) -> None:
    """Nói thẳng vì sao máy chưa thật hợp nhu cầu, và cần thêm bao nhiêu tiền để có máy đủ mức."""
    luat = USE_CASE_RULES[it.use_case]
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
    if r:
        m = res.goi_y = present_row(r)
        card = f"card {m['gpu']}, " if m["card_roi"] == "Có" else ""
        res.notes.append(f"Nếu thêm {fmt_gia(m['gia_vnd'] - it.gia_max)} thì có {m['ten_model']} đủ mức nên có: "
                         f"{m['cpu']}, {card}RAM {m['ram_gb']}GB, giá {m['gia_hien_thi']}.")


def _run_compare(con, it: Intent, res: SearchResult) -> None:
    re_nhat = []
    for kw in it.model_keywords[:3]:
        found, fuzzy = [], False
        for mode in ("phrase", "tokens"):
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
            d = present_row(r)
            d["yeu_cau"] = kw
            res.rows.append(d)
            if r is found[0] and not fuzzy:
                re_nhat.append(d)
    res.total = len(res.rows)
    if len(re_nhat) == 2:
        res.tinh_san = _chenh_lech(*re_nhat)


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
    cur = con.execute(
        f"SELECT h.ten_hang AS hang, COUNT(*) AS so_mau {FROM_JOIN} WHERE {where_sql} "
        "GROUP BY h.ten_hang ORDER BY so_mau DESC, h.ten_hang LIMIT 10", params)
    res.rows = [{"hang": r["hang"], "so_mau": r["so_mau"]} for r in cur]
    res.total = sum(r["so_mau"] for r in res.rows)


def run_intent(con: sqlite3.Connection, it: Intent) -> SearchResult:
    res = SearchResult(kind=it.intent)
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
    return res
