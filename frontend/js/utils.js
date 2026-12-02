// Small shared helpers: formatting, escaping, server-synchronised clock.

export const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
export const money = (n) => (n == null ? "–" : usd.format(n));

export const fmtTime = (iso) =>
  iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }) : "–";
export const fmtDateTime = (iso) =>
  iso ? new Date(iso).toLocaleString([], { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }) : "–";
export const fmtDate = (d) => (d ? new Date(d + "T00:00:00").toLocaleDateString([], { day: "2-digit", month: "short", year: "numeric" }) : "–");

export function countdown(ms) {
  if (ms <= 0) return "00:00:00";
  const s = Math.floor(ms / 1000);
  const h = String(Math.floor(s / 3600)).padStart(2, "0");
  const m = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
  return `${h}:${m}:${String(s % 60).padStart(2, "0")}`;
}

export const TRIGGERS = {
  L1_RANK_CHANGE: { label: "L1 rank change", long: "Extends only when a different supplier takes the lowest price (L1)." },
  ANY_RANK_CHANGE: { label: "Any rank change", long: "Extends when any already-ranked supplier changes position." },
  ANY_BID: { label: "Any bid", long: "Extends on every bid placed inside the trigger window." },
};

export const STATUS_LABEL = { ACTIVE: "ACTIVE", CLOSED: "CLOSED", FORCE_CLOSED: "FORCE CLOSED" };
export const statusBadge = (s) =>
  `<span class="badge ${s.toLowerCase()}"><span class="dot"></span>${STATUS_LABEL[s] || s}</span>`;

// Server clock sync: browsers' clocks drift, and the server is the source of truth for deadlines.
let offsetMs = 0;
export const syncClock = (serverIso) => {
  if (serverIso) offsetMs = new Date(serverIso).getTime() - Date.now();
};
export const nowMs = () => Date.now() + offsetMs;

const recent = new Map();
export function toast(title, message, type = "info", ms = 5000) {
  // The submitting client hears about its own bid twice (REST reply + WebSocket); show it once.
  const key = title + message, t = Date.now();
  if (recent.get(key) > t - 3000) return;
  recent.set(key, t);
  const box = document.getElementById("toasts");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.innerHTML = `<b>${esc(title)}</b><span class="muted">${esc(message)}</span>`;
  box.appendChild(el);
  setTimeout(() => el.remove(), ms);
}
