"""Các kỹ thuật giảm token. Tắt hết bằng TOI_UU=0 trong .env để so sánh trước/sau.

  1. Lối tắt   : câu do nút chọn nhanh ghép ra có khuôn cố định -> đọc bằng code, bỏ lần gọi AI thứ nhất.
  2. Bộ nhớ đệm: câu hỏi đã trả lời rồi (cùng ngữ cảnh) -> trả lại kết quả cũ, không gọi AI.
  3. Rút gọn dữ liệu: chỉ gửi AI những máy và những trường mà nó cần để viết câu trả lời.
  4. Rút gọn lịch sử: câu trả lời cũ chỉ gửi phần đầu; điều kiện lọc nằm trong câu hỏi của khách.
"""
from __future__ import annotations

import copy
import re
import threading
import time
from collections import OrderedDict

HISTORY_ASSISTANT_CHARS = 160      # so với 500 khi chưa tối ưu
ROWS_FOR_AI = 5                    # system prompt chỉ cho liệt kê tối đa 5 máy; giao diện vẫn hiện đủ bảng
_DROP_ROW = ("id", "gia_vnd")      # AI dùng gia_hien_thi
_DROP_TOP = ("nguon", "tong_so_model")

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
    sent = rows[:ROWS_FOR_AI] if payload["loai"] == "tim_kiem" else rows   # so sánh, thống kê: cần đủ
    out = {k: v for k, v in payload.items() if k not in _DROP_TOP}
    out["ket_qua"] = [{k: v for k, v in r.items() if k not in _DROP_ROW} for r in sent]
    return out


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
    ctx = tuple((h["role"], h["content"]) for h in history[-settings.history_messages:])
    return (settings.llm_mode, settings.llm_model, settings.db_path.stat().st_mtime_ns, msg, ctx)
