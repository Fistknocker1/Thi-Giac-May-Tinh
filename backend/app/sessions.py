"""Lưu lịch sử hội thoại trong bộ nhớ theo từng phiên (UC05). Mất khi tắt server - đủ cho đồ án."""
from __future__ import annotations

import threading
from collections import OrderedDict, deque


class SessionStore:
    def __init__(self, max_sessions: int = 500, max_messages: int = 20):
        self._data: OrderedDict[str, deque] = OrderedDict()
        self._lock = threading.Lock()
        self._max_sessions = max_sessions
        self._max_messages = max_messages

    def get(self, session_id: str) -> list[dict]:
        with self._lock:
            return list(self._data.get(session_id, []))

    def append(self, session_id: str, role: str, content: str, ghi_nho: str | None = None,
               trang_thai: dict | None = None) -> None:
        with self._lock:
            if session_id not in self._data:
                self._data[session_id] = deque(maxlen=self._max_messages)
            self._data.move_to_end(session_id)
            msg = {"role": role, "content": content}
            if ghi_nho:                              # một dòng số liệu chính của lượt này, xem toi_uu.lich_su
                msg["ghi_nho"] = ghi_nho
            if trang_thai:                           # các máy đã giới thiệu và bộ lọc gần nhất, xem may_khac.py
                msg["trang_thai"] = trang_thai
            self._data[session_id].append(msg)
            while len(self._data) > self._max_sessions:  # chống phình bộ nhớ
                self._data.popitem(last=False)
