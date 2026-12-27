"""Đọc cấu hình từ biến môi trường hoặc file backend/.env (không bao giờ ghi key vào code)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .phien_ban import MAC_DINH, PHIEN_BAN, KyThuat

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv không bắt buộc khi test
    load_dotenv = None

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

if load_dotenv:
    load_dotenv(BACKEND_DIR / ".env")

# Cổng tương thích OpenAI của Gemini: dùng được thư viện `openai` với khóa và mô hình của Google.
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


def _clean_key(value: str | None) -> str | None:
    """Bỏ khoảng trắng và dấu ngoặc kép thừa (lỗi hay gặp khi dán key vào .env)."""
    value = (value or "").strip().strip("\"'").strip()
    return value or None


def _bool(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    llm_mode: str                 # "gemini", "openai" hoặc "mock"
    gemini_api_key: str | None
    gemini_model: str
    openai_api_key: str | None
    openai_model: str
    reasoning_effort: str
    db_path: Path
    max_message_chars: int
    history_messages: int
    llm_timeout: float
    cors_origins: tuple
    debug: bool
    toi_uu: bool = True            # False = chạy như bản gốc v0, không lối tắt, không bộ nhớ đệm
    phien_ban: str = MAC_DINH      # xem phien_ban.py
    bo_nho_dem: bool = True        # tắt khi đo để lần chạy nào cũng gọi AI thật
    temperature: float | None = None   # None = theo mặc định từng bước; công cụ đo đặt 0
    llm_retries: int = 2           # số lần thư viện tự gọi lại khi lỗi mạng (công cụ đo đặt 0 để thời gian không bị lẫn)
    usd_vnd: int = 26000           # tỷ giá giả định để đổi chi phí sang đồng
    usage_log: Path | None = None  # file nhật ký token; None = không ghi

    @property
    def ky_thuat(self) -> KyThuat:
        return PHIEN_BAN[self.phien_ban if self.toi_uu else "v0"]

    # --- thông tin của nhà cung cấp đang được dùng (suy ra từ llm_mode) ---
    @property
    def llm_api_key(self) -> str | None:
        return {"gemini": self.gemini_api_key, "openai": self.openai_api_key}.get(self.llm_mode)

    @property
    def llm_model(self) -> str:
        return {"gemini": self.gemini_model, "openai": self.openai_model}.get(self.llm_mode, "mock")

    @property
    def llm_base_url(self) -> str | None:
        return GEMINI_BASE_URL if self.llm_mode == "gemini" else None


def get_settings() -> Settings:
    gemini_key = _clean_key(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    openai_key = _clean_key(os.getenv("OPENAI_API_KEY"))
    mode = (os.getenv("LLM_MODE") or "").strip().lower()
    if mode not in {"gemini", "openai", "mock"}:      # để trống: tự chọn, ưu tiên Gemini
        mode = "gemini" if gemini_key else "openai" if openai_key else "mock"

    db_path = Path(os.getenv("DB_PATH") or PROJECT_DIR / "02_Data" / "laptop.db")
    if not db_path.is_absolute():
        db_path = (BACKEND_DIR / db_path).resolve()

    phien_ban = (os.getenv("PHIEN_BAN") or MAC_DINH).strip().lower()
    origins = tuple(o.strip() for o in (os.getenv("CORS_ORIGINS") or "").split(",") if o.strip())
    return Settings(
        llm_mode=mode,
        gemini_api_key=gemini_key,
        gemini_model=(os.getenv("GEMINI_MODEL") or "gemini-3.1-flash-lite").strip().removeprefix("models/"),
        openai_api_key=openai_key,
        openai_model=(os.getenv("OPENAI_MODEL") or "gpt-6-luna").strip(),
        reasoning_effort=(os.getenv("REASONING_EFFORT") or "low").strip().lower(),
        db_path=db_path,
        max_message_chars=_int("MAX_MESSAGE_CHARS", 500),
        history_messages=_int("HISTORY_MESSAGES", 6),
        llm_timeout=float(_int("LLM_TIMEOUT", 30)),
        cors_origins=origins,
        debug=_bool(os.getenv("DEBUG", "0")),
        toi_uu=_bool(os.getenv("TOI_UU") or "1"),
        phien_ban=phien_ban if phien_ban in PHIEN_BAN else MAC_DINH,
        usd_vnd=_int("USD_VND", 26000),
        usage_log=BACKEND_DIR / "logs" / "usage.jsonl" if _bool(os.getenv("USAGE_LOG") or "1") else None,
    )
