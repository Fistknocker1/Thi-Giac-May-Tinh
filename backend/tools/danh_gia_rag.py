"""Đo chất lượng TÌM KIẾM của RAG (không gọi AI, không tốn token).

Chạy (trong thư mục backend):   python -m tools.danh_gia_rag

  Hit@1 : đoạn đúng đứng đầu.     Hit@3 : đoạn đúng nằm trong 3 đoạn gửi cho AI.
  Từ chối đúng : câu ngoài kho kiến thức thì không trả về đoạn nào.
"""
import json
import sys
from pathlib import Path

from app import rag

DATA = Path(__file__).resolve().parent.parent / "tests" / "rag_cau_hoi.json"
DATA_MOI = DATA.with_name("rag_cau_hoi_moi.json")


def evaluate(de: Path = DATA, mo_rong: bool = True) -> dict:
    tim = lambda q: rag.search(q, mo_rong=mo_rong)
    data = json.loads(de.read_text(encoding="utf-8"))
    hit1 = hit3 = sent = 0
    wrong = []
    for q in data["co_trong_kho"]:
        muc = [h.chunk.muc for h in tim(q["hoi"])]
        sent += len(muc)
        ok1, ok3 = bool(muc) and q["muc"] in muc[0], any(q["muc"] in m for m in muc)
        hit1 += ok1
        hit3 += ok3
        if not ok1:
            wrong.append((q["hoi"], q["muc"], muc))
    leaked = [(q, h[0].chunk.muc) for q in data["khong_co_trong_kho"] if (h := tim(q))]
    n, m = len(data["co_trong_kho"]), len(data["khong_co_trong_kho"])
    return {"n": n, "hit1": hit1, "hit3": hit3, "doan_tb": sent / n, "m": m, "tu_choi": m - len(leaked),
            "sai": wrong, "lot": leaked}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    in_ra("Câu hỏi gốc, kho gốc KT01-KT09 (v0-v6)", evaluate(DATA, False), False)
    in_ra("Câu hỏi gốc, kho mở rộng KT01-KT15 (v7)", evaluate(DATA, True), True)
    in_ra("Câu hỏi mới cho KT10-KT15 (v7)", evaluate(DATA_MOI, True), True)


def in_ra(ten: str, r: dict, mo_rong: bool) -> None:
    print(f"\n== {ten} ==\nKho kiến thức: {len(rag.load_chunks(mo_rong=mo_rong))} đoạn")
    print(f"Hit@1        : {r['hit1']}/{r['n']} ({r['hit1'] / r['n']:.0%})")
    print(f"Hit@3        : {r['hit3']}/{r['n']} ({r['hit3'] / r['n']:.0%})")
    print(f"Từ chối đúng : {r['tu_choi']}/{r['m']} ({r['tu_choi'] / r['m']:.0%})")
    print(f"Số đoạn gửi AI trung bình: {r['doan_tb']:.1f}")
    for hoi, dung, ra in r["sai"]:
        print(f"  [chưa đứng đầu] {hoi}\n      đúng: {dung} | tìm được: {ra or 'không có'}")
    for hoi, ra in r["lot"]:
        print(f"  [không từ chối] {hoi} -> {ra}")


if __name__ == "__main__":
    main()
