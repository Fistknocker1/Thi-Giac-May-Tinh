"""Đo token và chi phí TRƯỚC / SAU tối ưu trên cùng một bộ câu hỏi.

Chạy (trong thư mục backend):
    python -m tools.do_token           # không cần key, không tốn tiền: đếm token của đúng nội dung sẽ gửi cho AI
    python -m tools.do_token --that    # gọi Gemini THẬT (cần key, tốn lượt gọi), số token do Google trả về

Chế độ không cần key:
  * Token vào: đếm bằng bộ tách từ của Google nếu đã cài  pip install "google-genai[local-tokenizer]"
    (chỉ dùng cho công cụ đo, server không cần). Chưa cài thì ước lượng 2,8 ký tự = 1 token.
  * Token ra : lấy câu trả lời dựng sẵn làm mẫu, giống nhau ở cả hai cột nên không làm lệch phép so sánh.
  * KHÔNG gồm: token suy nghĩ của mô hình và phần schema JSON gửi kèm. Vì vậy chi phí thật sẽ cao hơn.
"""
import argparse
import dataclasses
import json
import sys
import time
import warnings
from types import SimpleNamespace as NS

from app import llm, llm_mock, toi_uu, usage
from app.config import get_settings
from app.db import connect, list_brands
from app.pipeline import handle_chat

TRUOC_DO = "Laptop dưới 20 triệu, RAM từ 16GB trở lên có những mẫu nào?"
NHOM = {
    "Câu mới, tự gõ": [
        TRUOC_DO, "Laptop đồ họa từ 40 đến 60 triệu nên chọn máy nào?", "Hãng nào có nhiều mẫu dưới 15 triệu nhất?",
        "Trong tầm giá dưới 25 triệu, laptop nào nhẹ nhất?", "Laptop có card đồ họa rời, giá từ 20 đến 30 triệu?",
        "Hãng Lenovo có những dòng laptop nào?"],
    "Câu nối tiếp (có lịch sử)": ["Laptop Dell dưới 20 triệu thì sao?", "Laptop HP dưới 20 triệu, RAM 16GB?"],
    "Bấm nút chọn nhanh": [
        "Mình cần laptop để chơi game, giá trên 60 triệu. Nên chọn máy nào?",
        "Mình cần laptop để lập trình, giá từ 15 đến 20 triệu. Nên chọn máy nào?",
        "Mình cần laptop mỏng nhẹ, dễ mang đi. Nên chọn máy nào?"],
    "Hỏi kiến thức (RAG)": ["Màn hình OLED khác gì IPS?", "RAM 8GB có đủ không?", "Card rời là gì?"],
    "Hỏi lại câu đã hỏi": [TRUOC_DO, "Màn hình OLED khác gì IPS?"],
}


def make_counter(model: str):
    try:
        warnings.simplefilter("ignore")
        from google.genai.local_tokenizer import LocalTokenizer
        tk = LocalTokenizer(model_name=model)
        tk.count_tokens("thử")
        return (lambda s: tk.count_tokens(s).total_tokens), "bộ tách từ của Google cho " + model
    except Exception:  # noqa: BLE001 - chưa cài, mất mạng, mô hình lạ: đều chuyển sang ước lượng
        return (lambda s: round(len(s) / 2.8)), "ƯỚC LƯỢNG 2,8 ký tự = 1 token"


def fake_client(count, settings, state):
    """Đóng vai Gemini: đếm token thật của nội dung nhận được, trả lời bằng kết quả dựng sẵn."""
    def create(**kw):
        if "response_format" in kw:
            with_con = connect(settings.db_path)
            text = json.dumps(llm_mock.parse_intent(state["hoi"], list_brands(with_con), with_con), ensure_ascii=False)
            with_con.close()
        else:
            text = state["mau"]
        tok_in, out = sum(count(m["content"]) for m in kw["messages"]), count(text)
        return NS(usage=NS(prompt_tokens=tok_in, completion_tokens=out, total_tokens=tok_in + out),
                  choices=[NS(message=NS(content=text), finish_reason="stop")])
    return lambda *a, **k: NS(chat=NS(completions=NS(create=create)))


def run(settings, mock, state, cho: float) -> dict:
    toi_uu.CACHE.clear()
    out = {}
    for ten, cau_hoi in NHOM.items():
        cong = usage.empty()
        for q in cau_hoi:
            mau = handle_chat(q, [], mock)["reply"]
            state.update(hoi=q, mau=mau)
            lich_su = ([{"role": "user", "content": TRUOC_DO},
                        {"role": "assistant", "content": handle_chat(TRUOC_DO, [], mock)["reply"]}]
                       if "nối tiếp" in ten else [])
            u = handle_chat(q, lich_su, settings)["su_dung"]
            for k in cong:
                cong[k] = None if u[k] is None or cong[k] is None else cong[k] + u[k]
            if cho and u["luot_goi_ai"]:
                time.sleep(cho)
        out[ten] = {k: None if v is None else v / len(cau_hoi) for k, v in cong.items()}
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--that", action="store_true", help="gọi Gemini thật")
    ap.add_argument("--cho", type=float, default=8, help="số giây nghỉ sau mỗi câu khi gọi thật (tránh lỗi 429)")
    args = ap.parse_args()

    base = dataclasses.replace(get_settings(), usage_log=None)
    mock = dataclasses.replace(base, llm_mode="mock", toi_uu=False)
    state = {}
    if args.that:
        if base.llm_mode == "mock":
            sys.exit("Chưa có key: hãy điền GEMINI_API_KEY trong backend/.env.")
        settings, cach = base, "số token do nhà cung cấp AI trả về"
    else:
        settings = dataclasses.replace(base, llm_mode="gemini", gemini_api_key="gia-lap")
        count, cach = make_counter(settings.llm_model)
        llm._client = fake_client(count, settings, state)

    cho = args.cho if args.that else 0
    try:
        truoc = run(dataclasses.replace(settings, toi_uu=False), mock, state, cho)
        sau = run(dataclasses.replace(settings, toi_uu=True), mock, state, cho)
    except llm.LLMError as exc:
        sys.exit(f"Dừng đo vì AI báo lỗi: {exc}")

    tok = lambda r: r["token_vao"] + r["token_ra"]
    vnd = lambda r: usage.to_vnd(r["chi_phi_usd"], settings.usd_vnd)
    fmt = lambda x: "chưa có giá" if x is None else f"{x:.2f}đ"
    print(f"Mô hình: {settings.llm_model} | Cách đếm: {cach} | Tỷ giá giả định: {settings.usd_vnd}đ/USD")
    print("Trung bình cho MỘT câu hỏi:\n")
    print("| Loại câu hỏi | Lượt gọi AI | Token vào | Token ra | Chi phí | Giảm token |")
    print("|---|---|---|---|---|---|")
    for ten in NHOM:
        a, b = truoc[ten], sau[ten]
        print(f"| {ten} | {a['luot_goi_ai']:.0f} -> {b['luot_goi_ai']:.0f} | {a['token_vao']:.0f} -> {b['token_vao']:.0f} "
              f"| {a['token_ra']:.0f} -> {b['token_ra']:.0f} | {fmt(vnd(a))} -> {fmt(vnd(b))} "
              f"| {1 - tok(b) / tok(a):.0%} |")


if __name__ == "__main__":
    main()
