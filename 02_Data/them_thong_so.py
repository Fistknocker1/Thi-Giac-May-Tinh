"""
them_thong_so.py : thêm BẢNG MỚI `thong_so_them` (pin, cổng, tần số quét, khe RAM, Wi-Fi, bảo hành...) vào laptop.db.

Cách chạy (trong thư mục 02_Data):
    python them_thong_so.py

  * Không đụng tới bảng `laptop` và `hang`: chạy xong tự đối chiếu, khác một ô là hủy toàn bộ.
  * Chỉ 200 máy thêm ngày 27/12/2026 có thông tin này. Máy cũ không có dòng nào trong bảng mới.
  * Có bản ghi gốc trong raw/ thì tách lại file clean/thong_so_them.csv; không có thì nạp thẳng từ file CSV đó.
  * Chạy lại bao nhiêu lần cũng ra cùng kết quả.
"""
import csv
import html
import json
import re
import shutil
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "laptop.db"
BACKUP_PATH = BASE_DIR / "laptop_sao_luu.db"
RAW_PATH = BASE_DIR / "raw" / "cellphones_2026-12-27.json"
CSV_PATH = BASE_DIR / "clean" / "thong_so_them.csv"

COT = {"tan_so_quet_hz": "INTEGER", "tam_nen": "TEXT", "do_sang_nit": "INTEGER", "mau_sac_man_hinh": "TEXT", "pin": "TEXT", "pin_wh": "REAL",
       "cong_ket_noi": "TEXT", "khe_ram": "TEXT", "nang_cap_ram": "INTEGER", "wifi": "TEXT", "bluetooth": "TEXT", "webcam": "TEXT",
       "den_ban_phim": "TEXT", "chat_lieu": "TEXT", "kich_thuoc": "TEXT", "bao_hanh": "TEXT"}
TAO_BANG = ("CREATE TABLE IF NOT EXISTS thong_so_them (laptop_id INTEGER PRIMARY KEY REFERENCES laptop(id), "
            + ", ".join(f"{c} {k}" for c, k in COT.items()) + ")")


def sach(s) -> str:
    """Bỏ thẻ HTML, mỗi dòng gốc cách nhau bằng dấu chấm phẩy."""
    s = re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>", "\n", html.unescape(str(s or "")), flags=re.I))
    dong = [re.sub(r"\s+", " ", d).strip(" .;-") for d in s.replace("\u2011", "-").split("\n")]
    return "; ".join(d for d in dong if d)


def so_dau(mau: str, s: str):
    m = re.search(mau, s, flags=re.I)
    return float(m[1].replace(",", ".")) if m else None


def nang_cap_ram(khe: str, loai: str):
    """1 = lắp thêm hoặc thay được, 0 = hàn chết. Nguồn không nói rõ thì để trống, không đoán."""
    k = f"{khe} {loai}".lower()
    if re.search(r"không nâng cấp|không thể nâng cấp", k):
        return 0
    if re.search(r"có thể nâng cấp|nâng cấp tối đa|khe trống|\d\s*khe|so-?dimm", k):
        return 1
    if re.search(r"on\s*-?board|soldered|hàn|lpddr", k):
        return 0
    return None


