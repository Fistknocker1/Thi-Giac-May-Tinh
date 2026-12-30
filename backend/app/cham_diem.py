"""Xếp hạng máy theo nhu cầu bằng QUY TẮC giải thích được, thay cho cách "lấy máy đắt nhất trong ngân sách".

Mỗi máy được cho điểm từng phần (0 đến 1), nhân với trọng số của nhu cầu rồi cộng lại. Điểm chỉ để XẾP THỨ TỰ:
  * Bậc CPU và card suy từ TÊN dòng (i5, Ryzen 7, RTX 5060...), không phải điểm đo hiệu năng.
  * Không đưa điểm cho khách xem, chỉ đưa lý do lấy từ thông số thật (cột `ly_do`).
NHÓM NÊN TỰ ĐIỀU CHỈNH trọng số bên dưới và giải thích được vì sao chọn.
"""
from __future__ import annotations

import re

TRONG_SO = {
    "lap_trinh": {"cpu": 3, "ram": 3, "ssd": 1.5, "man": 1, "nhe": 1},
    "gaming": {"gpu": 5, "cpu": 2, "ram": 2, "ssd": 0.5},
    "do_hoa": {"gpu": 2.5, "man": 2.5, "cpu": 2, "ram": 2},
    "van_phong": {"cpu": 2, "ram": 1.5, "nhe": 1.5, "ssd": 1, "man": 0.5},
    "mong_nhe": {"nhe": 4, "cpu": 2, "ram": 1.5, "man": 1},
    "ky_thuat_3d": {"gpu": 3, "cpu": 3, "ram": 3, "ssd": 0.5, "man": 0.5},
    "ai_du_lieu": {"gpu": 4.5, "ram": 2.5, "cpu": 2, "ssd": 0.5},
    None: {"cpu": 2, "ram": 2, "ssd": 1, "man": 1, "gpu": 1, "nhe": 0.5},
}
TEN_PHAN = {"cpu": "CPU", "gpu": "card đồ họa", "ram": "RAM", "ssd": "SSD", "man": "độ nét màn hình", "nhe": "cân nặng"}
CAN_X86 = {"lap_trinh", "gaming", "do_hoa", "ky_thuat_3d", "ai_du_lieu"}    # hay dùng phần mềm chưa chạy tốt trên Windows ARM (chip Snapdragon)
MAN_NHO = 11                # màn hình nhỏ hơn mức này (inch) thì xếp cuối
GIA_MOC = 40_000_000        # khách chưa nói ngân sách thì so giá với mốc này
TRONG_SO_GIA = 1.0          # có ngân sách: cấu hình là chính, rẻ hơn thì được cộng một ít
TRONG_SO_DANG_TIEN = 3.5    # khách hỏi "đáng tiền" hoặc chưa nói ngân sách: giá quan trọng hơn

_CPU_YEU = re.compile(r"celeron|pentium|athlon|processor n\d|i3-n\d|core 3 n\d|\ba4-|mediatek|kompanio|snapdragon 7c", re.I)
_CPU_BAC = [(4.0, re.compile(r"ultra x?9|core 9|i9-|ryzen 9|ryzen ai 9|ai max|apple m\d+ (?:pro|max)", re.I)),
            (3.3, re.compile(r"ultra x?7|core 7|i7-|ryzen 7|ryzen ai 7|apple m\d|x2? elite", re.I)),
            (2.6, re.compile(r"ultra x?5|core 5|i5-|ryzen 5|ryzen ai 5|snapdragon x|apple a\d", re.I)),
            (1.5, re.compile(r"i3-|core 3|ryzen 3", re.I))]
_GPU_SO = {"5090": 10, "4090": 9.5, "5080": 9, "4080": 8.5, "5070 ti": 8, "3080 ti": 8, "3080": 7.5, "5070": 7, "4070": 7, "3070 ti": 7,
           "3070": 6.5, "2080": 6.5, "5060": 6, "4060": 5.5, "3060": 5, "5050": 5, "2070": 5, "4050": 4.3, "2060": 4, "3050 ti": 3.6,
           "3050": 3, "1660": 3, "2050": 2.3, "1650": 2.2, "1060": 2.3, "1050": 1.5}
_GPU_PRO = {"5000": 9, "4000": 8, "3000": 7, "2000": 5.5, "1000": 4.5, "500": 4}


def bac_cpu(cpu: str | None) -> float:
    """0 (yếu) đến 4,4 (mạnh), xếp theo tên dòng và đời CPU."""
    s = cpu or ""
    if _CPU_YEU.search(s):
        return 0.4
    bac = next((b for b, rx in _CPU_BAC if rx.search(s)), 0.8)
    m = re.search(r"i[3579]-(\d{4,5})", s)
    if m:                                        # đời Intel: 7500U -> 7, 1135G7 -> 11, 13620H -> 13
        so = m[1]
        doi = int(so[:2]) if len(so) == 5 or so[0] == "1" else int(so[0])
        bac -= 1.2 if doi <= 10 else 0.6 if doi == 11 else 0
    m = re.search(r"ryzen \d (?:pro )?([2345])\d{3}", s, re.I)
    if m:
        bac -= {"2": 1.2, "3": 1.2, "4": 0.8, "5": 0.4}[m[1]]
    if re.search(r"\d(?:H|HX|HS|HK|HX3D)\b", s):  # dòng hiệu năng cao
        bac += 0.4
    return max(bac, 0.2)


