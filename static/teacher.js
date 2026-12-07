// Teacher / invigilator page: set up a session, build a paper from dictated text, list answer sheets.

const $ = (id) => document.getElementById(id);
let papers = [];

let pin = "";
try { pin = sessionStorage.getItem("ezhuthu-pin") || ""; } catch (_) { /* private mode */ }

async function api(path, body) {
  const headers = { "Content-Type": "application/json" };
  if (pin) headers["X-Teacher-Pin"] = pin;
  const r = await fetch(path, body === undefined ? { headers } : {
    method: "POST", headers, body: JSON.stringify(body),
  });
  if (r.status === 401) {
    pin = prompt("Teacher PIN") || "";
    try { sessionStorage.setItem("ezhuthu-pin", pin); } catch (_) { /* private mode */ }
    // a cookie (not the URL) carries the PIN to answer-sheet pages, so it never appears in links or logs
    document.cookie = `ezpin=${encodeURIComponent(pin)}; path=/; SameSite=Strict`;
    if (pin) return api(path, body);
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}

async function loadPapers(selectId) {
  papers = await api("/api/papers");
  const sel = $("paper");
  sel.innerHTML = "";
  const lang = $("lang").value;
  for (const p of papers.filter((x) => (x.langs || ["ta"]).includes(lang))) {
    const o = document.createElement("option");
    o.value = p.id;
    o.textContent = `${lang === "en" ? p.title_en || p.title : p.title} · ${p.questions} questions` +
      (p.minutes ? ` · ${p.minutes} min` : "") + (p.by_teacher ? " · built here" : "");
    sel.appendChild(o);
  }
  if (!sel.options.length) {
    const o = document.createElement("option");
    o.value = "";
    o.textContent = "No paper in this language yet";
    sel.appendChild(o);
  }
  if (selectId) sel.value = selectId;
  updateHint();
}

function updateHint() {
  const p = papers.find((x) => x.id === $("paper").value);
  const extra = Number($("extra").value || 0);
  const exam = $("mode").value === "exam";
  $("extra").disabled = !exam;
  $("time-hint").textContent = !exam ? "Practice mode has no time limit."
    : p && p.minutes ? `Total time: ${p.minutes} + ${extra} = ${p.minutes + extra} minutes.`
    : "This paper has no time limit.";
}

async function startExam() {
  try {
    const s = await api("/api/setup", {
      paper_id: $("paper").value, lang: $("lang").value, mode: $("mode").value, input: $("input").value, readback: $("readback").value,
      extra_minutes: Number($("extra").value || 0), student: $("student").value,
    });
    // this device becomes the student's: remove the teacher's PIN cookie from it first
    document.cookie = "ezpin=; Max-Age=0; path=/; SameSite=Strict";
    try { sessionStorage.removeItem("ezhuthu-pin"); } catch (_) { /* private mode */ }
    location.href = `/?session=${s.id}&k=${encodeURIComponent(s.token)}`;
  } catch (e) {
    alert("Could not start: " + e.message);
  }
}

async function savePaper() {
  $("pmsg").textContent = "";
  try {
    const r = await api("/api/papers", {
      title: $("ptitle").value, lang: $("plang").value, minutes: Number($("pminutes").value) || null, text: $("ptext").value,
    });
    $("pmsg").textContent = `Saved with ${r.questions} questions. It is now selected in step 1.`;
    $("lang").value = $("plang").value;
    await loadPapers(r.id);
  } catch (e) {
    $("pmsg").textContent = "Not saved: " + e.message;
  }
}

async function loadSessions() {
  const rows = await api("/api/sessions");
  const tb = $("rows");
  tb.innerHTML = "";
  if (!rows.length) {
    tb.innerHTML = "<tr><td colspan='6'>No answer papers yet. Start an exam on the left.</td></tr>";
    return;
  }
  // submitted papers first, newest first
  rows.sort((a, b) => (b.finished ? 1 : 0) - (a.finished ? 1 : 0) || b.created - a.created);
  const fmt = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const q = ($("find") ? $("find").value : "").trim().toLowerCase();
  const shown = q ? rows.filter((r) => (r.student || "").toLowerCase().includes(q)) : rows;
  if (!shown.length) tb.innerHTML = `<tr><td colspan='7'>No papers for “${q.replace(/[<&]/g, "")}”.</td></tr>`;
  for (const r of shown) {
    const tr = document.createElement("tr");
    if (r.finished) tr.className = "done-row";
    const status = r.integrity === undefined ? "not started"
      : !r.integrity ? "✖ check failed" : r.finished ? "✔ submitted" : "… in progress";
    const cells = [fmt.format(new Date(r.created * 1000)), r.student || "—",
      `${r.lang === "en" ? "English" : "தமிழ்"} · ${r.mode}`, r.total ? `${r.answered ?? 0}/${r.total}` : "—", r.objective || "—", status];
    for (const c of cells) {
      const td = document.createElement("td");
      td.textContent = c;
      tr.appendChild(td);
    }
    const td = document.createElement("td");
    if (r.integrity !== undefined) {
      const a = document.createElement("a");
      a.href = `/sheet/${r.id}`;
      a.textContent = "Open paper";
      a.className = "open";
      td.appendChild(a);
    }
    tr.appendChild(td);
    tb.appendChild(tr);
  }
}

$("paper").addEventListener("change", updateHint);
$("lang").addEventListener("change", () => loadPapers());
$("mode").addEventListener("change", updateHint);
$("extra").addEventListener("input", updateHint);
$("start").addEventListener("click", startExam);
if ($("find")) $("find").addEventListener("input", () => loadSessions().catch(() => {}));
if ($("psave")) $("psave").addEventListener("click", savePaper); // paper builder: in development
loadPapers().then(loadSessions).catch((e) => alert(e.message));
