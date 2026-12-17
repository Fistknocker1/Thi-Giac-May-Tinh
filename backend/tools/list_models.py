"""In ra danh sách mô hình mà KHÓA API đang cấu hình gọi được (không in ra khóa).

Chạy trong thư mục backend:   python -m tools.list_models
Chọn một tên trong danh sách rồi dán vào GEMINI_MODEL (hoặc OPENAI_MODEL) trong file .env.
"""
import sys

sys.stdout.reconfigure(encoding="utf-8")

from app.config import get_settings  # noqa: E402
from app.llm import _client           # noqa: E402


def main() -> None:
    s = get_settings()
    if s.llm_mode == "mock" or not s.llm_api_key:
        sys.exit("Chưa có API key trong file .env nên đang ở chế độ mock. Hãy điền GEMINI_API_KEY trước.")
    print(f"Nhà cung cấp: {s.llm_mode} | mô hình đang cấu hình: {s.llm_model}\n")
    try:
        models = _client(s.llm_api_key, s.llm_timeout, s.llm_base_url).models.list()
        ids = sorted(m.id.removeprefix("models/") for m in models)
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"Không lấy được danh sách mô hình: {type(exc).__name__}: {exc}")
    for mid in ids:
        print(("-> " if mid == s.llm_model else "   ") + mid)
    if s.llm_model not in ids:
        print(f"\nCẢNH BÁO: '{s.llm_model}' không có trong danh sách. Hãy đổi sang một tên ở trên.")


if __name__ == "__main__":
    main()
