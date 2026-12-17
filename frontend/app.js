"use strict";
/* ============================================================================
   Giao diện chatbot tư vấn laptop (phiên bản 3, toàn màn hình).
   Trái: cuộc trò chuyện. Phải: khung chọn nhanh, hoặc bảng so sánh các máy tìm được.

   Quy tắc an toàn quan trọng nhất của file này:
   MỌI chữ (của khách, của AI, của CSDL) đều được đưa vào trang bằng textContent / createTextNode,
   KHÔNG BAO GIỜ bằng innerHTML. Nhờ đó không thể chèn mã độc (XSS) qua tin nhắn hay dữ liệu.
   ============================================================================ */

/* ------------------------------------------------------------ cấu hình (dễ chỉnh) */
// Mặc định gọi cùng địa chỉ với trang (backend phục vụ luôn giao diện).
// Nếu mở trang bằng Live Server (cổng 5500), thêm ?api=http://127.0.0.1:8001 vào địa chỉ.
const API_BASE = new URLSearchParams(typeof location !== "undefined" ? location.search : "").get("api") || "";
const MAX_CHARS = 500;               // khớp MAX_MESSAGE_CHARS ở backend
const REQUEST_TIMEOUT_MS = 90000;    // AI có thể mất vài chục giây
const SESSION_KEY = "laptop_chat_session";
const NARROW = "(max-width: 860px)"; // khớp @media trong style.css

// Chọn nhanh. `phrase` là đoạn được ghép vào câu hỏi gửi cho chatbot.
const NEEDS = [
  { id: "lap_trinh", name: "Lập trình", hint: "Chạy máy ảo, biên dịch mượt", phrase: "để lập trình", icon: "code" },
  { id: "gaming", name: "Chơi game", hint: "Hình ảnh mượt, card rời", phrase: "để chơi game", icon: "gamepad" },
  { id: "do_hoa", name: "Thiết kế đồ họa", hint: "Dựng hình, chỉnh ảnh", phrase: "để thiết kế đồ họa", icon: "palette" },
  { id: "van_phong", name: "Học tập, văn phòng", hint: "Làm bài, họp online", phrase: "để học tập và làm văn phòng", icon: "book" },
  { id: "mong_nhe", name: "Mỏng nhẹ", hint: "Dễ mang đi mỗi ngày", phrase: "mỏng nhẹ, dễ mang đi", icon: "feather" },
];
const BUDGETS = [
  { id: "b1", name: "Dưới 10 triệu", phrase: "dưới 10 triệu" },
  { id: "b2", name: "10 – 15 triệu", phrase: "từ 10 đến 15 triệu" },
  { id: "b3", name: "15 – 20 triệu", phrase: "từ 15 đến 20 triệu" },
  { id: "b4", name: "20 – 30 triệu", phrase: "từ 20 đến 30 triệu" },
  { id: "b5", name: "Trên 30 triệu", phrase: "trên 30 triệu" },
];
const SAMPLE_QUESTIONS = [
  "Laptop dưới 20 triệu, RAM từ 16GB trở lên có những mẫu nào?",
  "Trong tầm giá dưới 25 triệu, laptop nào nhẹ nhất?",
  "Hãng nào có nhiều mẫu dưới 15 triệu nhất?",
  "Laptop Lenovo IdeaPad Slim 3 có CPU, RAM và ổ cứng như thế nào?",
];

// Biểu tượng (khung 24x24, nét mảnh). Mỗi chuỗi là dữ liệu đường vẽ của thẻ <path>.
const ICONS = {
  code: "M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16",
  gamepad: "M6 8h12a4 4 0 0 1 4 4v1a3 3 0 0 1-5.2 2L15.5 13.5h-7L7.2 15A3 3 0 0 1 2 13v-1a4 4 0 0 1 4-4zM7 10.5v3M5.5 12h3M16 11.5h.01M18 13h.01",
  palette: "M12 3a9 9 0 1 0 0 18c1.1 0 1.6-.8 1.3-1.6-.3-1 .3-1.9 1.4-1.9H17a4 4 0 0 0 4-4c0-5-4-10.5-9-10.5zM7.5 11h.01M10 7.5h.01M14.5 7.5h.01",
  book: "M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 19a2 2 0 0 1 2-2h13",
  feather: "M20 4C9 4 5 11 5 17M5 17l-1 3M8 14c4 0 9-1 12-10",
  laptop: "M5 6a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v9H5zM2 19h20",
  table: "M4 5h16v14H4zM4 10h16M10 10v9",
  check: "M5 12.5l4.5 4.5L19 7.5",
  sort: "M8 10l4-4 4 4M8 14l4 4 4-4",
  up: "M8 14l4-4 4 4",
  down: "M8 10l4 4 4-4",
};

