"""Các kỹ thuật giảm token. Tắt hết bằng TOI_UU=0 trong .env. Bật tắt từng kỹ thuật: xem phien_ban.py.

  1. Lối tắt   : câu do nút chọn nhanh ghép ra có khuôn cố định -> đọc bằng code, bỏ lần gọi AI thứ nhất.
  2. Bộ nhớ đệm: câu hỏi đã trả lời rồi (cùng ngữ cảnh) -> trả lại kết quả cũ, không gọi AI.
  3. Rút gọn dữ liệu: chỉ gửi AI những máy và những trường mà nó cần để viết câu trả lời.
  Câu chỉ xin "mẫu khác" cũng đi lối tắt: dùng lại bộ lọc cũ (may_khac.py).
  4. Rút gọn lịch sử: mỗi lượt cũ thành một dòng ghi nhớ do code viết (không gọi thêm AI để tóm tắt).
"""
from __future__ import annotations

import copy
import re
import threading
import time
from collections import OrderedDict

from .may_khac import trang_thai

HISTORY_ASSISTANT_CHARS = 160      # cắt câu trả lời cũ khi gửi vài lượt gần nhất
ROWS_FOR_AI = 5                    # system prompt chỉ cho liệt kê tối đa 5 máy; giao diện vẫn hiện đủ bảng
_DROP_ROW = ("id", "gia_vnd")      # AI dùng gia_hien_thi
_DROP_TOP = ("nguon", "tong_so_model", "hoi_dich_danh", "noi", "so_dong_gui")

# Phải khớp NEEDS và composeGuidedQuestion trong frontend/app.js (có test kiểm tra)
_NEEDS = {
    "để lập trình": "lap_trinh", "để chơi game": "gaming", "để thiết kế đồ họa": "do_hoa",
    "để học tập và làm văn phòng": "van_phong", "mỏng nhẹ, dễ mang đi": "mong_nhe",
}
_GUIDED = re.compile(
    r"mình cần (?:mua laptop|laptop (?P<need>" + "|".join(map(re.escape, _NEEDS)) + r"))"
    r"(?:, giá (?:dưới (?P<max>\d+)|từ (?P<a>\d+) đến (?P<b>\d+)|trên (?P<min>\d+)) triệu)?"
    r"\. nên chọn máy nào\?", re.I)


def parse_guided(message: str) -> dict | None:
    """Chỉ nhận khi TOÀN BỘ câu khớp khuôn. Khách sửa dù một chữ thì vẫn để AI phân tích như thường."""
    m = _GUIDED.fullmatch(message.strip())
    if not m or not any(m.groupdict().values()):
        return None
    trieu = lambda s: int(s) * 1_000_000 if s else None
    return {"intent": "search", "use_case": _NEEDS[m["need"].lower()] if m["need"] else None,
            "gia_min": trieu(m["a"] or m["min"]), "gia_max": trieu(m["b"] or m["max"])}


def compact_payload(payload: dict) -> dict:
    """Bản rút gọn để gửi AI. Giữ nguyên giá trị null vì prompt quy ước null = 'chưa có dữ liệu'."""
    rows = payload["ket_qua"]
    # so sánh, thống kê, hỏi đích danh một model: cần đủ các dòng
    sent = rows[:payload.get("so_dong_gui", ROWS_FOR_AI)] if payload["loai"] == "tim_kiem" and not payload.get("hoi_dich_danh") else rows
    out = {k: v for k, v in payload.items() if k not in _DROP_TOP}
    out["ket_qua"] = [{k: v for k, v in r.items() if k not in _DROP_ROW} for r in sent]
    return out


