"""Chạy 30 câu kiểm thử trên các phiên bản v0 -> v7 bằng AI THẬT và ghi danh_gia/log.csv.

Chạy (trong thư mục backend, đã điền GEMINI_API_KEY vào .env):
    python -m tools.chay_danh_gia                    # đủ 8 phiên bản, mỗi phiên bản 3 lần
    python -m tools.chay_danh_gia --phien-ban v0 v1  # chỉ vài phiên bản
    python -m tools.chay_danh_gia --lan 1            # mỗi phiên bản 1 lần (đủ để chấm điểm trước)
    python -m tools.chay_danh_gia --thu              # chạy thử không cần key, ghi vào danh_gia/thu_nghiem/

Dừng giữa chừng (hết lượt miễn phí, mất mạng, Ctrl+C) thì chạy lại đúng lệnh đó: câu đã xong được bỏ qua.
Riêng câu 21-30 là một cuộc trò chuyện liền mạch nên nếu dở dang sẽ chạy lại từ câu 21.
"""
import argparse
import csv
import dataclasses
import hashlib
import json
import logging
import sys
import time
from datetime import datetime

from app import llm
from app.config import PROJECT_DIR, get_settings
from app.phien_ban import PHIEN_BAN
from app.pipeline import handle_chat
from tools.kiem_tra_testset import DE, kiem_tra

GOC = PROJECT_DIR / "danh_gia"
COT = ["version", "q_id", "input_tokens", "output_tokens", "t_retrieval", "t_total", "answer",       # đúng thứ tự file mẫu
       "run", "cost_usd", "llm_calls", "intent", "sources", "model", "temperature", "de_sha", "luc"]
THU_LAI = 3
NGHI_KHI_LOI = 65          # giây; hạn mức miễn phí thường tính theo phút


def thu_muc(thu: bool):
    d = GOC / "thu_nghiem" if thu else GOC
    d.mkdir(parents=True, exist_ok=True)
    return d


