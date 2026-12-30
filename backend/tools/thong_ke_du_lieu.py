"""Xuất dữ liệu đã làm sạch kèm metadata và bảng thống kê dữ liệu cho báo cáo. Không gọi AI.

Chạy (trong thư mục backend):   python -m tools.thong_ke_du_lieu
Tạo: 02_Data/clean/laptop.csv, 02_Data/clean/metadata.csv, 02_Data/clean/THONG_KE.md
"""
import csv
import json
import sqlite3
import sys
from collections import Counter

from app import rag
from app.config import PROJECT_DIR, get_settings
from tools.do_token import make_counter
from tools.kiem_tra_testset import DE, kiem_tra

CLEAN = PROJECT_DIR / "02_Data" / "clean"
PHAM_VI = ("Chatbot trả lời câu hỏi về giá tham khảo, cấu hình, so sánh và cách chọn laptop bán ở Việt Nam, "
           "dành cho sinh viên và người mua phổ thông.")
NHOM = """CASE WHEN l.gpu_roi = 1 THEN 'Laptop có card rời'
               WHEN l.can_nang_kg <= 1.5 THEN 'Laptop mỏng nhẹ (từ 1,5 kg trở xuống)'
               ELSE 'Laptop phổ thông' END"""
META = ["id", "title", "source_url", "topic", "year", "updated_at"]
vn = lambda x: f"{x:,}".replace(",", ".")


def ghi(path, cot, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([cot, *rows])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    s = get_settings()
    con = sqlite3.connect(s.db_path.resolve().as_uri() + "?mode=ro", uri=True)
    cur = con.execute(f"""SELECT 'LT' || l.id AS id, l.ten_model AS title, l.nguon_url AS source_url, {NHOM} AS topic,
        SUBSTR(l.ngay_thu_thap, 1, 4) AS year, l.ngay_thu_thap AS updated_at, h.ten_hang AS hang, l.cpu, l.gpu, l.gpu_roi, l.ram_gb,
        l.ssd_gb, l.hdd_gb, l.man_hinh_inch, l.do_phan_giai, l.cam_ung, l.he_dieu_hanh, l.can_nang_kg, l.gia_vnd
        FROM laptop l JOIN hang h ON h.id = l.hang_id ORDER BY l.id""")
    cot, may = [c[0] for c in cur.description], cur.fetchall()
    ghi(CLEAN / "laptop.csv", cot, may)

    docs = [rag.read_doc(p) for p in sorted(rag.KB_DIR.glob("*.md"))]
    thieu = [f"{m['id']}: {k}" for m, _ in docs for k in META if not m.get(k)]
    if thieu:
        sys.exit("Tài liệu thiếu metadata: " + ", ".join(thieu))
    ghi(CLEAN / "metadata.csv", META + ["nguon_khac", "trang_thai"],
        [[m[k] for k in META] + [" ".join(v for k, v in m.items() if k.startswith("source_url_")), m.get("trang_thai", "")] for m, _ in docs])

    dem, cach = make_counter("gemini-3.1-flash-lite")
    chunks = rag.load_chunks()
    tok_kt = [dem(c.muc + "\n" + c.noi_dung) for c in chunks]
    dong = [", ".join(str(x) for x in r[6:] if x is not None) for r in may]
    tok_may = sum(dem(r[1] + ", " + d) for r, d in zip(may, dong))
    chu_de = Counter(r[3] for r in may)
    nguon_rieng = sum(r[2].count("/") > 2 for r in may)
    cau = json.loads(DE.read_text(encoding="utf-8"))["cau"]
    loi, co = kiem_tra(), sum(c["co_trong_du_lieu"] for c in cau)
    muc = Counter(c.id.split("-")[0] for c in chunks)
    theo_topic: dict = {}
    for m, _ in docs:
        theo_topic.setdefault(m["topic"], []).append(m["id"])
    md = ["# Thống kê dữ liệu", "", f"**Phạm vi:** {PHAM_VI}", "",
          "File này do `python -m tools.thong_ke_du_lieu` tạo, đừng sửa tay.", "", "| Mục | Số liệu |", "|---|---|",
          f"| Tài liệu kiến thức | {len(docs)} |", f"| Bản ghi laptop (mỗi máy một bản ghi) | {vn(len(may))} |",
          f"| Số chunk kiến thức (cắt theo mục ##) | {len(chunks)}, trung bình {round(sum(tok_kt) / len(tok_kt))} token |",
          f"| Tổng token kiến thức | {vn(sum(tok_kt))} |", f"| Tổng token bản ghi laptop | {vn(tok_may)} |",
          f"| Cách đếm token | {cach} |",
          f"| Câu kiểm thử có đáp án trong dữ liệu | {co - (1 if loi else 0) * len(loi)}/{co} câu cần dữ liệu "
          f"({30 - co} câu còn lại cố ý hỏi điều không có để kiểm tra chatbot không bịa) |",
          f"| Máy có link nguồn riêng từng sản phẩm | {vn(nguon_rieng)}/{vn(len(may))} |", "",
          f"## {len(theo_topic) + len(chu_de)} chủ đề con", "", "| Chủ đề | Số tài liệu hoặc bản ghi | Số chunk |", "|---|---|---|",
          *(f"| {t} ({', '.join(ma)}) | {len(ma)} | {sum(muc[i] for i in ma)} |" for t, ma in theo_topic.items()),
          *(f"| {k} | {vn(v)} | truy vấn SQL, không cắt chunk |" for k, v in chu_de.most_common())]
    (CLEAN / "THONG_KE.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    con.close()
    print("\n".join(md))


if __name__ == "__main__":
    main()
