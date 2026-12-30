"""Lớp API (FastAPI). Chạy: uvicorn app.main:app --reload  ->  mở http://127.0.0.1:8000/docs"""
from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import usage
from .config import get_settings
from .db import connect, get_meta
from .llm import LLMError
from .pipeline import clean_message, handle_chat
from .sessions import SessionStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("chatbot.api")

settings = get_settings()
sessions = SessionStore()


@asynccontextmanager
async def lifespan(_: FastAPI):
    con = connect(settings.db_path)          # lỗi rõ ràng ngay lúc khởi động nếu chưa có laptop.db
    meta = get_meta(con)
    con.close()
    log.info("CSDL: %s laptop | chế độ AI: %s | mô hình: %s",
             meta["so_laptop"], settings.llm_mode, settings.llm_model)
    if settings.llm_mode == "mock":
        log.warning("Đang chạy chế độ MOCK (không gọi AI thật). Điền GEMINI_API_KEY vào .env để dùng AI thật.")
    yield


app = FastAPI(title="Chatbot tư vấn laptop", version="0.1.0", lifespan=lifespan)

if settings.cors_origins:
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=settings.max_message_chars)
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    intent: str
    results: list[dict] = []
    tong_so_phu_hop: int | None = None
    nguon: str | None = None
    ngay_thu_thap: str | None = None   # ngày cũ nhất trong các máy đang hiển thị
    ngay_moi_nhat: str | None = None   # khác ngày trên nếu bảng có máy thuộc nhiều đợt thu thập
    tai_lieu: list[dict] = []          # nguồn trong kho kiến thức (chỉ có ở câu hỏi kiến thức)
    goi_y: list[str] = []              # câu hỏi tiếp theo để khách bấm (v7)
    su_dung: dict | None = None        # token và chi phí ước tính của câu hỏi này


@app.get("/health")
def health():
    con = connect(settings.db_path)
    try:
        meta = get_meta(con)
        so_hang = con.execute("SELECT COUNT(DISTINCT hang_id) FROM laptop").fetchone()[0]
    finally:
        con.close()
    return {"status": "ok", "llm_mode": settings.llm_mode, "so_laptop": meta["so_laptop"],
            "so_hang": so_hang, "ngay_moi_nhat": meta["ngay_moi_nhat"]}


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    # `def` (không async) để FastAPI chạy trong thread riêng: gọi AI/CSDL là việc chặn (blocking)
    if not clean_message(req.message, settings.max_message_chars):
        raise HTTPException(status_code=422, detail="Tin nhắn không được để trống.")
    sid = req.session_id or uuid.uuid4().hex
    history = sessions.get(sid)
    try:
        result = handle_chat(req.message, history, settings)
    except LLMError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception:  # noqa: BLE001 - không lộ chi tiết lỗi nội bộ ra ngoài
        log.exception("Lỗi không mong đợi khi xử lý /chat")
        raise HTTPException(status_code=500, detail="Có lỗi xảy ra phía máy chủ. Vui lòng thử lại.")
    sessions.append(sid, "user", req.message)
    sessions.append(sid, "assistant", result["reply"], result.get("ghi_nho"), result.get("trang_thai"))
    return ChatResponse(session_id=sid, **{k: result[k] for k in
                        ("reply", "intent", "results", "tong_so_phu_hop", "nguon", "ngay_thu_thap",
                         "ngay_moi_nhat")},
                        tai_lieu=result.get("tai_lieu", []), goi_y=result.get("goi_y", []), su_dung=result.get("su_dung"))


@app.get("/usage")
def usage_summary():
    """Tổng token và chi phí ước tính từ lúc server khởi động (chỉ có số liệu, không có nội dung câu hỏi)."""
    return usage.summary(settings)


@app.get("/history/{session_id}")
def history(session_id: str):
    return {"session_id": session_id, "messages": [{"role": m["role"], "content": m["content"]} for m in sessions.get(session_id)]}


# --- Phục vụ giao diện (thư mục laptop-chatbot/frontend) ---
# PHẢI đặt cuối file: các đường dẫn API ở trên (/chat, /health, /usage, /history, /docs) được ưu tiên,
# mọi đường dẫn còn lại (kể cả "/") rơi vào thư mục frontend.
class GiaoDien(StaticFiles):
    """Dặn trình duyệt luôn hỏi lại máy chủ xem file có bản mới không, để sửa giao diện xong là thấy ngay."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/", GiaoDien(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    log.warning("Không thấy thư mục giao diện: %s", FRONTEND_DIR)
