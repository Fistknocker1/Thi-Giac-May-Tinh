"""Điều phối toàn bộ luồng: Tin nhắn -> kiểm tra -> AI phân tích -> truy vấn CSDL -> AI diễn đạt -> trả lời."""
from __future__ import annotations

import json
import logging
import re
import time

from . import chi_tiet, doc_luat, goi_y, llm, may_khac, rag, toi_uu, usage, xa_giao
from .config import Settings, get_settings
from .db import connect, get_dates, get_meta, list_brands
from .guard import check_message
from .llm import LLMError
from .search import (NHU_CAU, SearchResult, bo_dieu_kien_tu_them, chenh_cac_ban, describe_filters, has_constraints,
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
_GIO_PIN = re.compile(r"(?<!\w)pin(?!\w).{0,40}(?:tiếng|giờ|bao lâu)|(?:tiếng|giờ).{0,20}(?<!\w)pin(?!\w)", re.I)
_GIA_SAP_TOI = re.compile(r"(?:dự đoán|dự báo|đoán).{0,40}giá|giá.{0,50}(?:năm sau|năm tới|sang năm|tháng sau|tháng tới|tương lai|sắp tới)|(?:sắp|sẽ|bao giờ|khi nào) (?:có )?(?:giảm|tăng|hạ) giá", re.I)
MSG_GIA_SAP_TOI = "Hệ thống chỉ có giá đã ghi nhận, không dự đoán được giá sắp tới"
MSG_GIO_PIN = "CSDL không có số giờ dùng pin thực tế, chỉ có dung lượng pin (Wh) của một phần số máy"
MSG_NOI_BAN = ("Hệ thống chỉ tư vấn, không bán hàng, nên không có thông tin trả góp, khuyến mãi, tồn kho hay giao hàng. "
               "Khách xem ở trang của nơi bán (link của máy nếu có)")
_HOI_MUA_O_DAU = re.compile(r"(?<!\w)(?:mua|bán) (?:\S+ ){0,6}?ở (?:đâu|chỗ nào)|(?:chỗ|nơi|shop|cửa hàng) nào (?:có )?bán|đặt mua", re.I)
_HOI_CHENH = re.compile(r"(?:giá|tiền).{0,60}(?:thay đổi|chênh|tăng|đắt hơn|thêm bao nhiêu)|(?:chênh|đắt hơn|thêm) .{0,30}(?:bao nhiêu|mấy)", re.I)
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
    if it.mo_rong and it.intent != "compare" and not it.model_keywords and (res.noi or res.goi_y):
        dau = f"Mình không tìm thấy laptop nào khớp với yêu cầu ({describe_filters(it)})."
        ghi = [f"- {xung_ho(n).rstrip('.')}." for n in res.notes]
        noi = [f"- Nếu {x}." for x in res.noi]
        return "\n".join([dau, *ghi, *noi, "Bạn muốn nới điều kiện nào thì nhắn mình nhé."])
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
    if it.mo_rong and _GIO_PIN.search(message):
        notes.append(MSG_GIO_PIN)
    if it.mo_rong and _GIA_SAP_TOI.search(message):
        notes.append(MSG_GIA_SAP_TOI)
    hoi_mua = it.mo_rong and (it.hoi_mua or bool(_HOI_MUA_O_DAU.search(message)))
    if hoi_mua:
        notes.append(MSG_NOI_BAN)
    loai = {"search": "tim_kiem", "compare": "so_sanh", "stats": "thong_ke"}.get(it.intent, "tim_kiem")
    # chỉ gửi link khi khách hỏi tới, vì mỗi link tốn thêm token
    bo = () if _HOI_LINK.search(message) or hoi_mua else ("link",)
    rows = [{k: v for k, v in r.items() if k not in bo} for r in res.rows]
    out = {
        "loai": loai,
        "bo_loc_da_ap_dung": describe_filters(it),
        "quy_tac_nhu_cau": ({NHU_CAU[it.use_case]["ten"]: mo_ta_nhu_cau(it)}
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
    if res.cach_xep:
        out["cach_xep_hang"] = res.cach_xep
    if it.khach_goi:
        out["khach_goi"] = it.khach_goi
    if it.mo_rong and it.use_case and it.intent == "search" and not it.trong_ds:
        out["so_dong_gui"] = 3                    # gợi ý theo nhu cầu chỉ nói 3 máy; gửi thêm thì AI kể dài dòng và tốn token
    return out


_HANG_DAU = re.compile(r"^(?:Apple|HP|Lenovo|ASUS|Dell|Acer|MSI|GIGABYTE|Microsoft|Samsung|LG|HONOR|Huawei|Alienware|AORUS|Dynabook|Fujitsu|Toshiba)\s+", re.I)


def _cach_goi(ten: str) -> list[str]:
    """Các cách AI hay viết tên máy, từ đầy đủ đến ngắn: bỏ phần trong ngoặc, bỏ tên hãng, 'MacBook Neo 13 A18 Pro' -> 'MacBook Neo 13'."""
    gon = re.sub(r"\s*\([^)]*\)", "", ten).strip()
    khong_hang = _HANG_DAU.sub("", gon)
    ra = [ten, gon]
    if len(khong_hang.split()) >= 2:
        ra += [khong_hang, re.sub(r"\s+(?:A\d+|M\d+)(?:\s+(?:Pro|Max))?$", "", khong_hang)]
    return [x.lower() for x in dict.fromkeys(ra)]


def ghi_nguon_v7(rows: list[dict], reply: str, toi_da: int = 5) -> list[str]:
    """Như ghi_nguon nhưng nhận ra tên viết gọn, chỉ ghi đúng bản có giá được nhắc, và so sánh thì máy nào cũng có nguồn."""
    co_ma, r_ = [r for r in rows if r.get("id")], reply.lower()
    co_ten = lambda r: any(re.search(rf"(?<!\w){re.escape(t)}(?!\w)", r_) for t in _cach_goi(r["ten_model"]))
    nhac = [r for r in co_ma if co_ten(r) or (r.get("yeu_cau") and r["yeu_cau"].lower() in r_)] or co_ma
    chon = []
    for r in nhac:                                      # máy có nhiều bản: chỉ giữ bản được nêu giá (nếu có bản nào được nêu)
        cung = [x for x in nhac if x["ten_model"] == r["ten_model"]]
        neu_gia = [x for x in cung if x.get("gia_hien_thi") and x["gia_hien_thi"] in reply]
        if not neu_gia or r in neu_gia:
            chon.append(r)
    nhom: dict = {}
    for r in chon:
        nhom.setdefault(r.get("yeu_cau"), []).append(r)
    xen = [r for bo in zip(*(g + [None] * (len(chon) - len(g)) for g in nhom.values())) for r in bo if r]   # xen kẽ các máy được so sánh
    return [f"LT{r['id']}" for r in xen[:toi_da]]


_GIA_TRONG_LOI = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{3}){2,3}(?![\d.]*\d)")


def gia_la(reply: str, payload: dict, message: str) -> list[str]:
    """Các số tiền trong lời AI mà không có trong dữ liệu gửi cho nó (và khách cũng không nói). Có thì không được dùng câu trả lời đó."""
    biet = json.dumps(payload, ensure_ascii=False) + " " + message
    for v in re.findall(r"(\d+(?:[.,]\d+)?)\s*(?:triệu|tr)(?!\w)", biet, re.I):   # "20 triệu" -> 20.000.000
        biet += " " + f"{round(float(v.replace(',', '.')) * 1_000_000):,}".replace(",", ".")
    return [g for g in dict.fromkeys(_GIA_TRONG_LOI.findall(reply)) if g not in biet]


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
        lines += [f"- {r['hang']}: {r['so_mau']} {'cấu hình' if 'gia_trung_binh' in r else 'mẫu'}" + (f", giá từ {r['gia_thap_nhat']}, trung bình khoảng {r['gia_trung_binh']}" if "gia_trung_binh" in r else "")
                  for r in payload["ket_qua"]]
        lines += [f"{n}." for n in payload.get("tinh_san", [])]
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
                     + (f" (chưa đạt: {r['chua_dat']})" if r.get("chua_dat") else "")
                     + (f". Điểm mạnh: {r['ly_do']}" if r.get("ly_do") else "")
                     + (f". Thông số thêm: {chi_tiet.thanh_chu(r['thong_so_them'])}" if r.get("thong_so_them") else ""))
    if len(rows) > len(shown):
        lines.append(f"Còn {len(rows) - len(shown)} máy khác trong bảng so sánh bên dưới.")
    lines += [f"{n}." for n in payload.get("tinh_san", [])]
    lines += [f"Lưu ý: {n}" for n in payload["ghi_chu"]]
    if payload.get("kien_thuc"):
        lines.insert(0, payload["kien_thuc"][0]["noi_dung"])
    if payload["quy_tac_nhu_cau"]:
        (uc, mo_ta), = payload["quy_tac_nhu_cau"].items()
        lines.append(f"Quy tắc chọn máy cho nhu cầu '{uc}': {mo_ta}.")
    lines.append(f"Lưu ý: đây là {payload['cau_nhac_gia']}.")
    return "\n".join(lines)


def xung_ho(ghi_chu: str) -> str:
    """Ghi chú viết cho AI đọc ("Khách hỏi..."). Khi đưa thẳng cho khách thì đổi thành "Bạn hỏi..."."""
    return re.sub(r"(?<!\w)khách(?!\w)", "bạn", re.sub(r"(?<!\w)Khách(?!\w)", "Bạn", ghi_chu))


def cau_dung_san(payload: dict, mo_rong: bool) -> str:
    return render_plain({**payload, "ghi_chu": [xung_ho(n) for n in payload["ghi_chu"]]} if mo_rong else payload)


def tim_kien_thuc(cau: str, settings: Settings) -> list:
    kt = settings.ky_thuat
    return rag.search(cau, kt.top_k, kt.doan, kt.nguong, kt.mo_rong)


def answer_knowledge(message: str, settings: Settings, meta: dict, viet_lai: str | None = None) -> dict:
    """Nhánh RAG trên tài liệu: tìm đoạn liên quan -> AI diễn đạt -> code ghi nguồn (AI không tự ghi nguồn)."""
    t = time.perf_counter()
    hits = tim_kien_thuc(viet_lai or message, settings)     # câu nối tiếp ("thế loại nào bền hơn?") phải viết lại đủ nghĩa mới tìm đúng
    t = time.perf_counter() - t
    if not hits:
        return {**_simple("no_result", MSG_NO_KNOWLEDGE, meta), "t_truy_xuat": t}
    ok = True
    if settings.llm_mode == "mock":
        reply = hits[0].chunk.noi_dung
    else:
        try:
            reply = llm.compose_knowledge(message if not viet_lai else f"{message}\n(nghĩa là: {viet_lai})", hits, settings)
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
        co_them = out.pop("_co_them", set())
        if settings.ky_thuat.mo_rong:
            out["goi_y"] = goi_y.goi_y(out["intent"], out["results"], out.get("_it"), out.get("tai_lieu"), co_them)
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
        mo_rong = settings.ky_thuat.mo_rong
        if mo_rong and (kieu := xa_giao.loai(message)):
            usage.count("loi_tat")
            return _simple("xa_giao", xa_giao.tra_loi(kieu, meta, len(brands), bool(da_co["da_xem"])), meta)
        raw = toi_uu.parse_guided(message) if settings.toi_uu else None
        if raw is None and settings.toi_uu and da_co["bo_loc"] and may_khac.chi_xin_may_khac(message):
            raw = {"intent": "search", "may_khac": True}      # bộ lọc cũ được điền lại ở may_khac.ap_dung
        if raw is None and mo_rong and not da_co["da_xem"] and settings.llm_mode != "mock":
            raw = doc_luat.doc_nhanh(message, brands)         # câu đầu, mọi chữ đều hiểu được: khỏi gọi AI
        phan_tich_ok = True
        if raw is not None:
            usage.count("loi_tat")
        else:
            try:
                raw = llm.parse_intent(message, history, brands, settings, con)
            except LLMError:
                if not mo_rong:
                    raise
                raw = doc_luat.phan_tich(message, brands, con, da_co)
                thu = normalize_intent(raw, brands, True)
                if thu.intent in ("out_of_scope", "clarify") or (thu.intent == "search" and not has_constraints(thu) and not thu.may_khac):
                    raise                                     # quy tắc cũng không hiểu: báo lỗi thật để khách bấm thử lại
                log.warning("AI phân tích lỗi, dùng bộ quy tắc dự phòng")
                phan_tich_ok = False
        it = normalize_intent(raw, brands, mo_rong)
        bo_dieu_kien_tu_them(it, " ".join([h["content"] for h in history if h["role"] == "user"] + [message]), da_co["bo_loc"])
        may_khac.ap_dung(it, message, da_co, has_constraints)

        nhom = may_khac.trong_danh_sach(message, da_co) if mo_rong and it.intent in ("search", "clarify") and not it.may_khac else None
        if nhom and not any(k.lower() in message.lower() for k in it.model_keywords):
            may_khac.chi_tim_trong(it, nhom[1], da_co)
            it.khach_goi = f"'{nhom[0]}' là {len(nhom[1])} mẫu đã giới thiệu ở câu trước. Kết quả chỉ gồm các mẫu đó" + (", đã xếp sẵn, máy đứng đầu là máy cần tìm" if it.sort_by or it.use_case else "")
        elif mo_rong and it.intent == "search" and not it.may_khac and (thu_may := doc_luat.may_thu_may(message, da_co)):
            it.khach_goi, it.model_keywords = f"'{thu_may[0]}' là {thu_may[1]}", [thu_may[1]]     # code đếm, không để AI đếm

        if it.intent == "out_of_scope":
            return _simple("out_of_scope", MSG_OUT_OF_SCOPE, meta)
        if it.intent == "knowledge":
            return answer_knowledge(message, settings, meta, it.cau_hoi_kien_thuc if history else None)
        if it.intent == "recap":
            return answer_recap(message, history, settings, meta)
        if it.intent == "clarify" or (it.intent == "search" and not has_constraints(it)):
            return _simple("clarify", it.clarify_question or MSG_CLARIFY, meta)

        if mo_rong:
            it.chi_tiet = chi_tiet.khach_hoi(message)
        t = time.perf_counter()
        res = run_intent(con, it)
        if it.trong_ds and res.rows and (thieu := len(it.trong_ds) - len({r["ten_model"] for r in res.rows})) > 0:
            res.notes.append(f"{thieu} mẫu trong danh sách không có ở đây vì chưa có dữ liệu cần xếp hoặc không đạt điều kiện khách vừa nêu")
        t_truy_xuat = time.perf_counter() - t
        if mo_rong and it.intent == "search" and it.model_keywords and _HOI_CHENH.search(message):
            res.tinh_san += chenh_cac_ban(res.rows)
        co_ma = [r for r in [*res.rows, res.goi_y] if r and "id" in r]
        ids = [r["id"] for r in co_ma]
        co_them = chi_tiet.ma_co_them(con, co_ma) if mo_rong else set()
        if ids:
            meta.update(get_dates(con, ids))
    finally:
        con.close()

    luu_duoc, nguon_id, kem = phan_tich_ok, [], []
    if not res.rows:
        reply = _no_result_message(it, res)
        kind = "no_result"
    else:
        kind = it.intent
        payload = build_payload(it, res, meta, message)
        if mo_rong and it.cau_hoi_kien_thuc:           # vừa hỏi kiến thức vừa nhờ tìm máy
            kem = tim_kien_thuc(it.cau_hoi_kien_thuc, settings)[:1]
            if kem:
                payload["kien_thuc"] = [{"muc": h.chunk.muc, "noi_dung": h.chunk.noi_dung} for h in kem]
        try:
            reply = cau_dung_san(payload, mo_rong) if settings.llm_mode == "mock" else llm.compose_answer(message, payload, settings, thu_lai=phan_tich_ok)
        except LLMError:
            log.warning("Diễn đạt bằng AI lỗi, dùng câu trả lời dựng sẵn")
            reply, luu_duoc = cau_dung_san(payload, mo_rong), False
        if mo_rong and settings.llm_mode != "mock" and (la := gia_la(reply, payload, message)):
            log.warning("Câu trả lời của AI có giá không nằm trong dữ liệu %s, dùng câu dựng sẵn", la)
            reply, luu_duoc = cau_dung_san(payload, mo_rong), False
        nguon_id = (ghi_nguon_v7 if mo_rong else ghi_nguon)(co_ma, reply)
        nguon_id += [h.chunk.id for h in kem]
        if nguon_id:                                   # code ghi nguồn, AI không tự ghi
            reply += "\nNguồn: " + ", ".join(nguon_id)
        kem = [{"id": h.chunk.id, "tai_lieu": h.chunk.tai_lieu, "muc": h.chunk.muc} for h in kem]

    log.info("intent=%s filters=[%s] rows=%d total=%s %.0fms", kind, describe_filters(it),
             len(res.rows), res.total, (time.perf_counter() - t0) * 1000)
    out = {"reply": reply, "intent": kind, "results": res.rows, "tong_so_phu_hop": res.total,
           "nguon": meta.get("nguon"), "ngay_thu_thap": meta.get("ngay_thu_thap"),
           "ngay_moi_nhat": meta.get("ngay_moi_nhat"), "_luu_duoc": luu_duoc,
           "nguon_id": nguon_id, "t_truy_xuat": t_truy_xuat, "_tinh_san": res.tinh_san, "_it": it, "_co_them": co_them, "tai_lieu": kem}
    if settings.debug:
        out["debug_intent"] = vars(it)
    return out
