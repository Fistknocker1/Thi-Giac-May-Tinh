"""Điều phối toàn bộ luồng: Tin nhắn -> kiểm tra -> AI phân tích -> truy vấn CSDL -> AI diễn đạt -> trả lời."""
from __future__ import annotations

import logging
import re
import time

from . import llm, may_khac, rag, toi_uu, usage
from .config import Settings, get_settings
from .db import connect, get_dates, get_meta, list_brands
from .guard import check_message
from .llm import LLMError
from .search import (USE_CASE_RULES, SearchResult, bo_dieu_kien_tu_them, describe_filters, has_constraints,
                     mo_ta_nhu_cau, normalize_intent, run_intent)

log = logging.getLogger("chatbot.pipeline")

MSG_EMPTY = "Bạn hãy nhập câu hỏi về laptop nhé."
MSG_BLOCKED = ("Mình không thể chia sẻ thông tin cấu hình nội bộ hay khóa truy cập của hệ thống. "
               "Nếu bạn cần chọn laptop, hãy cho mình biết ngân sách và nhu cầu sử dụng nhé.")
MSG_OUT_OF_SCOPE = ("Mình là trợ lý tư vấn laptop nên chưa thể trả lời câu hỏi này. Bạn có thể hỏi mình về "
                    "thông số, giá tham khảo, so sánh hoặc gợi ý laptop theo ngân sách và nhu cầu nhé.")
MSG_CLARIFY = ("Bạn cho mình biết thêm ngân sách và nhu cầu sử dụng chính (học tập, lập trình, đồ họa, "
               "chơi game...) để mình gợi ý chính xác hơn nhé?")


MSG_NO_KNOWLEDGE = ("Kho kiến thức của mình chưa có nội dung cho câu hỏi này nên mình không trả lời để tránh sai. "
                    "Bạn có thể hỏi về RAM, CPU, card đồ họa, màn hình, ổ cứng, hoặc cho mình biết ngân sách và "
                    "nhu cầu để mình tìm máy.")


MSG_NO_HISTORY = "Cuộc trò chuyện này chưa có gì để tóm tắt. Bạn hỏi mình về một chiếc laptop trước nhé."
_HOI_LINK = re.compile(r"(?<!\w)(?:link|website|web|url|đường dẫn|trang (?:sản phẩm|bán|mua))(?!\w)", re.I)


