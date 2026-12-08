// Teacher / invigilator page: set up a session, make a paper (typed, pasted or dictated), list answer sheets.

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
  if (!r.ok) {
    const d = data.detail;
    throw new Error(Array.isArray(d) ? d.map((x) => `${(x.loc || []).slice(1).join(" ")}: ${x.msg}`).join("; ") : d || `HTTP ${r.status}`);
  }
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
  const ml = $("mlpaper");
  const keep = ml.value;
  ml.length = 1;
  for (const p of papers) ml.appendChild(el("option", { value: p.id }, `${p.title} (one column per question)`));
  ml.value = keep;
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

// ---------------------------------------------------------------- a whole class
let classes = [];
async function loadClasses(keep) {
  try { classes = await api("/api/classes"); } catch (_) { classes = []; }
  const sel = $("cls");
  sel.length = 1;
  for (const c of classes) sel.appendChild(el("option", { value: c.id }, `${c.name} (${c.students.length})`));
  sel.value = keep || "";
  $("cls-del").hidden = !sel.value;
}
function pickClass() {
  const c = classes.find((x) => x.id === $("cls").value);
  $("cls-name").value = c ? c.name : "";
  $("cls-names").value = c ? c.students.join("\n") : "";
  $("cls-del").hidden = !c;
}
const classNames = () => $("cls-names").value.split("\n").map((x) => x.trim()).filter(Boolean);
async function saveClass() {
  try {
    if (!$("cls-name").value.trim()) { $("cls-name").focus(); throw new Error("give the list a name, e.g. Class 10 A."); }
    if (!classNames().length) { $("cls-names").focus(); throw new Error("type the students, one per line."); }
    const r = await api("/api/classes", { name: $("cls-name").value.trim(), students: classNames() });
    await loadClasses(r.id);
    $("cls-msg").textContent = `Saved the list “${$("cls-name").value.trim()}”.`;
  } catch (e) { $("cls-msg").textContent = "Not saved: " + e.message; }
}
async function deleteClass() {
  const c = classes.find((x) => x.id === $("cls").value);
  if (!c || !confirm(`Delete the class list “${c.name}”? Answer papers are kept.`)) return;
  try { await api(`/api/classes/${c.id}`, undefined, "DELETE"); await loadClasses(); pickClass(); $("cls-msg").textContent = "Class list deleted."; }
  catch (e) { $("cls-msg").textContent = "Not deleted: " + e.message; }
}
let lastCodes = [];
async function startClass() {
  const names = classNames();
  if (!names.length) { $("cls-names").focus(); $("cls-msg").textContent = "Type the students, one per line (or pick a saved list)."; return; }
  if (!$("paper").value) { $("paper").focus(); $("cls-msg").textContent = "Choose a question paper first."; return; }
  const same = names.length - new Set(names.map((x) => x.toLowerCase())).size;
  if (!confirm(`Start “${$("paper").selectedOptions[0].textContent}” for ${names.length} students?` +
    (same ? `\n${same} name(s) appear twice; they get “(2)” after the name.` : ""))) return;
  try {
    const r = await api("/api/class-start", {
      paper_id: $("paper").value, lang: $("lang").value, mode: $("mode").value, input: $("input").value,
      readback: $("readback").value, extra_minutes: Number($("extra").value || 0), students: names,
    });
    lastCodes = r.sessions;
    const tb = $("cls-rows");
    tb.innerHTML = "";
    for (const x of lastCodes) tb.appendChild(el("tr", {}, el("td", {}, x.student), el("td", { class: "code" }, x.code)));
    $("cls-out").hidden = false;
    $("cls-out").querySelector("table").tabIndex = -1;
    $("cls-msg").textContent = `${lastCodes.length} answer papers are ready. On each laptop open ${joinUrl()} and type that student's code. The clock starts when the student starts.`;
    $("cls-out").querySelector("table").focus();
    loadSessions();
  } catch (e) { $("cls-msg").textContent = "Could not start: " + e.message; }
}
function joinUrl() {
  const local = /^(localhost|127\.|\[::1\])/.test(location.hostname);
  return local && cfg.lan_url ? `${cfg.lan_url}/join` : `${location.origin}/join`;
}
function printCodes() {
  const w = window.open("", "_blank");
  if (!w) return alert("Allow pop-ups to print the codes.");
  const d = w.document;
  d.title = "Exam codes";
  d.body.append(el("h1", {}, `Exam codes · ${$("paper").selectedOptions[0]?.textContent || ""}`),
    el("p", {}, `On each student's laptop open ${joinUrl()} and type the code. Each code works once.`));
  const t = el("table", { border: 1, cellpadding: 8, style: "border-collapse:collapse;font-size:18px" });
  for (const x of lastCodes) t.append(el("tr", {}, el("td", {}, x.student), el("td", { style: "font-family:monospace;font-size:24px" }, x.code)));
  d.body.append(t);
  w.print();
}

