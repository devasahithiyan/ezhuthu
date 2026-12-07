// Teacher / invigilator page: set up a session, build a paper from dictated text, list answer sheets.

const $ = (id) => document.getElementById(id);
let papers = [];

let pin = "";
try { pin = sessionStorage.getItem("ezhuthu-pin") || ""; } catch (_) { /* private mode */ }

function rememberPin(p) {
  pin = p;
  try { sessionStorage.setItem("ezhuthu-pin", pin); } catch (_) { /* private mode */ }
  // a cookie (not the URL) carries the PIN to answer-sheet pages, so it never appears in links or logs
  document.cookie = `ezpin=${encodeURIComponent(pin)}; path=/; SameSite=Strict`;
}

let lastTotal = null;
async function api(path, body, method) {
  const headers = { "Content-Type": "application/json" };
  if (pin) headers["X-Teacher-Pin"] = pin;
  const r = await fetch(path, body === undefined && !method ? { headers } : {
    method: method || "POST", headers, body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (r.status === 401 && path === "/api/teacher/pin") throw new Error("the current PIN is not right.");
  if (r.status === 401 && cfg.teacher_pin) {
    const p = (prompt(pin ? "That PIN was not right. Teacher PIN (digits):" : "Teacher PIN (digits)") || "").trim();
    if (p && /^[0-9]+$/.test(p)) { rememberPin(p); return api(path, body, method); }
    if (p) throw new Error("The teacher PIN is digits only (0-9).");
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  if (r.headers.get("X-Total-Count") !== null) lastTotal = Number(r.headers.get("X-Total-Count"));
  return data;
}

// First use on a school install: the teacher creates a PIN before any answer paper can be read.
let cfg = {};
// The same form changes the PIN later (it then asks for the current one).
let changing = false;
function showSetPin(change = false) {
  changing = change;
  $("setpin-title").textContent = change ? "Change the teacher PIN" : "Create a teacher PIN";
  $("setpin-go").textContent = change ? "Change PIN" : "Create PIN";
  $("curpin-row").hidden = $("setpin-cancel").hidden = !change;
  $("curpin").required = change;
  $("setpin").hidden = false;
  (change ? $("curpin") : $("newpin")).focus();
}
$("setpin-cancel").addEventListener("click", () => { $("setpin").hidden = true; $("pinmsg").textContent = ""; });
$("setpin").addEventListener("submit", async (e) => {
  e.preventDefault();
  const a = $("newpin").value.trim(), b = $("newpin2").value.trim();
  if (!/^[0-9]{6,12}$/.test(a)) { $("pinmsg").textContent = "Use 6 to 12 digits (0-9)."; return; }
  if (a !== b) { $("pinmsg").textContent = "The two PINs are different. Type the same PIN twice."; return; }
  try {
    await api("/api/teacher/pin", changing ? { pin: a, current: $("curpin").value.trim() } : { pin: a });
    rememberPin(a);
    cfg.teacher_pin = true;
    $("setpin").hidden = true;
    $("setpin").reset();
    $("pinmsg").textContent = "";
    $("status-msg").textContent = changing ? "Teacher PIN changed."
      : "Teacher PIN created. Keep it safe: it protects every student's answers and recordings.";
    await loadSessions();
  } catch (err) { $("pinmsg").textContent = "Not saved: " + err.message; }
});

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
  const ed = $("pedit");
  if (ed) {
    const keep = ed.value;
    ed.length = 1;
    for (const p of papers.filter((x) => x.by_teacher)) ed.add(new Option(p.title, p.id));
    ed.value = [...ed.options].some((o) => o.value === keep) ? keep : "";
  }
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

// ---------------------------------------------------------------- paper builder
function paperBody() {
  if (!$("ptitle").value.trim()) { $("ptitle").focus(); throw new Error("give the paper a title."); }
  if ($("pminutes").validity.badInput || ($("pminutes").value && !$("pminutes").checkValidity())) {
    $("pminutes").focus();
    throw new Error("minutes must be a number from 1 to 300 (type digits, e.g. 30), or leave it empty.");
  }
  return {
  title: $("ptitle").value.trim(), lang: $("plang").value,
  minutes: Number($("pminutes").value) || null, text: $("ptext").value,
  replace: $("pedit").value || null,
  };
}
function showLines(lines) {
  const ol = $("pview");
  ol.innerHTML = "";
  for (const l of lines) {
    const li = document.createElement("li");
    li.textContent = l;
    ol.appendChild(li);
  }
}
async function checkPaper() {
  $("pmsg").textContent = "";
  try {
    const r = await api("/api/papers/preview", paperBody());
    showLines(r.lines);
    $("pmsg").textContent = `Read each question below as students will get it (${r.questions} questions, ${r.marks} marks), then Save.`;
    $("pview").focus();
  } catch (e) { showLines([]); $("pmsg").textContent = "Please fix: " + e.message; }
}
async function savePaper() {
  $("pmsg").textContent = "";
  try {
    const r = await api("/api/papers", paperBody());
    showLines(r.lines);
    $("pmsg").textContent = `Saved: ${r.questions} questions. It is now selected in step 1.`;
    $("lang").value = $("plang").value;
    await loadPapers(r.id);
    $("pedit").value = r.id;
    $("pdelete").hidden = false;
  } catch (e) { $("pmsg").textContent = "Not saved: " + e.message; }
}
async function editPaper() {
  const id = $("pedit").value;
  $("pdelete").hidden = !id;
  $("pmsg").textContent = "";
  showLines([]);
  if (!id) { $("ptitle").value = $("ptext").value = $("pminutes").value = ""; return; }
  try {
    const d = await api(`/api/papers/${id}/source`);
    $("ptitle").value = d.title; $("plang").value = d.lang; $("pminutes").value = d.minutes || ""; $("ptext").value = d.text;
    $("pmsg").textContent = "Loaded. Change it, then Check and Save. Exams already taken keep the old version.";
  } catch (e) { $("pmsg").textContent = "Could not load: " + e.message; }
}
async function deletePaper() {
  const id = $("pedit").value;
  if (!id || !confirm(`Delete the paper “${$("ptitle").value}”? Exams already taken on it are kept.`)) return;
  try {
    await api(`/api/papers/${id}`, undefined, "DELETE");
    $("pedit").value = "";
    await editPaper();
    await loadPapers();
    $("status-msg").textContent = "Paper deleted.";
  } catch (e) { $("pmsg").textContent = "Not deleted: " + e.message; }
}

async function loadSessions() {
  const tb = $("rows");
  if (!cfg.teacher_pin && !cfg.demo_open) {
    tb.innerHTML = "<tr><td colspan='8'>Create a teacher PIN above to see answer papers.</td></tr>";
    return;
  }
  const q = ($("find") ? $("find").value : "").trim();
  const rows = await api(`/api/sessions?q=${encodeURIComponent(q)}`);
  tb.innerHTML = "";
  const total = lastTotal ?? rows.length;
  // said by screen readers after each search (aria-live)
  $("count").textContent = (q ? `${total} paper${total === 1 ? "" : "s"} for “${q}”` : `${total} paper${total === 1 ? "" : "s"}`) +
    (rows.length < total ? `, showing the newest ${rows.length}` : "") + ".";
  if (!rows.length) {
    const tr = tb.insertRow();
    const td = tr.insertCell();
    td.colSpan = 8;
    td.textContent = q ? `No papers for “${q}”.` : "No answer papers yet. Start an exam on the left.";
    return;
  }
  // submitted papers first, newest first
  rows.sort((a, b) => (b.finished ? 1 : 0) - (a.finished ? 1 : 0) || b.created - a.created);
  const fmt = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  for (const r of rows) {
    const tr = document.createElement("tr");
    if (r.finished) tr.className = "done-row";
    // plain words, not symbols: a screen reader reads "✔" as "heavy check mark"
    const status = r.integrity === undefined ? "Not started"
      : !r.integrity ? "Audit check failed" : r.finished ? "Submitted" : "In progress";
    const when = fmt.format(new Date(r.created * 1000));
    const who = r.student || "unnamed student";
    const cells = [when, r.student || "—",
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
      a.setAttribute("aria-label", `Open paper of ${who}, ${when}`);
      td.appendChild(a);
    }
    tr.appendChild(td);
    const del = document.createElement("td");
    const b = document.createElement("button");
    b.type = "button";
    b.className = "del";
    b.textContent = "Delete";
    b.setAttribute("aria-label", `Delete paper of ${who}, ${when}`);
    b.addEventListener("click", async () => {
      if (!confirm(`Delete the paper of ${who} (${when}) for good? Its answers and voice recordings cannot be brought back. Back up first if you need it.`)) return;
      try {
        await api(`/api/session/${r.id}`, undefined, "DELETE");
        $("status-msg").textContent = `Deleted the paper of ${who}, ${when}.`;
        await loadSessions();
      } catch (e) { alert("Not deleted: " + e.message); }
    });
    del.appendChild(b);
    tr.appendChild(del);
    tb.appendChild(tr);
  }
}

// A backup link only downloads after the PIN is checked, so a wrong PIN never saves an error as .zip
async function backup(e) {
  e.preventDefault();
  try {
    await api("/api/sessions?limit=1");
    $("status-msg").textContent = "Preparing the backup. The download starts when it is ready.";
    location.href = "/api/export.zip";
  } catch (err) { alert("Backup not available: " + err.message); }
}

let findTimer = null;
$("paper").addEventListener("change", updateHint);
$("lang").addEventListener("change", () => loadPapers());
$("mode").addEventListener("change", updateHint);
$("extra").addEventListener("input", updateHint);
$("start").addEventListener("click", startExam);
if ($("find")) $("find").addEventListener("input", () => {
  clearTimeout(findTimer);
  findTimer = setTimeout(() => loadSessions().catch(() => {}), 300);
});
$("export").addEventListener("click", backup);
$("changepin").addEventListener("click", () => showSetPin(true));
$("psave").addEventListener("click", savePaper);
$("pcheck").addEventListener("click", checkPaper);
$("pedit").addEventListener("change", editPaper);
$("pdelete").addEventListener("click", deletePaper);
fetch("/api/config").then((r) => r.json()).then((c) => {
  cfg = c;
  if (!cfg.teacher_pin && !cfg.demo_open) showSetPin();
  if (!cfg.paper_builder) $("builder").hidden = true;
  return loadPapers().then(loadSessions);
}).catch((e) => alert(e.message));
