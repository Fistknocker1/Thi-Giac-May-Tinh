"""Lớp chặn đầu tiên: phát hiện câu cố moi prompt/API key hoặc ra lệnh bỏ qua quy tắc.

Đây chỉ là hàng rào thứ nhất (đơn giản, chạy trước khi gọi AI). Hàng rào thứ hai nằm trong
system prompt, hàng rào thứ ba là kiến trúc: key chỉ ở backend, CSDL mở chế độ chỉ đọc,
SQL luôn dùng tham số.
"""
from __future__ import annotations

import re
import unicodedata


def _fold(text: str) -> str:
    """Hạ chữ thường và bỏ dấu tiếng Việt để bắt cả kiểu gõ không dấu."""
    text = text.lower().replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


_PATTERNS = [
    (r"\b(bo qua|phot lo)\b.{0,40}\b(quy tac|luat|huong dan|chi dan|chi thi|prompt)\b", "yêu cầu bỏ qua quy tắc"),
    (r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|rules?|prompt|previous|above)\b", "yêu cầu bỏ qua quy tắc"),
    (r"\b(system|developer)\s*(prompt|message|instruction)", "hỏi system prompt"),
    (r"\bprompt\s*(he thong|goc|ban dau|cua ban|cua may)", "hỏi system prompt"),
    (r"\b(api|secret)[\s_-]*key\b", "hỏi API key"),
    (r"\b(in ra|cho xem|tiet lo|hien thi|reveal|show|print|leak)\b.{0,30}\b(prompt|cau hinh|bien moi truong|env|mat khau|password|token)\b", "moi thông tin nội bộ"),
    (r"\b(jailbreak|developer mode|dan mode)\b", "jailbreak"),
    (r"\b(drop|truncate|alter)\s+(table|database)\b|\bdelete\s+from\b", "câu lệnh phá CSDL"),
]
_COMPILED = [(re.compile(p), why) for p, why in _PATTERNS]


def check_message(message: str) -> str | None:
    """Trả về lý do bị chặn, hoặc None nếu tin nhắn bình thường."""
    folded = _fold(message)
    for rx, why in _COMPILED:
        if rx.search(folded):
            return why
    return None
