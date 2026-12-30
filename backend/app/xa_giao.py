"""Câu xã giao (chào, cảm ơn, tạm biệt, hỏi bot là ai, làm được gì): code trả lời ngay, không gọi AI.

Chỉ nhận khi CẢ CÂU là xã giao. "Chào shop, tư vấn laptop 20 triệu" vẫn đi luồng bình thường.
"""
from __future__ import annotations

import re

from .guard import _fold

_GOI = set("shop ban ad admin em anh chi moi nguoi bot chatbot oi a nhe nha nhi nhen minh toi cau".split())
_CHAO = set("xin chao hello hi hey alo helo hllo buoi sang trua chieu toi".split())
_CAM_ON = set("cam on thanks thank you tks thks ty nhieu rat lam qua vi da giup do tu van huu ich ok oke okay tuyet voi hay the duoc roi".split())
_BIET = set("tam biet bye goodbye hen gap lai nghi thoi di".split())
_OK = set("ok oke okay okela u um uh vang da duoc roi tot lam qua hay tuyet voi hieu biet the thoi chuan dung".split())
_LAM_GI = re.compile(r"\b(?:lam|giup|ho tro|tra loi|tu van|biet)\b.{0,12}\b(?:duoc )?(?:nhung |cai )?gi\b|\b(?:co the|biet) (?:lam|giup)\b.{0,12}\bgi\b"
                     r"|\bco (?:chuc nang|tinh nang) gi\b|\bhuong dan su dung\b|\bdung (?:chatbot|bot) (?:the nao|sao)\b|^(?:help|menu|tro giup)$")
_LA_AI = re.compile(r"\b(?:ban|may|em|bot|chatbot|shop) (?:la ai|ten (?:la )?gi|la (?:nguoi|robot|bot|ai|may|chatgpt|gemini|chatbot|con nguoi)\b)|\bai tao ra\b|\bai (?:lam|viet) ra\b")


def _tu(message: str) -> list[str]:
    return re.findall(r"\w+", _fold(message))


def loai(message: str) -> str | None:
    tu = _tu(message)
    if not tu or len(tu) > 14:
        return None
    ca_cau, bo = " ".join(tu), set(tu)
    if "cam on" in ca_cau or bo & {"thanks", "thank", "tks", "thks"}:
        return "cam_on" if bo <= _CAM_ON | _GOI | _CHAO else None
    if "tam biet" in ca_cau or bo & {"bye", "goodbye"}:
        return "tam_biet" if bo <= _BIET | _GOI | _CHAO | _CAM_ON else None
    if bo & {"chao", "hello", "hi", "hey", "alo", "helo", "hllo"} and bo <= _CHAO | _GOI:
        return "chao"
    if not any(c.isdigit() for c in message) and not bo & {"laptop", "lap", "ram", "ssd", "card", "cpu", "game"}:
        if _LA_AI.search(ca_cau):
            return "la_ai"
        if _LAM_GI.search(ca_cau):
            return "lam_gi"
    if bo & {"ok", "oke", "okay", "okela", "vang", "da", "u", "um", "hieu", "duoc", "tuyet", "hay"} and bo <= _OK | _GOI:
        return "dong_y"
    return None


def tra_loi(kieu: str, meta: dict, so_hang: int, da_hoi: bool) -> str:
    so = f"{meta['so_laptop']:,}".replace(",", ".")
    if kieu == "chao":
        return (f"Chào bạn! Mình là trợ lý tư vấn laptop, đang có dữ liệu {so} cấu hình của {so_hang} hãng.\n"
                "Bạn cho mình biết ngân sách và việc hay làm (học, code, chơi game, đồ họa...) để mình gợi ý nhé.")
    if kieu == "cam_on":
        return "Không có gì ạ! " + ("Bạn cần so sánh thêm hoặc xem mẫu khác thì cứ nhắn mình nhé." if da_hoi else "Bạn cần tìm laptop thì cứ nhắn mình nhé.")
    if kieu == "tam_biet":
        return "Tạm biệt bạn, chúc bạn chọn được máy ưng ý!"
    if kieu == "dong_y":
        return "Vâng ạ. Bạn muốn xem mẫu khác, so sánh hai máy hay hỏi kỹ hơn về máy nào thì nhắn mình nhé."
    if kieu == "la_ai":
        return ("Mình là chatbot tư vấn laptop trong đồ án của Nhóm 4: một chương trình tự động, không phải nhân viên bán hàng.\n"
                f"Mình trả lời dựa trên dữ liệu {so} cấu hình laptop và một kho kiến thức nhỏ, không biết thì mình nói là chưa có dữ liệu.")
    return (f"Mình tư vấn laptop dựa trên {so} cấu hình của {so_hang} hãng. Bạn có thể nhờ mình:\n"
            "- Gợi ý máy theo ngân sách và nhu cầu: \"Laptop lập trình dưới 20 triệu\"\n"
            "- Tra giá, cấu hình, cổng, pin, khe RAM của một máy: \"MacBook Neo 13 có mấy cổng?\"\n"
            "- So sánh 2 đến 3 máy: \"So sánh MacBook Neo 13 với ASUS Zenbook 14 UX3405CA\"\n"
            "- Tìm máy tương tự hoặc rẻ hơn, xem giá trung bình của từng hãng\n"
            "- Giải thích kiến thức: \"OLED khác gì IPS?\"")
