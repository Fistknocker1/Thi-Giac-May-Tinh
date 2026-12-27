"""RAG trên tài liệu: tìm đoạn kiến thức liên quan trong 02_Data/kien_thuc/*.md để đưa cho AI trả lời.

Dự án có HAI kiểu truy xuất (Retrieval), chọn theo ý định của câu hỏi:
  * Hỏi về MÁY (giá, cấu hình, gợi ý, so sánh) -> search.py truy vấn SQL. Số liệu phải chính xác tuyệt đối.
  * Hỏi về KIẾN THỨC (OLED là gì, 8GB RAM có đủ không) -> file này tìm đoạn văn bằng BM25.
Sau đó AI chỉ diễn đạt lại phần đã tìm được (Augmented Generation). Không tìm được gì -> không gọi AI.

Vì sao dùng BM25 mà chưa dùng embedding (tìm theo vector)? Kho chỉ có vài chục đoạn, BM25 chạy ngay trên máy chủ,
không tốn token, không cần key và giải thích được vì sao một đoạn được chọn. Kho lớn hơn thì nên thử embedding.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .config import PROJECT_DIR
from .guard import _fold

KB_DIR = PROJECT_DIR / "02_Data" / "kien_thuc"
TOP_K = 3
MIN_COVERAGE = 0.5      # ít nhất nửa số từ có nghĩa trong câu hỏi phải nằm trong đoạn (chặn câu lạc đề)
REL_SCORE = 0.45        # đoạn phụ phải đạt ít nhất 45% điểm của đoạn đầu, nếu không thì bỏ cho đỡ tốn token
K1, B = 1.5, 0.75       # hai hằng số quen dùng của BM25
HEADING_WEIGHT = 3      # từ nằm trong tiêu đề mục quan trọng hơn từ trong thân bài

# Từ quá chung, bỏ đi khi tìm (đã bỏ dấu)
STOP = set("""la va co khong the nao gi thi nen chon cho cua voi mot cac nhung khi de duoc hay hoac nhu bao nhieu
    minh em toi ban a nhe laptop may tinh mua can hon nhau khac dung vay ay sao vi tai loai nao do o ve ra vao
    phai muon hoi giup biet nay kia thoi rat qua lam loi""".split())


@dataclass(frozen=True)
class Chunk:
    tai_lieu: str
    muc: str
    noi_dung: str


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float
    coverage: float


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", _fold(text)) if w not in STOP]


def _terms(text: str) -> list[str]:
    """Từ đơn + cặp từ liền nhau ("do phan", "phan giai"): tiếng Việt nhiều từ ghép, cặp từ giúp tìm đúng hơn."""
    w = _words(text)
    return w + [f"{a} {b}" for a, b in zip(w, w[1:])]


def load_chunks(kb_dir: Path = KB_DIR) -> list[Chunk]:
    """Cắt mỗi file theo tiêu đề '## ': mỗi mục là một đoạn trọn ý, có nguồn rõ ràng để trích dẫn."""
    out = []
    for path in sorted(Path(kb_dir).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = re.search(r"^# (.+)$", text, flags=re.M)
        for part in re.split(r"^## ", text, flags=re.M)[1:]:
            muc, _, body = part.partition("\n")
            if body.strip():
                out.append(Chunk(title[1].strip() if title else path.stem, muc.strip(), " ".join(body.split())))
    return out


class Index:
    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.tf = [Counter(_terms(c.muc) * HEADING_WEIGHT + _terms(c.noi_dung)) for c in chunks]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1
        df = Counter(term for t in self.tf for term in t)
        n = len(chunks)
        self.idf = {term: math.log(1 + (n - d + 0.5) / (d + 0.5)) for term, d in df.items()}

    def search(self, question: str, k: int = TOP_K) -> list[Hit]:
        terms, words = set(_terms(question)), set(_words(question))
        if not words:
            return []
        hits = []
        for chunk, tf, length in zip(self.chunks, self.tf, self.len):
            score = sum(self.idf[t] * tf[t] * (K1 + 1) / (tf[t] + K1 * (1 - B + B * length / self.avg))
                        for t in terms if t in tf)
            if score > 0:
                hits.append(Hit(chunk, score, sum(w in tf for w in words) / len(words)))
        hits.sort(key=lambda h: -h.score)
        if not hits or hits[0].coverage < MIN_COVERAGE:
            return []
        return [h for h in hits[:k] if h.score >= REL_SCORE * hits[0].score]


@lru_cache(maxsize=1)
def get_index() -> Index:
    return Index(load_chunks())


def search(question: str, k: int = TOP_K) -> list[Hit]:
    return get_index().search(question, k)
