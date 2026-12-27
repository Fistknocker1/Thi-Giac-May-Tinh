"use strict";
/* ============================================================================
   Giao diện chatbot tư vấn laptop (phiên bản 5, tông đen tím, có lịch sử).
   Trái: lịch sử chat (lưu trong localStorage của trình duyệt). Giữa: cuộc trò chuyện,
   mỗi câu trả lời kèm bảng so sánh các máy tìm được.

   Quy tắc an toàn quan trọng nhất của file này:
   MỌI chữ (của khách, của AI, của CSDL, của lịch sử đã lưu) đều được đưa vào trang bằng
   textContent / createTextNode, KHÔNG BAO GIỜ bằng innerHTML. Nhờ đó không thể chèn mã độc (XSS).
   ============================================================================ */

/* ------------------------------------------------------------ cấu hình (dễ chỉnh) */
// Mặc định gọi cùng địa chỉ với trang (backend phục vụ luôn giao diện).
// Nếu mở trang bằng Live Server (cổng 5500), thêm ?api=http://127.0.0.1:8001 vào địa chỉ.
const API_BASE = new URLSearchParams(typeof location !== "undefined" ? location.search : "").get("api") || "";
const MAX_CHARS = 500;               // khớp MAX_MESSAGE_CHARS ở backend
const REQUEST_TIMEOUT_MS = 90000;    // AI có thể mất vài chục giây
const STORE_KEY = "laptop_chat_history_v1";
const SIDE_KEY = "laptop_side_closed";
const MAX_CONVERSATIONS = 30;        // giữ 30 cuộc trò chuyện gần nhất
const NARROW = "(max-width: 860px)"; // khớp @media trong style.css

// Chọn nhanh. `phrase` là đoạn được ghép vào câu hỏi.
const NEEDS = [
  { id: "lap_trinh", name: "Lập trình", phrase: "để lập trình", icon: "code" },
  { id: "gaming", name: "Chơi game", phrase: "để chơi game", icon: "gamepad" },
  { id: "do_hoa", name: "Thiết kế đồ họa", phrase: "để thiết kế đồ họa", icon: "palette" },
  { id: "van_phong", name: "Học tập, văn phòng", phrase: "để học tập và làm văn phòng", icon: "book" },
  { id: "mong_nhe", name: "Mỏng nhẹ", phrase: "mỏng nhẹ, dễ mang đi", icon: "feather" },
];
const BUDGETS = [
  { id: "b1", name: "Dưới 10 triệu", phrase: "dưới 10 triệu" },
  { id: "b2", name: "10 – 15 triệu", phrase: "từ 10 đến 15 triệu" },
  { id: "b3", name: "15 – 20 triệu", phrase: "từ 15 đến 20 triệu" },
  { id: "b4", name: "20 – 30 triệu", phrase: "từ 20 đến 30 triệu" },
  { id: "b5", name: "30 – 40 triệu", phrase: "từ 30 đến 40 triệu" },
  { id: "b6", name: "40 – 60 triệu", phrase: "từ 40 đến 60 triệu" },
  { id: "b7", name: "Trên 60 triệu", phrase: "trên 60 triệu" },
];
// Sáu thẻ ở màn hình chào: mỗi thẻ là một loại câu hỏi chatbot trả lời được. Bấm là gửi đúng câu `question`.
const SAMPLES = [
  { name: "Lọc theo giá", question: "Laptop dưới 20 triệu, RAM từ 16GB trở lên", icon: "tag", tone: "#f58ac0" },
  { name: "Tìm theo card", question: "Có máy nào dùng card RTX 5060 không?", icon: "chip", tone: "#45d6bd" },
  { name: "So sánh máy", question: "So sánh IdeaPad Slim 3 và Aspire 7 về CPU, RAM và giá", icon: "compare", tone: "#f7c14d" },
  { name: "Xếp hạng", question: "Laptop nào nhẹ nhất dưới 30 triệu?", icon: "feather", tone: "#74b3fb" },
  { name: "Thống kê hãng", question: "Hãng nào có nhiều mẫu dưới 15 triệu nhất?", icon: "bars", tone: "#ad95fb" },
  { name: "Hỏi kiến thức", question: "Màn hình OLED khác gì IPS?", icon: "book", tone: "#fb9d62" },
];