// ---------------------------------------------------------------- paper builder
// The form is the paper. Dictated or pasted text is first turned into questions for the form, so a
// teacher can type, dictate or paste, and then correct anything before saving.
const KINDS = [["blank", "Fill in the blank"], ["choose", "Choose the answer"], ["short", "Short answer"], ["long", "Long answer"], ["match", "Match the following"]];
const DEFAULT_MARKS = { blank: 1, choose: 1, short: 2, long: 5, match: 1 };
const LETTERS = "ABCDEF";
let PQ = [];  // the questions in the form

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") e.className = v;
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}
const blankQ = (type = "short") => ({ type, text: "", marks: DEFAULT_MARKS[type], options: type === "choose" ? ["", "", "", ""] : [],
  correct: type === "match" ? [null, null] : null, accept: [], key_terms: [], model_answer: "",
  left: type === "match" ? ["", ""] : [], right: type === "match" ? ["", ""] : [] });

function readForm() {  // the DOM into PQ (the form is re-drawn from PQ after structural changes)
  document.querySelectorAll("#pqs fieldset.pq").forEach((fs, i) => {
    const q = PQ[i];
    if (!q) return;
    q.text = fs.querySelector(".pq-text").value;
    q.marks = fs.querySelector(".pq-marks").value;
    if (q.type === "blank") q.accept = fs.querySelector(".pq-accept").value.split(",").map((x) => x.trim()).filter(Boolean);
    if (q.type === "choose") {
      q.options = [...fs.querySelectorAll(".pq-opt")].map((x) => x.value);
      const r = fs.querySelector(".pq-correct:checked");
      q.correct = r ? Number(r.value) : null;
    }
    if (q.type === "match") {
      q.left = [...fs.querySelectorAll(".pq-left")].map((x) => x.value);
      q.right = [...fs.querySelectorAll(".pq-right")].map((x) => x.value);
      q.correct = [...fs.querySelectorAll(".pq-match")].map((x) => (x.value === "" ? null : Number(x.value)));
    }
    if (q.type === "short" || q.type === "long") {
      q.key_terms = fs.querySelector(".pq-keys").value.split(",").map((x) => x.trim()).filter(Boolean);
      q.model_answer = fs.querySelector(".pq-model").value;
    }
  });
}

