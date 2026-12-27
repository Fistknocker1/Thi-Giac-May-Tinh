"""Từ log_cham.csv (đã chấm điểm) tạo bảng tổng hợp, bảng 30 câu của từng phiên bản và 5 biểu đồ cho báo cáo.

Chạy (trong thư mục backend):   python -m tools.tong_hop
Kết quả: danh_gia/bang_phien_ban.csv, danh_gia/bang_phien_ban.md, danh_gia/ket_qua_30_cau.xlsx, danh_gia/bieu_do/*.png
"""
import argparse
import csv
import json
import sys
from collections import Counter

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                                    # noqa: E402
from matplotlib.colors import ListedColormap                       # noqa: E402
from openpyxl import Workbook                                      # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill           # noqa: E402

from app.config import get_settings                                # noqa: E402
from app.phien_ban import PHIEN_BAN                                # noqa: E402
from tools.chay_danh_gia import doc_log, thu_muc                   # noqa: E402
from tools.kiem_tra_testset import DE                              # noqa: E402

CHU, CHU_PHU, LUOI = "#191919", "#666666", "#e4e4e4"
XANH, XANH_NHAT, CAM = "#2a78d6", "#9dc8f7", "#eb6834"             # xanh = phiên bản được chọn
XAM, XAM_NHAT = "#9a9a9a", "#d2d2d2"
NGUONG = 5                                                         # điểm %
MUC = {"Dễ": range(1, 11), "Trung bình": range(11, 21), "Khó": range(21, 31)}
vn = lambda x, n=0: f"{x:,.{n}f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def tinh(rows: list[dict]) -> dict:
    """Một dòng của bảng tổng hợp."""
    tb = lambda c: sum(float(r[c]) for r in rows) / len(rows)
    q = {int(r["q_id"]): r for r in rows}
    d = {i: int(r["score"]) for i, r in q.items()}
    co_gia = all(r["cost_usd"] != "" for r in rows)
    return {"vao": tb("input_tokens"), "ra": tb("output_tokens"), "t": tb("t_total"), "t_ret": tb("t_retrieval"),
            "usd": sum(float(r["cost_usd"]) for r in rows) if co_gia else None,
            "acc": sum(d.values()) / 60 * 100, "ctx": sum(int(q[i]["ctx"]) for i in MUC["Khó"]) / 20 * 100,
            **{m: sum(d[i] for i in ids) / 20 * 100 for m, ids in MUC.items()}, "diem": d, "q": q,
            "runs": min(int(r["runs"]) for r in rows)}


def chon(kq: dict) -> str:
    """Bản rẻ nhất (rồi nhanh nhất) trong các bản có độ chính xác kém bản tốt nhất không quá 5 điểm."""
    cao = max(k["acc"] for k in kq.values())
    dat = [v for v in kq if kq[v]["acc"] >= cao - NGUONG - 1e-9]
    return min(dat, key=lambda v: (kq[v]["usd"] if kq[v]["usd"] is not None else kq[v]["vao"] + 6 * kq[v]["ra"], kq[v]["t"]))


def pct(moi, cu) -> str:
    return "0%" if not cu else f"{(moi / cu - 1) * 100:+.0f}%".replace("-", "−")


def ghi_chu(kq: dict) -> dict:
    """Bản nào kém bản liền trước thì ghi rõ kém ở câu nào, vì sao (lấy từ cột nguyên nhân do nhóm chấm)."""
    out, vs = {}, list(kq)
    for a, b in zip(vs, vs[1:]):
        giam = kq[a]["acc"] - kq[b]["acc"]
        if giam <= 0.01:
            continue
        cau = [i for i in range(1, 31) if kq[b]["diem"][i] < kq[a]["diem"][i]]
        nn = Counter(kq[b]["q"][i]["cause"] for i in cau if kq[b]["q"][i]["cause"])
        out[b] = (f"{b} kém {a} {vn(giam, 1)} điểm: câu {', '.join(map(str, cau))}"
                  + (f" ({', '.join(f'{k} {n}' for k, n in nn.most_common())})" if nn else "")
                  + (". Vượt mức 5 điểm cho phép" if giam > NGUONG else ""))
    return out


