"""
run_queries.py : chạy các câu truy vấn trong queries.sql trên laptop.db và in kết quả.

Cách chạy (trong thư mục 02_Data, sau khi đã chạy load_data.py):
    python run_queries.py

Muốn thử câu truy vấn của riêng bạn: sửa/thêm vào queries.sql rồi chạy lại.
Mỗi câu phải bắt đầu bằng 1 dòng chú thích '-- Truy vấn ...' và kết thúc bằng dấu ';'.
"""
import sqlite3
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "laptop.db"
SQL_PATH = BASE_DIR / "queries.sql"


def in_bang(cot, dong):
    if not dong:
        print("  (không có dòng nào)")
        return
    dong = [["NULL" if x is None else (f"{x:,}" if isinstance(x, int) and x > 100000 else str(x))
             for x in r] for r in dong]
    rong = [max(len(str(c)), *(min(len(r[i]), 45) for r in dong)) for i, c in enumerate(cot)]
    cat = lambda s, w: (s if len(s) <= w else s[: w - 1] + "…").ljust(w)
    print("  " + " | ".join(cat(str(c), rong[i]) for i, c in enumerate(cot)))
    print("  " + "-+-".join("-" * w for w in rong))
    for r in dong:
        print("  " + " | ".join(cat(r[i], rong[i]) for i in range(len(cot))))


def main():
    if not DB_PATH.exists():
        sys.exit("Chưa có laptop.db. Hãy chạy `python load_data.py` trước.")
    con = sqlite3.connect(DB_PATH)
    for khoi in SQL_PATH.read_text(encoding="utf-8").split(";"):
        khoi = khoi.strip()
        if not khoi:
            continue
        tieu_de = khoi.splitlines()[0].lstrip("- ").strip()
        print(f"\n=== {tieu_de} ===")
        cur = con.execute(khoi)
        in_bang([d[0] for d in cur.description], cur.fetchall())
    con.close()


if __name__ == "__main__":
    main()
