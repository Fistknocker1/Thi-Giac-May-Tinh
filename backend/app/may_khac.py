"""Khách xin "mẫu khác": nhớ những máy đã giới thiệu trong cuộc trò chuyện để lần sau đưa máy mới.

Việc nhớ do CODE làm, không trông vào AI. Mỗi câu trả lời mang theo một `trang_thai`:
  da_xem : tên các mẫu đã hiện cho khách (kể cả trong bảng)
  vua_xem: các mẫu ở câu trả lời gần nhất có máy, đúng thứ tự khách thấy
  danh_sach: danh sách gần nhất có từ 2 mẫu, để hiểu "máy thứ hai", "2 máy đầu"
  ds_theo_loc: danh_sach có phải do lần tìm theo bo_loc sinh ra không
  bo_loc : điều kiện của lần tìm máy gần nhất, để "mẫu khác" vẫn đúng ngân sách và nhu cầu cũ
"""
from __future__ import annotations

import re
import unicodedata

TOI_DA = 300                       # số mẫu nhớ tối đa trong một cuộc trò chuyện
_BO_LOC = ("hang", "gia_min", "gia_max", "ram_min", "ssd_min_gb", "inch_min", "inch_max", "can_nang_max", "gpu_roi",
           "cam_ung", "he_dieu_hanh", "cpu_keyword", "gpu_keyword", "use_case", "sort_by", "sort_dir", "limit",
           "hang_loai_tru", "man_net", "tam_nen", "tan_so_quet_min", "nang_cap_ram", "den_ban_phim", "cong", "gia_tu_suy")

_MAY = r"(?:máy|mẫu|con|chiếc|cái|laptop|lap|model|dòng|loại|lựa chọn|phương án|sản phẩm)"
_NOI = r"(?:\s+(?:máy|mẫu|laptop|model|nào))*"
_MAU_CAU = re.compile(
    rf"(?<!\w)(?:{_MAY}{_NOI}(?:\s+(?!(?:này|đó|kia|có|và)\s)\w+)?\s+(?:khác(?!\s+(?:gì|nhau|biệt|với|thế nào|ra sao))|nữa)"          # mẫu máy khác, mẫu Dell khác, còn con nào nữa
    rf"|còn\s+{_MAY}{_NOI}\s+không"                                                             # còn máy nào không
    rf"|thêm\s+(?:(?:\d+|vài|mấy|một số|một|hai|ba)\s+)?{_MAY}"                                 # thêm vài máy
    r"|(?:giới thiệu|gợi ý|đề xuất|tư vấn|xem|tìm)(?:\s+(?:cho|giúp)?\s*(?:mình|tôi|tớ|em|anh|chị))?\s+thêm"
    r"(?!\s+(?:về|thông tin|chi tiết|giá|cấu hình|link|hình|ảnh)))(?!\w)", re.I)
_KHONG_DAU = re.compile(r"\b(?:may|con|chiec|laptop|lap|model|lua chon)(?: (?:may|laptop|model|nao))* (?:khac(?! (?:gi|nhau|biet|voi))|nua)\b", re.I)

# Câu chỉ gồm các từ này thì không có điều kiện nào mới: dùng lại bộ lọc cũ, khỏi cần AI phân tích
_TU_DEM = set("""giới thiệu gợi ý đề xuất tư vấn cho xem tìm đưa ra kiếm lấy đổi chọn giúp tôi mình em anh chị tớ bạn shop
    mẫu máy con chiếc cái laptop lap model dòng loại lựa phương án sản phẩm khác nữa thêm vài mấy một số các những nào
    còn có không ko hông k được muốn cần hãy thử đi với nhé nha nhá ạ à á ơi vậy thế thì ngoài này đó kia trên trừ ra
    gioi thieu goi y de xuat tu van cho xem tim dua kiem lay doi chon giup toi minh ban mau may chiec cai lua phuong an
    san pham khac nua them vai mot so cac nhung nao co khong duoc muon can hay thu di voi nhe ngoai nay do tren tru""".split())


def hoi_may_khac(message: str) -> bool:
    message = unicodedata.normalize("NFC", message)
    if _MAU_CAU.search(message):
        return True
    khong_dau = all(not unicodedata.combining(c) for c in unicodedata.normalize("NFD", message)) and "đ" not in message.lower()
    return khong_dau and bool(_KHONG_DAU.search(message))


def chi_xin_may_khac(message: str) -> bool:
    """'giới thiệu cho tôi mẫu máy khác' -> True. 'có mẫu Dell khác không' -> False (có điều kiện mới, để AI đọc)."""
    return hoi_may_khac(message) and all(t in _TU_DEM for t in re.findall(r"\w+", unicodedata.normalize("NFC", message).lower()))


def trang_thai(history: list[dict]) -> dict:
    """Trạng thái mới nhất. Mỗi lượt đều chép tiếp trạng thái cũ nên không mất khi lịch sử bị cắt ngắn."""
    return next((h["trang_thai"] for h in reversed(history) if h.get("trang_thai")), {"da_xem": [], "bo_loc": None, "vua_xem": [], "danh_sach": []})


