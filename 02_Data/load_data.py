"""
load_data.py : đọc raw/Final.xlsx -> làm sạch -> nạp vào SQLite (laptop.db), rồi nạp thêm các file trong bo_sung/

Cách chạy (trong thư mục 02_Data):
    pip install pandas openpyxl
    python load_data.py

Chạy lại bao nhiêu lần cũng được: mỗi lần sẽ xóa laptop.db và dựng lại từ đầu.
"""
import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

from them_du_lieu import them
from them_thong_so import nap as nap_thong_so

sys.stdout.reconfigure(encoding="utf-8")  # để in tiếng Việt không bị lỗi trên Windows

# ---------------------------------------------------------------- CẤU HÌNH
BASE_DIR = Path(__file__).parent
XLSX_PATH = BASE_DIR / "raw" / "Final.xlsx"          # dữ liệu gốc, không sửa trực tiếp
SCHEMA_PATH = BASE_DIR / "schema.sql"
DB_PATH = BASE_DIR / "laptop.db"

NGUON_URL = "https://cellphones.com.vn"
# TODO: điền ngày nhóm thực sự thu thập dữ liệu, dạng "YYYY-MM-DD".
# Chatbot sẽ dùng ngày này để nói "giá tham khảo tại ngày ...".
NGAY_THU_THAP ="2026-11-15"
# ----------------------------------------------------------------------


def la_gpu_roi(gpu: str) -> int:
    """Quy tắc xác định card đồ họa RỜI dựa trên tên GPU (1 = rời, 0 = tích hợp)."""
    g = str(gpu).lower()
    if "nvidia" in g or "geforce" in g or "quadro" in g:
        return 1
    if re.search(r"radeon rx \d{4}", g):      # Radeon RX 6600M... (không tính RX Vega = tích hợp)
        return 1
    if re.search(r"intel arc a\d{3}", g):     # Arc dòng A (A370M...) là card rời
        return 1
    return 0


def doc_du_lieu() -> pd.DataFrame:
    if not XLSX_PATH.exists():
        sys.exit(f"Không tìm thấy {XLSX_PATH}. Hãy để file Final.xlsx trong thư mục 02_Data/raw.")
    df = pd.read_excel(XLSX_PATH, sheet_name=0)
    df.columns = [str(c).strip() for c in df.columns]

    so = ["Inches", "X_res", "Y_res", "ppi", "TouchScreen", "Ips", "Ram_GB",
          "Weight_kg", "SSD", "HHD", "Total_Storage_GB", "Price"]
    for c in so:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ["Company", "TypeName", "ScreenResolution", "Cpu", "Gpu", "OpSys",
              "Storage_Type", "Storage_Category", "Review"]:
        df[c] = df[c].astype("string").str.strip()
    return df


def lam_sach(df: pd.DataFrame):
    bao_cao = []

    n = len(df)
    df = df.drop_duplicates().copy()
    bao_cao.append(f"Bỏ {n - len(df)} dòng trùng lặp hoàn toàn")

    # 1. Tính lại cột card rời bằng quy tắc rõ ràng
    moi = df["Gpu"].apply(la_gpu_roi)
    bao_cao.append(f"Sửa {int((moi != df['Dedicated_Gpu']).sum())} dòng có Dedicated_Gpu sai")
    df["Dedicated_Gpu"] = moi

    # 2. Cân nặng = 0 là thiếu dữ liệu -> NULL
    so_0 = int((df["Weight_kg"] <= 0).sum())
    df.loc[df["Weight_kg"] <= 0, "Weight_kg"] = None
    bao_cao.append(f"Đặt NULL cho {so_0} dòng có cân nặng bằng 0")

    # 3. Thiếu dữ liệu ổ cứng
    mask = df["Storage_Type"].str.contains("No Storage", na=False)
    df.loc[mask, ["Storage_Type", "Total_Storage_GB", "Storage_Category"]] = None
    bao_cao.append(f"Đặt NULL thông tin ổ cứng cho {int(mask.sum())} dòng 'No Storage Data'")

    # Cảnh báo (KHÔNG tự sửa, nhóm cần kiểm tra bằng tay)
    gia_cao = df[df["Price"] > 150_000_000]
    for _, r in gia_cao.iterrows():
        bao_cao.append(f"[CẦN KIỂM TRA] Giá rất cao: {r['TypeName']} = {int(r['Price']):,} đ")
    hdd = df[(df["Storage_Type"] == "HDD Only") & (df["Total_Storage_GB"] <= 128)]
    if len(hdd):
        bao_cao.append(f"[CẦN KIỂM TRA] {len(hdd)} dòng 'HDD Only' dung lượng <= 128GB "
                       f"(có thể là eMMC), ví dụ: {hdd.iloc[0]['TypeName']}")
    return df, bao_cao