# ------------------------------------------------------------------ BIỂU ĐỒ
def khung(tieu_de: str, phu: str, y: str, rong=9.0, cao=5.0):
    fig, ax = plt.subplots(figsize=(rong, cao))
    fig.subplots_adjust(top=0.80, bottom=0.17, left=0.09, right=0.97)
    fig.text(0.02, 0.955, tieu_de, fontsize=13.5, fontweight="bold", color=CHU, va="top")
    fig.text(0.02, 0.885, phu, fontsize=10, color=CHU_PHU, va="top")
    ax.set_ylabel(y, color=CHU_PHU, fontsize=10)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(LUOI)
    ax.tick_params(length=0, colors=CHU_PHU, labelsize=10)
    ax.grid(axis="y", color=LUOI, lw=0.8)
    ax.set_axisbelow(True)
    return fig, ax


def luu(fig, d, ten, ghi_chu_, thu):
    if ghi_chu_:
        fig.text(0.02, 0.02, "\n".join(ghi_chu_[:3]), fontsize=8.5, color=CHU_PHU, va="bottom")
        fig.subplots_adjust(bottom=0.17 + 0.035 * len(ghi_chu_[:3]))
    if thu:
        fig.text(0.5, 0.45, "DỮ LIỆU THỬ, KHÔNG DÙNG", fontsize=34, color="#d00000", alpha=0.18, ha="center", rotation=18)
    fig.savefig(d / ten, dpi=160, facecolor="white")
    plt.close(fig)


