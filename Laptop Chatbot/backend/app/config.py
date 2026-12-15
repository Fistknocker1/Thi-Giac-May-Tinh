"""Đọc cấu hình từ biến môi trường hoặc file backend/.env (không bao giờ ghi key vào code)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv không bắt buộc khi test
    load_dotenv = None

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

if load_dotenv:
    load_dotenv(BACKEND_DIR / ".env")


def _bool(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    llm_mode: str                 # "openai" hoặc "mock"
    openai_api_key: str | None
    openai_model: str
    db_path: Path
    max_message_chars: int
    history_messages: int
    llm_timeout: float
    cors_origins: tuple
    debug: bool


def get_settings() -> Settings:
    key = (os.getenv("OPENAI_API_KEY") or "").strip() or None
    mode = (os.getenv("LLM_MODE") or "").strip().lower()
    if mode not in {"openai", "mock"}:
        mode = "openai" if key else "mock"

    db_path = Path(os.getenv("DB_PATH") or PROJECT_DIR / "02_Data" / "laptop.db")
    if not db_path.is_absolute():
        db_path = (BACKEND_DIR / db_path).resolve()

    origins = tuple(o.strip() for o in (os.getenv("CORS_ORIGINS") or "").split(",") if o.strip())
    return Settings(
        llm_mode=mode,
        openai_api_key=key,
        openai_model=(os.getenv("OPENAI_MODEL") or "gpt-4.1-mini").strip(),
        db_path=db_path,
        max_message_chars=_int("MAX_MESSAGE_CHARS", 500),
        history_messages=_int("HISTORY_MESSAGES", 6),
        llm_timeout=float(_int("LLM_TIMEOUT", 30)),
        cors_origins=origins,
        debug=_bool(os.getenv("DEBUG", "0")),
    )
