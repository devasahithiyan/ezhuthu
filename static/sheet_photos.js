// "Photos during the exam" on the answer paper (/sheet/<id>), for the teacher's screen only: it is
// left out of the print and of the downloaded answer sheet (that one is built elsewhere).
const sid = location.pathname.split("/")[2];
const qs = location.search;

const css = `
#photos-sec { margin: 24px 0; padding: 12px 0; border-top: 1px solid #b7c0d0; }
#photos-sec h2 { font-size: 1.15rem; margin: 0 0 8px; }
#photos-sec ul { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 16px; }
#photos-sec li { max-width: 220px; }
#photos-sec button.th { padding: 0; border: 2px solid #566074; border-radius: 6px; background: none; cursor: zoom-in; display: block; }
#photos-sec button.th:focus-visible { outline: 3px solid #1a56db; outline-offset: 2px; }
#photos-sec img { display: block; width: 200px; height: auto; border-radius: 4px; }
#photos-sec .cap { display: block; margin-top: 4px; }
#photos-sec .none { border: 1px dashed #566074; padding: 10px 12px; border-radius: 6px; }
#photo-big { max-width: 96vw; max-height: 96vh; padding: 8px; }
#photo-big img { max-width: 90vw; max-height: 80vh; display: block; }
@media print { #photos-sec, #photo-big { display: none !important; } }
`;

export const clock = (s) => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.max(0, Math.round(s)) % 60).padStart(2, "0")}`;

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "onclick") e.addEventListener("click", v);
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const c of kids) if (c != null) e.append(c);
  return e;
}

async function run() {
  let data;
  try {
    const r = await fetch(`/api/session/${encodeURIComponent(sid)}/photos${qs}`);
    if (!r.ok) return;
    data = await r.json();
  } catch (_) { return; }
  if (data.mode !== "exam") return; // practice: no photos are taken
  document.head.append(el("style", {}, css));
  const dlg = el("dialog", { id: "photo-big", "aria-label": "Photo, enlarged" });
  const big = el("img", { alt: "" });
  const cap = el("p", {});
  dlg.append(big, cap, el("button", { type: "button", onclick: () => dlg.close() }, "Close"));
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  const ul = el("ul", {});
  const items = data.items || [];
  let i = 0;
  for (const it of items) {
    if (it.ok) {
      i++;
      const text = `Photo ${i}: at ${clock(it.at)} into the exam`;
      const img = el("img", { src: it.url + qs, alt: text, loading: "lazy" });
      const b = el("button", { type: "button", class: "th", "aria-label": `${text}. Enlarge`, onclick: () => { big.src = it.url + qs; big.alt = text; cap.textContent = text; dlg.showModal(); } }, img);
      ul.append(el("li", {}, b, el("span", { class: "cap" }, `at ${clock(it.at)} into the exam`)));
    } else {
      ul.append(el("li", {}, el("p", { class: "none", title: it.reason || "" },
        `No photo: camera not available (at ${clock(it.at)})`, it.reason ? el("small", { class: "cap" }, `Reason: ${it.reason}`) : null)));
    }
  }
  const sec = el("section", { id: "photos-sec", "aria-labelledby": "photos-h" },
    el("h2", { id: "photos-h" }, "Photos during the exam"),
    items.length ? ul : el("p", {}, "No photos were taken."), dlg);
  (document.querySelector("main") || document.body).append(sec);
}
run();
