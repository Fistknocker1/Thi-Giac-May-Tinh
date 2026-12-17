-- =====================================================================
-- schema.sql : thiết kế CSDL cho chatbot tư vấn laptop (SQLite)
-- Chạy file này sẽ XÓA và TẠO LẠI toàn bộ bảng.
-- =====================================================================
PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS laptop;
DROP TABLE IF EXISTS hang;

-- Bảng 1: danh sách hãng (mỗi hãng chỉ xuất hiện 1 lần)
CREATE TABLE hang (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ten_hang  TEXT NOT NULL UNIQUE
);

-- Bảng 2: mỗi dòng là 1 cấu hình laptop cụ thể
CREATE TABLE laptop (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    hang_id             INTEGER NOT NULL REFERENCES hang(id),   -- khóa ngoại tới bảng hang
    ten_model           TEXT    NOT NULL,
    man_hinh_inch       REAL,
    do_phan_giai        TEXT,
    x_res               INTEGER,
    y_res               INTEGER,
    ppi                 REAL,
    cam_ung             INTEGER NOT NULL DEFAULT 0 CHECK (cam_ung IN (0, 1)),
    ips                 INTEGER NOT NULL DEFAULT 0 CHECK (ips IN (0, 1)),
    cpu                 TEXT    NOT NULL,
    gpu                 TEXT,
    gpu_roi             INTEGER NOT NULL DEFAULT 0 CHECK (gpu_roi IN (0, 1)),  -- 1 = card đồ họa rời
    he_dieu_hanh        TEXT,
    ram_gb              INTEGER NOT NULL CHECK (ram_gb > 0),
    can_nang_kg         REAL CHECK (can_nang_kg IS NULL OR can_nang_kg > 0),   -- NULL = chưa có dữ liệu
    ssd_gb              INTEGER DEFAULT 0,
    hdd_gb              INTEGER DEFAULT 0,
    loai_luu_tru        TEXT,
    tong_dung_luong_gb  INTEGER,
    nhom_dung_luong     TEXT,
    gia_vnd             INTEGER NOT NULL CHECK (gia_vnd > 0),                  -- giá tham khảo (đồng)
    nhan_xet            TEXT,
    nguon_url           TEXT,
    ngay_thu_thap       TEXT                                                   -- dạng YYYY-MM-DD
);

-- Index giúp lọc theo giá / RAM / hãng nhanh hơn
CREATE INDEX idx_laptop_gia  ON laptop(gia_vnd);
CREATE INDEX idx_laptop_ram  ON laptop(ram_gb);
CREATE INDEX idx_laptop_hang ON laptop(hang_id);
