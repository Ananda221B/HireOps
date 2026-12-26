// Service worker — handles local API requests to http://127.0.0.1:8000 cleanly outside LinkedIn's page CSP.
const API_BASE = "http://127.0.0.1:8000";

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === "HEALTH_CHECK") {
    fetch(`${API_BASE}/api/health`)
      .then((r) => r.json())
      .then((data) => sendResponse({ ok: true, data }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  if (msg.type === "SEND_JOBS") {
    fetch(`${API_BASE}/api/intake/linkedin-capture`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ jobs: msg.jobs }),
    })
      .then(async (r) => {
        const body = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(body.detail || `HTTP ${r.status}`);
        sendResponse({ ok: true, data: body });
      })
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
});