def tach_mot_may(a: dict) -> dict:
    man, pin, khe, loai = sach(a.get("display_type")), sach(a.get("battery")), sach(a.get("laptop_so_khe_ram")), sach(a.get("laptop_loai_ram"))
    hz = so_dau(r"(\d{2,3})\s*hz", sach(a.get("laptop_tan_so_quet"))) or so_dau(r"(\d{2,3})\s*hz", sach(a.get("additional_information"))) or so_dau(r"(\d{2,3})\s*hz", man)
    nit = so_dau(r"độ sáng\s*(?:tối đa\s*)?(\d{3,4})\s*nit", man) or so_dau(r"(\d{3,4})\s*nit", man)
    mau = re.search(r"\d{2,3}\s*%\s*(?:DCI-?P3|sRGB|NTSC|Adobe RGB)|(?:DCI-?P3|sRGB|NTSC)\s*\d{2,3}\s*%", man, flags=re.I)
    wh = so_dau(r"(\d{2,3}(?:[.,]\d+)?)\s*(?:whrs?|wh|watt.?giờ)", pin)
    den, vo = sach(a.get("laptop_loai_den_ban_phim")), sach(a.get("laptop_chat_lieu"))
    return {
        "tan_so_quet_hz": int(hz) if hz else None, "tam_nen": sach(a.get("laptop_tam_nen_man_hinh")).replace("Tấm nền ", "").replace("Oled", "OLED") or None,
        "do_sang_nit": int(nit) if nit else None, "mau_sac_man_hinh": mau[0] if mau else None,
        "pin": pin or None, "pin_wh": wh, "cong_ket_noi": sach(a.get("ports_slots")) or None,
        "khe_ram": "; ".join(x for x in (khe, loai) if x) or None, "nang_cap_ram": nang_cap_ram(khe, loai),
        "wifi": sach(a.get("wlan")) or None, "bluetooth": sach(a.get("bluetooth")) or None, "webcam": sach(a.get("laptop_camera_webcam")) or None,
        "den_ban_phim": {"Không": "Không có đèn nền", "Có": "Có đèn nền"}.get(den, den) or None, "chat_lieu": vo or None,
        "kich_thuoc": sach(a.get("dimensions")) or None, "bao_hanh": sach(a.get("warranty_information")) or None}


def tach() -> None:
    goc = json.loads(RAW_PATH.read_text(encoding="utf-8"))
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, ["nguon_url", *COT])
        w.writeheader()
        for slug, trang in goc.items():
            a = trang["general"]["attributes"]
            w.writerow({"nguon_url": f"https://cellphones.com.vn/{a.get('url_path') or slug}", **tach_mot_may(a)})


def nap(con: sqlite3.Connection) -> tuple[int, int]:
    """Trả về (số máy có thông số thêm, số dòng CSV không khớp máy nào)."""
    cu = [con.execute(f"SELECT * FROM {b} ORDER BY id").fetchall() for b in ("laptop", "hang")]
    ma = dict(con.execute("SELECT nguon_url, id FROM laptop WHERE nguon_url LIKE 'http%.html'"))
    n = la = 0
    with con:
        con.execute(TAO_BANG)
        con.execute("DELETE FROM thong_so_them")          # chỉ xóa bảng do chính file này tạo
        with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r["nguon_url"] not in ma:
                    la += 1
                    continue
                gt = [None if r[c] == "" else int(float(r[c])) if k == "INTEGER" else float(r[c]) if k == "REAL" else r[c] for c, k in COT.items()]
                con.execute(f"INSERT INTO thong_so_them (laptop_id, {', '.join(COT)}) VALUES (?{', ?' * len(COT)})", [ma[r["nguon_url"]], *gt])
                n += 1
        if [con.execute(f"SELECT * FROM {b} ORDER BY id").fetchall() for b in ("laptop", "hang")] != cu:
            raise RuntimeError("Dữ liệu cũ bị thay đổi, đã hủy.")
        if con.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("Lỗi khóa ngoại, đã hủy.")
    return n, la


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not DB_PATH.exists():
        sys.exit("Không tìm thấy laptop.db. Hãy chạy python load_data.py trước.")
    if RAW_PATH.exists():
        tach()
    shutil.copy2(DB_PATH, BACKUP_PATH)
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA foreign_keys = ON")
    n, la = nap(con)
    print(f"Bảng thong_so_them: {n} máy" + (f", {la} dòng không khớp máy nào" if la else ""))
    for c in COT:
        print(f"  {c:18s} có dữ liệu: {con.execute(f'SELECT COUNT({c}) FROM thong_so_them').fetchone()[0]}")
    con.close()


if __name__ == "__main__":
    main()
