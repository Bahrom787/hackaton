const BASE = import.meta.env.VITE_API_URL || "";

// Токен нужен, только когда интерфейс открыт с другого компьютера (сервер запущен с HOST=0.0.0.0 и API_TOKEN)
const TOKEN_KEY = "clickguard.apiToken";
const getToken = () => { try { return sessionStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; } };
const setToken = (t) => { try { sessionStorage.setItem(TOKEN_KEY, t); } catch { /* хранилище недоступно */ } };

async function req(path, opts = {}, retried = false) {
  const headers = opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {};
  const token = getToken();
  if (token) headers["X-API-Token"] = token;
  const r = await fetch(BASE + path, { ...opts, headers });
  if (r.status === 401 && !retried) {
    const t = window.prompt("Введите токен доступа (API_TOKEN), заданный на сервере");
    if (t) { setToken(t.trim()); return req(path, opts, true); }
  }
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = j.detail || JSON.stringify(j); } catch { /* ignore */ }
    const e = new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    e.status = r.status;
    throw e;
  }
  return r.json();
}

export const qs = (o) =>
  Object.entries(o).filter(([, v]) => v !== "" && v !== null && v !== undefined).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");

export const api = {
  base: BASE,
  get: (p) => req(p),
  post: (p, body) => req(p, { method: "POST", body: body instanceof FormData ? body : JSON.stringify(body || {}) }),
  health: () => req("/api/health"),
  dashboard: () => req("/api/dashboard"),
  transactions: (q) => req("/api/transactions?" + qs(q)),
  transaction: (id) => req(`/api/transactions/${id}`),
  review: (id, decision) => req(`/api/transactions/${id}/review`, { method: "POST", body: JSON.stringify({ decision }) }),
  clients: (q) => req("/api/clients?" + qs(q)),
  client: (id) => req(`/api/clients/${id}`),
  merchants: (q) => req("/api/merchants?" + qs(q)),
  merchant: (id) => req(`/api/merchants/${id}`),
  merchantsGeo: () => req("/api/merchants/geo"),
  alerts: (q) => req("/api/alerts?" + qs(q)),
  resolve: (id, body) => req(`/api/alerts/${id}/resolve`, { method: "POST", body: JSON.stringify(body) }),
  simulate: (body) => req("/api/click/simulate", { method: "POST", body: JSON.stringify(body) }),
  verify: (id, code) => req(`/api/click/${id}/verify`, { method: "POST", body: JSON.stringify({ code }) }),
  complaints: () => req("/api/complaints"),
  complaintAI: (id) => req(`/api/complaints/${id}/analyze`, { method: "POST" }),
  explain: (transaction_id) => req("/api/ai/explain", { method: "POST", body: JSON.stringify({ transaction_id }) }),
  chat: (question) => req("/api/ai/chat", { method: "POST", body: JSON.stringify({ question }) }),
  network: (q) => req("/api/network?" + qs(q)),
  rings: () => req("/api/network/rings"),
  settings: () => req("/api/settings"),
  saveSettings: (b) => req("/api/settings", { method: "POST", body: JSON.stringify(b) }),
  preview: () => req("/api/threshold/preview"),
  analyze: (stage) => req("/api/analyze", { method: "POST", body: JSON.stringify({ stage }) }),
  status: () => req("/api/analysis/status"),
  stage: (stage) => req("/api/stage", { method: "POST", body: JSON.stringify({ stage }) }),
  logs: () => req("/api/logs"),
  exportUrl: (stage) => `${BASE}/api/export${stage ? "?stage=" + stage : ""}`,
  filteredExportUrl: (q) => `${BASE}/api/transactions/export?` + qs(q),
};