def _gop_may(rows: list[dict]) -> list[str]:
    """Các bản của cùng một model gộp thành một ý: phần giống nhau viết một lần, chỉ liệt kê chỗ khác nhau."""
    model: dict = {}
    for r in rows:
        model.setdefault(r["ten_model"], []).append(r)
    out = []
    for ten, rs in model.items():
        truong = {"cpu": lambda r: r["cpu"],
                  "gpu": lambda r: f"card {'rời' if r['card_roi'] == 'Có' else 'tích hợp'} {r['gpu']}",
                  "ram": lambda r: f"RAM {r['ram_gb']}GB", "o_cung": lambda r: r["o_cung"],
                  "kg": lambda r: f"{_so(r['can_nang_kg'])}kg" if r["can_nang_kg"] else None}
        chung = [k for k, f in truong.items() if len({f(r) for r in rs}) == 1]
        dau = ", ".join(filter(None, [ten] + [truong[k](rs[0]) for k in chung]))
        ban = [" ".join(filter(None, [*(f(r) for k, f in truong.items() if k not in chung), r["gia_hien_thi"],
                                      f"({r['so_voi_ngan_sach']})" if r.get("so_voi_ngan_sach") else None])) for r in rs]
        out.append(f"{dau}: {'; '.join(ban)}")
    return out


def _so(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def ghi_nho(message: str, out: dict, tinh_san: list | None = None) -> str:
    """Một dòng ghi lại lượt vừa xong: khách hỏi gì, dữ liệu trả về gì. Số liệu lấy từ CSDL, không lấy từ lời AI."""
    if tinh_san:                                       # so sánh hai máy: số chênh lệch đã gồm đủ ý chính
        kq = ". ".join(tinh_san)
    elif out["results"] and "ten_model" in out["results"][0]:
        kq = " | ".join(_gop_may(out["results"][:4]))
        if len(out["results"]) > 4:
            kq += f" (và {len(out['results']) - 4} máy khác)"
    else:
        kq = out["reply"].split("\nNguồn")[0]
        kq = " ".join(kq.split())[:200]
    return f"Khách: {message[:160]} => {kq}"


def lich_su(history: list[dict], settings) -> tuple[list[dict], str]:
    """Trả về (các tin nhắn cũ gửi nguyên dạng, khối ghi nhớ). Chỉ một trong hai có nội dung."""
    kieu = settings.ky_thuat.lich_su
    if kieu == "ghi_nho":
        notes = [h["ghi_nho"] for h in history if h.get("ghi_nho")]
        if notes or not history:
            return [], "\n".join(f"{i}. {n}" for i, n in enumerate(notes, 1))
    if kieu == "day_du":
        return [{"role": h["role"], "content": h["content"]} for h in history], ""
    return [{"role": h["role"], "content": h["content"][:HISTORY_ASSISTANT_CHARS if h["role"] == "assistant" else 500]}
            for h in history[-settings.history_messages:]], ""


class AnswerCache:
    """LRU có hạn dùng, nằm trong bộ nhớ server (mất khi khởi động lại)."""
    def __init__(self, max_items: int = 300, ttl: float = 24 * 3600):
        self._data: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self._max, self._ttl = max_items, ttl

    def get(self, key):
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            if time.monotonic() - item[0] > self._ttl:
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return copy.deepcopy(item[1])

    def put(self, key, value) -> None:
        with self._lock:
            self._data[key] = (time.monotonic(), copy.deepcopy(value))
            self._data.move_to_end(key)
            while len(self._data) > self._max:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


CACHE = AnswerCache()


def cache_key(message: str, history: list[dict], settings) -> tuple:
    """Có cả lịch sử trong khóa: 'còn Dell thì sao?' có nghĩa khác nhau tùy câu trước.
    Có thời điểm sửa CSDL: nạp dữ liệu mới thì câu trả lời cũ tự hết hiệu lực."""
    msg = re.sub(r"\s+", " ", message.lower()).strip(" ?.!")
    ctx = tuple((h["role"], h["content"]) for h in history) + (repr(trang_thai(history)),)   # máy đã xem khác -> trả lời khác
    return (settings.phien_ban, settings.llm_mode, settings.llm_model, settings.db_path.stat().st_mtime_ns, msg, ctx)
