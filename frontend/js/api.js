// REST client. Throws Error(message) with a human-readable message on failure.

async function request(method, path, body) {
  const res = await fetch(`/api/v1${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    let msg = data.detail;
    if (Array.isArray(msg)) msg = msg.map((e) => `${(e.loc || []).slice(1).join(".")}: ${e.msg.replace(/^Value error, /, "")}`).join("; ");
    throw new Error(msg || `Request failed (${res.status})`);
  }
  return data;
}

export const api = {
  listRfqs: (status) => request("GET", `/rfqs${status ? `?status=${status}` : ""}`),
  getRfq: (id) => request("GET", `/rfqs/${encodeURIComponent(id)}`),
  createRfq: (payload) => request("POST", "/rfqs", payload),
  submitQuote: (id, payload) => request("POST", `/rfqs/${encodeURIComponent(id)}/quotes`, payload),
};
