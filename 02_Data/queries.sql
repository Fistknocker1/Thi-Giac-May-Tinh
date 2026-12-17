-- Truy vấn 1: ĐẾM số laptop giá dưới 20 triệu và RAM từ 16GB (dùng để đối chiếu với Excel)
SELECT COUNT(*) AS so_may
FROM laptop
WHERE gia_vnd < 20000000 AND ram_gb >= 16;

-- Truy vấn 2: LIỆT KÊ 10 máy rẻ nhất trong nhóm trên (câu hỏi mẫu Q04)
SELECT l.id, h.ten_hang, l.ten_model, l.cpu, l.ram_gb, l.ssd_gb, l.gia_vnd
FROM laptop AS l
JOIN hang AS h ON h.id = l.hang_id
WHERE l.gia_vnd < 20000000 AND l.ram_gb >= 16
ORDER BY l.gia_vnd ASC
LIMIT 10;

-- Truy vấn 3: Hãng nào có nhiều mẫu dưới 15 triệu nhất (câu hỏi mẫu Q10)
SELECT h.ten_hang, COUNT(*) AS so_mau
FROM laptop AS l
JOIN hang AS h ON h.id = l.hang_id
WHERE l.gia_vnd < 15000000
GROUP BY h.ten_hang
ORDER BY so_mau DESC;

-- Truy vấn 4: Trong tầm giá dưới 25 triệu, 5 máy nhẹ nhất (câu hỏi mẫu Q09)
SELECT h.ten_hang, l.ten_model, l.can_nang_kg, l.gia_vnd
FROM laptop AS l
JOIN hang AS h ON h.id = l.hang_id
WHERE l.gia_vnd < 25000000 AND l.can_nang_kg IS NOT NULL
ORDER BY l.can_nang_kg ASC
LIMIT 5;
