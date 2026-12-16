"use strict";
/* ============================================================================
   Giao diện chatbot tư vấn laptop: gọi API của backend và vẽ kết quả.

   Quy tắc an toàn quan trọng nhất của file này:
   MỌI chữ (của khách, của AI, của CSDL) đều được đưa vào trang bằng textContent / createTextNode,
   KHÔNG BAO GIỜ bằng innerHTML. Nhờ đó không thể chèn mã độc (XSS) qua tin nhắn hay dữ liệu.
   ============================================================================ */

/* ------------------------------------------------------------ cấu hình (dễ chỉnh) */
// Mặc định gọi cùng địa chỉ với trang (backend phục vụ luôn giao diện).
// Nếu mở trang bằng Live Server (cổng 5500), thêm ?api=http://127.0.0.1:8000 vào địa chỉ.
const API_BASE = new URLSearchParams(typeof location !== "undefined" ? location.search : "").get("api") || "";
const MAX_CHARS = 500;               // khớp MAX_MESSAGE_CHARS ở backend
const REQUEST_TIMEOUT_MS = 90000;    // AI có thể mất vài chục giây
const SESSION_KEY = "laptop_chat_session";
const SAMPLE_QUESTIONS = [
  "Laptop dưới 20 triệu, RAM từ 16GB trở lên có những mẫu nào?",
  "Mình là sinh viên CNTT, cần code và chạy máy ảo, ngân sách 20 triệu, nên chọn máy nào?",
  "Trong tầm giá dưới 25 triệu, laptop nào nhẹ nhất?",
  "Laptop có card đồ họa rời, giá từ 20 đến 30 triệu?",
  "Hãng nào có nhiều mẫu dưới 15 triệu nhất?",
  "Laptop Lenovo IdeaPad Slim 3 có CPU, RAM và ổ cứng như thế nào?",
];

