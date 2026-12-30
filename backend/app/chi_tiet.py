"""Thông số thêm của máy (pin, cổng, tần số quét, khe RAM, bảo hành...), nằm ở bảng `thong_so_them`.

Chỉ các máy thêm từ ngày 27/12/2026 có bảng này. Máy cũ không có dòng nào: phải nói "chưa có dữ liệu", không đoán.
CODE nhận ra khách hỏi thông số nào từ chính câu hỏi, không trông vào AI.
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata

BANG = "thong_so_them"
# nhóm -> (các cột cần lấy, cách khách hay gọi)
NHOM = {
    "pin": (("pin",), r"(?<!\w)pin(?!\w)|sạc|battery"),
    "cong": (("cong_ket_noi",), r"cổng|hdmi|usb|type[- ]?c(?!\w)|thunderbolt|displayport|(?<!\w)lan(?!\w)|rj-?45|jack|tai nghe|thẻ nhớ|đọc thẻ"),
    "tan_so_quet": (("tan_so_quet_hz",), r"(?<![a-z])hz(?!\w)|hertz|tần số quét"),
    "tam_nen": (("tam_nen", "do_sang_nit", "mau_sac_man_hinh"), r"oled|(?<!\w)ips(?!\w)|tấm nền|độ sáng|(?<!\w)nits?(?!\w)|srgb|dci|ntsc|độ phủ màu|chuẩn màu"),
    "khe_ram": (("khe_ram", "nang_cap_ram"), r"nâng cấp|nâng ram|khe ram|(?:gắn|lắp|cắm) thêm|thêm ram|on-?board|hàn chết"),
    "wifi": (("wifi", "bluetooth"), r"wi-?fi|bluetooth"),
    "webcam": (("webcam",), r"webcam|camera"),
    "ban_phim": (("den_ban_phim",), r"bàn phím|đèn phím|(?:đèn|led) (?:nền )?phím|phím số|numpad"),
    "chat_lieu": (("chat_lieu",), r"(?<!\w)vỏ(?!\w)|chất liệu|nhôm|kim loại"),
    "kich_thuoc": (("kich_thuoc",), r"kích thước|độ dày|(?:dày|mỏng) (?:bao nhiêu|mấy)"),
    "bao_hanh": (("bao_hanh",), r"bảo hành"),
}
_DAY_DU = re.compile(r"thông số|cấu hình (?:chi tiết|đầy đủ|cụ thể)|chi tiết", re.I)
_BO_DAY_DU = ("tan_so_quet", "tam_nen", "pin", "cong", "khe_ram", "bao_hanh")
NHAN = {"pin": "pin", "cong_ket_noi": "cổng kết nối", "tan_so_quet_hz": "tần số quét (Hz)", "tam_nen": "tấm nền", "do_sang_nit": "độ sáng (nit)",
        "mau_sac_man_hinh": "độ phủ màu", "khe_ram": "khe RAM", "nang_cap_ram": "nâng cấp được RAM", "wifi": "Wi-Fi", "bluetooth": "Bluetooth",
        "webcam": "webcam", "den_ban_phim": "bàn phím", "chat_lieu": "chất liệu vỏ", "kich_thuoc": "kích thước", "bao_hanh": "bảo hành"}
CHUA_CO = "chưa có dữ liệu"

# Điều kiện lọc trên bảng này. Chuỗi SQL cố định trong code, không chứa chữ của khách.
CONG = {"HDMI": ("hdmi",), "LAN": ("rj-45", "rj45", "ethernet", "lan ("), "Thunderbolt": ("thunderbolt",), "USB-C": ("usb-c", "type-c", "type c"),
        "USB-A": ("usb-a", "type-a", "type a"), "thẻ nhớ": ("thẻ", "sdxc", "microsd", "sd card"), "jack tai nghe": ("tai nghe", "3.5", "3,5")}
SQL_DEN_PHIM = ("(den_ban_phim LIKE '%đèn%' OR den_ban_phim LIKE '%RGB%' OR den_ban_phim LIKE '%backlit%') "
                "AND den_ban_phim NOT LIKE '%Không có%' AND den_ban_phim NOT LIKE 'không%'")


def sql_cong(ten: str) -> str:
    return "(" + " OR ".join(f"cong_ket_noi LIKE '%{x}%'" for x in CONG[ten]) + ")"


def co_bang(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (BANG,)).fetchone() is not None


def so_may(con: sqlite3.Connection) -> int:
    return con.execute(f"SELECT COUNT(*) FROM {BANG}").fetchone()[0] if co_bang(con) else 0


def ma_co_them(con: sqlite3.Connection, rows: list[dict]) -> set:
    """Mã những máy trong `rows` có thông số thêm, để chỉ gợi ý câu hỏi trả lời được."""
    ma = [r["id"] for r in rows if r.get("id")]
    if not ma or not co_bang(con):
        return set()
    return {r[0] for r in con.execute(f"SELECT laptop_id FROM {BANG} WHERE laptop_id IN ({','.join('?' * len(ma))})", ma)}


def _nhom(cau: str) -> list[str]:
    cau = unicodedata.normalize("NFC", cau).lower()
    return [k for k, (_, rx) in NHOM.items() if re.search(rx, cau)]


def khach_hoi(message: str) -> list[str]:
    """Các nhóm thông số khách nhắc tới trong câu."""
    return _nhom(message) or (list(_BO_DAY_DU) if _DAY_DU.search(unicodedata.normalize("NFC", message)) else [])


def tra_loi_duoc(muc: str) -> bool:
    """Mục AI xếp vào 'chưa có dữ liệu' nhưng thật ra nằm trong bảng này."""
    return bool(_nhom(muc))


def gan(con: sqlite3.Connection, rows: list[dict], nhom: list[str]) -> None:
    """Gắn thêm r['thong_so_them'] cho từng máy. Các bản giống hệt bản đầu thì ghi ngắn lại cho đỡ tốn token."""
    cot = [c for k in nhom for c in NHOM[k][0]]
    ma = [r["id"] for r in rows if r.get("id")]
    if not cot or not ma:
        return
    co = {}
    if co_bang(con):
        for r in con.execute(f"SELECT laptop_id, {', '.join(cot)} FROM {BANG} WHERE laptop_id IN ({','.join('?' * len(ma))})", ma):
            co[r["laptop_id"]] = {NHAN[c]: _hien(c, r[c]) for c in cot}
    dau: dict = {}
    for r in rows:
        t = co.get(r.get("id"))
        if t is not None and dau.get(r["ten_model"]) == t:
            r["thong_so_them"] = "giống bản trên"
        else:
            r["thong_so_them"] = t or {", ".join(NHAN[c] for c in cot): CHUA_CO}
            dau.setdefault(r["ten_model"], t)


def _hien(cot: str, v):
    if v is None:
        return CHUA_CO
    return ("có" if v else "không") if cot == "nang_cap_ram" else v


def thanh_chu(t) -> str:
    return t if isinstance(t, str) else "; ".join(f"{k}: {v}" for k, v in t.items())
