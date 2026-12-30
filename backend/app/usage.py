"""Đếm token và ước tính chi phí của mỗi lần gọi AI.

  * Số token lấy từ trường `usage` mà nhà cung cấp trả về, không tự đoán.
  * Chi phí = token x đơn giá. Gói miễn phí của Gemini không thu tiền: con số là chi phí NẾU dùng gói trả phí.
  * Nhật ký chỉ ghi số liệu, KHÔNG ghi nội dung câu hỏi (tránh lưu thông tin cá nhân).
"""
from __future__ import annotations

import json
import logging
import threading
from contextvars import ContextVar
from datetime import datetime

log = logging.getLogger("chatbot.usage")

# USD cho 1 triệu token: (vào, vào đã được nhà cung cấp cache, ra - tính cả token suy nghĩ).
# Nguồn: https://ai.google.dev/gemini-api/docs/pricing, bậc Standard, xem ngày 27/12/2026.
PRICES = {"gemini-3.1-flash-lite": (0.25, 0.025, 1.50)}

_FIELDS = ("luot_goi_ai", "token_vao", "token_vao_cache", "token_ra")


def cost_usd(model: str, tok_in: int, cached: int, tok_out: int) -> float | None:
    """None = chưa có đơn giá của mô hình này (thà báo thiếu còn hơn báo sai)."""
    price = PRICES.get(model)
    if price is None:
        return None
    return ((tok_in - cached) * price[0] + cached * price[1] + tok_out * price[2]) / 1_000_000


def read_usage(u) -> tuple[int, int, int]:
    """(vào, vào đã cache, ra). Token suy nghĩ cũng bị tính tiền, nhưng có nơi chỉ cộng nó vào total_tokens,
    nên số token ra = max(completion, total - prompt)."""
    tok_in = getattr(u, "prompt_tokens", 0) or 0
    out = getattr(u, "completion_tokens", 0) or 0
    total = getattr(u, "total_tokens", 0) or 0
    cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
    return tok_in, min(cached, tok_in), max(out, total - tok_in)


def empty() -> dict:
    return {**dict.fromkeys(_FIELDS, 0), "chi_phi_usd": 0.0}


def _add(target: dict, tok_in: int, cached: int, out: int, usd: float | None) -> None:
    target["luot_goi_ai"] += 1
    target["token_vao"] += tok_in
    target["token_vao_cache"] += cached
    target["token_ra"] += out
    if usd is None or target["chi_phi_usd"] is None:
        target["chi_phi_usd"] = None
    else:
        target["chi_phi_usd"] += usd


_current: ContextVar[dict | None] = ContextVar("usage_current", default=None)  # số liệu của câu hỏi đang xử lý
_lock = threading.Lock()


class Totals:
    """Cộng dồn từ lúc server khởi động."""
    def __init__(self):
        self.reset()

    def reset(self) -> None:
        with _lock:
            self.cau_hoi = self.tu_bo_nho_dem = self.loi_tat = 0
            self.tong, self.theo_buoc, self.loi = empty(), {}, {}


TOTALS = Totals()


def start():
    return _current.set(empty())


def current() -> dict:
    return dict(_current.get() or empty())


def finish(token) -> None:
    _current.reset(token)
    with _lock:
        TOTALS.cau_hoi += 1


def count(field: str) -> None:
    with _lock:
        setattr(TOTALS, field, getattr(TOTALS, field) + 1)


def ghi_loi(step: str, ma) -> None:
    """Đếm lần gọi AI thất bại theo mã lỗi (429 = hết lượt, 503 = quá tải, APITimeoutError = chờ quá lâu)."""
    with _lock:
        TOTALS.loi[f"{step}:{ma}"] = TOTALS.loi.get(f"{step}:{ma}", 0) + 1


def record(settings, step: str, resp_usage) -> None:
    """Gọi sau MỖI phản hồi của AI (kể cả lần phải thử lại, vì lần đó vẫn tốn token)."""
    if resp_usage is None:
        return
    tok_in, cached, out = read_usage(resp_usage)
    model = settings.llm_model
    usd = cost_usd(model, tok_in, cached, out)
    if (cur := _current.get()) is not None:
        _add(cur, tok_in, cached, out, usd)
    with _lock:
        _add(TOTALS.tong, tok_in, cached, out, usd)
        _add(TOTALS.theo_buoc.setdefault(step, empty()), tok_in, cached, out, usd)
        if settings.usage_log:
            row = {"luc": datetime.now().isoformat(timespec="seconds"), "buoc": step, "mo_hinh": model,
                   "token_vao": tok_in, "token_vao_cache": cached, "token_ra": out, "chi_phi_usd": usd}
            try:
                settings.usage_log.parent.mkdir(parents=True, exist_ok=True)
                with settings.usage_log.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            except OSError as exc:      # không ghi được nhật ký thì vẫn phải trả lời khách
                log.warning("Không ghi được nhật ký token: %s", exc)
    log.info("buoc=%s token vao=%d (cache %d) ra=%d", step, tok_in, cached, out)


def to_vnd(usd: float | None, rate: int) -> float | None:
    return None if usd is None else round(usd * rate, 2)


def summary(settings) -> dict:
    with _lock:
        n, tong = TOTALS.cau_hoi, dict(TOTALS.tong)
        buoc = {k: dict(v) for k, v in TOTALS.theo_buoc.items()}
        dem, tat, loi = TOTALS.tu_bo_nho_dem, TOTALS.loi_tat, dict(TOTALS.loi)
    tokens = tong["token_vao"] + tong["token_ra"]
    return {
        "mo_hinh": settings.llm_model, "toi_uu": settings.toi_uu,
        "so_cau_hoi": n, "tra_loi_tu_bo_nho_dem": dem, "dung_loi_tat": tat,
        "tong": {**tong, "chi_phi_vnd": to_vnd(tong["chi_phi_usd"], settings.usd_vnd)},
        "theo_buoc": buoc, "lan_goi_loi": loi,
        "trung_binh_token_moi_cau": round(tokens / n, 1) if n else 0,
        "ghi_chu": "Tính từ lúc server khởi động. Chi phí là ước tính theo giá gói trả phí; gói miễn phí không thu tiền.",
    }