// Cột của bảng so sánh máy.
//  sort: tên trường số dùng để sắp xếp (bỏ trống = cột không sắp xếp được)
//  best: "min"/"max" = tô màu giá trị tốt nhất trong bảng, bestText = chữ đọc cho trình đọc màn hình
// Thứ tự: các cột số ngắn (sắp xếp được) đứng sát tên máy để luôn thấy, cột chữ dài đặt sau.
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
  const count = total && total > shown ? `Hiện ${shown} máy trong ${total} cấu hình phù hợp.` : `Hiện ${shown} máy.`;
  const date = formatDate(data.ngay_thu_thap);
  const src = hostOf(data.nguon);
  const price = date
    ? `Giá tham khảo ngày ${date}${src ? `, nguồn ${src}` : ""}.`
    : `Giá tham khảo${src ? `, nguồn ${src}` : ""} (chưa ghi ngày thu thập).`;
  return `${count} ${price}`;
}
function errorText(status, body) {             // chuyển lỗi API thành câu dễ hiểu
  if (body && typeof body.detail === "string") return body.detail;
  if (status === 422) return `Tin nhắn không hợp lệ. Hãy nhập từ 1 đến ${MAX_CHARS} ký tự.`;
  if (status >= 500) return "Máy chủ đang gặp lỗi. Bạn thử lại sau ít phút.";
  return `Yêu cầu không thành công (mã ${status}).`;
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
function icon(name) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "ic"); svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", ICONS[name] || "");
  svg.append(path);
  return svg;
}
function inlineNodes(text) {
  return splitInline(text).map((p) => (p.bold ? h("strong", { text: p.text }) : p.text));
}
function richText(text) {
  return parseBlocks(text).map((b) =>
    b.type === "p"
      ? h("p", {}, inlineNodes(b.text))
      : h(b.type, {}, b.items.map((i) => h("li", {}, inlineNodes(i)))));
}

