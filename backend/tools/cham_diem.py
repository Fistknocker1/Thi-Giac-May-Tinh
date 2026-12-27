"""Chấm điểm 30 câu: hai người chấm độc lập trên hai file Excel, rồi gộp lại.

Chạy (trong thư mục backend):
    python -m tools.cham_diem tao    # sau khi có log.csv: tạo cham_nguoi_1.xlsx và cham_nguoi_2.xlsx
    python -m tools.cham_diem gop    # sau khi hai người chấm xong: gộp thành log_cham.csv

Hai người cho điểm khác nhau thì công cụ tạo cham_thong_nhat.xlsx; hai người bàn lại, điền điểm chốt, chạy gop lần nữa.
"""
import argparse
import json
import sys
from collections import defaultdict

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from tools.chay_danh_gia import doc_log, thu_muc
from tools.kiem_tra_testset import DE

NGUYEN_NHAN = ["thiếu dữ liệu", "RAG lấy sai", "mô hình hiểu sai", "mất ngữ cảnh"]
COT = [("version", 9), ("q_id", 6), ("Mức", 11), ("Câu hỏi", 38), ("Kiểm tra điều gì", 26), ("Đáp án chuẩn", 48),
       ("Nguồn chuẩn", 16), ("Câu trả lời", 70), ("Nguồn chatbot ghi", 16), ("Điểm đúng", 9), ("Điểm ngữ cảnh", 10),
       ("Nguyên nhân nếu sai", 20)]
I_DUNG, I_NC, I_NN = 9, 10, 11


def dung_sheet(ws, rows) -> None:
    ws.append([c for c, _ in COT])
    for i, (_, w) in enumerate(COT):
        ws.column_dimensions[chr(65 + i)].width = w
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="4A3A8C")
    for r in rows:
        ws.append(list(r))
        for c in ws[ws.max_row]:
            c.alignment = Alignment(wrap_text=True, vertical="top")
            if isinstance(c.value, str):
                c.data_type = "s"                     # câu trả lời bắt đầu bằng "=" cũng không thành công thức
        if int(r[1]) >= 21:
            ws.cell(ws.max_row, I_NC + 1).fill = PatternFill("solid", fgColor="FFF4CC")
        ws.cell(ws.max_row, I_DUNG + 1).fill = PatternFill("solid", fgColor="FFF4CC")
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    diem = DataValidation(type="list", formula1='"0,1,2"', allow_blank=True)
    nn = DataValidation(type="list", formula1='"' + ",".join(NGUYEN_NHAN) + '"', allow_blank=True)
    ws.add_data_validation(diem); ws.add_data_validation(nn)
    diem.add(f"J2:K{ws.max_row}"); nn.add(f"L2:L{ws.max_row}")


def doc_xlsx(path) -> dict:
    """{(version, q_id): dòng}. File chưa có thì trả về rỗng."""
    if not path.exists():
        return {}
    rows = load_workbook(path).active.iter_rows(min_row=2, values_only=True)
    return {(r[0], int(r[1])): list(r[:len(COT)]) for r in rows if r[0]}


def luu(path, rows) -> None:
    wb = Workbook()
    dung_sheet(wb.active, rows)
    try:
        wb.save(path)
    except PermissionError:
        sys.exit(f"Không ghi được {path.name}. Hãy đóng file này trong Excel rồi chạy lại.")


def tao(d) -> None:
    log = [r for r in doc_log(d / "log.csv") if r["run"] == "1"]
    if not log:
        sys.exit("Chưa có log.csv. Chạy python -m tools.chay_danh_gia trước.")
    de = {c["id"]: c for c in json.loads(DE.read_text(encoding="utf-8"))["cau"]}
    log.sort(key=lambda r: (r["version"], int(r["q_id"])))
    for n in (1, 2):
        path = d / f"cham_nguoi_{n}.xlsx"
        cu, rows = doc_xlsx(path), []
        for r in log:
            c = de[int(r["q_id"])]
            k = (r["version"], c["id"])
            diem = cu[k][I_DUNG:] if k in cu and cu[k][7] == r["answer"] else [None] * 3     # giữ điểm đã chấm
            rows.append([r["version"], c["id"], c["muc"], c["cau_hoi"], c["kiem_tra"], c["dap_an"],
                         ", ".join(c["nguon_id"]) or "(cố ý không có)", r["answer"], r["sources"], *diem])
        luu(path, rows)
        print(f"Đã tạo {path} ({len(rows)} dòng)")
    print("Mỗi người mở một file, điền các ô vàng, KHÔNG xem điểm của nhau. Xong thì chạy: python -m tools.cham_diem gop")


