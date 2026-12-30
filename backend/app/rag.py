"""RAG trên tài liệu: tìm đoạn kiến thức liên quan trong 02_Data/clean/kien_thuc/*.md để đưa cho AI trả lời.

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

KB_DIR = PROJECT_DIR / "02_Data" / "clean" / "kien_thuc"
TOP_K = 3
MIN_COVERAGE = 0.5      # ít nhất nửa số từ có nghĩa trong câu hỏi phải nằm trong đoạn (chặn câu lạc đề)
REL_SCORE = 0.45        # đoạn phụ phải đạt ít nhất 45% điểm của đoạn đầu, nếu không thì bỏ cho đỡ tốn token
K1, B = 1.5, 0.75       # hai hằng số quen dùng của BM25
CHARS_PER_TOKEN = 2.8   # ước lượng cho tiếng Việt, dùng khi cắt đoạn theo số token
OVERLAP = 0.12          # hai đoạn liền nhau chồng lên nhau 12% để không cắt mất ý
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
    id: str = ""            # ví dụ KT05-2 = mục thứ 2 của tài liệu KT05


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


def read_doc(path: Path) -> tuple[dict, str]:
    """Tách phần metadata (giữa hai dòng ---) khỏi nội dung. Metadata không đưa cho AI nên không tốn token."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, flags=re.S)
    if not m:
        return {"id": path.stem}, text
    meta = dict(line.split(": ", 1) for line in m[1].splitlines() if ": " in line)
    return {"id": path.stem, **meta}, text[m.end():]


def _cat_theo_token(text: str, so_token: int) -> list[str]:
    size, out, cur = int(so_token * CHARS_PER_TOKEN), [], []
    for w in text.split():
        if cur and len(" ".join(cur)) + 1 + len(w) > size:
            out.append(" ".join(cur))
            keep, n = [], 0
            while cur and n < size * OVERLAP:
                keep.insert(0, cur.pop()); n += len(keep[0]) + 1
            cur = keep
        cur.append(w)
    return out + [" ".join(cur)] if cur else out


def load_chunks(kb_dir: Path = KB_DIR, doan: str | int = "muc", mo_rong: bool = True) -> list[Chunk]:
    """doan="muc": cắt theo tiêu đề '## ', mỗi mục là một đoạn trọn ý, có nguồn rõ ràng để trích dẫn.
    doan=800: cắt theo số token (bản gốc v0); tài liệu ngắn hơn 800 token thì cả tài liệu là một đoạn.
    mo_rong=False: chỉ dùng 9 tài liệu đầu (KT01-KT09), đúng kho lúc đo v0-v6."""
    out = []
    for path in sorted(Path(kb_dir).glob("*.md")):
        meta, text = read_doc(path)
        if not mo_rong and meta["id"] > "KT09":
            continue
        m = re.search(r"^# (.+)$", text, flags=re.M)
        title = m[1].strip() if m else path.stem
        parts = re.split(r"^## ", text, flags=re.M)[1:]
        if doan == "muc":
            for i, part in enumerate(parts, 1):
                muc, _, body = part.partition("\n")
                if body.strip():
                    out.append(Chunk(title, muc.strip(), " ".join(body.split()), f"{meta['id']}-{i}"))
        else:
            pieces = _cat_theo_token("\n".join(parts), int(doan))
            for i, p in enumerate(pieces, 1):
                many = len(pieces) > 1
                out.append(Chunk(title, title + (f" (phần {i})" if many else ""), p, meta["id"] + (f".{i}" if many else "")))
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

    def search(self, question: str, k: int = TOP_K, nguong: bool = True) -> list[Hit]:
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
        return [h for h in hits[:k] if not nguong or h.score >= REL_SCORE * hits[0].score]


@lru_cache(maxsize=4)
def get_index(doan: str | int = "muc", mo_rong: bool = True) -> Index:
    return Index(load_chunks(doan=doan, mo_rong=mo_rong))


_CHU_CHUNG = re.compile(r"\b(?:uu (?:diem )?(?:va )?nhuoc diem|uu diem|nhuoc diem|dac diem|so voi|tac dung|cong dung|y nghia|the con|con|cu the|chi tiet|giai thich)\b")


def _tim_cot_loi(kho: Index, question: str, k: int, nguong: bool) -> list[Hit]:
    """'HDD là gì và có ưu nhược điểm gì?' -> bỏ 'ưu nhược điểm', chỉ còn 'hdd' để tìm.
    Tìm rộng hơn nên điều kiện chặt hơn: từ khóa phải nằm ngay trong tiêu đề của đoạn đứng đầu."""
    cau = _CHU_CHUNG.sub(" ", _fold(question))
    hits = kho.search(cau, k, nguong)
    return hits if hits and hits[0].coverage >= .6 and set(_words(cau)) & set(_words(hits[0].chunk.muc)) else []


def search(question: str, k: int = TOP_K, doan: str | int = "muc", nguong: bool = True, mo_rong: bool = True) -> list[Hit]:
    """Không có đoạn nào đủ khớp thì trả về rỗng ở MỌI phiên bản: chặn câu ngoài kho là quy tắc an toàn, không phải tối ưu."""
    kho = get_index(doan, mo_rong)
    return kho.search(question, k, nguong) or (_tim_cot_loi(kho, question, k, nguong) if mo_rong else [])