/* ------------------------------------------------------------ bảng so sánh (chỉ vẽ, không giữ trạng thái) */
function buildLaptopTable(entry, sort, onSort) {
  const compare = entry.data.intent === "compare";
  const bests = COLUMNS.map((c) => (c.best ? bestValue(entry.rows, c.sort, c.best) : null));

  const headCells = COLUMNS.map((c) => {
    const th = h("th", { scope: "col", class: [c.num ? "num" : "", c.wide ? "wide" : ""].join(" ").trim() || null });
    if (!c.sort) { th.textContent = c.label; return th; }
    const active = sort.key === c.sort;
    th.setAttribute("aria-sort", active ? (sort.dir === "asc" ? "ascending" : "descending") : "none");
    th.append(h("button", { type: "button", class: "sort" + (active ? " on" : ""), onclick: () => onSort(c.sort) },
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
    ? groupByRequest(entry.rows).map(([name, list]) => h("tbody", {},
        name ? h("tr", { class: "group" }, h("th", { scope: "colgroup", colspan: String(COLUMNS.length + 1), text: `Bạn hỏi: ${name}` })) : null,
        bodyRows(list)))
    : [h("tbody", {}, bodyRows(entry.rows))];

  return h("table", { class: "grid" },
    h("caption", { class: "sr-only", text: `Bảng so sánh ${entry.rows.length} máy` }),
    h("thead", {}, h("tr", {}, h("th", { scope: "col", class: "key" }, "Máy"), headCells)),
    tbodies);
}
function buildStatsTable(entry) {
  const max = Math.max(...entry.rows.map((r) => r.so_mau), 1);
  return h("table", { class: "grid stats" },
    h("caption", { class: "sr-only", text: "Số mẫu theo hãng" }),
    h("thead", {}, h("tr", {},
      h("th", { scope: "col", class: "key", text: "Hãng" }),
      h("th", { scope: "col", class: "num", text: "Số mẫu" }),
      h("th", { scope: "col", class: "barcol" }, h("span", { class: "sr-only", text: "Biểu đồ" })))),
    h("tbody", {}, entry.rows.map((r) => {
      const fill = h("span", { class: "bar-fill" });
      fill.style.width = `${Math.max(2, Math.round((r.so_mau / max) * 100))}%`;
      return h("tr", {},
        h("th", { scope: "row", class: "key" }, h("span", { class: "model", text: r.hang })),
        h("td", { class: "num", text: String(r.so_mau) }),
        h("td", { class: "barcol", "aria-hidden": "true" }, h("span", { class: "bar" }, fill)));
    })));
}

/* ------------------------------------------------------------ phần còn lại cần DOM */
function init() {
  const $ = (id) => document.getElementById(id);
  const app = $("app"), stage = $("stage"), log = $("log"), empty = $("empty"), form = $("composer");
  const input = $("input"), sendBtn = $("send"), newBtn = $("new-chat"), counter = $("counter");
  const banner = $("banner"), goBtn = $("guide-go"), previewText = $("preview-text");
  const picker = $("picker"), sheet = $("sheet"), sheetTitle = $("sheet-title"), sheetWork = $("sheet-work");
  const sheetScope = $("sheet-scope"), resetSortBtn = $("reset-sort"), backBtn = $("back-to-sheet"), tabDesk = $("tab-desk");
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = matchMedia("(pointer: fine)").matches;
  const narrow = matchMedia(NARROW);

  let sessionId = null, busy = false;
  const pick = { need: null, budget: null };
  const entries = [];                  // mỗi câu trả lời có bảng: { question, data, rows, button }
  let active = null;                   // entry đang hiện trên bảng
  const sort = { key: null, dir: "asc" };

  try { sessionId = localStorage.getItem(SESSION_KEY); } catch { /* trình duyệt chặn lưu trữ: bỏ qua */ }
  const saveSession = (id) => { sessionId = id; try { localStorage.setItem(SESSION_KEY, id); } catch {} };
  const clearSession = () => { sessionId = null; try { localStorage.removeItem(SESSION_KEY); } catch {} };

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

  /* ---- chuyển phần đang xem (chỉ có tác dụng trên màn hình hẹp) ---- */
  function setView(view, focusEl) {
    app.dataset.view = view;
    document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-pressed", String(t.dataset.go === view)));
    if (focusEl && narrow.matches) focusEl.focus({ preventScroll: true });
  }
  function updateDeskTab() {
    tabDesk.textContent = active ? `Bảng máy (${active.rows.length})` : "Chọn nhanh";
  }
  document.querySelectorAll("[data-go]").forEach((b) => b.addEventListener("click", () => {
    const target = b.dataset.go;
    setView(target, target === "desk" ? (sheet.hidden ? $("picker-title") : sheetTitle) : input);
  }));

  /* ---- bàn làm việc: khung chọn nhanh / bảng so sánh ---- */
  function showPicker(focus) {
    sheet.hidden = true; picker.hidden = false;
    backBtn.hidden = !active;
    if (focus) $("picker-title").focus();
  }
  function renderSheet() {
    if (!active) return;
    const isStats = active.data.intent === "stats";
    sheetTitle.textContent = active.question;
    resetSortBtn.hidden = isStats || !sort.key;
    sheetWork.replaceChildren(isStats ? buildStatsTable(active) : buildLaptopTable(active, sort, onSort));
    const scope = [];
    if (isStats) {
      scope.push(h("p", { text: `${active.rows.length} hãng, xếp theo số mẫu phù hợp với câu hỏi.` }));
    } else {
      scope.push(h("p", { text: scopeText(active.data, active.rows.length) }));
      if (COLUMNS.some((c) => c.best && bestValue(active.rows, c.sort, c.best) !== null)) {
        scope.push(h("p", { class: "legend" }, h("span", { class: "swatch", "aria-hidden": "true" }),
          "Chữ xanh: giá thấp nhất, RAM lớn nhất và máy nhẹ nhất trong bảng."));
      }
    }
    sheetScope.replaceChildren(...scope);
  }
  function onSort(key) {
    if (sort.key === key) sort.dir = sort.dir === "asc" ? "desc" : "asc";
    else { sort.key = key; sort.dir = key === "ram_gb" ? "desc" : "asc"; }  // RAM: lớn trước; giá, cân nặng: nhỏ trước
    renderSheet();
    const btn = sheetWork.querySelector(".sort.on");                         // giữ tiêu điểm ở nút vừa bấm
    if (btn) btn.focus();
  }
  function showEntry(entry, { focus = false } = {}) {
    if (active !== entry) { sort.key = null; sort.dir = "asc"; }
    active = entry;
    for (const e of entries) e.button.classList.toggle("on", e === entry);
    picker.hidden = true; sheet.hidden = false;
    renderSheet(); updateDeskTab();
    sheetWork.scrollTo({ top: 0, left: 0 });
    if (!reduceMotion) { sheetWork.classList.remove("fresh"); void sheetWork.offsetWidth; sheetWork.classList.add("fresh"); }
    if (focus) sheetTitle.focus({ preventScroll: true });
  }
  resetSortBtn.addEventListener("click", () => { sort.key = null; sort.dir = "asc"; renderSheet(); sheetTitle.focus(); });
  $("to-picker").addEventListener("click", () => showPicker(true));
  backBtn.addEventListener("click", () => { if (active) showEntry(active, { focus: true }); });

  /* ---- vẽ tin nhắn ---- */
  const scrollToBottom = () => stage.scrollTo({ top: stage.scrollHeight, behavior: reduceMotion ? "auto" : "smooth" });
  const showEmpty = (on) => { empty.hidden = !on; newBtn.disabled = on; };
  const userRow = (text) => h("div", { class: "msg user" }, h("div", { class: "bubble" }, h("p", { text })));
  const botRow = (...bodyKids) => h("div", { class: "msg bot" },
    h("div", { class: "avatar", "aria-hidden": "true" }, icon("laptop")), h("div", { class: "body" }, bodyKids));

  function addUser(text) { log.append(userRow(text)); scrollToBottom(); }
  function addBot(data, question) {
    const rows = Array.isArray(data.results) ? data.results : [];
    const parts = [h("div", { class: "reply" }, richText(data.reply))];
    let entry = null;
    if (rows.length) {
      entry = { question, data, rows, button: null };
      const label = data.intent === "stats" ? `Xem bảng ${rows.length} hãng` : `Xem ${rows.length} máy trong bảng`;
      entry.button = h("button", { type: "button", class: "open-sheet" }, icon("table"), h("span", { text: label }));
      entry.button.addEventListener("click", () => { showEntry(entry, { focus: true }); setView("desk"); });
      entries.push(entry);
      parts.push(entry.button);
    }
    const row = botRow(parts);
    log.append(row);
    row.scrollIntoView({ block: "start", behavior: reduceMotion ? "auto" : "smooth" });
    if (entry) showEntry(entry);       // màn hình rộng: bảng bên phải cập nhật ngay
  }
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

  /* ---- gửi và nhận ---- */
  function setBusy(on) {
    busy = on; sendBtn.disabled = on; newBtn.disabled = on || !log.children.length;
    log.setAttribute("aria-busy", String(on));
    updateGuide();
  }
  async function requestReply(text) {
    const typing = addTyping();
    try {
      const data = await api("/chat", { method: "POST", body: JSON.stringify({ message: text, session_id: sessionId }) });
      typing.remove();
      if (data.session_id) saveSession(data.session_id);
      addBot(data, text);
    } catch (e) {
      typing.remove();
      const row = addError(e.message, async () => {
        if (busy) return;
        row.remove(); setBusy(true); await requestReply(text); setBusy(false);
      });
    }
  }
  async function send(raw) {
    const text = raw.trim();
    if (busy || !text) return;
    setBusy(true); showEmpty(false); setView("chat"); addUser(text);
    input.value = ""; autosize(); updateCounter();
    await requestReply(text);
    setBusy(false);
    if (finePointer) input.focus();
  }

  /* ---- chọn nhanh: nhu cầu + ngân sách ---- */
  const needBtns = new Map(), budgetBtns = new Map();
  function updateGuide() {
    for (const [id, b] of needBtns) b.setAttribute("aria-pressed", String(pick.need?.id === id));
    for (const [id, b] of budgetBtns) b.setAttribute("aria-pressed", String(pick.budget?.id === id));
    const any = Boolean(pick.need || pick.budget);
    previewText.textContent = any ? composeGuidedQuestion(pick.need, pick.budget) : "Chọn một nhu cầu hoặc một mức giá ở trên.";
    previewText.classList.toggle("ready", any);
    goBtn.disabled = !any || busy;
  }
  function resetGuide() { pick.need = null; pick.budget = null; updateGuide(); }
  function buildGuide() {
    $("needs").append(...NEEDS.map((n) => {
      const b = h("button", { type: "button", class: "need", "aria-pressed": "false" },
        h("span", { class: "need-ico" }, icon(n.icon)),
        h("span", { class: "need-text" }, h("span", { class: "need-name", text: n.name }), h("span", { class: "need-hint", text: n.hint })),
        h("span", { class: "tick" }, icon("check")));
      b.addEventListener("click", () => { pick.need = pick.need?.id === n.id ? null : n; updateGuide(); });
      needBtns.set(n.id, b);
      return b;
    }));
    $("budgets").append(...BUDGETS.map((bd) => {
      const b = h("button", { type: "button", class: "budget", "aria-pressed": "false", text: bd.name });
      b.addEventListener("click", () => { pick.budget = pick.budget?.id === bd.id ? null : bd; updateGuide(); });
      budgetBtns.set(bd.id, b);
      return b;
    }));
    goBtn.addEventListener("click", () => {
      const question = composeGuidedQuestion(pick.need, pick.budget);
      resetGuide();
      send(question);
    });
    $("samples").append(...SAMPLE_QUESTIONS.map((q) =>
      h("li", {}, h("button", { type: "button", class: "sample", text: q, onclick: () => send(q) }))));
  }

  /* ---- ô nhập ---- */
  function autosize() { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 160)}px`; }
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
  newBtn.addEventListener("click", () => {
    if (busy) return;
    clearSession(); log.replaceChildren(); resetGuide();
    entries.length = 0; active = null; sort.key = null;
    showPicker(false); updateDeskTab(); showEmpty(true); setView("chat");
    stage.scrollTop = 0; input.focus();
  });
  buildGuide();

  /* ---- khởi động: kiểm tra server, khôi phục lịch sử ---- */
  async function loadHealth() {
    try {
      const info = await api("/health");
      $("data-line").textContent = info.so_laptop
        ? `${info.so_laptop.toLocaleString("vi-VN")} cấu hình laptop trong dữ liệu`
        : "Hỏi giá, cấu hình, so sánh";
      if (info.llm_mode === "mock") {
        banner.textContent = "Đang chạy thử nghiệm: lời trả lời chưa do AI thật viết. Bảng máy vẫn lấy từ dữ liệu.";
        banner.hidden = false;
      }
    } catch (e) {
      $("data-line").textContent = "Chưa kết nối được dữ liệu";
      banner.textContent = e.message; banner.className = "banner error"; banner.hidden = false;
    }
  }
  async function restoreHistory() {
    if (!sessionId) return;
    try {
      const data = await api(`/history/${encodeURIComponent(sessionId)}`);
      const msgs = Array.isArray(data.messages) ? data.messages : [];
      if (!msgs.length) { clearSession(); return; }
      showEmpty(false);
      for (const m of msgs) {
        log.append(m.role === "user" ? userRow(m.content) : botRow(h("div", { class: "reply" }, richText(m.content))));
      }
      newBtn.disabled = false;
      stage.scrollTop = stage.scrollHeight;
    } catch { /* lỗi khôi phục không quan trọng: hiện màn hình đầu */ }
  }
  updateGuide();
  (async () => { await loadHealth(); await restoreHistory(); })();
}

if (typeof document !== "undefined") init();
if (typeof module !== "undefined") {
  module.exports = { formatDate, formatKg, hostOf, composeGuidedQuestion, splitInline, parseBlocks,
    groupByRequest, sortRows, bestValue, scopeText, errorText, NEEDS, BUDGETS, COLUMNS };
}