/* ------------------------------------------------------------ hàm thuần (không đụng DOM, test được) */
function formatDate(iso) {                     // "2026-12-01" -> "01/12/2026"
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  return m ? `${m[3]}/${m[2]}/${m[1]}` : null;
}
function formatKg(kg) {                        // 1.5 -> "1,5 kg"
  return kg === null || kg === undefined ? null : `${String(kg).replace(".", ",")} kg`;
}
function hostOf(url) {                         // "https://cellphones.com.vn" -> "cellphones.com.vn"
  try { return new URL(url).hostname; } catch { return url || null; }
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
function inlineNodes(text) {
  return splitInline(text).map((p) => (p.bold ? h("strong", { text: p.text }) : p.text));
}
function richText(text) {
  return parseBlocks(text).map((b) =>
    b.type === "p"
      ? h("p", {}, inlineNodes(b.text))
      : h(b.type, {}, b.items.map((i) => h("li", {}, inlineNodes(i)))));
}

/* ------------------------------------------------------------ thẻ máy, thống kê */
function buildCard(r) {
  const card = [
    ["CPU", r.cpu],
    ["RAM", r.ram_gb != null ? `${r.ram_gb} GB` : null],
    ["Ổ cứng", r.o_cung],
    ["Màn hình", r.man_hinh],
    ["Cân nặng", formatKg(r.can_nang_kg)],
    ["Card đồ họa", r.gpu ? `${r.gpu} (${r.card_roi === "Có" ? "rời" : "tích hợp"})` : null],
    ["Hệ điều hành", r.he_dieu_hanh],
  ];
  return h("article", { class: "card" },
    h("div", { class: "card-top" },
      h("span", { class: "card-brand", text: r.hang }),
      h("span", { class: "price", text: r.gia_hien_thi || "Chưa có giá" })),
    h("h4", { class: "model", text: r.ten_model, title: r.ten_model }),
    h("dl", { class: "specs" },
      card.map(([k, v]) => [h("dt", { text: k }), h("dd", { class: v ? "" : "na", text: v || "Chưa có dữ liệu" })])));
}
function buildStats(rows) {
  const max = Math.max(...rows.map((r) => r.so_mau), 1);
  return h("details", { class: "results", open: true },
    h("summary", { text: "Số mẫu theo hãng" }),
    h("div", { class: "panel" },
      h("ul", { class: "bars" }, rows.map((r) => {
        const fill = h("span", { class: "bar-fill" });
        fill.style.width = `${Math.max(4, Math.round((r.so_mau / max) * 100))}%`;
        return h("li", {}, h("span", { text: r.hang }), h("span", { class: "bar-track" }, fill),
          h("span", { class: "bar-value", text: String(r.so_mau) }));
      }))));
}
function buildCards(rows, data) {
  const groups = groupByRequest(rows);
  const compare = data.intent === "compare";
  const total = data.tong_so_phu_hop;
  const summary = compare ? `Máy tìm thấy trong dữ liệu (${rows.length})`
    : total && total > rows.length ? `Chi tiết ${rows.length} máy (trong ${total} cấu hình phù hợp)`
    : `Chi tiết ${rows.length} máy`;
  return h("details", { class: "results", open: true },
    h("summary", { text: summary }),
    groups.map(([name, list]) => [
      compare && name ? h("h3", { class: "group-title", text: `Bạn hỏi: ${name}` }) : null,
      h("div", { class: "cards" }, list.map(buildCard)),
    ]));
}
function buildNote(data) {
  const date = formatDate(data.ngay_thu_thap);
  const src = hostOf(data.nguon);
  const text = date
    ? `Giá tham khảo tại ngày ${date}${src ? `, nguồn ${src}` : ""}.`
    : `Giá tham khảo${src ? `, nguồn ${src}` : ""} (chưa ghi nhận ngày thu thập).`;
  return h("p", { class: "note", text });
}

/* ------------------------------------------------------------ phần còn lại cần DOM */
function init() {
  const $ = (id) => document.getElementById(id);
  const stage = $("stage"), log = $("log"), empty = $("empty"), form = $("composer");
  const input = $("input"), sendBtn = $("send"), newBtn = $("new-chat"), counter = $("counter");
  const banner = $("banner");
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = matchMedia("(pointer: fine)").matches;

  let sessionId = null, busy = false;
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
      throw new ApiError(0, "Không kết nối được tới máy chủ. Kiểm tra server đã chạy chưa (lệnh: uvicorn app.main:app --reload).");
    } finally { clearTimeout(timer); }
  }

  /* ---- vẽ tin nhắn ---- */
  const scrollToBottom = () => stage.scrollTo({ top: stage.scrollHeight, behavior: reduceMotion ? "auto" : "smooth" });
  const showEmpty = (on) => { empty.hidden = !on; newBtn.disabled = on; };

  function addUser(text) {
    log.append(h("div", { class: "msg user" }, h("div", { class: "bubble user" }, h("p", { text }))));
    scrollToBottom();
  }
  function addBot(data) {
    log.querySelectorAll("details.results[open]").forEach((d) => { d.open = false; }); // thu gọn kết quả cũ
    const rows = Array.isArray(data.results) ? data.results : [];
    const row = h("div", { class: "msg bot" }, h("div", { class: "bubble bot" }, richText(data.reply)));
    if (rows.length) {
      row.append(data.intent === "stats" ? buildStats(rows) : buildCards(rows, data));
      if (data.intent !== "stats") row.append(buildNote(data));
    }
    log.append(row);
    row.scrollIntoView({ block: "start", behavior: reduceMotion ? "auto" : "smooth" });
  }
  function addTyping() {
    const row = h("div", { class: "msg bot" },
      h("div", { class: "bubble bot", role: "status" },
        "Đang tìm trong dữ liệu", h("span", { class: "dots", "aria-hidden": "true" }, h("i"), h("i"), h("i"))));
    log.append(row); scrollToBottom();
    return row;
  }
  function addError(message, retry) {
    const bubble = h("div", { class: "bubble error", role: "alert" }, h("p", { text: message }));
    if (retry) bubble.append(h("button", { type: "button", class: "retry", text: "Gửi lại", onclick: retry }));
    const row = h("div", { class: "msg bot" }, bubble);
    log.append(row); scrollToBottom();
    return row;
  }

  /* ---- gửi và nhận ---- */
  function setBusy(on) {
    busy = on; sendBtn.disabled = on; newBtn.disabled = on || !log.children.length;
    log.setAttribute("aria-busy", String(on));
  }
  async function requestReply(text) {
    const typing = addTyping();
    try {
      const data = await api("/chat", { method: "POST", body: JSON.stringify({ message: text, session_id: sessionId }) });
      typing.remove();
      if (data.session_id) saveSession(data.session_id);
      addBot(data);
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
    setBusy(true); showEmpty(false); addUser(text);
    input.value = ""; autosize(); updateCounter();
    await requestReply(text);
    setBusy(false);
    if (finePointer) input.focus();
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
    clearSession(); log.replaceChildren(); showEmpty(true); input.focus();
  });
  $("samples").append(...SAMPLE_QUESTIONS.map((q) =>
    h("li", {}, h("button", { type: "button", class: "sample", text: q, onclick: () => send(q) }))));

  /* ---- khởi động: kiểm tra server, khôi phục lịch sử ---- */
  async function loadHealth() {
    try {
      const info = await api("/health");
      if (info.so_laptop) $("empty-lead").textContent =
        `Cho mình biết ngân sách và nhu cầu, mình sẽ tìm trong dữ liệu của ${info.so_laptop.toLocaleString("vi-VN")} cấu hình laptop.`;
      if (info.llm_mode === "mock") {
        banner.textContent = "Đang ở chế độ thử nghiệm: câu trả lời chưa do AI thật tạo ra.";
        banner.hidden = false;
      }
    } catch (e) {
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
        if (m.role === "user") log.append(h("div", { class: "msg user" }, h("div", { class: "bubble user" }, h("p", { text: m.content }))));
        else log.append(h("div", { class: "msg bot" }, h("div", { class: "bubble bot" }, richText(m.content))));
      }
      newBtn.disabled = false;
      stage.scrollTop = stage.scrollHeight;
    } catch { /* lỗi khôi phục không quan trọng: hiện màn hình trống */ }
  }
  (async () => { await loadHealth(); await restoreHistory(); })();
}

if (typeof document !== "undefined") init();
if (typeof module !== "undefined") {
  module.exports = { formatDate, formatKg, hostOf, splitInline, parseBlocks, groupByRequest, errorText };
}