def bieu_do(kq: dict, best: str, d, thu: bool) -> None:
    d.mkdir(exist_ok=True)
    vs, x = list(kq), range(len(kq))
    b, v0, nc = kq[best], kq["v0"], list(ghi_chu(kq).values())
    tong = {v: kq[v]["vao"] + kq[v]["ra"] for v in vs}
    lan = min(k["runs"] for k in kq.values())
    nhan = [f"{v}\n(chọn)" if v == best else v for v in vs]
    giam = lambda moi, cu: f"{'giảm' if moi <= cu else 'tăng'} {abs(1 - moi / cu):.0%}" if cu else "không đổi"

    # 1. token
    fig, ax = khung(f"{best} {giam(tong[best], tong['v0'])} token mỗi câu so với v0, độ chính xác {vn(b['acc'], 1)}%",
                    f"Token trung bình mỗi câu trên 30 câu baseline, trung bình {lan} lần chạy", "Token")
    cao = max(tong.values())
    khe = cao * 0.006
    for i, v in enumerate(vs):
        m1, m2 = (XANH, XANH_NHAT) if v == best else (XAM, XAM_NHAT)
        ax.bar(i, kq[v]["vao"], 0.6, color=m1)
        ax.bar(i, max(kq[v]["ra"] - khe, 0), 0.6, bottom=kq[v]["vao"] + khe, color=m2)
        ax.text(i, tong[v] + cao * 0.02, vn(tong[v]), ha="center", color=CHU, fontsize=10, fontweight="bold" if v == best else None)
    ax.bar(0, 0, color=XAM, label="Token vào (màu đậm)"); ax.bar(0, 0, color=XAM_NHAT, label="Token ra (màu nhạt)")
    ax.legend(frameon=False, fontsize=9.5, loc="upper right", bbox_to_anchor=(1, 1.1), ncol=2, labelcolor=CHU_PHU)
    ax.set_xticks(x, nhan); ax.set_ylim(0, cao * 1.12)
    ax.yaxis.set_major_formatter(lambda t, _: vn(t))
    luu(fig, d, "1_token.png", nc, thu)

    # 2. thời gian
    fig, ax = khung(f"{best} trả lời trong {vn(b['t'], 2)} giây, {giam(b['t'], v0['t'])} thời gian so với v0",
                    f"Thời gian phản hồi trung bình mỗi câu (giây) trên 30 câu baseline, trung bình {lan} lần chạy", "Giây")
    cao = max(k["t"] for k in kq.values())
    for i, v in enumerate(vs):
        ax.bar(i, kq[v]["t"], 0.6, color=XANH if v == best else XAM)
        ax.text(i, kq[v]["t"] + cao * 0.02, vn(kq[v]["t"], 2) + " s", ha="center", color=CHU, fontsize=10, fontweight="bold" if v == best else None)
    ax.set_xticks(x, nhan); ax.set_ylim(0, cao * 1.12 or 1)
    luu(fig, d, "2_thoi_gian.png", nc, thu)

    # 3. độ chính xác và ngữ cảnh
    tot = max(k["acc"] for k in kq.values())
    fig, ax = khung(f"{best} đạt độ chính xác {vn(b['acc'], 1)}% và điểm ngữ cảnh {vn(b['ctx'], 1)}%",
                    "Độ chính xác trên 30 câu baseline và điểm ngữ cảnh trên câu 21-30 (%)", "%")
    for c, mau, ten in (("acc", XANH, "Độ chính xác"), ("ctx", CAM, "Điểm ngữ cảnh")):
        ys = [kq[v][c] for v in vs]
        ax.plot(x, ys, color=mau, lw=2, marker="o", ms=8, mec="white", mew=1.5, label=ten)
        khac = "ctx" if c == "acc" else "acc"
        for i, v in enumerate(vs):
            tren = kq[v][c] > kq[v][khac] or (kq[v][c] == kq[v][khac] and c == "acc")
            ax.annotate(vn(ys[i], 1), (i, ys[i]), (0, 9 if tren else -18), textcoords="offset points", ha="center", fontsize=9, color=CHU)
    ax.axhline(tot - NGUONG, color=CHU_PHU, lw=1.2, ls=(0, (5, 4)), label=f"Ngưỡng chấp nhận: {vn(tot - NGUONG, 1)}% (bản tốt nhất trừ 5 điểm)")
    ax.axvspan(vs.index(best) - 0.3, vs.index(best) + 0.3, color=XANH, alpha=0.08, lw=0)
    ax.legend(frameon=False, fontsize=9.5, loc="upper center", bbox_to_anchor=(0.5, 1.12), ncol=3, labelcolor=CHU_PHU)
    ax.set_xticks(x, nhan)
    ax.set_ylim(max(0, min(min(k["acc"], k["ctx"]) for k in kq.values()) - 12), 108)
    ax.set_yticks([t for t in ax.get_yticks() if t <= 100])
    luu(fig, d, "3_do_chinh_xac.png", nc, thu)

    # 4. điểm từng câu
    sai = [i for i in range(1, 31) if kq[best]["diem"][i] < 2]
    fig, ax = khung(f"{best} trả lời đúng hoàn toàn {30 - len(sai)}/30 câu, v0 đúng {sum(s == 2 for s in v0['diem'].values())}/30 câu",
                    "Điểm từng câu theo phiên bản (2 = đúng và đủ, 1 = đúng một phần, 0 = sai), 30 câu baseline", "", 12, 0.5 * len(vs) + 2.6)
    ax.grid(False)
    luoi = [[kq[v]["diem"][i] for i in range(1, 31)] for v in vs]
    ax.pcolormesh(range(31), range(len(vs) + 1), luoi, cmap=ListedColormap(["#c2410c", "#fdba74", "#e8eef7"]), vmin=0, vmax=2, edgecolors="white", lw=2)
    for r_, dong in enumerate(luoi):
        for c_, s in enumerate(dong):
            ax.text(c_ + .5, r_ + .5, s, ha="center", va="center", fontsize=9, color="white" if s == 0 else CHU)
    ax.set_yticks([i + .5 for i in x], [f"{v} (chọn)" if v == best else v for v in vs]); ax.invert_yaxis()
    ax.set_xticks([i + .5 for i in range(30)], range(1, 31))
    for k in (10, 20):
        ax.axvline(k, color=CHU, lw=1.5)
    for k, m in ((5, "Dễ"), (15, "Trung bình"), (25, "Khó (một cuộc trò chuyện)")):
        ax.text(k, -0.12, m, ha="center", va="bottom", fontsize=10, color=CHU_PHU)
    ax.spines["bottom"].set_visible(False)
    luu(fig, d, "4_diem_tung_cau.png", nc, thu)

    # 5. đánh đổi
    fig, ax = khung(f"{best} là bản rẻ nhất còn nằm trong ngưỡng chấp nhận",
                    "Mỗi điểm là một phiên bản, đo trên 30 câu baseline. Càng về góc trên bên trái càng tốt", "Độ chính xác (%)")
    ax.axhline(tot - NGUONG, color=CHU_PHU, lw=1.2, ls=(0, (5, 4)))
    ax.text(0.995, tot - NGUONG, "ngưỡng chấp nhận", transform=ax.get_yaxis_transform(), ha="right", va="bottom", fontsize=9, color=CHU_PHU)
    for i, v in enumerate(vs):
        ax.scatter(tong[v], kq[v]["acc"], s=230 if v == best else 70, color=XANH if v == best else XAM, edgecolor="white", lw=1.5, zorder=3 if v == best else 4)      # bản khác đè lên trên để không bị che
        ax.annotate(v, (tong[v], kq[v]["acc"]), (0, 10 if i % 2 == 0 else -19), textcoords="offset points", ha="center", fontsize=10, color=CHU,
                    fontweight="bold" if v == best else None)
    ax.set_xlabel("Token trung bình mỗi câu (vào + ra)", color=CHU_PHU); ax.margins(0.12, 0.2)
    ax.xaxis.set_major_formatter(lambda t, _: vn(t))
    luu(fig, d, "5_danh_doi.png", nc, thu)


