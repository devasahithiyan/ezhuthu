// Teacher / invigilator page: set up a session, build a paper from dictated text, list answer sheets.

const $ = (id) => document.getElementById(id);
let papers = [];

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}

async function loadPapers(selectId) {
  papers = await api("/api/papers");
  const sel = $("paper");
  sel.innerHTML = "";
  for (const p of papers) {
    const o = document.createElement("option");
    o.value = p.id;
    o.textContent = `${p.title} · ${p.questions} questions` +
      (p.minutes ? ` · ${p.minutes} min` : "") + (p.by_teacher ? " · built here" : "");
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
      paper_id: $("paper").value, mode: $("mode").value, input: $("input").value,
      extra_minutes: Number($("extra").value || 0), student: $("student").value,
    });
    location.href = `/?session=${s.id}&k=${encodeURIComponent(s.token)}`;
  } catch (e) {
    alert("Could not start: " + e.message);
  }
}

async function savePaper() {
  $("pmsg").textContent = "";
  try {
    const r = await api("/api/papers", {
      title: $("ptitle").value, minutes: Number($("pminutes").value) || null, text: $("ptext").value,
    });
    $("pmsg").textContent = `Saved with ${r.questions} questions. It is now selected in step 1.`;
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
    tb.innerHTML = "<tr><td colspan='7'>No sessions yet.</td></tr>";
    return;
  }
  for (const r of rows) {
    const tr = document.createElement("tr");
    const when = new Date(r.created * 1000).toLocaleString();
    const integ = r.integrity === undefined ? "not started"
      : r.integrity ? "✔ verified" : "✖ problems";
    const status = r.finished ? "submitted" : r.integrity === undefined ? "" : "in progress";
    const cells = [when, r.student || "—", r.paper_id, r.mode, r.answered ?? 0, `${integ} ${status}`];
    for (const c of cells) {
      const td = document.createElement("td");
      td.textContent = c;
      tr.appendChild(td);
    }
    const td = document.createElement("td");
    if (r.integrity !== undefined) {
      const a = document.createElement("a");
      a.href = `/sheet/${r.id}`;
      a.textContent = "Answer sheet";
      td.appendChild(a);
    }
    tr.appendChild(td);
    tb.appendChild(tr);
  }
}

$("paper").addEventListener("change", updateHint);
$("mode").addEventListener("change", updateHint);
$("extra").addEventListener("input", updateHint);
$("start").addEventListener("click", startExam);
$("psave").addEventListener("click", savePaper);
loadPapers().then(loadSessions).catch((e) => alert(e.message));