// Biểu tượng (khung 24x24, nét mảnh). Mỗi chuỗi là dữ liệu đường vẽ của thẻ <path>.
const ICONS = {
  code: "M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16",
  gamepad: "M6 8h12a4 4 0 0 1 4 4v1a3 3 0 0 1-5.2 2L15.5 13.5h-7L7.2 15A3 3 0 0 1 2 13v-1a4 4 0 0 1 4-4zM7 10.5v3M5.5 12h3M16 11.5h.01M18 13h.01",
  palette: "M12 3a9 9 0 1 0 0 18c1.1 0 1.6-.8 1.3-1.6-.3-1 .3-1.9 1.4-1.9H17a4 4 0 0 0 4-4c0-5-4-10.5-9-10.5zM7.5 11h.01M10 7.5h.01M14.5 7.5h.01",
  book: "M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 19a2 2 0 0 1 2-2h13",
  feather: "M20 4C9 4 5 11 5 17M5 17l-1 3M8 14c4 0 9-1 12-10",
  tag: "M4 4h8l8 8-8 8-8-8zM8 8h.01",
  chip: "M7 7h10v10H7zM10 4v3M14 4v3M10 17v3M14 17v3M4 10h3M4 14h3M17 10h3M17 14h3",
  compare: "M4 5h6v14H4zM14 5h6v14h-6z",
  bars: "M5 20v-6M12 20V5M19 20v-10",
  chat: "M5 5h14v10H9l-4 4z",
  trash: "M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12",
  sort: "M8 10l4-4 4 4M8 14l4 4 4-4",
  up: "M8 14l4-4 4 4",
  down: "M8 10l4 4 4-4",
};

// Cột của bảng so sánh máy. Cột số ngắn (sắp xếp được) đứng sát tên máy, cột chữ dài đặt sau.
//  sort: tên trường số dùng để sắp xếp. best: "min"/"max" = tô giá trị tốt nhất trong bảng.
const COLUMNS = [
  { label: "Giá", num: true, sort: "gia_vnd", best: "min", bestText: "rẻ nhất trong bảng", value: (r) => r.gia_hien_thi },
  { label: "RAM", num: true, sort: "ram_gb", best: "max", bestText: "RAM lớn nhất trong bảng", value: (r) => (r.ram_gb != null ? `${r.ram_gb} GB` : null) },
  { label: "Cân nặng", num: true, sort: "can_nang_kg", best: "min", bestText: "nhẹ nhất trong bảng", value: (r) => formatKg(r.can_nang_kg) },
  { label: "Ổ cứng", value: (r) => r.o_cung },
  { label: "CPU", wide: true, value: (r) => r.cpu },
  { label: "Card đồ họa", wide: true, value: (r) => (r.gpu ? `${r.gpu} (${r.card_roi === "Có" ? "rời" : "tích hợp"})` : null) },
  { label: "Màn hình", value: (r) => (r.man_hinh ? r.man_hinh + (r.cam_ung === "Có" ? ", cảm ứng" : "") : null) },
  { label: "Hệ điều hành", value: (r) => r.he_dieu_hanh },
];

