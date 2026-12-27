"""
them_du_lieu.py : CHỈ THÊM máy mới vào laptop.db từ các file CSV trong thư mục bo_sung/.

Cách chạy (trong thư mục 02_Data):
    python them_du_lieu.py

  * Không sửa, không xóa dòng cũ, không đổi cột.
  * Chạy lại bao nhiêu lần cũng được: máy đã có (cùng nguon_url) thì bỏ qua.
  * Trước khi thêm máy mới, tự sao lưu CSDL ra laptop_sao_luu.db.
  * Thêm xong tự đối chiếu: nếu dòng cũ thay đổi dù chỉ một ô thì hủy toàn bộ.
"""
import csv
import shutil
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "laptop.db"
BACKUP_PATH = BASE_DIR / "laptop_sao_luu.db"
CSV_DIR = BASE_DIR / "bo_sung"

SO_NGUYEN = {"x_res", "y_res", "cam_ung", "ips", "gpu_roi", "ram_gb", "ssd_gb", "hdd_gb", "tong_dung_luong_gb", "gia_vnd"}
SO_THUC = {"man_hinh_inch", "ppi", "can_nang_kg"}


def gia_tri(cot: str, chu: str):
    """Ô trống -> NULL (chưa có dữ liệu)."""
    chu = chu.strip()
    if chu == "":
        return None
    return int(chu) if cot in SO_NGUYEN else float(chu) if cot in SO_THUC else chu


def co_may_moi(con: sqlite3.Connection) -> bool:
    da_co = {r[0] for r in con.execute("SELECT nguon_url FROM laptop")}
    for path in CSV_DIR.glob("*.csv"):
        with path.open(encoding="utf-8-sig", newline="") as f:
            if any(r["nguon_url"] not in da_co for r in csv.DictReader(f)):
                return True
    return False


def them(con: sqlite3.Connection) -> tuple[int, int]:
    """Trả về (số máy đã thêm, số máy bỏ qua vì đã có)."""
    cot_bang = [r[1] for r in con.execute("PRAGMA table_info(laptop)")]
    da_co = {r[0] for r in con.execute("SELECT nguon_url FROM laptop")}
    max_id = con.execute("SELECT COALESCE(MAX(id), 0) FROM laptop").fetchone()[0]
    truoc = con.execute("SELECT * FROM laptop ORDER BY id").fetchall()
    hang_truoc = con.execute("SELECT * FROM hang ORDER BY id").fetchall()

    n_them = n_bo_qua = 0
    with con:                                        # có lỗi ở giữa thì tự hoàn tác tất cả
        for path in sorted(CSV_DIR.glob("*.csv")):
            with path.open(encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    if r["nguon_url"] in da_co:
                        n_bo_qua += 1
                        continue
                    da_co.add(r["nguon_url"])
                    hang = r.pop("hang")
                    con.execute("INSERT OR IGNORE INTO hang (ten_hang) SELECT ? WHERE NOT EXISTS "
                                "(SELECT 1 FROM hang WHERE ten_hang = ?)", (hang, hang))
                    hang_id = con.execute("SELECT id FROM hang WHERE ten_hang = ?", (hang,)).fetchone()[0]
                    cot = [c for c in cot_bang if c in r]         # chỉ dùng tên cột có thật trong bảng
                    con.execute(f"INSERT INTO laptop (hang_id, {', '.join(cot)}) VALUES (?{', ?' * len(cot)})",
                                [hang_id] + [gia_tri(c, r[c]) for c in cot])
                    n_them += 1
        if con.execute("SELECT * FROM laptop WHERE id <= ? ORDER BY id", (max_id,)).fetchall() != truoc:
            raise RuntimeError("Dòng cũ bị thay đổi, đã hủy việc thêm dữ liệu.")
        if con.execute("SELECT * FROM hang ORDER BY id").fetchall()[:len(hang_truoc)] != hang_truoc:
            raise RuntimeError("Bảng hãng cũ bị thay đổi, đã hủy việc thêm dữ liệu.")
        if con.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("Lỗi khóa ngoại, đã hủy việc thêm dữ liệu.")
    return n_them, n_bo_qua


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not DB_PATH.exists():
        sys.exit("Không tìm thấy laptop.db. Hãy chạy python load_data.py trước.")
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA foreign_keys = ON")
    cu = con.execute("SELECT COUNT(*) FROM laptop").fetchone()[0]
    if not co_may_moi(con):                          # không ghi đè bản sao lưu khi chẳng có gì để thêm
        con.close()
        print(f"Không có máy mới để thêm. CSDL vẫn có {cu} máy.")
        return
    shutil.copy2(DB_PATH, BACKUP_PATH)
    n_them, n_bo_qua = them(con)
    moi = con.execute("SELECT COUNT(*) FROM laptop").fetchone()[0]
    con.close()
    print(f"Trước: {cu} máy | Thêm: {n_them} | Bỏ qua vì đã có: {n_bo_qua} | Bây giờ: {moi} máy")
    print(f"Dữ liệu cũ còn nguyên. Bản sao lưu: {BACKUP_PATH.name}")


if __name__ == "__main__":
    main()