def bac_gpu(gpu: str | None, roi) -> float:
    s = (gpu or "").lower()
    if not roi:
        return 0.8 if "arc" in s or "apple" in s else 0.3
    m = re.search(r"(rtx|gtx|mx)\s*(pro |a)?(\d{3,4})(?:\s*(ti))?(?: (ada))?", s)
    if not m:
        return 1.5
    if m[2] or m[5]:
        return _GPU_PRO.get(m[3], 3)
    return _GPU_SO.get(f"{m[3]} ti" if m[4] else m[3], _GPU_SO.get(m[3], 1))


def _bac_thang(x, moc: list[tuple]) -> float:
    return next((d for nguong, d in moc if (x or 0) >= nguong), 0)


def tung_phan(r) -> dict:
    """Điểm 0-1 của từng phần. r là một dòng CSDL có thêm cột x_res."""
    kg = r["can_nang_kg"]
    return {"cpu": min(bac_cpu(r["cpu"]) / 4.4, 1), "gpu": min(bac_gpu(r["gpu"], r["gpu_roi"]) / 8, 1),
            "ram": _bac_thang(r["ram_gb"], [(32, 1), (24, .88), (16, .75), (12, .5), (8, .35)]),
            "ssd": _bac_thang(r["ssd_gb"], [(1000, 1), (500, .75), (250, .4), (1, .1)]),
            "man": _bac_thang(r["x_res"], [(2560, 1), (1900, .5)]),
            "nhe": .3 if kg is None else min(max((2.5 - kg) / 1.5, 0), 1)}


def diem(r, use_case: str | None, gia_max: int | None, dang_tien: bool = False) -> float:
    ts = TRONG_SO.get(use_case, TRONG_SO[None])
    phan = tung_phan(r)
    gia = 1 - r["gia_vnd"] / (gia_max or GIA_MOC)
    arm = 1.5 if use_case in CAN_X86 and "snapdragon" in (r["cpu"] or "").lower() else 0
    may_cam_tay = (r["man_hinh_inch"] or 14) < MAN_NHO      # máy chơi game cầm tay, máy bảng: không gợi ý khi khách hỏi laptop chung chung
    return sum(w * phan[k] for k, w in ts.items()) + gia * (TRONG_SO_DANG_TIEN if dang_tien or not gia_max else TRONG_SO_GIA) - 10 * may_cam_tay - arm


def _so(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def ly_do(r, use_case: str | None, gia_max: int | None) -> str | None:
    """Tối đa 3 điểm mạnh của máy, theo thứ tự quan trọng với nhu cầu. Chỉ dùng thông số có trong CSDL."""
    phan, ts = tung_phan(r), TRONG_SO.get(use_case, TRONG_SO[None])
    gpu = re.sub(r"NVIDIA |GeForce |\s*\(.*\)", "", r["gpu"] or "")
    chu = {"gpu": f"card rời {gpu}" if r["gpu_roi"] and phan["gpu"] >= .35 else None,
           "cpu": f"CPU mạnh ({re.sub(r'^(Intel|AMD|Qualcomm|Apple) ', '', r['cpu'])})" if bac_cpu(r["cpu"]) >= 3.2 else None,
           "ram": f"RAM {r['ram_gb']}GB" if r["ram_gb"] >= 16 else None,
           "ssd": f"SSD {dung_luong(r['ssd_gb'])}" if (r["ssd_gb"] or 0) >= 1000 else None,
           "man": f"màn hình nét ({r['do_phan_giai'].strip(' )')})" if phan["man"] == 1 and r["do_phan_giai"] else None,
           "nhe": f"nhẹ {_so(r['can_nang_kg'])} kg" if r["can_nang_kg"] and r["can_nang_kg"] <= 1.45 else None}
    chon = [chu[k] for k in sorted(ts, key=lambda k: -ts[k] * phan[k]) if chu[k]][:3]
    if gia_max and r["gia_vnd"] <= .9 * gia_max:
        chon = chon[:2] + [f"còn dư {gia_max - r['gia_vnd']:,}đ so với ngân sách".replace(",", ".")]
    return ", ".join(chon) or None


def dung_luong(gb: int) -> str:
    """1000 và 1024 -> '1TB', 2000 -> '2TB', 512 -> '512GB'."""
    for don_vi in (1000, 1024):
        if gb >= don_vi and gb % don_vi == 0:
            return f"{gb // don_vi}TB"
    return f"{gb}GB"


def cach_xep(use_case: str | None, co_ngan_sach: bool) -> str:
    """Một câu nói rõ máy được xếp theo gì, để khách hỏi 'vì sao' thì trả lời được."""
    ts = TRONG_SO.get(use_case, TRONG_SO[None])
    phan = ", ".join(TEN_PHAN[k] for k in sorted(ts, key=lambda k: -ts[k])[:3])
    return f"Xếp theo {phan}" + (" rồi tới giá" if co_ngan_sach else " so với giá") + "; bậc CPU và card lấy theo tên dòng, không phải điểm đo hiệu năng"