/* ------------------------------------------------------------ hàm thuần (không đụng DOM, test được) */
function formatDate(iso) {                     // "2026-12-01" -> "01/12/2026"
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  return m ? `${m[3]}/${m[2]}/${m[1]}` : null;
}
function formatKg(kg) {                        // 1.5 -> "1,5 kg"
  return kg === null || kg === undefined ? null : `${String(kg).replace(".", ",")} kg`;
}
function hostOf(url) {                         // "https://cellphones.com.vn/abc" -> "cellphones.com.vn"
  try { return new URL(url).hostname; } catch { return url || null; }
}
function composeGuidedQuestion(need, budget) { // ghép lựa chọn nhanh thành một câu hỏi tự nhiên
  const parts = [need ? `Mình cần laptop ${need.phrase}` : "Mình cần mua laptop"];
  if (budget) parts.push(`giá ${budget.phrase}`);
  return `${parts.join(", ")}. Nên chọn máy nào?`;
}
function titleFrom(text) {                     // tiêu đề cuộc trò chuyện = câu hỏi đầu, cắt gọn
  const t = String(text || "").replace(/\s+/g, " ").trim();
  return t.length > 60 ? `${t.slice(0, 57).trimEnd()}…` : t || "Cuộc trò chuyện";
}
function foldText(text) {                      // bỏ dấu để tìm lịch sử: "Lập trình" khớp "lap trinh"
  return String(text || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d").trim();
}
function splitInline(text) {                   // "a **b** c" -> [{text:"a ",bold:false},{text:"b",bold:true},...]
  const parts = []; const re = /\*\*([^*]+)\*\*/g; let last = 0, m;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) parts.push({ text: text.slice(last, m.index), bold: false });
    parts.push({ text: m[1], bold: true });
    last = m.index + m[0].length;
  }
  if (last < text.length) parts.push({ text: text.slice(last), bold: false });
  return parts;
}
function parseBlocks(text) {                   // chuỗi nhiều dòng -> các khối đoạn văn / danh sách
  const blocks = [];
  for (const raw of String(text || "").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const bullet = /^(?:[-*•]|(\d+)[.)])\s+(.*)$/.exec(line);
    if (bullet) {
      const type = bullet[1] ? "ol" : "ul";
      const last = blocks[blocks.length - 1];
      if (last && last.type === type) last.items.push(bullet[2]);
      else blocks.push({ type, items: [bullet[2]] });
      continue;
    }
    const heading = /^#{1,6}\s+(.*)$/.exec(line);
    blocks.push({ type: "p", text: heading ? `**${heading[1].replace(/\*\*/g, "")}**` : line });
  }
  return blocks;
}
function groupByRequest(rows) {                // gom các dòng theo model khách hỏi (dùng cho so sánh)
  const groups = new Map();
  for (const r of rows) {
    const key = r.yeu_cau || "";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(r);
  }
  return [...groups.entries()];
}
function sortRows(rows, key, dir) {            // sắp xếp bản sao; ô thiếu dữ liệu luôn nằm cuối
  if (!key) return rows.slice();
  const sign = dir === "desc" ? -1 : 1;
  return rows.map((r, i) => ({ r, i })).sort((a, b) => {
    const x = a.r[key], y = b.r[key];
    const xMissing = typeof x !== "number", yMissing = typeof y !== "number";
    if (xMissing || yMissing) return xMissing === yMissing ? a.i - b.i : (xMissing ? 1 : -1);
    return (x - y) * sign || a.i - b.i;
  }).map((o) => o.r);
}
function bestValue(rows, key, mode) {          // giá trị tốt nhất của một cột; null nếu không có gì để so
  const vals = rows.map((r) => r[key]).filter((v) => typeof v === "number");
  if (vals.length < 2) return null;
  const best = mode === "min" ? Math.min(...vals) : Math.max(...vals);
  return vals.every((v) => v === best) ? null : best;
}
function scopeText(data, shown) {              // dòng chú thích dưới bảng: đếm + nguồn + ngày
  const total = data.tong_so_phu_hop;
  const count = total && total > shown ? `${shown} trong ${total} cấu hình phù hợp.` : `${shown} máy.`;
  const date = formatDate(data.ngay_thu_thap);
  const newest = formatDate(data.ngay_moi_nhat);
  const when = newest && newest !== date ? `từ ${date} đến ${newest}` : `ngày ${date}`;
  const src = hostOf(data.nguon);
  const price = date
    ? `Giá tham khảo ${when}${src ? `, nguồn ${src}` : ""}.`
    : `Giá tham khảo${src ? `, nguồn ${src}` : ""} (chưa ghi ngày thu thập).`;
  return `${count} ${price}`;
}
function usageText(u) {                        // dòng nhỏ dưới câu trả lời: token và chi phí của lượt hỏi
  if (!u) return null;
  if (u.tu_bo_nho_dem) return "Lấy từ bộ nhớ đệm, không tốn token";
  if (!u.luot_goi_ai) return null;             // chế độ thử nghiệm hoặc câu trả lời cố định: không gọi AI
  const tokens = (u.token_vao + u.token_ra).toLocaleString("vi-VN");
  const cost = u.chi_phi_vnd === null ? "" : `, ước tính ${u.chi_phi_vnd.toLocaleString("vi-VN", { maximumFractionDigits: 1 })}đ theo giá gói trả phí`;
  return `${u.luot_goi_ai} lượt gọi AI, ${tokens} token${cost}`;
}
function keepUsage(u) {                        // chỉ giữ các con số (dữ liệu lưu trong trình duyệt có thể bị sửa)
  if (!u || typeof u !== "object") return null;
  const num = (v) => (Number.isFinite(v) ? v : 0);
  return { luot_goi_ai: num(u.luot_goi_ai), token_vao: num(u.token_vao), token_ra: num(u.token_ra),
    chi_phi_vnd: Number.isFinite(u.chi_phi_vnd) ? u.chi_phi_vnd : null, tu_bo_nho_dem: u.tu_bo_nho_dem === true };
}
function errorText(status, body) {             // chuyển lỗi API thành câu dễ hiểu
  if (body && typeof body.detail === "string") return body.detail;
  if (status === 422) return `Tin nhắn không hợp lệ. Hãy nhập từ 1 đến ${MAX_CHARS} ký tự.`;
  if (status >= 500) return "Máy chủ đang gặp lỗi. Bạn thử lại sau ít phút.";
  return `Yêu cầu không thành công (mã ${status}).`;
}
function cleanConversations(raw) {             // dữ liệu đọc từ localStorage: chỉ giữ phần đúng dạng
  if (!Array.isArray(raw)) return [];
  return raw.filter((c) => c && typeof c.id === "string" && Array.isArray(c.messages))
    .map((c) => ({
      id: c.id,
      sessionId: typeof c.sessionId === "string" ? c.sessionId : null,
      title: titleFrom(c.title),
      updated: Number(c.updated) || 0,
      messages: c.messages
        .filter((m) => m && (m.role === "user" ? typeof m.text === "string" : m.role === "bot" && typeof m.reply === "string"))
        .map((m) => (m.role === "user" ? { role: "user", text: m.text }
          : { role: "bot", reply: m.reply, data: m.data && typeof m.data === "object" ? keepData(m.data) : null })),
    }))
    .filter((c) => c.messages.length)
    .sort((a, b) => b.updated - a.updated)
    .slice(0, MAX_CONVERSATIONS);
}
function keepData(data) {                      // phần của câu trả lời cần lưu để mở lại bảng sau này
  return {
    intent: data.intent,
    results: Array.isArray(data.results) ? data.results.filter((r) => r && typeof r === "object") : [],
    tong_so_phu_hop: data.tong_so_phu_hop ?? null,
    nguon: data.nguon ?? null,
    ngay_thu_thap: data.ngay_thu_thap ?? null,
    ngay_moi_nhat: data.ngay_moi_nhat ?? null,
    su_dung: keepUsage(data.su_dung),
  };
}

