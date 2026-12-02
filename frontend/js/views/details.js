import { api } from "../api.js";
import { connect } from "../realtime.js";
import { TRIGGERS, countdown, esc, fmtDate, fmtDateTime, fmtTime, money, nowMs, statusBadge, syncClock, toast } from "../utils.js";

export function mountDetails(root, id) {
  let rfq = null;
  let prevOrder = "";

  root.innerHTML = `
    <div class="crumbs"><a href="#/" class="btn btn-sm">← Auctions</a><span class="mono" id="rid"></span><span id="status"></span>
      <span id="live" class="live-pill off" style="margin-left:auto"><span class="dot"></span><span>connecting…</span></span></div>
    <div class="page-head"><div><h1 id="title">Loading…</h1><p id="route"></p></div></div>
    <div class="layout">
      <div class="stack">
        <div class="card">
          <div class="timers">
            <div class="timer dynamic" id="tDyn">
              <div class="label"><span>Bid close time (dynamic)</span><span id="extBadge"></span></div>
              <div class="big" id="cdDyn">--:--:--</div>
              <div class="cell-sub">Closes at <b class="mono" id="atDyn"></b> <span id="orig" class="muted"></span></div>
            </div>
            <div class="timer forced" id="tForced">
              <div class="label"><span>Forced close (hard cap)</span><span class="badge force_closed">NEVER EXCEEDED</span></div>
              <div class="big" id="cdForced">--:--:--</div>
              <div class="cell-sub">Hard stop at <b class="mono" id="atForced"></b></div>
            </div>
          </div>
          <div class="label muted" style="font-size:11px;letter-spacing:.08em;text-transform:uppercase;font-weight:700" id="zoneText"></div>
          <div class="timeline" id="timeline"><div class="seg-regular" id="sReg"></div><div class="seg-zone" id="sZone"></div><div class="seg-room" id="sRoom"></div><div class="marker" id="marker"></div></div>
          <div class="legend"><span><i style="background:#2a3566"></i>Normal bidding</span><span><i style="background:#f6b73c"></i>Trigger window (X)</span><span><i style="background:rgba(255,107,129,.5)"></i>Extension headroom to hard cap</span></div>
        </div>

        <div class="card">
          <h3>Live ranking</h3>
          <div class="table-wrap" style="padding:0"><table>
            <thead><tr><th>Rank</th><th>Supplier</th><th class="num">Freight</th><th class="num">Origin</th><th class="num">Dest.</th><th class="num">Total</th><th class="center">Transit</th><th>Valid until</th></tr></thead>
            <tbody id="board"></tbody>
          </table></div>
        </div>

        <div class="card"><h3>Audit trail <span class="muted" id="logCount"></span></h3><div class="log" id="log"></div></div>
      </div>

      <div class="stack sticky">
        <div class="card">
          <h3>Auction rules</h3>
          <div class="kv" id="rules"></div>
        </div>
        <div class="card">
          <h3>Submit a quote</h3>
          <form id="qf">
            <div class="field"><label>Supplier / carrier</label><input id="carrier" list="carriers" required minlength="2" placeholder="e.g. Maersk Line" autocomplete="off">
              <datalist id="carriers"></datalist></div>
            <div class="grid3">
              <div class="field"><label>Freight ($)</label><input id="freight" type="number" min="0" step="0.01" required></div>
              <div class="field"><label>Origin ($)</label><input id="origin" type="number" min="0" step="0.01" required value="0"></div>
              <div class="field"><label>Dest. ($)</label><input id="dest" type="number" min="0" step="0.01" required value="0"></div>
            </div>
            <div class="total-box"><div><div class="muted" style="font-size:11px;font-weight:700;letter-spacing:.08em">TOTAL PRICE</div><div class="muted" style="font-size:11px">freight + origin + destination</div></div><div class="amt" id="total">$0.00</div></div>
            <div class="grid2">
              <div class="field"><label>Transit time (days)</label><input id="transit" type="number" min="1" max="365" required value="25"></div>
              <div class="field"><label>Quote valid until</label><input id="valid" type="date" required></div>
            </div>
            <div class="hint" id="qhint"></div>
            <div id="qerr" class="form-error hidden"></div>
            <button class="btn btn-good" id="qbtn" style="width:100%;justify-content:center" type="submit">Submit quote</button>
          </form>
        </div>
      </div>
    </div>`;

  const $ = (s) => root.querySelector(s);
  const valid = new Date(Date.now() + 30 * 864e5);
  $("#valid").value = valid.toISOString().slice(0, 10);

  // ---------------------------------------------------------------- renderers
  function renderStatic() {
    document.title = `${rfq.rfq_name} · British Auction`;
    $("#rid").textContent = rfq.id;
    $("#status").innerHTML = statusBadge(rfq.status);
    $("#title").textContent = rfq.rfq_name;
    $("#route").innerHTML = `${esc(rfq.origin)} → ${esc(rfq.destination)} · pickup ${fmtDate(rfq.pickup_date)}`;
    $("#atDyn").textContent = fmtDateTime(rfq.bid_close_time);
    $("#atForced").textContent = fmtDateTime(rfq.forced_bid_close_time);
    const ext = rfq.bid_close_time !== rfq.original_bid_close_time;
    $("#extBadge").innerHTML = ext ? '<span class="badge warn">EXTENDED</span>' : "";
    $("#orig").textContent = ext ? `(originally ${fmtTime(rfq.original_bid_close_time)})` : "";

    const c = rfq.config;
    $("#rules").innerHTML = `
      <div><span class="k">Trigger window X</span><span class="v mono">${c.trigger_window_minutes} min</span></div>
      <div><span class="k">Extension Y</span><span class="v mono" style="color:var(--good)">+${c.extension_duration_minutes} min</span></div>
      <div><span class="k">Rule</span><span class="v">${TRIGGERS[c.trigger_type].label}</span></div>
      <div><span class="k">Bidding opened</span><span class="v mono">${fmtDateTime(rfq.bid_start_time)}</span></div>
      <div><span class="k">Current L1</span><span class="v mono" style="color:var(--good)">${rfq.current_l1_price != null ? money(rfq.current_l1_price) : "–"}</span></div>
      <p class="hint" style="margin:2px 2px 0">${TRIGGERS[c.trigger_type].long}</p>`;

    // supplier-name suggestions
    $("#carriers").innerHTML = rfq.ranked_quotes.map((q) => `<option value="${esc(q.carrier_name)}">`).join("");

    const open = rfq.status === "ACTIVE";
    $("#qbtn").disabled = !open;
    $("#qbtn").textContent = open ? "Submit quote" : `Bidding ${rfq.status === "FORCE_CLOSED" ? "force closed" : "closed"}`;
    const l1 = rfq.current_l1_price;
    $("#qhint").innerHTML = open
      ? (l1 != null ? `To become <b>L1</b> your total must be below <b class="mono">${money(l1)}</b>. A supplier's new bid must also beat its own previous bid.`
                    : "No bids yet. The first bid becomes L1.")
      : "This auction no longer accepts quotes.";
  }

  function renderBoard() {
    const rows = rfq.ranked_quotes;
    $("#board").innerHTML = rows.length ? rows.map((q) => `
      <tr class="${q.rank === 1 ? "l1" : ""}" data-sup="${esc(q.carrier_name)}">
        <td><span class="rank ${q.rank === 1 ? "l1" : ""}">${q.rank_label}</span></td>
        <td><div class="cell-title">${esc(q.carrier_name)}</div><div class="cell-sub mono">${esc(q.id)} · ${fmtTime(q.submitted_at)}</div></td>
        <td class="num mono breakdown">${money(q.freight_charges)}</td>
        <td class="num mono breakdown">${money(q.origin_charges)}</td>
        <td class="num mono breakdown">${money(q.destination_charges)}</td>
        <td class="num mono" style="font-weight:800;color:${q.rank === 1 ? "var(--good)" : "var(--text)"}">${money(q.total_price)}</td>
        <td class="center mono">${q.transit_time_days}d</td>
        <td class="mono muted">${fmtDate(q.validity_date)}</td>
      </tr>`).join("") : `<tr><td colspan="8" class="empty">No quotes yet. Be the first to bid.</td></tr>`;
    const order = rows.map((q) => q.carrier_name + q.total_price).join("|");
    if (prevOrder && order !== prevOrder) $("#board").classList.add("flash");
    setTimeout(() => $("#board") && $("#board").classList.remove("flash"), 1500);
    prevOrder = order;
  }

  function renderLog() {
    $("#logCount").textContent = `· ${rfq.activity_logs.length} events`;
    $("#log").innerHTML = rfq.activity_logs.map((l) => `
      <div class="log-item"><span class="t">${fmtTime(l.created_at)}</span>
        <span class="ev ${l.event_type}">${l.event_type.replace(/_/g, " ")}</span>
        <div>${esc(l.description)}${l.event_type === "AUCTION_EXTENDED" && l.previous_close_time
          ? `<span class="arrow">close ${fmtTime(l.previous_close_time)} → ${fmtTime(l.new_close_time)}</span>` : ""}</div></div>`).join("");
  }

  function renderAll() { renderStatic(); renderBoard(); renderLog(); tick(); }

  // ------------------------------------------------------------- live clock
  function tick() {
    if (!rfq) return;
    const now = nowMs();
    const close = new Date(rfq.bid_close_time).getTime();
    const forced = new Date(rfq.forced_bid_close_time).getTime();
    const start = new Date(rfq.bid_start_time).getTime();
    const x = rfq.config.trigger_window_minutes * 60000;
    const open = rfq.status === "ACTIVE";

    $("#cdDyn").textContent = open ? countdown(close - now) : "00:00:00";
    $("#cdForced").textContent = open ? countdown(forced - now) : "00:00:00";
    $("#tDyn").classList.toggle("ended", !open);
    $("#tForced").classList.toggle("ended", !open);
    const inZone = open && now >= close - x && now < close;
    $("#tDyn").classList.toggle("in-zone", inZone);
    $("#zoneText").innerHTML = !open ? "Auction ended"
      : inZone ? `<span style="color:var(--warn)">⚡ Inside the trigger window: a qualifying bid adds ${rfq.config.extension_duration_minutes} min</span>`
      : `Trigger window opens in ${countdown(close - x - now)}`;

    const span = Math.max(1, forced - start);
    const pct = (a, b) => `${Math.max(0, ((b - a) / span) * 100)}%`;
    $("#sReg").style.width = pct(start, close - x);
    $("#sZone").style.width = pct(close - x, close);
    $("#sRoom").style.width = pct(close, forced);
    $("#marker").style.left = `${Math.min(100, Math.max(0, ((now - start) / span) * 100))}%`;
    $("#marker").style.display = open ? "" : "none";
  }

  // ------------------------------------------------------------------- form
  const total = () => (+$("#freight").value || 0) + (+$("#origin").value || 0) + (+$("#dest").value || 0);
  ["freight", "origin", "dest"].forEach((k) => $("#" + k).addEventListener("input", () => ($("#total").textContent = money(total()))));

  $("#qf").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("#qerr");
    err.classList.add("hidden");
    $("#qbtn").disabled = true;
    try {
      const res = await api.submitQuote(id, {
        carrier_name: $("#carrier").value.trim(), freight_charges: +$("#freight").value, origin_charges: +$("#origin").value,
        destination_charges: +$("#dest").value, transit_time_days: +$("#transit").value, validity_date: $("#valid").value,
      });
      adopt(res.rfq);
      toast(res.extended ? "New bid: auction extended" : "New bid", res.message, res.extended ? "warn" : "info", 4500);
    } catch (ex) {
      err.textContent = ex.message; err.classList.remove("hidden");
      load(); // state may have changed (e.g. auction just closed)
    } finally { $("#qbtn").disabled = rfq?.status !== "ACTIVE"; }
  });

  // -------------------------------------------------------------- data flow
  function adopt(snapshot) {
    // Ignore stale snapshots (an older event arriving after a newer REST response).
    if (rfq && new Date(snapshot.server_time) < new Date(rfq.server_time)) return;
    rfq = snapshot;
    syncClock(snapshot.server_time);
    renderAll();
  }
  async function load() { adopt(await api.getRfq(id)); }

  load().catch((e) => { $("#title").textContent = "Auction not found"; $("#route").textContent = e.message; });

  const ws = connect(`/ws/rfqs/${encodeURIComponent(id)}`, (msg) => {
    adopt(msg.snapshot);
    // One toast per bid (its message already says if the auction was extended); one for closing.
    if (msg.type === "BID_SUBMITTED") {
      const extended = /extended/i.test(msg.message);
      toast(extended ? "New bid: auction extended" : "New bid", msg.message, extended ? "warn" : "info", 4500);
    } else if (msg.type === "AUCTION_CLOSED") toast("Auction ended", msg.message, "error", 8000);
  }, (on) => {
    const el = $("#live");
    if (!el) return;
    el.className = `live-pill ${on ? "on" : "off"}`;
    el.lastElementChild.textContent = on ? "live" : "reconnecting…";
    if (on && rfq) load().catch(() => {});
  });

  const timer = setInterval(tick, 250);
  return () => { clearInterval(timer); ws.close(); document.title = "British Auction RFQ"; };
}