def cap_nhat(cu: dict, rows: list[dict], it=None) -> dict:
    """Ghi thêm các máy vừa hiện. Chỉ lần tìm theo điều kiện mới đổi bộ lọc; hỏi riêng một máy thì giữ bộ lọc cũ."""
    ten = [r["ten_model"] for r in rows if r.get("ten_model")]
    bo_loc, rieng, theo_loc = cu["bo_loc"], list(dict.fromkeys(ten)), cu.get("ds_theo_loc", False)
    if ten and it is not None and it.intent == "search" and not it.model_keywords and not it.trong_ds:
        bo_loc, theo_loc = {k: getattr(it, k) for k in _BO_LOC}, True
    elif len(rieng) > 1 and not (it is not None and it.trong_ds):
        theo_loc = False
    return {"da_xem": list(dict.fromkeys([*cu["da_xem"], *ten]))[-TOI_DA:], "bo_loc": bo_loc,
            "vua_xem": rieng or cu.get("vua_xem", []), "danh_sach": rieng if len(rieng) > 1 else cu.get("danh_sach", []), "ds_theo_loc": theo_loc}


_KHONG_UNG = re.compile(r"(?<!\w)(?:khác|nữa|thêm|ngoài|trừ|chê|(?:không|ko|hông|chưa)\s+(?:ưng|thích|ổn|hợp|muốn|vừa ý))(?!\w)", re.I)


def _ai_noi_dung(it, message: str, bo_loc: dict | None) -> bool:
    """AI bảo khách xin mẫu khác. Khách chỉ đổi điều kiện ('giảm RAM còn 8GB') thì không phải: máy cũ vẫn có thể hợp nhất."""
    doi = bo_loc is not None and any(getattr(it, k) not in (v, None, []) for k, v in bo_loc.items() if k != "limit")
    return bool(it.may_khac) and (not doi or bool(_KHONG_UNG.search(unicodedata.normalize("NFC", message))))


def ap_dung(it, message: str, cu: dict, co_dieu_kien) -> bool:
    """Sửa ý định `it` cho đúng nghĩa 'mẫu khác'. Trả về True nếu câu này đúng là xin máy khác."""
    if it.intent not in ("search", "clarify") or not cu["da_xem"] or not (hoi_may_khac(message) or _ai_noi_dung(it, message, cu["bo_loc"])):
        return False
    if any(k.lower() in message.lower() for k in it.model_keywords):
        return False                                   # khách tự gõ tên máy: đang hỏi về chính máy đó
    it.model_keywords = []                             # tên máy AI chép từ lịch sử là máy cũ, không phải thứ cần tìm
    if not co_dieu_kien(it):
        if not cu["bo_loc"]:
            return False                               # chưa từng tìm theo điều kiện nào -> hỏi lại khách
        for k, v in cu["bo_loc"].items():
            setattr(it, k, list(v) if isinstance(v, list) else v)
    it.intent = "search"
    it.bo_qua = list(cu["da_xem"])
    return True


_TRONG_DS = re.compile(r"(?<!\w)(?:(?:trong|của) )?(?:mấy|các|những|số|đống|3|ba|4|bốn|5|năm|6|sáu)(?: (?:máy|mẫu|con|cái|chiếc|laptop))? (?:đó|này|trên|ấy|kia|vừa rồi|ở trên)(?!\w)"
                       r"|(?<!\w)trong (?:đó|danh sách(?: (?:đó|này|trên|ấy))?)(?!\w)", re.I)
_SO = {"3": 3, "ba": 3, "4": 4, "bốn": 4, "5": 5, "năm": 5, "6": 6, "sáu": 6}
_CHON = re.compile(r"(?<!\w)(?:nào|nhất|chọn|mua)(?!\w)", re.I)


def trong_danh_sach(message: str, cu: dict) -> tuple[str, list[str]] | None:
    """'mẫu nào nhẹ nhất trong mấy máy đó' -> ('trong mấy máy đó', các máy vừa giới thiệu). Không phải thì None."""
    message, ds = unicodedata.normalize("NFC", message), cu.get("danh_sach") or []
    m = _TRONG_DS.search(message)
    if not m or len(ds) < 2 or not _CHON.search(message) or hoi_may_khac(message) or _KHONG_UNG.search(message):
        return None
    n = next((_SO[t] for t in m[0].lower().split() if t in _SO), len(ds))
    return m[0].strip(), ds[:n]


def chi_tim_trong(it, ds: list[str], cu: dict) -> None:
    """Giữ điều kiện của lần tìm đã sinh ra danh sách, để vẫn hiện đúng bản khách đã thấy."""
    it.intent, it.model_keywords, it.trong_ds, it.may_khac, it.tuong_tu = "search", [], ds, False, None
    it.limit = len(ds)
    if cu.get("ds_theo_loc") and cu["bo_loc"]:
        for k, v in cu["bo_loc"].items():
            if k not in ("sort_by", "sort_dir", "limit") and getattr(it, k) in (None, [], False):
                setattr(it, k, list(v) if isinstance(v, list) else v)