def doc_log(path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def ghi(path, rows: list[dict]) -> None:
    moi = not path.exists()
    with open(path, "a", encoding="utf-8-sig" if moi else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COT)
        if moi:
            w.writeheader()
        w.writerows(rows)


def mot_cau(hoi: str, history: list, s, nghi: float) -> tuple[dict, float]:
    """Hỏi một câu. AI lỗi thì đợi rồi đo lại từ đầu, không bao giờ ghi câu trả lời dự phòng vào log."""
    for lan in range(1, THU_LAI + 1):
        t = time.perf_counter()
        try:
            r = handle_chat(hoi, history, s)
            t = time.perf_counter() - t
            if not r["du_phong"]:
                return r, t
            ly_do = "AI lỗi ở bước viết câu trả lời"
        except llm.LLMError as exc:
            ly_do = str(exc)
        print(f"    lỗi: {ly_do}", flush=True)
        if lan < THU_LAI:
            print(f"    đợi {nghi:.0f} giây rồi hỏi lại ({lan}/{THU_LAI - 1})", flush=True)
            time.sleep(nghi)
    sys.exit("\nDừng lại vì AI báo lỗi nhiều lần. Các câu đã xong vẫn còn trong log. "
             "Đợi hạn mức hồi lại rồi chạy đúng lệnh vừa rồi để làm tiếp.")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    logging.disable(logging.WARNING)
    ap = argparse.ArgumentParser(description="Chạy 30 câu kiểm thử trên các phiên bản")
    ap.add_argument("--phien-ban", nargs="+", choices=list(PHIEN_BAN), default=list(PHIEN_BAN))
    ap.add_argument("--lan", type=int, default=3, help="số lần chạy mỗi phiên bản (thời gian lấy trung bình)")
    ap.add_argument("--cho", type=float, default=8, help="số giây nghỉ giữa hai câu, không tính vào thời gian đo")
    ap.add_argument("--thu", action="store_true", help="chạy thử không cần key; KHÔNG dùng làm kết quả")
    a = ap.parse_args()

    loi = kiem_tra()
    if loi:
        sys.exit("Đáp án chuẩn không khớp dữ liệu, sửa trước khi chạy:\n" + "\n".join(loi))
    goc = get_settings()
    if a.thu:
        goc = dataclasses.replace(goc, llm_mode="mock")
    elif goc.llm_mode == "mock":
        sys.exit("Chưa có key: hãy điền GEMINI_API_KEY trong backend/.env (hoặc thêm --thu để chạy thử).")
    path = thu_muc(a.thu) / "log.csv"
    # chuẩn hóa xuống dòng trước khi băm: Git trên Windows có thể đổi LF thành CRLF
    sha = hashlib.sha256(DE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]
    cau = json.loads(DE.read_text(encoding="utf-8"))["cau"]

    cu = doc_log(path)
    if any(r["de_sha"] != sha for r in cu):
        sys.exit(f"Bộ câu hỏi đã bị sửa sau khi chạy. Theo quy tắc: khôi phục {DE.name}, hoặc lưu bản sửa thành "
                 f"testset_v2.json và đổi tên {path.name} cũ rồi chạy lại mọi phiên bản.")
    if any(r["model"] != goc.llm_model for r in cu):
        sys.exit(f"log.csv đang dùng mô hình {cu[0]['model']}, .env đang đặt {goc.llm_model}. "
                 "Mọi phiên bản phải chạy cùng một mô hình.")
    xong = {(r["version"], int(r["run"]), int(r["q_id"])) for r in cu}
    chung = dataclasses.replace(goc, toi_uu=True, bo_nho_dem=False, temperature=0.0, llm_retries=0,
                                llm_timeout=max(goc.llm_timeout, 60.0))    # đo thì chờ đủ lâu, không bỏ câu chậm
    nghi = 0 if a.thu else a.cho
    con_lai = sum((v, n, c["id"]) not in xong for v in a.phien_ban for n in range(1, a.lan + 1) for c in cau)
    print(f"Mô hình: {goc.llm_model} | đề: {DE.name} ({sha}) | còn {con_lai} lượt hỏi, khoảng {2 * con_lai} lần gọi AI")
    if con_lai and not a.thu:
        mot_cau("Laptop Dell dưới 20 triệu", [], chung, NGHI_KHI_LOI)     # khởi động kết nối, không ghi log

    for lan in range(1, a.lan + 1):                    # chạy hết lần 1 của mọi phiên bản trước để có thể chấm sớm
        for v in a.phien_ban:
            s = dataclasses.replace(chung, phien_ban=v)
            chuoi_xong = all((v, lan, i) in xong for i in range(21, 31))
            history, cho_ghi = [], []
            for c in cau:
                i, noi_tiep = c["id"], c["id"] >= 21
                if chuoi_xong if noi_tiep else (v, lan, i) in xong:
                    continue
                r, t = mot_cau(c["cau_hoi"], history if noi_tiep else [], s, 0 if a.thu else NGHI_KHI_LOI)
                u = r["su_dung"]
                bo_temp = "temperature" in llm._LEARNED["drop"].get(goc.llm_mode, ())
                row = {"version": v, "q_id": i, "input_tokens": u["token_vao"], "output_tokens": u["token_ra"],
                       "t_retrieval": f"{r.get('t_truy_xuat') or 0:.4f}", "t_total": f"{t:.3f}", "answer": r["reply"],
                       "run": lan, "cost_usd": "" if u["chi_phi_usd"] is None else f"{u['chi_phi_usd']:.8f}",
                       "llm_calls": u["luot_goi_ai"], "intent": r["intent"], "sources": " ".join(r.get("nguon_id") or []),
                       "model": goc.llm_model, "temperature": "mặc định (bị từ chối)" if bo_temp else 0,
                       "de_sha": sha, "luc": datetime.now().isoformat(timespec="seconds")}
                print(f"{v} lần {lan} câu {i:>2}: {r['intent']:<12} {u['token_vao']:>5}+{u['token_ra']:<4} token  {t:.1f}s", flush=True)
                if noi_tiep:
                    cho_ghi.append(row)
                    history += [{"role": "user", "content": c["cau_hoi"]},
                                {"role": "assistant", "content": r["reply"], "ghi_nho": r["ghi_nho"], "trang_thai": r["trang_thai"]}]
                else:
                    ghi(path, [row])
                time.sleep(nghi)
            if cho_ghi:
                ghi(path, cho_ghi)
    print(f"\nXong. Kết quả ở {path}\nBước tiếp theo: python -m tools.cham_diem tao" + (" --thu" if a.thu else ""))


if __name__ == "__main__":
    main()