# ------------------------------------------------------------------ BẢNG
def bang(kq: dict, best: str, d, thu: bool) -> None:
    gia_vnd = get_settings().usd_vnd
    cot = ["Phiên bản", "Thay đổi", "Token vào TB", "Token ra TB", "Thời gian TB (s)", "Truy xuất TB (s)", "Chi phí/30 câu (đ)",
           "Độ chính xác (%)", "Điểm ngữ cảnh (%)", "Dễ (%)", "Trung bình (%)", "Khó (%)", "So với v0"]
    v0, rows = kq["v0"], []
    for v, k in kq.items():
        so = "mốc" if v == "v0" else (f"token {pct(k['vao'] + k['ra'], v0['vao'] + v0['ra'])}, thời gian {pct(k['t'], v0['t'])}, "
                                      + f"độ chính xác {k['acc'] - v0['acc']:+.1f} điểm".replace(".", ",").replace("-", "−"))
        rows.append([v, PHIEN_BAN[v].thay_doi, vn(k["vao"]), vn(k["ra"]), vn(k["t"], 2), vn(k["t_ret"], 4),
                     "chưa có đơn giá" if k["usd"] is None else vn(k["usd"] * gia_vnd, 1), vn(k["acc"], 1), vn(k["ctx"], 1),
                     *(vn(k[m], 1) for m in MUC), so])
    with open(d / "bang_phien_ban.csv", "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([cot, *rows])
    dam = lambda r: [f"**{c}**" for c in r] if r[0] == best else r
    md = (["> DỮ LIỆU THỬ, KHÔNG DÙNG LÀM KẾT QUẢ", ""] if thu else []) + [
        "# Bảng tổng hợp các phiên bản", "",
        f"30 câu baseline ({DE.name}), mô hình {next(iter(v0['q'].values()))['model']}, temperature 0, "
        f"trung bình {min(k['runs'] for k in kq.values())} lần chạy, tỷ giá {vn(gia_vnd)}đ/USD.", "",
        "| " + " | ".join(cot) + " |", "|" + "---|" * len(cot), *("| " + " | ".join(dam(r)) + " |" for r in rows), "",
        f"Phiên bản được chọn: **{best}**. Đây là bản rẻ nhất trong các bản có độ chính xác kém bản tốt nhất không quá {NGUONG} điểm.", "",
        *(f"- {n}." for n in ghi_chu(kq).values())]
    (d / "bang_phien_ban.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    de = {c["id"]: c for c in json.loads(DE.read_text(encoding="utf-8"))["cau"]}
    wb = Workbook(); wb.remove(wb.active)
    dau = [("#", 5), ("Mức", 11), ("Câu hỏi", 36), ("Đáp án chuẩn (id nguồn)", 46), ("Câu trả lời của chatbot", 66), ("Điểm đúng (0-2)", 10),
           ("Điểm ngữ cảnh (0-2)", 10), ("Token vào", 9), ("Token ra", 9), ("Thời gian (s)", 9), ("Nguyên nhân nếu sai", 20)]
    for v in sorted(kq, key=lambda v: v != best):
        ws = wb.create_sheet(f"{v} (chọn)" if v == best else v)
        ws.append([c for c, _ in dau])
        for i, (_, w) in enumerate(dau):
            ws.column_dimensions[chr(65 + i)].width = w
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="4A3A8C")
        for i in range(1, 31):
            r, c = kq[v]["q"][i], de[i]
            ws.append([i, c["muc"], c["cau_hoi"], f"{c['dap_an']} ({', '.join(c['nguon_id']) or 'không có trong dữ liệu'})", r["answer"], int(r["score"]),
                       int(r["ctx"]) if r["ctx"] else None, float(r["input_tokens"]), float(r["output_tokens"]), float(r["t_total"]), r["cause"]])
            for o in ws[ws.max_row]:
                o.alignment = Alignment(wrap_text=True, vertical="top")
                if isinstance(o.value, str):
                    o.data_type = "s"
        ws.freeze_panes = "C2"
    wb.save(d / "ket_qua_30_cau.xlsx")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Bảng tổng hợp và biểu đồ")
    ap.add_argument("--thu", action="store_true", help="dùng thư mục danh_gia/thu_nghiem")
    d = thu_muc(ap.parse_args().thu)
    log = doc_log(d / "log_cham.csv")
    if not log:
        sys.exit("Chưa có log_cham.csv. Chấm điểm xong rồi chạy python -m tools.cham_diem gop trước.")
    kq = {}
    for v in PHIEN_BAN:
        rows = [r for r in log if r["version"] == v]
        if rows and sorted(int(r["q_id"]) for r in rows) != list(range(1, 31)):
            sys.exit(f"{v} mới có {len(rows)}/30 câu. Mỗi phiên bản phải đủ 30 câu mới so sánh được.")
        if rows:
            kq[v] = tinh(rows)
    if "v0" not in kq or len(kq) < 2:
        sys.exit("Cần v0 và ít nhất một phiên bản khác.")
    thu, best = any(r["model"] == "mock" for r in log), chon(kq)
    try:
        bang(kq, best, d, thu)
    except PermissionError as exc:
        sys.exit(f"Không ghi được {exc.filename}. Hãy đóng file này trong Excel rồi chạy lại.")
    bieu_do(kq, best, d / "bieu_do", thu)
    print((d / "bang_phien_ban.md").read_text(encoding="utf-8"))
    print(f"Biểu đồ: {d / 'bieu_do'}\nBảng 30 câu từng phiên bản: {d / 'ket_qua_30_cau.xlsx'}")
    if len(kq) < 5:
        print("Lưu ý: đề bài yêu cầu ít nhất 4 lần tối ưu (v0 và 4 phiên bản trở lên).")


if __name__ == "__main__":
    main()
