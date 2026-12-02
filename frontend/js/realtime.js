// WebSocket client with auto-reconnect. onStatus(true|false) reports connectivity.

export function connect(path, onMessage, onStatus = () => {}) {
  let ws, timer, ping, closed = false, attempt = 0;

  const open = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}${path}`);
    ws.onopen = () => {
      attempt = 0;
      onStatus(true);
      ping = setInterval(() => ws.readyState === 1 && ws.send("ping"), 25000);
    };
    ws.onmessage = (e) => {
      if (e.data === "pong") return;
      try { onMessage(JSON.parse(e.data)); } catch (err) { console.error(err); }
    };
    ws.onclose = () => {
      clearInterval(ping);
      onStatus(false);
      if (!closed) timer = setTimeout(open, Math.min(1000 * 2 ** attempt++, 10000));
    };
  };
  open();
  return { close() { closed = true; clearTimeout(timer); clearInterval(ping); ws && ws.close(); } };
}
