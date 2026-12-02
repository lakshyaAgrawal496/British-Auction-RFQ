import { api } from "../api.js";
import { TRIGGERS, esc, toast } from "../utils.js";

const pad = (n) => String(n).padStart(2, "0");
const local = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
const plus = (min) => local(new Date(Date.now() + min * 60000));

export function mountCreate(root) {
  const pickup = new Date(Date.now() + 14 * 864e5).toISOString().slice(0, 10);
  root.innerHTML = `
    <div class="page-head"><div><h1>Create RFQ</h1><p>Configure the British auction rules. The forced close time is a hard cap that extensions can never pass.</p></div></div>
    <form id="f" class="layout">
      <div class="stack">
        <div class="card">
          <h3>Shipment</h3>
          <div class="field"><label>RFQ name</label><input id="name" required minlength="3" placeholder="e.g. Ocean FCL 40' HC: Nhava Sheva to Rotterdam"></div>
          <div class="grid2">
            <div class="field"><label>Origin</label><input id="origin" required value="Nhava Sheva (INNSA)"></div>
            <div class="field"><label>Destination</label><input id="dest" required value="Rotterdam (NLRTM)"></div>
          </div>
          <div class="field" style="max-width:240px"><label>Pickup date</label><input id="pickup" type="date" required value="${pickup}"></div>
        </div>
        <div class="card">
          <h3>Auction schedule</h3>
          <div class="presets">
            <button type="button" class="btn btn-sm" data-preset="5,12,2,1">Quick demo (closes in 5 min)</button>
            <button type="button" class="btn btn-sm" data-preset="15,30,5,3">15 min auction</button>
            <button type="button" class="btn btn-sm" data-preset="60,90,10,5">1 hour auction</button>
          </div>
          <div class="grid3">
            <div class="field"><label>Bid start</label><input id="start" type="datetime-local" required value="${plus(0)}"></div>
            <div class="field"><label>Bid close</label><input id="close" type="datetime-local" required value="${plus(15)}"></div>
            <div class="field"><label>Forced close (hard cap)</label><input id="forced" type="datetime-local" required value="${plus(30)}"></div>
          </div>
        </div>
      </div>
      <div class="stack sticky">
        <div class="card">
          <h3>Extension rules</h3>
          <div class="grid2">
            <div class="field"><label>Trigger window X (min)</label><input id="x" type="number" min="1" max="1440" required value="5"></div>
            <div class="field"><label>Extension Y (min)</label><input id="y" type="number" min="1" max="1440" required value="3"></div>
          </div>
          <label>Trigger rule</label>
          ${Object.entries(TRIGGERS).map(([k, t], i) => `
            <label class="radio-card"><input type="radio" name="trig" value="${k}" ${i === 0 ? "checked" : ""}>
              <div><strong>${t.label}</strong><span>${t.long}</span></div></label>`).join("")}
          <div id="err" class="form-error hidden"></div>
          <button class="btn btn-primary" style="width:100%;justify-content:center" type="submit">Publish RFQ</button>
        </div>
      </div>
    </form>`;

  const $ = (s) => root.querySelector(s);
  root.querySelectorAll("[data-preset]").forEach((b) =>
    b.addEventListener("click", () => {
      const [close, forced, x, y] = b.dataset.preset.split(",").map(Number);
      $("#start").value = plus(0); $("#close").value = plus(close); $("#forced").value = plus(forced);
      $("#x").value = x; $("#y").value = y;
    }));

  $("#f").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("#err");
    err.classList.add("hidden");
    const t = (id) => new Date($(id).value);
    const [start, close, forced] = [t("#start"), t("#close"), t("#forced")];
    const fail = (m) => { err.textContent = m; err.classList.remove("hidden"); };
    if (!(start < close)) return fail("Bid close must be after bid start.");
    if (!(forced > close)) return fail("Forced close must be after bid close.");
    if (close <= new Date()) return fail("Bid close must be in the future.");
    try {
      const rfq = await api.createRfq({
        rfq_name: $("#name").value.trim(), origin: $("#origin").value.trim(), destination: $("#dest").value.trim(),
        pickup_date: $("#pickup").value,
        bid_start_time: start.toISOString(), bid_close_time: close.toISOString(), forced_bid_close_time: forced.toISOString(),
        config: {
          trigger_window_minutes: +$("#x").value, extension_duration_minutes: +$("#y").value,
          trigger_type: root.querySelector("input[name=trig]:checked").value,
        },
      });
      toast("RFQ published", rfq.id, "success");
      location.hash = `#/rfq/${rfq.id}`;
    } catch (ex) { fail(ex.message); }
  });
  return () => {};
}