def fmt_ngay(d: str | None) -> str | None:
    """'2026-12-01' -> '01/12/2026' (giữ nguyên nếu không đúng định dạng)."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", d or "")
    return f"{m[3]}/{m[2]}/{m[1]}" if m else d


def cau_gia(d: str | None, moi: str | None = None) -> str:
    if d and moi and moi != d:
        return f"giá tham khảo, ghi nhận từ ngày {fmt_ngay(d)} đến ngày {fmt_ngay(moi)}"
    return f"giá tham khảo tại ngày {fmt_ngay(d)}" if d else "giá tham khảo (chưa ghi nhận ngày thu thập)"


def clean_message(message: str, max_chars: int) -> str:
    message = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", message or "")   # bỏ ký tự điều khiển
    return re.sub(r"\s+", " ", message).strip()[:max_chars]


def _simple(kind: str, text: str, meta: dict | None = None) -> dict:
    meta = meta or {}
    return {"reply": text, "intent": kind, "results": [], "tong_so_phu_hop": None,
            "nguon": meta.get("nguon"), "ngay_thu_thap": meta.get("ngay_thu_thap"),
            "ngay_moi_nhat": meta.get("ngay_moi_nhat")}


def _no_result_message(it, res: SearchResult) -> str:
    if res.da_het:
        return (f"Mình đã giới thiệu hết {res.total_models} mẫu khớp với yêu cầu ({describe_filters(it)}). "
                "Bạn thử tăng ngân sách, đổi hãng hoặc bớt một điều kiện để mình tìm thêm mẫu khác nhé.")
    notes = " ".join(res.notes)
    if it.model_keywords:
        names = ", ".join(f'"{k}"' for k in it.model_keywords)
        return (f"Mình không tìm thấy {names} trong cơ sở dữ liệu nên không có thông tin để cung cấp "
                "(mình không đoán số liệu). Bạn thử hỏi model khác hoặc cho mình biết ngân sách và nhu cầu "
                "để mình gợi ý nhé.")
    extra = f" {notes}" if notes else ""
    return (f"Mình không tìm thấy laptop nào trong cơ sở dữ liệu khớp với yêu cầu ({describe_filters(it)}).{extra} "
            "Bạn thử tăng ngân sách hoặc bỏ bớt một điều kiện nhé.")


def build_payload(it, res: SearchResult, meta: dict, message: str = "") -> dict:
    notes = list(res.notes)
    for u in it.unsupported:
        notes.append(f"Khách hỏi về '{u}' nhưng CSDL chưa có thông tin này.")
    loai = {"search": "tim_kiem", "compare": "so_sanh", "stats": "thong_ke"}.get(it.intent, "tim_kiem")
    # chỉ gửi link khi khách hỏi tới, vì mỗi link tốn thêm token
    bo = () if _HOI_LINK.search(message) else ("link",)
    rows = [{k: v for k, v in r.items() if k not in bo} for r in res.rows]
    out = {
        "loai": loai,
        "bo_loc_da_ap_dung": describe_filters(it),
        "quy_tac_nhu_cau": ({USE_CASE_RULES[it.use_case]["ten"]: mo_ta_nhu_cau(it)}
                            if it.use_case and not it.noi_long and not it.model_keywords else None),
        "tong_so_may_phu_hop": res.total,
        "tong_so_model": res.total_models,
        "so_dong_hien_thi": len(res.rows),
        "khop_gan_dung": res.fuzzy,
        "ghi_chu": notes,
        "ket_qua": rows,
        "nguon": meta.get("nguon"),
        "cau_nhac_gia": cau_gia(meta.get("ngay_thu_thap"), meta.get("ngay_moi_nhat")),
        "hoi_dich_danh": bool(it.model_keywords),     # chỉ dùng trong code, không gửi AI
    }
    if res.tinh_san:
        out["tinh_san"] = res.tinh_san
    return out


def ghi_nguon(rows: list[dict], reply: str, toi_da: int = 5) -> list[str]:
    """Mã các máy đã dùng (LT + số id trong CSDL). Ưu tiên máy được nhắc tên trong câu trả lời."""
    co_ma = [r for r in rows if r.get("id")]
    nhac = [r for r in co_ma if r["ten_model"].lower() in reply.lower()] or co_ma
    return [f"LT{r['id']}" for r in nhac[:toi_da]]


def render_plain(payload: dict) -> str:
    """Câu trả lời dựng bằng code (không dùng AI). Dùng cho chế độ mock và khi AI bị lỗi."""
    lines = []
    if payload["loai"] == "thong_ke":
        lines.append("Số mẫu theo hãng (" + payload["bo_loc_da_ap_dung"] + "):")
        lines += [f"- {r['hang']}: {r['so_mau']} mẫu" for r in payload["ket_qua"]]
        return "\n".join(lines)
    if payload["khop_gan_dung"]:
        lines.append("Không có đúng model bạn hỏi; đây là các model gần giống nhất trong dữ liệu:")
    elif payload["loai"] == "tim_kiem" and payload["tong_so_may_phu_hop"]:
        muc = "gần với nhu cầu" if any(r.get("chua_dat") for r in payload["ket_qua"]) else "phù hợp"
        lines.append(f"Có {payload['tong_so_may_phu_hop']} cấu hình {muc} ({payload['bo_loc_da_ap_dung']}). "
                     f"Đây là {min(3, payload['so_dong_hien_thi'])} máy nổi bật:")
    rows = payload["ket_qua"]
    shown = rows if payload["loai"] != "tim_kiem" else rows[:3]   # so sánh: nêu đủ; tìm kiếm: 3 máy, còn lại xem bảng
    for r in shown:
        kg = f"{r['can_nang_kg']} kg" if r["can_nang_kg"] else "chưa có dữ liệu cân nặng"
        tag = f"[{r['yeu_cau']}] " if r.get("yeu_cau") else ""
        card = f"card {r['gpu']}, " if r["card_roi"] == "Có" else ""
        lines.append(f"- {tag}{r['ten_model']}: CPU {r['cpu']}, {card}RAM {r['ram_gb']}GB, "
                     f"{r['o_cung'] or 'chưa có dữ liệu ổ cứng'}, {kg}, giá {r['gia_hien_thi']}"
                     + (f" ({r['so_voi_ngan_sach']})" if r.get("so_voi_ngan_sach") else "")
                     + (f", link: {r['link']}" if r.get("link") else "")
                     + (f" (chưa đạt: {r['chua_dat']})" if r.get("chua_dat") else ""))
    if len(rows) > len(shown):
        lines.append(f"Còn {len(rows) - len(shown)} máy khác trong bảng so sánh bên dưới.")
    lines += [f"{n}." for n in payload.get("tinh_san", [])]
    lines += [f"Lưu ý: {n}" for n in payload["ghi_chu"]]
    if payload["quy_tac_nhu_cau"]:
        (uc, mo_ta), = payload["quy_tac_nhu_cau"].items()
        lines.append(f"Quy tắc chọn máy cho nhu cầu '{uc}': {mo_ta}.")
    lines.append(f"Lưu ý: đây là {payload['cau_nhac_gia']}.")
    return "\n".join(lines)


def answer_knowledge(message: str, settings: Settings, meta: dict) -> dict:
    """Nhánh RAG trên tài liệu: tìm đoạn liên quan -> AI diễn đạt -> code ghi nguồn (AI không tự ghi nguồn)."""
    kt = settings.ky_thuat
    t = time.perf_counter()
    hits = rag.search(message, kt.top_k, kt.doan, kt.nguong)
    t = time.perf_counter() - t
    if not hits:
        return {**_simple("no_result", MSG_NO_KNOWLEDGE, meta), "t_truy_xuat": t}
    ok = True
    if settings.llm_mode == "mock":
        reply = hits[0].chunk.noi_dung
    else:
        try:
            reply = llm.compose_knowledge(message, hits, settings)
        except LLMError:
            log.warning("Diễn đạt kiến thức bằng AI lỗi, dùng nguyên văn đoạn tài liệu")
            reply, ok = hits[0].chunk.noi_dung, False
    docs = [{"id": h.chunk.id, "tai_lieu": h.chunk.tai_lieu, "muc": h.chunk.muc} for h in hits]
    # mock và dự phòng chỉ dùng đoạn đầu; AI thì được đọc mọi đoạn trong docs
    cited = docs if ok and settings.llm_mode != "mock" else docs[:1]
    reply += "\nNguồn trong kho kiến thức: " + "; ".join(f"[{d['id']}] {d['muc']}" for d in cited)
    return {**_simple("knowledge", reply, meta), "tai_lieu": cited, "nguon_id": [d["id"] for d in cited],
            "t_truy_xuat": t, "_luu_duoc": ok}


def answer_recap(message: str, history: list[dict], settings: Settings, meta: dict) -> dict:
    if not history:
        return _simple("clarify", MSG_NO_HISTORY, meta)
    ok, notes = True, [h["ghi_nho"] for h in history if h.get("ghi_nho")]
    du_phong = "Những gì bạn đã hỏi:\n" + "\n".join(f"- {n}" for n in notes)
    if settings.llm_mode == "mock":
        reply = du_phong
    else:
        try:
            reply = llm.compose_recap(message, history, settings)
        except LLMError:
            log.warning("Tóm tắt bằng AI lỗi, dùng ghi nhớ do code viết")
            reply, ok = du_phong, False
    return {**_simple("recap", reply, meta), "_luu_duoc": ok}


def handle_chat(message: str, history: list[dict], settings: Settings | None = None) -> dict:
    """Vỏ ngoài: bộ nhớ đệm + đếm token. Phần xử lý câu hỏi nằm ở _handle."""
    settings = settings or get_settings()
    message = clean_message(message, settings.max_message_chars)
    token = usage.start()
    try:
        key = None
        if settings.toi_uu and settings.bo_nho_dem and settings.llm_mode != "mock" and message and not check_message(message):
            key = toi_uu.cache_key(message, history, settings)
            hit = toi_uu.CACHE.get(key)
            if hit is not None:
                usage.count("tu_bo_nho_dem")
                return {**hit, "su_dung": _su_dung(settings, tu_bo_nho_dem=True)}
        out = _handle(message, history, settings)
        out["du_phong"] = out.get("_luu_duoc") is False      # AI lỗi ở bước diễn đạt, đang dùng câu dựng sẵn
        out["trang_thai"] = may_khac.cap_nhat(may_khac.trang_thai(history), out["results"], out.pop("_it", None))
        out["ghi_nho"] = toi_uu.ghi_nho(message, out, out.pop("_tinh_san", None))
        # Chỉ lưu câu trả lời trọn vẹn: nếu AI vừa lỗi phải dùng câu dự phòng thì lần sau nên thử lại
        if out.pop("_luu_duoc", False) and key is not None:
            toi_uu.CACHE.put(key, out)
        return {**out, "su_dung": _su_dung(settings)}
    finally:
        usage.finish(token)


def _su_dung(settings: Settings, tu_bo_nho_dem: bool = False) -> dict:
    u = usage.current()
    return {**u, "chi_phi_vnd": usage.to_vnd(u["chi_phi_usd"], settings.usd_vnd), "tu_bo_nho_dem": tu_bo_nho_dem}


def _handle(message: str, history: list[dict], settings: Settings) -> dict:
    t0 = time.perf_counter()
    if not message:
        return _simple("invalid", MSG_EMPTY)

    why = check_message(message)
    if why:
        log.warning("Chặn tin nhắn (%s)", why)
        return _simple("blocked", MSG_BLOCKED)

    con = connect(settings.db_path)
    try:
        brands, meta = list_brands(con), get_meta(con)
        da_co = may_khac.trang_thai(history)
        raw = toi_uu.parse_guided(message) if settings.toi_uu else None
        if raw is None and settings.toi_uu and da_co["bo_loc"] and may_khac.chi_xin_may_khac(message):
            raw = {"intent": "search", "may_khac": True}      # bộ lọc cũ được điền lại ở may_khac.ap_dung
        if raw is not None:
            usage.count("loi_tat")
        else:
            raw = llm.parse_intent(message, history, brands, settings, con)
        it = normalize_intent(raw, brands)
        bo_dieu_kien_tu_them(it, " ".join([h["content"] for h in history if h["role"] == "user"] + [message]), da_co["bo_loc"])
        may_khac.ap_dung(it, message, da_co, has_constraints)

        if it.intent == "out_of_scope":
            return _simple("out_of_scope", MSG_OUT_OF_SCOPE, meta)
        if it.intent == "knowledge":
            return answer_knowledge(message, settings, meta)
        if it.intent == "recap":
            return answer_recap(message, history, settings, meta)
        if it.intent == "clarify" or (it.intent == "search" and not has_constraints(it)):
            return _simple("clarify", it.clarify_question or MSG_CLARIFY, meta)

        t = time.perf_counter()
        res = run_intent(con, it)
        t_truy_xuat = time.perf_counter() - t
        co_ma = [r for r in [*res.rows, res.goi_y] if r and "id" in r]
        ids = [r["id"] for r in co_ma]
        if ids:
            meta.update(get_dates(con, ids))
    finally:
        con.close()

    luu_duoc, nguon_id = True, []
    if not res.rows:
        reply = _no_result_message(it, res)
        kind = "no_result"
    else:
        kind = it.intent
        payload = build_payload(it, res, meta, message)
        try:
            reply = render_plain(payload) if settings.llm_mode == "mock" else llm.compose_answer(message, payload, settings)
        except LLMError:
            log.warning("Diễn đạt bằng AI lỗi, dùng câu trả lời dựng sẵn")
            reply, luu_duoc = render_plain(payload), False
        nguon_id = ghi_nguon(co_ma, reply)
        if nguon_id:                                   # code ghi nguồn, AI không tự ghi
            reply += "\nNguồn: " + ", ".join(nguon_id)

    log.info("intent=%s filters=[%s] rows=%d total=%s %.0fms", kind, describe_filters(it),
             len(res.rows), res.total, (time.perf_counter() - t0) * 1000)
    out = {"reply": reply, "intent": kind, "results": res.rows, "tong_so_phu_hop": res.total,
           "nguon": meta.get("nguon"), "ngay_thu_thap": meta.get("ngay_thu_thap"),
           "ngay_moi_nhat": meta.get("ngay_moi_nhat"), "_luu_duoc": luu_duoc,
           "nguon_id": nguon_id, "t_truy_xuat": t_truy_xuat, "_tinh_san": res.tinh_san, "_it": it}
    if settings.debug:
        out["debug_intent"] = vars(it)
    return out
