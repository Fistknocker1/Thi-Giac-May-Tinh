"""Đối chiếu đáp án chuẩn của 30 câu kiểm thử với CSDL và kho kiến thức. Không gọi AI, không cần key.

Chạy (trong thư mục backend):   python -m tools.kiem_tra_testset
"""
import json
import sqlite3
import sys
from pathlib import Path

from app import rag
from app.config import PROJECT_DIR, get_settings

DE = PROJECT_DIR / "danh_gia" / "testset_v1.json"


def kiem_tra(path: Path = DE) -> list[str]:
    """Trả về danh sách lỗi; rỗng nghĩa là mọi đáp án đều có thật trong dữ liệu."""
    cau, loi = json.loads(Path(path).read_text(encoding="utf-8"))["cau"], []
    con = sqlite3.connect(get_settings().db_path.resolve().as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    doan = {c.id: c.noi_dung for c in rag.load_chunks()}
    if [c["id"] for c in cau] != list(range(1, 31)):
        loi.append("Đề phải đủ 30 câu, đánh số 1-30 đúng thứ tự")
    for c in cau:
        for i in c["nguon_id"]:
            co = i in doan if i.startswith("KT") else con.execute("SELECT 1 FROM laptop WHERE id=?", (i[2:],)).fetchone()
            if not co:
                loi.append(f"Câu {c['id']}: nguồn {i} không tồn tại")
        for d in c["doi_chieu"]:
            if "sql" in d:
                that = [list(r) for r in con.execute(d["sql"])]
                if that != d["ket_qua"]:
                    loi.append(f"Câu {c['id']}: CSDL trả {that}, đáp án ghi {d['ket_qua']}")
            elif "may" in d:
                r = con.execute("SELECT * FROM laptop WHERE id=?", (d["may"],)).fetchone()
                loi += [f"Câu {c['id']}: máy {d['may']} cột {k} là {r[k]!r}, đáp án ghi {v!r}"
                        for k, v in d.items() if k != "may" and r[k] != v]
            else:
                loi += [f"Câu {c['id']}: đoạn {d['doan']} không có câu '{s}'" for s in d["co_cau"] if s not in doan.get(d["doan"], "")]
    con.close()
    return loi


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    loi = kiem_tra()
    print("\n".join(loi) or "Đạt: 30 câu, mọi đáp án chuẩn khớp với dữ liệu.")
    sys.exit(1 if loi else 0)