function drawForm(focus) {
  const box = $("pqs");
  box.innerHTML = "";
  PQ.forEach((q, i) => {
    const n = i + 1;
    const kind = el("select", { class: "pq-kind", "aria-label": `Question ${n}: kind` },
      ...KINDS.map(([v, t]) => el("option", { value: v, selected: q.type === v }, t)));
    kind.addEventListener("change", () => {
      readForm();
      const t = kind.value;
      if (q.marks == DEFAULT_MARKS[q.type] || q.marks === "") q.marks = DEFAULT_MARKS[t];
      q.type = t;
      if (t === "choose" && (q.options || []).length < 2) q.options = ["", "", "", ""];
      if (t === "choose" && !Number.isInteger(q.correct)) q.correct = null;
      if (t === "match") {
        if ((q.left || []).length < 2) q.left = ["", ""];
        if ((q.right || []).length < q.left.length) q.right = q.left.map((_, k) => (q.right || [])[k] || "");
        if (!Array.isArray(q.correct)) q.correct = q.left.map(() => null);
      }
      drawForm(`#pq${i} .pq-kind`);
    });
    const fs = el("fieldset", { class: "pq", id: `pq${i}` }, el("legend", {}, `Question ${n}`),
      el("div", { class: "pq-row" },
        el("label", {}, "Kind ", kind),
        el("label", {}, q.type === "match" ? "Marks for each pair " : "Marks ",
          el("input", { class: "pq-marks", type: "number", min: 1, max: 100, value: q.marks ?? "" }))),
      el("label", {}, q.type === "blank" ? "Question (write ____ or the word “blank” where the blank is)"
        : q.type === "match" ? "Instruction (optional; students hear each item on the left as its own question)" : "Question",
        el("textarea", { class: "pq-text", rows: 2, value: q.text })));
    if (q.type === "blank") {
      fs.append(el("label", {}, "Accepted answers (separate with commas, e.g. oxygen, ஆக்சிஜன்)",
        el("input", { class: "pq-accept", value: (q.accept || []).join(", ") })));
    } else if (q.type === "choose") {
      const ol = el("ol", { class: "pq-opts", type: "A" });
      q.options.forEach((o, k) => {
        const rm = el("button", { type: "button", class: "btn small", "aria-label": `Remove option ${LETTERS[k]} of question ${n}` }, "✕");
        rm.addEventListener("click", () => {
          readForm(); q.options.splice(k, 1);
          if (q.correct === k) q.correct = null; else if (q.correct > k) q.correct--;
          drawForm(`#pq${i} .pq-add-opt`); status(`Option ${LETTERS[k]} of question ${n} removed.`);
        });
        ol.append(el("li", {}, el("div", { class: "pq-row-opt" },
          el("input", { class: "pq-opt", value: o, "aria-label": `Question ${n}, option ${LETTERS[k]}` }),
          el("label", { class: "pq-ok" }, el("input", { type: "radio", class: "pq-correct", name: `pq-correct-${i}`, value: k, checked: q.correct === k,
            "aria-label": `Option ${LETTERS[k]} is correct` }), "correct"),
          rm)));
      });
      const add = el("button", { type: "button", class: "btn small pq-add-opt", disabled: q.options.length >= 6 }, "+ Add an option");
      add.addEventListener("click", () => { readForm(); q.options.push(""); drawForm(`#pq${i} .pq-opts li:last-child .pq-opt`); });
      fs.append(el("div", { role: "group", "aria-label": `Options of question ${n}` }, ol, add));
    } else if (q.type === "match") {
      const right = el("ol", { class: "pq-opts", type: "A" });
      q.right.forEach((o, k) => {
        const rm = el("button", { type: "button", class: "btn small", "aria-label": `Remove right item ${LETTERS[k]} of question ${n}`,
          disabled: q.right.length <= q.left.length }, "✕");
        rm.addEventListener("click", () => {
          readForm(); q.right.splice(k, 1);
          q.correct = q.correct.map((c) => (c === k ? null : c > k ? c - 1 : c));
          drawForm(`#pq${i} .pq-add-right`); status(`Right item ${LETTERS[k]} of question ${n} removed.`);
        });
        right.append(el("li", {}, el("div", { class: "pq-row-opt" },
          el("input", { class: "pq-right", value: o, "aria-label": `Question ${n}, right item ${LETTERS[k]}` }), rm)));
      });
      const addR = el("button", { type: "button", class: "btn small pq-add-right", disabled: q.right.length >= 6 }, "+ Add a right item");
      addR.addEventListener("click", () => { readForm(); q.right.push(""); drawForm(`#pq${i} .pq-right-box li:last-child .pq-right`); });
      const left = el("ol", { class: "pq-opts" });
      q.left.forEach((o, k) => {
        const sel = el("select", { class: "pq-match", "aria-label": `Question ${n}, item ${k + 1}: its match` },
          el("option", { value: "", selected: !Number.isInteger(q.correct[k]) }, "choose its match"),
          ...q.right.map((r, j) => el("option", { value: j, selected: q.correct[k] === j }, `${LETTERS[j]}) ${r}`)));
        const rm = el("button", { type: "button", class: "btn small", "aria-label": `Remove left item ${k + 1} of question ${n}`,
          disabled: q.left.length <= 2 }, "✕");
        rm.addEventListener("click", () => {
          readForm(); q.left.splice(k, 1); q.correct.splice(k, 1);
          drawForm(`#pq${i} .pq-add-left`); status(`Left item ${k + 1} of question ${n} removed.`);
        });
        left.append(el("li", {}, el("div", { class: "pq-row-opt" },
          el("input", { class: "pq-left", value: o, "aria-label": `Question ${n}, left item ${k + 1}` }),
          el("label", { class: "pq-ok" }, "matches ", sel), rm)));
      });
      const addL = el("button", { type: "button", class: "btn small pq-add-left", disabled: q.left.length >= 6 }, "+ Add a left item");
      addL.addEventListener("click", () => {
        readForm(); q.left.push(""); q.correct.push(null);
        if (q.right.length < q.left.length) q.right.push("");
        drawForm(`#pq${i} .pq-left-box li:last-child .pq-left`);
      });
      fs.append(el("div", { role: "group", class: "pq-right-box", "aria-label": `Right column of question ${n} (the choices)` },
        el("p", { class: "hint" }, "Right column (the choices, in the order on your paper)"), right, addR));
      fs.append(el("div", { role: "group", class: "pq-left-box", "aria-label": `Left column of question ${n}` },
        el("p", { class: "hint" }, "Left column: type each item and choose its match"), left, addL));
      fs.addEventListener("input", (ev) => {  // keep the match lists in step with the right column
        if (!ev.target.classList.contains("pq-right")) return;
        const j = [...fs.querySelectorAll(".pq-right")].indexOf(ev.target);
        fs.querySelectorAll(".pq-match").forEach((s) => { if (s.options[j + 1]) s.options[j + 1].textContent = `${LETTERS[j]}) ${ev.target.value}`; });
      });
    } else {
      fs.append(el("label", {}, "Key words for marking (teacher only, separate with commas)",
        el("input", { class: "pq-keys", value: (q.key_terms || []).join(", ") })));
      fs.append(el("label", {}, "Model answer (teacher only, optional)",
        el("textarea", { class: "pq-model", rows: 2, value: q.model_answer || "" })));
    }
    const tools = el("div", { class: "pq-tools" });
    const btn = (label, aria, fn, dis) => {
      const b = el("button", { type: "button", class: "btn small", "aria-label": aria, disabled: !!dis }, label);
      b.addEventListener("click", () => { readForm(); fn(); });
      tools.append(b);
    };
    btn("↑ Move up", `Move question ${n} up`, () => { [PQ[i - 1], PQ[i]] = [PQ[i], PQ[i - 1]]; drawForm(`#pq${i - 1} legend`); status(`Moved: it is now question ${n - 1}.`); }, i === 0);
    btn("↓ Move down", `Move question ${n} down`, () => { [PQ[i + 1], PQ[i]] = [PQ[i], PQ[i + 1]]; drawForm(`#pq${i + 1} legend`); status(`Moved: it is now question ${n + 1}.`); }, i === PQ.length - 1);
    btn("Remove", `Remove question ${n}`, () => {
      if ((PQ[i].text || "").trim() && !confirm(`Remove question ${n}?`)) return;
      PQ.splice(i, 1); drawForm(PQ.length ? `#pq${Math.max(0, i - 1)} legend` : "#padd");
      status(`Question ${n} removed. ${PQ.length} questions left.`);
    });
    fs.append(tools);
    box.append(fs);
  });
  if (focus) {
    const f = document.querySelector(focus);
    if (f) { if (f.tagName === "LEGEND") { f.tabIndex = -1; } f.focus(); }
  }
}

