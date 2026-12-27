"""Kết nối CSDL ở chế độ CHỈ ĐỌC. Dù có lỗi bảo mật ở chỗ khác, chatbot cũng không thể sửa/xóa dữ liệu."""
from __future__ import annotations

import sqlite3
from pathlib import Path


def connect(db_path: Path) -> sqlite3.Connection:
    db_path = Path(db_path)
    if not db_path.exists():
        raise FileNotFoundError(
            f"Không tìm thấy CSDL tại {db_path}. Hãy chạy `python load_data.py` trong thư mục 02_Data trước."
        )
    con = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def list_brands(con: sqlite3.Connection) -> list[str]:
    return [r["ten_hang"] for r in con.execute("SELECT ten_hang FROM hang ORDER BY ten_hang")]


def get_meta(con: sqlite3.Connection) -> dict:
    """Nguồn và ngày thu thập dữ liệu (để chatbot nói 'giá tham khảo tại ngày ...')."""
    r = con.execute(
        "SELECT COUNT(*) AS n, MIN(nguon_url) AS nguon, MIN(ngay_thu_thap) AS cu, "
        "MAX(ngay_thu_thap) AS moi FROM laptop"
    ).fetchone()
    return {"so_laptop": r["n"], "nguon": r["nguon"], "ngay_thu_thap": r["cu"], "ngay_moi_nhat": r["moi"]}


def get_dates(con: sqlite3.Connection, ids: list[int]) -> dict:
    """Ngày thu thập cũ nhất và mới nhất của ĐÚNG các máy sắp hiển thị (dữ liệu được bổ sung theo nhiều đợt)."""
    marks = ",".join("?" * len(ids))
    r = con.execute(f"SELECT MIN(ngay_thu_thap) AS cu, MAX(ngay_thu_thap) AS moi FROM laptop WHERE id IN ({marks})",
                    ids).fetchone()
    return {"ngay_thu_thap": r["cu"], "ngay_moi_nhat": r["moi"]}