def _diem(x):
    return int(x) if x in (0, 1, 2, "0", "1", "2") else None


def kiem(rows: dict, ten: str) -> list[str]:
    loi = []
    for (v, i), r in rows.items():
        if _diem(r[I_DUNG]) is None:
            loi.append(f"{ten}: {v} câu {i} chưa có điểm đúng (0, 1 hoặc 2)")
        elif _diem(r[I_DUNG]) < 2 and r[I_NN] not in NGUYEN_NHAN:
            loi.append(f"{ten}: {v} câu {i} dưới 2 điểm nhưng chưa chọn nguyên nhân")
        if i >= 21 and _diem(r[I_NC]) is None:
            loi.append(f"{ten}: {v} câu {i} chưa có điểm ngữ cảnh")
    return loi


def gop(d) -> None:
    import csv
    a, b = doc_xlsx(d / "cham_nguoi_1.xlsx"), doc_xlsx(d / "cham_nguoi_2.xlsx")
    if not a or a.keys() != b.keys():
        sys.exit("Thiếu file chấm hoặc hai file không cùng số dòng. Chạy lại: python -m tools.cham_diem tao")
    loi = kiem(a, "Người 1") + kiem(b, "Người 2")
    if loi:
        sys.exit("\n".join(loi[:15]) + (f"\n... và {len(loi) - 15} chỗ nữa" if len(loi) > 15 else ""))
    diem = lambda r, i: (_diem(r[I_DUNG]), _diem(r[I_NC]) if i >= 21 else None)
    lech = [k for k in a if diem(a[k], k[1]) != diem(b[k], k[1])]
    print(f"Hai người chấm giống nhau {len(a) - len(lech)}/{len(a)} câu ({1 - len(lech) / len(a):.0%}).")
    chot, p = {}, d / "cham_thong_nhat.xlsx"
    if lech:
        chot = doc_xlsx(p)
        thieu = [k for k in lech if k not in chot]
        if thieu:
            rows = [chot.get(k) or a[k][:I_DUNG] + [None] * 3 for k in sorted(lech)]
            luu(p, rows)
            sys.exit(f"Còn {len(thieu)} câu lệch điểm. Hai người bàn lại, điền điểm chốt vào {p.name} rồi chạy lại lệnh này.")
        loi = kiem({k: chot[k] for k in lech}, "Điểm chốt")
        if loi:
            sys.exit("\n".join(loi[:15]))
    nhom = defaultdict(list)
    for r in doc_log(d / "log.csv"):
        nhom[r["version"], int(r["q_id"])].append(r)
    tb = lambda rs, c: sum(float(r[c]) for r in rs) / len(rs)
    out = d / "log_cham.csv"
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["version", "q_id", "input_tokens", "output_tokens", "t_retrieval", "t_total", "answer", "score", "ctx",
                    "cause", "cost_usd", "runs", "sources", "model"])
        for k in sorted(a):
            rs, r = nhom[k], chot[k] if k in lech else a[k]
            s, c = diem(r, k[1])
            gia = "" if any(x["cost_usd"] == "" for x in rs) else f"{tb(rs, 'cost_usd'):.8f}"
            w.writerow([k[0], k[1], round(tb(rs, "input_tokens"), 1), round(tb(rs, "output_tokens"), 1),
                        round(tb(rs, "t_retrieval"), 4), round(tb(rs, "t_total"), 3), r[7], s, "" if c is None else c,
                        (r[I_NN] or "") if s < 2 else "", gia, len(rs), rs[0]["sources"], rs[0]["model"]])
    print(f"Đã ghi {out}\nBước tiếp theo: python -m tools.tong_hop")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tạo file chấm điểm và gộp điểm")
    ap.add_argument("viec", choices=["tao", "gop"])
    ap.add_argument("--thu", action="store_true", help="dùng thư mục danh_gia/thu_nghiem")
    args = ap.parse_args()
    {"tao": tao, "gop": gop}[args.viec](thu_muc(args.thu))