def nap_vao_db(df: pd.DataFrame):
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

    # Bảng hang
    hang = sorted(df["Company"].dropna().unique())
    con.executemany("INSERT INTO hang (ten_hang) VALUES (?)", [(h,) for h in hang])
    hang_id = dict(con.execute("SELECT ten_hang, id FROM hang").fetchall())

    # Bảng laptop
    def v(x):  # NaN/NA -> None để SQLite lưu NULL; số numpy -> số Python
        if pd.isna(x):
            return None
        return x.item() if hasattr(x, "item") else x

    sql = """INSERT INTO laptop
        (hang_id, ten_model, man_hinh_inch, do_phan_giai, x_res, y_res, ppi, cam_ung, ips,
         cpu, gpu, gpu_roi, he_dieu_hanh, ram_gb, can_nang_kg, ssd_gb, hdd_gb,
         loai_luu_tru, tong_dung_luong_gb, nhom_dung_luong, gia_vnd, nhan_xet,
         nguon_url, ngay_thu_thap)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""
    dong = []
    for r in df.itertuples(index=False):
        dong.append((
            hang_id[r.Company], v(r.TypeName), v(r.Inches), v(r.ScreenResolution),
            v(r.X_res), v(r.Y_res), v(r.ppi), v(r.TouchScreen), v(r.Ips),
            v(r.Cpu), v(r.Gpu), v(r.Dedicated_Gpu), v(r.OpSys), v(r.Ram_GB),
            v(r.Weight_kg), v(r.SSD), v(r.HHD), v(r.Storage_Type),
            v(r.Total_Storage_GB), v(r.Storage_Category), v(r.Price), v(r.Review),
            NGUON_URL, NGAY_THU_THAP,
        ))
    con.executemany(sql, dong)
    con.commit()

    # Kiểm tra cuối
    n_db = con.execute("SELECT COUNT(*) FROM laptop").fetchone()[0]
    loi_fk = con.execute("PRAGMA foreign_key_check").fetchall()
    con.close()
    return len(hang), n_db, loi_fk


def main():
    df = doc_du_lieu()
    print(f"Đọc được {len(df)} dòng từ {XLSX_PATH.name}")
    df, bao_cao = lam_sach(df)
    print("\n--- Báo cáo làm sạch ---")
    for b in bao_cao:
        print(" -", b)

    n_hang, n_db, loi_fk = nap_vao_db(df)
    print("\n--- Kết quả nạp ---")
    print(f" - Bảng hang  : {n_hang} hãng")
    print(f" - Bảng laptop: {n_db} dòng (kỳ vọng {len(df)}) ->",
          "OK" if n_db == len(df) else "LỆCH SỐ DÒNG!")
    print(" - Khóa ngoại :", "OK" if not loi_fk else f"LỖI {loi_fk}")
    print(f" - File CSDL  : {DB_PATH}")

    # Nạp thêm các đợt bổ sung trong thư mục bo_sung/ (nếu không, dựng lại CSDL sẽ làm mất chúng)
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA foreign_keys = ON")
    n_them, _ = them(con)
    n_thong_so, _ = nap_thong_so(con)
    con.close()
    print(f" - Máy bổ sung: {n_them} dòng (tổng cộng {n_db + n_them})")
    print(f" - Thông số thêm (cổng, pin, tần số quét...): {n_thong_so} máy")
    if NGAY_THU_THAP is None:
        print("\nNHẮC: chưa điền NGAY_THU_THAP trong load_data.py. "
              "Hãy điền rồi chạy lại.")


if __name__ == "__main__":
    main()
