// Round 59, the teacher's live view (teacher.js is untouched): "📷 2 of 3" on each live card.
// The pictures themselves are on the answer paper (sheet_photos.js).
function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== false && v != null) e.setAttribute(k, v);
  for (const c of kids) if (c != null) e.append(c);
  return e;
}

function start() {
  // ---- photo counts on the live cards
  let counts = {};
  function mark() {
    for (const card of document.querySelectorAll("#live .live-card")) {
      const a = card.querySelector('a[href^="/sheet/"]');
      if (!a) continue;
      const sid = a.getAttribute("href").split("/")[2].split("?")[0];
      const c = counts[sid];
      const old = card.querySelector(".photo-count");
      if (!c) { if (old) old.remove(); continue; }
      const text = `📷 ${c.ok} of 3` + (c.failed ? " (camera not available once)" : "");
      if (old) { if (old.textContent !== text) old.textContent = text; continue; }
      const p = el("p", { class: "lmeta photo-count" }, text);
      const acts = card.querySelector(".lacts");
      card.insertBefore(p, acts);
    }
  }
  async function pollCounts() {
    try {
      const r = await fetch(API.counts, { cache: "no-store" });
      if (r.ok) { counts = await r.json(); mark(); }
    } catch (_) { /* later */ }
  }
  const liveBox = document.getElementById("live");
  if (liveBox) new MutationObserver(mark).observe(liveBox, { childList: true });
  pollCounts();
  setInterval(pollCounts, 6000);
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