/* ------------------------------------------------------------ dựng DOM an toàn */
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid);                              // chuỗi -> nút văn bản (an toàn), phần tử -> chèn trực tiếp
  }
  return el;
}
const SVG_NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, ...kids) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  el.append(...kids);
  return el;
}
const icon = (name) => svg("svg", { class: "ic", viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONS[name] || "" }));
const face = () => svg("svg", { class: "face" }, svg("use", { href: "#face" }));        // mặt robot, vẽ sẵn trong index.html
const wire = () => svg("svg", { class: "wire", viewBox: "0 0 52 40", "aria-hidden": "true" },   // dây nối thẻ với khung lớn
  svg("path", { d: "M8 32h10q8 0 8-6t8-6h18" }), svg("circle", { cx: "4", cy: "32", r: "3" }));
function inlineNodes(text) {
  return splitInline(text).map((p) => (p.bold ? h("strong", { text: p.text }) : p.text));
}
function richText(text) {
  return parseBlocks(text).map((b) =>
    b.type === "p"
      ? h("p", {}, inlineNodes(b.text))
      : h(b.type, {}, b.items.map((i) => h("li", {}, inlineNodes(i)))));
}

/* ------------------------------------------------------------ bảng kết quả (mỗi bảng tự giữ cách sắp xếp) */
function buildLaptopTable(data, rows, sort, onSort) {
  const compare = data.intent === "compare";
  const bests = COLUMNS.map((c) => (c.best ? bestValue(rows, c.sort, c.best) : null));

  const headCells = COLUMNS.map((c) => {
    const th = h("th", { scope: "col", class: [c.num ? "num" : "", c.wide ? "wide" : ""].join(" ").trim() || null });
    if (!c.sort) { th.textContent = c.label; return th; }
    const active = sort.key === c.sort;
    th.setAttribute("aria-sort", active ? (sort.dir === "asc" ? "ascending" : "descending") : "none");
    th.append(h("button", { type: "button", class: "sort" + (active ? " on" : ""), "data-key": c.sort, onclick: () => onSort(c.sort) },
      h("span", { text: c.label }), icon(active ? (sort.dir === "asc" ? "up" : "down") : "sort")));
    return th;
  });

  const bodyRows = (list) => sortRows(list, sort.key, sort.dir).map((r) =>
    h("tr", {},
      h("th", { scope: "row", class: "key" },
        h("span", { class: "model", text: r.ten_model }),
        h("span", { class: "maker", text: r.hang })),
      COLUMNS.map((c, i) => {
        const v = c.value(r);
        const isBest = bests[i] !== null && r[c.sort] === bests[i];
        return h("td", { class: [c.num ? "num" : "", isBest ? "best" : "", v ? "" : "na"].join(" ").trim() || null },
          v || "Chưa có",
          isBest ? h("span", { class: "sr-only", text: ` (${c.bestText})` }) : null);
      })));

  const tbodies = compare
    ? groupByRequest(rows).map(([name, list]) => h("tbody", {},
        name ? h("tr", { class: "group" }, h("th", { scope: "colgroup", colspan: String(COLUMNS.length + 1), text: `Bạn hỏi: ${name}` })) : null,
        bodyRows(list)))
    : [h("tbody", {}, bodyRows(rows))];

  return h("table", { class: "grid" },
    h("caption", { class: "sr-only", text: `Bảng so sánh ${rows.length} máy` }),
    h("thead", {}, h("tr", {}, h("th", { scope: "col", class: "key" }, "Máy"), headCells)),
    tbodies);
}
function buildStatsTable(rows) {
  const max = Math.max(...rows.map((r) => r.so_mau), 1);
  return h("table", { class: "grid stats" },
    h("caption", { class: "sr-only", text: "Số mẫu theo hãng" }),
    h("thead", {}, h("tr", {},
      h("th", { scope: "col", class: "key", text: "Hãng" }),
      h("th", { scope: "col", class: "num", text: "Số mẫu" }),
      h("th", { scope: "col", class: "barcol" }, h("span", { class: "sr-only", text: "Biểu đồ" })))),
    h("tbody", {}, rows.map((r) => {
      const fill = h("span", { class: "bar-fill" });
      fill.style.width = `${Math.max(2, Math.round((r.so_mau / max) * 100))}%`;
      return h("tr", {},
        h("th", { scope: "row", class: "key" }, h("span", { class: "model", text: r.hang })),
        h("td", { class: "num", text: String(r.so_mau) }),
        h("td", { class: "barcol", "aria-hidden": "true" }, h("span", { class: "bar" }, fill)));
    })));
}
function buildResult(data) {                   // khối kết quả dưới câu trả lời: bảng + dòng chú thích
  const rows = Array.isArray(data.results) ? data.results : [];
  if (!rows.length) return null;
  if (data.intent === "stats") {
    return h("figure", { class: "result" },
      h("div", { class: "table-wrap" }, buildStatsTable(rows)),
      h("figcaption", { class: "scope", text: `${rows.length} hãng, xếp theo số mẫu phù hợp với câu hỏi` }));
  }
  const sort = { key: null, dir: "asc" };
  const wrap = h("div", { class: "table-wrap", role: "region", tabindex: "0", "aria-label": `Bảng so sánh ${rows.length} máy` });
  const hasBest = COLUMNS.some((c) => c.best && bestValue(rows, c.sort, c.best) !== null);
  const render = (focusKey) => {
    wrap.replaceChildren(buildLaptopTable(data, rows, sort, onSort));
    if (focusKey) wrap.querySelector(`.sort[data-key="${focusKey}"]`)?.focus();  // giữ tiêu điểm ở nút vừa bấm
  };
  function onSort(key) {
    if (sort.key === key) sort.dir = sort.dir === "asc" ? "desc" : "asc";
    else { sort.key = key; sort.dir = key === "ram_gb" ? "desc" : "asc"; }  // RAM: lớn trước; giá, cân nặng: nhỏ trước
    render(key);
  }
  render();
  return h("figure", { class: "result" }, wrap,
    h("figcaption", { class: "scope" },
      h("span", { text: scopeText(data, rows.length) }),
      hasBest ? h("span", { class: "legend" }, h("span", { class: "swatch", "aria-hidden": "true" }),
        "Chữ xanh: giá thấp nhất, RAM lớn nhất, máy nhẹ nhất trong bảng") : null,
      h("span", { text: "Bấm tiêu đề Giá, RAM hoặc Cân nặng để sắp xếp" })));
}