function status(msg) { $("status-msg").textContent = msg; }  // a polite live region: read after the focus move
function addQuestion() {
  readForm();
  const last = PQ[PQ.length - 1];
  PQ.push(blankQ(last ? last.type : "short"));  // the same kind as the one before: papers come in sections
  drawForm(`#pq${PQ.length - 1} .pq-text`);
}

function paperBody() {
  if (!$("ptitle").value.trim()) { $("ptitle").focus(); throw new Error("give the paper a title."); }
  if ($("pminutes").validity.badInput || ($("pminutes").value && !$("pminutes").checkValidity())) {
    $("pminutes").focus();
    throw new Error("minutes must be a number from 1 to 300 (type digits, e.g. 30), or leave it empty.");
  }
  readForm();
  if (!PQ.length) { $("padd").focus(); throw new Error("add at least one question (or paste or dictate a paper, then “Turn it into questions”)."); }
  return {
    title: $("ptitle").value.trim(), lang: $("plang").value,
    minutes: Number($("pminutes").value) || null,
    questions: PQ.map((q) => ({ ...q, marks: q.marks === "" ? null : Number(q.marks) })),
    replace: $("pedit").value || null,
  };
}
function showLines(lines) {
  const ol = $("pview");
  ol.innerHTML = "";
  for (const l of lines) ol.appendChild(el("li", {}, l));
}
function say(msg, notes) {
  const m = $("pmsg");
  m.innerHTML = "";
  m.append(el("p", {}, msg));
  if (notes && notes.length) {
    m.append(el("ul", {}, ...notes.map((x) => {
      const k = /^question (\d+)/i.exec(x);
      if (!k) return el("li", {}, x);
      const b = el("button", { type: "button", class: "linkish" }, x);
      b.addEventListener("click", () => focusQuestionIn(x));
      return el("li", {}, b);
    })));
  }
}
function focusQuestionIn(message) {  // "question 3: …" → put the cursor in question 3
  const k = /question (\d+)/i.exec(message);
  const fs = k && $(`pq${Number(k[1]) - 1}`);
  if (!fs) return;
  const m = message.toLowerCase();
  const pick = [[/matching item|same match/, ".pq-match"], [/items on the left/, ".pq-left"], [/items on the right/, ".pq-right"],
    [/correct option|which option is correct/, ".pq-correct"], [/answer for the blank/, ".pq-accept"],
    [/options?\b/, ".pq-opt"], [/marks/, ".pq-marks"]].find(([re]) => re.test(m));
  let f = pick && (pick[1] === ".pq-match" ? [...fs.querySelectorAll(".pq-match")].find((s) => s.value === "") || fs.querySelector(".pq-match")
    : fs.querySelector(pick[1]));
  (f || fs.querySelector(".pq-text") || fs).focus();
}
async function fromText(kind) {
  const text = $(kind === "paste" ? "ppastetext" : "ptext").value;
  if (!text.trim()) return say("Nothing to turn into questions yet.");
  readForm();
  if (PQ.some((q) => (q.text || "").trim()) && !confirm("Replace the questions in the form with these?")) return;
  try {
    const r = await api("/api/papers/parse", { text, lang: $("plang").value, kind });
    PQ = r.questions;
    drawForm();
    say(`${PQ.length} questions are now in the form below. Check each one` + (r.notes.length ? ". Still to do (each item takes you to its question):" : ", then Save."), r.notes);
    $("pmsg").tabIndex = -1;
    $("pmsg").focus();  // the list of what is missing is read first, not cut off by a focus jump
  } catch (e) { say("Could not read it: " + e.message); }
}
async function checkPaper() {
  try {
    const r = await api("/api/papers/preview", paperBody());
    showLines(r.lines);
    say(`Read each question below as students will get it (${r.questions} questions, ${r.marks} marks), then Save.`);
    $("pview").focus();
  } catch (e) { showLines([]); say("Please fix: " + e.message); focusQuestionIn(e.message); }
}
async function savePaper() {
  try {
    const r = await api("/api/papers", paperBody());
    showLines(r.lines);
    say(`Saved: ${r.questions} questions. It is now selected in step 1.`);
    $("lang").value = $("plang").value;
    await loadPapers(r.id);
    $("pedit").value = r.id;
    $("pdelete").hidden = false;
  } catch (e) { say("Not saved: " + e.message); focusQuestionIn(e.message); }
}
async function editPaper() {
  const id = $("pedit").value;
  $("pdelete").hidden = !id;
  say("");
  showLines([]);
  if (!id) { $("ptitle").value = $("ptext").value = $("pminutes").value = ""; PQ = [blankQ()]; drawForm(); return; }
  try {
    const d = await api(`/api/papers/${id}/source`);
    $("ptitle").value = d.title; $("plang").value = d.lang; $("pminutes").value = d.minutes || ""; $("ptext").value = d.text || "";
    PQ = d.questions || [];
    drawForm();
    say("Loaded into the form. Change it, then Check and Save. Exams already taken keep the old version.");
  } catch (e) { say("Could not load: " + e.message); }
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
  } catch (e) { say("Not deleted: " + e.message); }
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
      `${r.lang === "en" ? "English" : "தமிழ்"} · ${r.mode}`, r.total ? `${r.answered ?? 0}/${r.total}` : "—",
      r.marks ? r.marks + (r.to_mark ? ` · ${r.to_mark} to mark` : "") : (r.objective ? `${r.objective} so far` : "—"), status];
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
    if (!r.finished) {  // a lost tab or broken laptop: a new one-time code for the same answer paper
      const nb = el("button", { type: "button", class: "btn small", "aria-label": `New exam code for ${who}` }, "New code");
      nb.addEventListener("click", async () => {
        try {
          const c = await api(`/api/session/${r.id}/new-code`);
          $("status-msg").textContent = `New exam code for ${who}: ${c.code}. Open ${joinUrl()} on the laptop and type it. Old codes no longer work.`;
          alert(`New exam code for ${who}: ${c.code}`);
        } catch (e) { alert("No new code: " + e.message); }
      });
      td.append(" ", nb);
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
$("padd").addEventListener("click", addQuestion);
$("cls").addEventListener("change", pickClass);
$("cls-save").addEventListener("click", saveClass);
$("cls-del").addEventListener("click", deleteClass);
$("cls-start").addEventListener("click", startClass);
$("cls-print").addEventListener("click", printCodes);
$("marks-csv").addEventListener("click", async (ev) => {  // with the PIN, and a spoken reason if it fails
  ev.preventDefault();
  const m = $("ml-msg");
  m.textContent = "Preparing the mark list…";
  try {
    const r = await fetch($("marks-csv").href, { headers: pin ? { "X-Teacher-Pin": pin } : {} });
    if (r.status === 401 && !ev.retried) {  // asks for the PIN once, then tries again
      await api("/api/sessions");
      const again = new MouseEvent("click", { cancelable: true }); again.retried = true;
      return $("marks-csv").dispatchEvent(again);
    }
    if (r.status === 401) throw new Error("the teacher PIN is needed.");
    if (!r.ok) throw new Error(`error ${r.status}`);
    const name = /filename\*?=(?:UTF-8'')?"?([^";]+)/i.exec(r.headers.get("Content-Disposition") || "");
    const a = el("a", { href: URL.createObjectURL(await r.blob()), download: name ? decodeURIComponent(name[1]) : "marks.csv" });
    document.body.append(a); a.click(); a.remove();
    m.textContent = "Mark list downloaded (in your Downloads folder).";
  } catch (e) {
    m.textContent = "Could not download the mark list: " + (e.message === "Failed to fetch" ? "no connection to the server." : e.message);
  }
});
$("mlpaper").addEventListener("change", () => {
  $("marks-csv").href = "/api/marks.csv" + ($("mlpaper").value ? "?paper_id=" + encodeURIComponent($("mlpaper").value) : "");
});
$("pfrompaste").addEventListener("click", () => fromText("paste"));
$("pfromdict").addEventListener("click", () => fromText("dictation"));
PQ = [blankQ()];
drawForm();
fetch("/api/config").then((r) => r.json()).then((c) => {
  cfg = c;
  if (!cfg.teacher_pin && !cfg.demo_open) showSetPin();
  if (!cfg.paper_builder) $("builder").hidden = true;
  $("join-url").textContent = joinUrl();
  return loadPapers().then(loadSessions).then(() => loadClasses());
}).catch((e) => alert(e.message));
