import { api } from "../api.js";
import { connect } from "../realtime.js";
import { TRIGGERS, countdown, esc, fmtDateTime, fmtDate, money, nowMs, statusBadge, syncClock } from "../utils.js";

export function mountList(root) {
  let rfqs = [];
  let filter = "ALL";
  let query = "";

  root.innerHTML = `
    <div class="page-head">
      <div><h1>Freight auctions</h1><p>Reverse auctions with anti-sniping extensions. Live updates over WebSocket.</p></div>
      <span id="live" class="live-pill off"><span class="dot"></span><span>connecting…</span></span>
    </div>
    <div class="stats" id="stats"></div>
    <div class="toolbar">
      <div class="tabs" id="tabs">
        ${[["ALL", "All"], ["ACTIVE", "Active"], ["CLOSED", "Closed"], ["FORCE_CLOSED", "Force closed"]]
          .map(([k, l]) => `<button class="tab ${k === "ALL" ? "active" : ""}" data-f="${k}">${l}</button>`).join("")}
      </div>
      <input id="search" placeholder="Search by name, ID or route…">
    </div>
    <div class="card table-wrap"><table>
      <thead><tr>
        <th>RFQ</th><th>Status</th><th class="num">Current L1</th><th>Bid close</th><th>Forced close</th><th>Rule</th><th class="center">Bids</th>
      </tr></thead>
      <tbody id="rows"></tbody>
    </table></div>`;

  const $ = (s) => root.querySelector(s);

  function render() {
    const active = rfqs.filter((r) => r.status === "ACTIVE").length;
    const bids = rfqs.reduce((n, r) => n + r.quote_count, 0);
    const extended = rfqs.filter((r) => r.status === "ACTIVE" && r.bid_close_time !== r.forced_bid_close_time).length;
    $("#stats").innerHTML = [
      ["Active auctions", active, "var(--good)"], ["Total RFQs", rfqs.length, "var(--text)"],
      ["Quotes received", bids, "#aab3ff"], ["Can still extend", extended, "var(--warn)"],
    ].map(([k, v, c]) => `<div class="card stat"><div class="k">${k}</div><div class="v mono" style="color:${c}">${v}</div></div>`).join("");

    const q = query.toLowerCase();
    const shown = rfqs.filter((r) =>
      (filter === "ALL" || r.status === filter) &&
      [r.rfq_name, r.id, r.origin, r.destination].some((x) => (x || "").toLowerCase().includes(q)));

    $("#rows").innerHTML = shown.length ? shown.map((r) => `
      <tr class="row-link" data-id="${esc(r.id)}">
        <td><div class="cell-title">${esc(r.rfq_name)}</div>
            <div class="cell-sub"><span class="mono">${esc(r.id)}</span> · ${esc(r.origin)} → ${esc(r.destination)} · pickup ${fmtDate(r.pickup_date)}</div></td>
        <td>${statusBadge(r.status)}</td>
        <td class="num">${r.current_l1_price != null
          ? `<div class="mono" style="color:var(--good);font-weight:800">${money(r.current_l1_price)}</div><div class="cell-sub">${esc(r.current_l1_carrier)}</div>`
          : '<span class="muted">No bids yet</span>'}</td>
        <td><div class="mono">${fmtDateTime(r.bid_close_time)}</div>
            <div class="cell-sub mono" data-cd="${r.bid_close_time}" data-active="${r.status === "ACTIVE"}"></div></td>
        <td><div class="mono" style="color:#ffc2cb">${fmtDateTime(r.forced_bid_close_time)}</div><div class="cell-sub">hard cap</div></td>
        <td><span class="tag">X ${r.config.trigger_window_minutes}m</span><span class="tag">+Y ${r.config.extension_duration_minutes}m</span>
            <div class="cell-sub">${TRIGGERS[r.config.trigger_type].label}</div></td>
        <td class="center mono">${r.quote_count}<div class="cell-sub">${r.supplier_count} suppliers</div></td>
      </tr>`).join("") : `<tr><td colspan="7" class="empty">No auctions match your filter.</td></tr>`;
    tick();
  }

  function tick() {
    root.querySelectorAll("[data-cd]").forEach((el) => {
      if (el.dataset.active !== "true") { el.textContent = "ended"; return; }
      const ms = new Date(el.dataset.cd).getTime() - nowMs();
      el.textContent = ms > 0 ? `closes in ${countdown(ms)}` : "closing…";
    });
  }

  async function load() {
    rfqs = await api.listRfqs();
    if (rfqs.length) syncClock(rfqs[0].server_time);
    render();
  }

  $("#tabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-f]");
    if (!b) return;
    filter = b.dataset.f;
    root.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t === b));
    render();
  });
  $("#search").addEventListener("input", (e) => { query = e.target.value; render(); });
  $("#rows").addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (tr) location.hash = `#/rfq/${tr.dataset.id}`;
  });

  load().catch((e) => ($("#rows").innerHTML = `<tr><td colspan="7" class="empty">Could not load auctions: ${esc(e.message)}</td></tr>`));

  const ws = connect("/ws/rfqs", (msg) => {
    const snap = msg.snapshot;
    syncClock(snap.server_time);
    const i = rfqs.findIndex((r) => r.id === snap.id);
    if (i >= 0) rfqs[i] = snap; else rfqs.unshift(snap);
    render();
    const row = root.querySelector(`tr[data-id="${snap.id}"]`);
    row && row.classList.add("flash");
  }, (on) => {
    const el = $("#live");
    if (!el) return;
    el.className = `live-pill ${on ? "on" : "off"}`;
    el.lastElementChild.textContent = on ? "live" : "reconnecting…";
    if (on) load().catch(() => {}); // catch up on anything missed while offline
  });

  const timer = setInterval(tick, 500);
  return () => { clearInterval(timer); ws.close(); };
}
