// Diagnostic log: what the page did, step by step, sent to the server so problems in a real
// session (no sound, no input, a stuck state) can be analysed afterwards.
// Privacy: answer text is NOT logged, only lengths and classifications, unless ?debug=1.

const DEBUG = new URL(location.href).searchParams.get("debug") === "1";
const queue = [];
let sid = null;
let timer = null;
const t0 = performance.now();

export function setSession(id) {
  sid = id;
}

// Log one event. Text fields are reduced to their length unless debugging.
export function diag(event, data = {}) {
  const d = {};
  for (const [k, v] of Object.entries(data)) {
    d[k] = typeof v === "string" && k.startsWith("text") && !DEBUG ? `[${v.length} chars]` : v;
  }
  const entry = { t: Math.round(performance.now() - t0), e: event, d };
  queue.push(entry);
  if (queue.length > 500) queue.shift();
  console.debug("[ezhuthu]", event, d);
  clearTimeout(timer);
  timer = setTimeout(flush, 1500);
}

export function flush() {
  if (!queue.length) return;
  const events = queue.splice(0, 200);
  const body = JSON.stringify({ session_id: sid || "none", page: location.pathname, events });
  try {
    if (navigator.sendBeacon) {
      navigator.sendBeacon("/api/log", new Blob([body], { type: "application/json" }));
    } else {
      fetch("/api/log", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true });
    }
  } catch (_) { /* logging must never break the exam */ }
}

window.addEventListener("pagehide", flush);
window.addEventListener("error", (e) => diag("js_error", { message: String(e.message), at: `${e.filename}:${e.lineno}` }));
window.addEventListener("unhandledrejection", (e) => diag("promise_error", { message: String(e.reason && e.reason.message || e.reason) }));
document.addEventListener("visibilitychange", () => diag("visibility", { state: document.visibilityState }));