/* ------------------------------------------------------------ phần còn lại cần DOM */
function init() {
  const $ = (id) => document.getElementById(id);
  const app = $("app"), stage = $("stage"), log = $("log"), welcome = $("welcome"), form = $("composer");
  const input = $("input"), sendBtn = $("send"), newBtn = $("new-chat"), counter = $("counter");
  const banner = $("banner"), historyList = $("history"), historyEmpty = $("history-empty");
  const scrim = $("scrim"), chatTitle = $("chat-title"), side = $("side");
  const search = $("search"), composerSlot = $("composer-slot"), composerWrap = $("composer-wrap");
  const menuBtns = [...document.querySelectorAll(".menu-btn")];
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = matchMedia("(pointer: fine)").matches;
  const narrow = matchMedia(NARROW);

  let busy = false;
  let current = null;                  // cuộc trò chuyện đang mở (null = cuộc mới, chưa lưu)
  const pick = { need: null, budget: null };
  let autoText = "";                   // câu do chọn nhanh ghép ra (để biết ô nhập chưa bị khách sửa)

  /* ---- lưu trữ trên trình duyệt ---- */
  const store = {
    read() { try { return cleanConversations(JSON.parse(localStorage.getItem(STORE_KEY))); } catch { return []; } },
    write(list) {
      let keep = list.slice(0, MAX_CONVERSATIONS);
      while (keep.length) {          // bộ nhớ đầy: bỏ dần cuộc cũ nhất rồi thử lại
        try { localStorage.setItem(STORE_KEY, JSON.stringify(keep)); return; } catch { keep = keep.slice(0, -1); }
      }
    },
  };
  let conversations = store.read();
  const saveAll = () => store.write(conversations);

  /* ---- gọi API ---- */
  class ApiError extends Error { constructor(status, message) { super(message); this.status = status; } }
  async function api(path, options = {}) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), REQUEST_TIMEOUT_MS);
    try {
      const res = await fetch(API_BASE + path, { headers: { "Content-Type": "application/json" }, signal: ctrl.signal, ...options });
      let body = null;
      try { body = await res.json(); } catch { /* không phải JSON */ }
      if (!res.ok) throw new ApiError(res.status, errorText(res.status, body));
      return body;
    } catch (e) {
      if (e instanceof ApiError) throw e;
      if (e.name === "AbortError") throw new ApiError(0, "Máy chủ phản hồi quá lâu. Bạn thử gửi lại.");
      throw new ApiError(0, "Không kết nối được tới máy chủ. Hãy chạy server trong thư mục backend: python -m uvicorn app.main:app --port 8001");
    } finally { clearTimeout(timer); }
  }

  /* ---- thanh bên: mở / thu gọn ---- */
  function setSide(open, { save = true } = {}) {
    app.dataset.side = open ? "open" : "closed";
    for (const b of menuBtns) {
      b.setAttribute("aria-expanded", String(open));
      b.setAttribute("aria-label", open ? "Thu gọn thanh bên" : "Mở lịch sử trò chuyện");
    }
    scrim.hidden = !(open && narrow.matches);
    side.inert = narrow.matches && !open;   // ngăn kéo đóng: không cho phím Tab đi vào các nút bị giấu
    if (save && !narrow.matches) { try { localStorage.setItem(SIDE_KEY, open ? "0" : "1"); } catch {} }
  }
  menuBtns.forEach((b) => b.addEventListener("click", () => {
    const open = app.dataset.side !== "open";
    setSide(open);
    if (open && narrow.matches) newBtn.focus();
  }));
  scrim.addEventListener("click", () => setSide(false));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && narrow.matches && app.dataset.side === "open") {
      setSide(false); document.querySelector(".bar-menu").focus();
    }
  });
  const sideClosedSaved = (() => { try { return localStorage.getItem(SIDE_KEY) === "1"; } catch { return false; } })();
  setSide(narrow.matches ? false : !sideClosedSaved, { save: false });
  narrow.addEventListener("change", () => { setSide(narrow.matches ? false : !sideClosedSaved, { save: false }); placeComposer(); });

  /* ---- danh sách lịch sử ---- */
  function renderHistory() {
    $("search-box").hidden = conversations.length === 0;
    if (!conversations.length) search.value = "";
    const q = foldText(search.value);
    const shown = q ? conversations.filter((c) => foldText(c.title).includes(q)) : conversations;
    historyEmpty.hidden = shown.length > 0;
    historyEmpty.textContent = q ? "Không có cuộc trò chuyện nào khớp" : "Chưa có cuộc trò chuyện nào. Lịch sử chỉ lưu trên trình duyệt này.";
    historyList.replaceChildren(...shown.map((c) => {
      const isCurrent = current && current.id === c.id;
      const open = h("button", { type: "button", class: "conv", "aria-current": isCurrent ? "page" : null, title: c.title },
        icon("chat"), h("span", { class: "conv-title", text: c.title }));
      open.addEventListener("click", () => openConversation(c.id));
      const del = h("button", { type: "button", class: "conv-del", "aria-label": `Xóa cuộc trò chuyện: ${c.title}` }, icon("trash"));
      del.addEventListener("click", () => deleteConversation(c.id));
      return h("li", { class: isCurrent ? "on" : null }, open, del);
    }));
  }
  search.addEventListener("input", renderHistory);
  function deleteConversation(id) {
    const c = conversations.find((x) => x.id === id);
    if (!c || busy) return;
    if (!window.confirm(`Xóa cuộc trò chuyện "${c.title}"? Không khôi phục được.`)) return;
    conversations = conversations.filter((x) => x.id !== id);
    saveAll();
    if (current && current.id === id) startNew({ focus: false });
    renderHistory();
    (historyList.querySelector(".conv") || newBtn).focus();
  }

  /* ---- vẽ tin nhắn ---- */
  const scrollToBottom = () => stage.scrollTo({ top: stage.scrollHeight, behavior: reduceMotion ? "auto" : "smooth" });
  const userRow = (text) => h("div", { class: "msg user" }, h("div", { class: "bubble" }, h("p", { text })));
  const botRow = (...bodyKids) => h("div", { class: "msg bot" },
    h("div", { class: "avatar", "aria-hidden": "true" }, face()), h("div", { class: "body" }, bodyKids));
  const botAnswer = (reply, data) => botRow(h("div", { class: "reply" }, richText(reply)),
    data ? buildResult(data) : null,
    data && usageText(data.su_dung) ? h("p", { class: "usage", text: usageText(data.su_dung) }) : null);

  // Chưa hỏi gì: ô nhập nằm giữa trang, dưới robot. Đã hỏi (hoặc trên điện thoại): ô nhập ở cuối trang.
  function placeComposer() {
    const home = !welcome.hidden && !narrow.matches ? composerSlot : composerWrap;
    if (form.parentElement === home) return;
    const focused = form.contains(document.activeElement) ? document.activeElement : null;
    home.prepend(form);
    focused?.focus();                  // chuyển chỗ làm mất tiêu điểm, đặt lại để khách gõ tiếp
  }
  function showWelcome(on) { welcome.hidden = !on; app.classList.toggle("is-empty", on); placeComposer(); }
  function setTitle() { chatTitle.textContent = current ? current.title : ""; document.title = current ? `${current.title} · Tư vấn laptop` : "Tư vấn laptop"; }

  function addTyping() {
    const row = botRow(h("div", { class: "reply typing", role: "status" },
      "Đang tìm trong dữ liệu", h("span", { class: "dots", "aria-hidden": "true" }, h("i"), h("i"), h("i"))));
    log.append(row); scrollToBottom();
    return row;
  }
  function addError(message, retry) {
    const box = h("div", { class: "reply error", role: "alert" }, h("p", { text: message }));
    if (retry) box.append(h("button", { type: "button", class: "retry", text: "Gửi lại câu hỏi", onclick: retry }));
    const row = botRow(box);
    log.append(row); scrollToBottom();
    return row;
  }

  /* ---- mở / tạo cuộc trò chuyện ---- */
  function startNew({ focus = true } = {}) {
    current = null; log.replaceChildren(); resetPicks(); showWelcome(true); setTitle(); renderHistory();
    stage.scrollTop = 0;
    if (narrow.matches) setSide(false);
    if (focus) input.focus();
  }
  function openConversation(id) {
    if (busy) return;
    const c = conversations.find((x) => x.id === id);
    if (!c) return;
    current = c; showWelcome(false); setTitle();
    log.replaceChildren(...c.messages.map((m) => (m.role === "user" ? userRow(m.text) : botAnswer(m.reply, m.data))));
    renderHistory();
    stage.scrollTop = stage.scrollHeight;
    if (narrow.matches) setSide(false);
    if (finePointer) input.focus();
  }
  function ensureConversation(firstText) {
    if (current) return current;
    current = { id: `c${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`, sessionId: null,
      title: titleFrom(firstText), updated: Date.now(), messages: [] };
    conversations.unshift(current);
    setTitle();
    return current;
  }
  function touch(conv) {               // đưa cuộc trò chuyện lên đầu danh sách và lưu
    conv.updated = Date.now();
    conversations = [conv, ...conversations.filter((x) => x.id !== conv.id)];
    saveAll(); renderHistory();
  }
  newBtn.addEventListener("click", () => { if (!busy) startNew(); });

  /* ---- gửi và nhận ---- */
  function setBusy(on) {
    busy = on; sendBtn.disabled = on; newBtn.disabled = on;
    log.setAttribute("aria-busy", String(on));
  }
  async function requestReply(conv, text) {
    const typing = addTyping();
    try {
      const data = await api("/chat", { method: "POST", body: JSON.stringify({ message: text, session_id: conv.sessionId }) });
      typing.remove();
      if (typeof data.session_id === "string") conv.sessionId = data.session_id;
      const kept = keepData(data);
      conv.messages.push({ role: "bot", reply: String(data.reply || ""), data: kept });
      touch(conv);
      if (current === conv) {
        const row = botAnswer(String(data.reply || ""), kept);
        log.append(row);
        row.scrollIntoView({ block: "start", behavior: reduceMotion ? "auto" : "smooth" });
      }
    } catch (e) {
      typing.remove();
      const row = addError(e.message, async () => {
        if (busy) return;
        row.remove(); setBusy(true); await requestReply(conv, text); setBusy(false);
      });
    }
  }
  async function send(raw) {
    const text = raw.trim();
    if (busy || !text) return;
    const conv = ensureConversation(text);
    setBusy(true); showWelcome(false);
    conv.messages.push({ role: "user", text });
    touch(conv);
    log.append(userRow(text)); scrollToBottom();
    input.value = ""; autoText = ""; resetPicks(); autosize(); updateCounter();
    await requestReply(conv, text);
    setBusy(false);
    if (finePointer) input.focus();
  }

  /* ---- chọn nhanh: ghép câu hỏi vào ô nhập để khách sửa hoặc gửi ---- */
  const needBtns = new Map(), budgetBtns = new Map();
  function updatePicks() {
    for (const [id, b] of needBtns) b.setAttribute("aria-pressed", String(pick.need?.id === id));
    for (const [id, b] of budgetBtns) b.setAttribute("aria-pressed", String(pick.budget?.id === id));
  }
  function resetPicks() { pick.need = null; pick.budget = null; updatePicks(); }
  function applyPicks() {
    updatePicks();
    const untouched = !input.value.trim() || input.value === autoText;   // không ghi đè chữ khách tự gõ
    if (!untouched) return;
    autoText = pick.need || pick.budget ? composeGuidedQuestion(pick.need, pick.budget) : "";
    input.value = autoText; autosize(); updateCounter();
  }
  function buildPickers() {
    $("needs").append(...NEEDS.map((n) => {
      const b = h("button", { type: "button", class: "chip", "aria-pressed": "false" }, icon(n.icon), h("span", { text: n.name }));
      b.addEventListener("click", () => { pick.need = pick.need?.id === n.id ? null : n; applyPicks(); });
      needBtns.set(n.id, b);
      return b;
    }));
    $("budgets").append(...BUDGETS.map((bd) => {
      const b = h("button", { type: "button", class: "chip", "aria-pressed": "false", text: bd.name });
      b.addEventListener("click", () => { pick.budget = pick.budget?.id === bd.id ? null : bd; applyPicks(); });
      budgetBtns.set(bd.id, b);
      return b;
    }));
    $("samples").append(...SAMPLES.map((s) => {
      const li = h("li", {}, wire(), h("button", { type: "button", class: "sample", onclick: () => send(s.question) },
        h("span", { class: "tile" }, icon(s.icon)),
        h("span", {}, h("span", { class: "sample-name", text: s.name }), h("span", { class: "sample-q", text: s.question }))));
      li.style.setProperty("--tone", s.tone);
      return li;
    }));
  }

  /* ---- ô nhập ---- */
  function autosize() { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 200)}px`; }
  function updateCounter() {
    const n = input.value.length;
    counter.textContent = n >= MAX_CHARS * 0.8 ? `${n}/${MAX_CHARS}` : "";
  }
  form.addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
  input.addEventListener("input", () => { autosize(); updateCounter(); });
  input.addEventListener("keydown", (e) => {
    // Enter gửi, Shift+Enter xuống dòng. Bỏ qua khi bộ gõ tiếng Việt đang chọn chữ (isComposing).
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); form.requestSubmit(); }
  });

  /* ---- khởi động ---- */
  async function loadHealth() {
    try {
      const info = await api("/health");
      if (info.so_laptop) {
        const n = info.so_laptop.toLocaleString("vi-VN");
        $("data-line").textContent = `Có ${n} cấu hình laptop`;
        $("status-dot").classList.add("ok");
        const date = formatDate(info.ngay_moi_nhat);
        if (info.so_hang && date) {
          $("fact-count").textContent = n; $("fact-brands").textContent = String(info.so_hang); $("fact-date").textContent = date;
          $("facts").hidden = false;
        }
      }
      if (info.llm_mode === "mock") {
        banner.textContent = "Đang chạy thử nghiệm: lời trả lời chưa do AI thật viết. Bảng máy vẫn lấy từ dữ liệu.";
        banner.hidden = false;
      }
    } catch (e) {
      $("data-line").textContent = "Chưa kết nối được dữ liệu"; $("status-dot").classList.add("bad");
      banner.textContent = e.message; banner.className = "banner error"; banner.hidden = false;
    }
  }
  buildPickers();
  startNew({ focus: false });
  loadHealth();
}

if (typeof document !== "undefined") init();
if (typeof module !== "undefined") {
  module.exports = { formatDate, formatKg, hostOf, composeGuidedQuestion, titleFrom, foldText, splitInline, parseBlocks,
    groupByRequest, sortRows, bestValue, scopeText, usageText, keepUsage, errorText, cleanConversations, keepData, NEEDS, BUDGETS, COLUMNS };
}
