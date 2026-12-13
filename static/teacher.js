// Teacher page: start an exam (one student or a whole class), make question papers, read answer papers.
// The teacher page has no password: anyone who can reach this computer can open it.

const $ = (id) => document.getElementById(id);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const radio = (name) => (document.querySelector(`input[name="${name}"]:checked`) || {}).value;
const setRadio = (name, v) => { const r = document.querySelector(`input[name="${name}"][value="${v}"]`); if (r) r.checked = true; };

let cfg = {};
let papers = [];
let lastTotal = null;

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null && k !== false) e.append(k);
  return e;
}

async function api(path, body, method) {
  let r;
  try {
    r = await fetch(path, body === undefined && !method ? {} : {
      method: method || "POST", headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (_) {
    throw new Error("Ezhuthu is not answering. Check that it is still running on the teacher's computer.");
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = data.detail;
    const t = Array.isArray(d) ? "Some details are not right: " + d.map((x) => x.msg).join("; ") : d || `Something went wrong (error ${r.status}).`;
    throw new Error(t.charAt(0).toUpperCase() + t.slice(1) + (/[.!?]$/.test(t) ? "" : "."));
  }
  if (r.headers.get("X-Total-Count") !== null) lastTotal = Number(r.headers.get("X-Total-Count"));
  return data;
}

// one request per press: a double click must not make two exams or two copies of a paper
let busyBtn = null;  // the button whose press is being handled: a dialog it opens gives it back its focus on Esc
async function busy(btn, fn) {
  if (btn.disabled) return;
  btn.disabled = true;
  const outer = busyBtn;
  busyBtn = btn;
  try { return await fn(); } finally {
    busyBtn = outer;
    btn.disabled = false;
    // a dialog the press opened (Esc or Cancel) hands the focus back to <body> while the button is disabled: put it back
    const a = document.activeElement;
    if (btn.isConnected && (!a || a === document.body) && !btn.hidden) btn.focus();
  }
}

// ---------------------------------------------------------------- toast and dialogs
let toastTimer = null;
function toast(msg, bad = false) {
  const t = $("toast");
  t.textContent = msg;
  t.className = "toast" + (bad ? " bad" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, bad ? 8000 : 5000);
}
function dialog({ title, body, ok = "OK", cancel = "Cancel", danger = false }) {
  const d = $("dlg");
  $("dlg-h").textContent = title;
  const b = $("dlg-body");
  b.innerHTML = "";
  for (const x of [].concat(body || [])) b.append(typeof x === "string" ? el("p", {}, x) : x);
  $("dlg-ok").textContent = ok;
  $("dlg-ok").className = "btn " + (danger ? "danger" : "primary");
  $("dlg-cancel").hidden = !cancel;
  $("dlg-cancel").textContent = cancel || "";
  d.returnValue = "";
  $("dlg-ok").disabled = false;
  // the modal blocks every press behind it, so the button that opened it can be live (and focused) meanwhile:
  // the browser then gives it the focus back when the dialog closes. It is locked again once the answer is yes.
  // buttons only: a file input re-enabled under the dialog would take a second file mid-upload
  const opener = busyBtn && busyBtn.tagName === "BUTTON" ? busyBtn : null;
  if (opener && opener.isConnected) { opener.disabled = false; opener.focus(); }
  d.showModal();
  return new Promise((res) => d.addEventListener("close", () => {
    const yes = d.returnValue === "ok";
    if (opener && yes) opener.disabled = true;
    res(yes);
  }, { once: true }));
}
const confirmDo = (title, body, ok, danger = true) => dialog({ title, body, ok, danger });

// ---------------------------------------------------------------- tabs
const TABS = ["exam", "papers", "results"];
function showTab(name, focus = false) {
  for (const t of TABS) {
    const on = t === name;
    $(`tab-${t}`).setAttribute("aria-selected", String(on));
    $(`tab-${t}`).tabIndex = on ? 0 : -1;
    $(`view-${t}`).hidden = !on;
  }
  if (focus) $(`tab-${name}`).focus();
  const want = name === "results" && viewMode() === "live" ? "live" : name;
  if (location.hash !== `#${want}`) history.replaceState(null, "", `#${want}`);
  if (name === "results") loadSessions().catch((e) => toast(e.message, true));
  window.scrollTo(0, 0);
}
for (const t of TABS) $(`tab-${t}`).addEventListener("click", () => showTab(t));
window.addEventListener("hashchange", () => {
  const t = location.hash.slice(1);
  if (t === "live") { setViewMode("live", false); showTab("results"); }  // #live: the results tab, as cards
  else if (TABS.includes(t)) showTab(t);
});
document.querySelector(".tabs").addEventListener("keydown", (e) => {
  const i = TABS.findIndex((t) => $(`tab-${t}`).getAttribute("aria-selected") === "true");
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
    e.preventDefault();
    showTab(TABS[(i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length], true);
  }
});

// ---------------------------------------------------------------- 1. start an exam
// lang=ta only on text that holds Tamil, so a screen reader picks the right voice
const taProps = (t, more = {}) => (/[\u0B80-\u0BFF]/.test(t || "") ? { ...more, lang: "ta" } : more);
const paperTitle = (p, lang) => (lang === "en" && p.title_en) || p.title;
function fillPaperSelect(keep) {
  const sel = $("paper");
  keep = keep ?? sel.value;
  sel.innerHTML = "";
  const mine = papers.filter((p) => p.by_teacher), samples = papers.filter((p) => !p.by_teacher);
  for (const [label, list] of [["Your papers", mine], ["Sample papers", samples]]) {
    if (!list.length) continue;
    const g = el("optgroup", { label });
    for (const p of list) g.append(el("option", taProps(paperTitle(p, radio("lang")), { value: p.id }), `${paperTitle(p, radio("lang"))} · ${p.items ?? p.questions} questions` + (p.minutes ? ` · ${p.minutes} min` : "")));
    sel.append(g);
  }
  if (!papers.length) sel.append(el("option", { value: "" }, "No question papers yet"));
  if (keep && papers.some((p) => p.id === keep)) sel.value = keep;
  paperChanged();
}
function paperChanged() {
  const p = papers.find((x) => x.id === $("paper").value);
  const langs = p ? p.langs || ["ta"] : ["ta", "en"];
  for (const r of $$('input[name="lang"]')) r.disabled = !langs.includes(r.value);
  if (!langs.includes(radio("lang"))) setRadio("lang", langs[0]);
  $("paper-help").textContent = p && langs.length === 1
    ? `This paper is only in ${langs[0] === "en" ? "English" : "Tamil"}.` : "";
  updateTime();
}
function updateTime() {
  const p = papers.find((x) => x.id === $("paper").value);
  const exam = radio("mode") === "exam";
  $("extra-row").hidden = !exam || !(p && p.minutes);
  $("extra-label").textContent = radio("who") === "one" ? "Extra time for this student (minutes)" : "Extra time for every student (minutes)";
  const extra = Math.max(0, Number($("extra").value || 0));
  $("time-hint").textContent = !p || !p.minutes ? ""
    : `Total time: ${p.minutes} + ${extra} = ${p.minutes + extra} minutes. The clock starts when the student starts.`;
}
function whoChanged() {
  const who = radio("who"), cls = who !== "one";
  showJoin();
  $("one-box").hidden = cls;
  $("class-box").hidden = !cls;
  $("how-one").hidden = who !== "one";
  $("how-class").hidden = who !== "class";
  $("how-list").hidden = who !== "list";
  $("list-help").hidden = who !== "list";
  updateStartLabel();
  updateTime();
}
function updateStartLabel() {
  const n = classNames().length;
  if (radio("who") === "list") {
    $("start").textContent = "Publish to the exam list";
    $("cls-count").textContent = n ? `${n} student${n === 1 ? "" : "s"} can check in.` : "No names: anyone can check in under the name they say.";
    return;
  }
  $("start").textContent = radio("who") === "class"
    ? (n ? `Make exam codes for ${n} student${n === 1 ? "" : "s"}` : "Make exam codes")
    : "Start the exam on this computer";
  $("cls-count").textContent = n ? `${n} student${n === 1 ? "" : "s"}. The list is saved for next time when you start.`
    : "The list is saved for next time when you start.";
}
function examSettings() {
  return {
    paper_id: $("paper").value, lang: radio("lang"), mode: radio("mode"), readback: radio("readback"),
    extra_minutes: radio("mode") === "exam" ? Math.min(240, Math.max(0, Number($("extra").value || 0))) : 0,
    ...(cfg && cfg.talk ? { talk: $("talk-on").checked } : {}),
  };
}
function examError(msg, field) {
  $("exam-err").textContent = msg;
  if (field) { field.setAttribute("aria-invalid", "true"); field.focus(); }
}
$("exam-form").addEventListener("input", (e) => { e.target.removeAttribute("aria-invalid"); $("exam-err").textContent = ""; });

async function startExam(e) {
  e.preventDefault();
  $("exam-err").textContent = "";
  if (!$("paper").value) return examError("Choose a question paper first. You can make one under Question papers.", $("paper"));
  const x = Number($("extra").value || 0);
  if (radio("mode") === "exam" && (!Number.isFinite(x) || x < 0 || x > 240)) return examError("Extra time should be a number of minutes from 0 to 240.", $("extra"));
  if (radio("who") === "class") return startClass();
  if (radio("who") === "list") return publishExam();
  try {
    const s = await api("/api/setup", { ...examSettings(), student: $("student").value.trim(), roll: $("roll").value.trim() });
    location.href = `/?session=${s.id}&k=${encodeURIComponent(s.token)}`;
    await new Promise(() => {});  // keep the button disabled while the student's screen opens
  } catch (err) {
    examError("The exam did not start. " + err.message);
  }
}

// a whole class
let classes = [];
async function loadClasses(keep) {
  try { classes = await api("/api/classes"); } catch (_) { classes = []; }
  const sel = $("cls");
  sel.length = 1;
  for (const c of classes) sel.append(el("option", { value: c.id }, `${c.name} (${c.students.length} students)`));
  sel.value = keep && classes.some((c) => c.id === keep) ? keep : "";
  pickClass(false);
}
function pickClass(fill = true) {
  const c = classes.find((x) => x.id === $("cls").value);
  if (fill) {
    $("cls-name").value = c ? c.name : "";
    $("cls-names").value = c ? c.students.join("\n") : "";
  }
  $("cls-del").hidden = !c;
  $("cls-name-row").hidden = !!c;
  updateStartLabel();
}
const classNames = () => $("cls-names").value.split("\n").map((x) => x.trim()).filter(Boolean);
async function deleteClass() {
  const c = classes.find((x) => x.id === $("cls").value);
  if (!c || !await confirmDo(`Delete the class list “${c.name}”?`, "Only the list of names is deleted. Answer papers are kept.", "Delete list")) return;
  try {
    await api(`/api/classes/${c.id}`, undefined, "DELETE");
    await loadClasses();
    pickClass();
    toast("Class list deleted.");
  } catch (e) { toast("Not deleted. " + e.message, true); }
}
let lastCodes = [];
let lastSitting = null;
const madeFor = {};  // class|paper -> time codes were made (this page only)
async function startClass() {
  const names = classNames();
  const existing = classes.find((x) => x.id === $("cls").value);
  const name = existing ? existing.name : $("cls-name").value.trim();
  if (!names.length) return examError("Type the students' names, one on each line.", $("cls-names"));
  if (!name) return examError("Give the class a name, for example Class 10 A.", $("cls-name"));
  const same = names.length - new Set(names.map((x) => x.toLowerCase())).size;
  const p = papers.find((x) => x.id === $("paper").value);
  const changed = existing && existing.students.join("\n") !== names.join("\n");
  const again = madeFor[name + "|" + $("paper").value];
  if (!await dialog({
    title: again ? `Codes for ${name} were already made` : `Make exam codes for ${names.length} students?`,
    body: [again ? `You made codes for this class and paper at ${again}. Making them again gives every student a second answer paper. The first codes keep working.` : null,
      el("p", {}, "Paper: ", el("span", taProps(paperTitle(p, radio("lang"))), paperTitle(p, radio("lang"))), "."),
      same ? `${same} name${same === 1 ? " appears" : "s appear"} twice; the second gets “(2)” after the name.` : null,
      changed ? `You changed the names. The saved list “${existing.name}” stays as it was; these names are used only now.` : null].filter(Boolean),
    ok: again ? "Make new codes anyway" : "Make the codes",
  })) return;
  try {
    // a new list is kept for next time; a saved list is never changed from here
    let keep = existing && existing.id;
    if (!existing) {
      try { keep = (await api("/api/classes", { name, students: names })).id; }
      catch (err) { toast("The codes are made, but the class list was not saved: " + err.message, true); }
    }
    const r = await api("/api/class-start", { ...examSettings(), students: names, class_name: name });
    lastCodes = r.sessions;
    lastSitting = r.sitting;
    madeFor[name + "|" + $("paper").value] = new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    const grid = $("code-grid");
    grid.innerHTML = "";
    for (const x of lastCodes) grid.append(el("div", { class: "code-card" }, el("div", { class: "who" }, x.student), el("div", { class: "code" }, x.code)));
    $("codes-h").textContent = `Exam codes for ${name} are ready`;
    $("codes-follow").hidden = !lastSitting;
    $("codes").hidden = false;
    $("codes").focus();
    $("codes").scrollIntoView({ behavior: "smooth", block: "start" });
    await loadClasses(keep);
    loadSittings(true).then(() => loadSessions()).catch(() => {});
  } catch (e) { examError("The codes were not made. " + e.message); }
}
// the exam list: exams the students pick on /exams by voice
async function publishExam() {
  const names = classNames();
  const existing = classes.find((x) => x.id === $("cls").value);
  const name = existing ? existing.name : $("cls-name").value.trim();
  if (names.length && !name) return examError("Give the class a name, for example Class 10 A, or clear the names to let anyone check in.", $("cls-name"));
  const p = papers.find((x) => x.id === $("paper").value);
  const same = names.length - new Set(names.map((x) => x.toLowerCase())).size;
  if (!await dialog({
    title: "Put this exam on the exam list?",
    body: [el("p", {}, "Paper: ", el("span", taProps(paperTitle(p, radio("lang"))), paperTitle(p, radio("lang"))), ` (${radio("lang") === "en" ? "English" : "Tamil"}).`),
      names.length ? `Only the ${plural(names.length, "student", "students")} of ${name} can check in.` : "Anyone can check in, under the name they say.",
      same ? `${same} name${same === 1 ? " appears" : "s appear"} twice; the second gets “(2)” after the name.` : null,
      "Every laptop that opens the exam list hears it until you close it."].filter(Boolean),
    ok: "Publish",
  })) return;
  try {
    let keep = existing && existing.id;
    if (names.length && !existing) {
      try { keep = (await api("/api/classes", { name, students: names })).id; }
      catch (err) { toast("The exam is on the list, but the class list was not saved: " + err.message, true); }
    }
    await api("/api/exams", { ...examSettings(), students: names, class_name: name });
    await loadClasses(keep);
    await loadPublished();
    toast("The exam is on the exam list.");
    $("published").focus();
    $("published").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { examError("The exam was not published. " + e.message); }
}
let published = [];
const examsUrl = () => (joinUrl() || `http://<this computer's Wi-Fi address>:${location.port || 3000}/join`).replace(/\/join$/, "/exams");
function pubCount(c) {
  if (!c) return "";
  const parts = [c.joined && `${c.joined} checked in`, c.ready && `${c.ready} ready`, c.started && `${c.started} starting`,
    c.writing && `${c.writing} writing`, c.submitted && `${c.submitted} submitted`].filter(Boolean);
  return parts.length ? parts.join(" · ") : "Nobody has checked in yet";
}
async function loadPublished() {
  let list;
  try { list = await api("/api/exams?all=1"); } catch (_) { return; }
  published = list;
  $("published").hidden = !list.length;
  const ul = $("pub-list");
  const keep = ul.contains(document.activeElement) ? document.activeElement.getAttribute("aria-label") : null;
  let n = 0;
  ul.replaceChildren(...list.map((x) => {
    const live = x.open && !x.missing;
    const num = live ? ++n : null;
    const title = x.title || x.paper_id;
    const meta = [x.lang === "en" ? "English" : "Tamil", x.mode === "exam" ? (x.minutes ? `${x.minutes} min exam` : "Exam") : "Practice",
      x.questions ? plural(x.questions, "question", "questions") : null,
      x.students && x.students.length ? `${x.class_name || "Class list"}: ${plural(x.students.length, "student", "students")}` : "Anyone can check in"].filter(Boolean).join(" · ");
    const acts = el("div", { class: "pacts" },
      el("button", { type: "button", class: "btn small", "aria-label": `Follow ${title} under Answer papers`, onclick: () => followSitting(x.id).catch((e) => toast(e.message, true)) }, "Follow"),
      el("button", { type: "button", class: "btn small", "aria-label": `${x.open ? "Close" : "Open again"}: ${title}`,
        onclick: (e) => busy(e.currentTarget, () => setPublished(x, !x.open)) }, x.open ? "Close" : "Open again"),
      el("button", { type: "button", class: "btn small danger", "aria-label": `Remove ${title} from the list`,
        onclick: (e) => busy(e.currentTarget, () => removePublished(x)) }, "Remove"));
    const where = x.missing ? "The paper was deleted or no longer has this language, so students do not hear this exam."
      : (x.open ? `Number ${num} on the list` : "Closed: students do not hear it") + " · " + meta;
    return el("li", { class: "pub-item" + (live ? "" : " closed") },
      el("span", { class: "pnum", "aria-hidden": "true" }, num ? String(num) : "–"),
      el("div", { class: "pmain" },
        el("div", { class: "ptitle", ...taProps(title) }, title),
        el("p", { class: "pmeta" }, where),
        el("p", { class: "pmeta" }, pubCount(x.count))),
      acts);
  }));
  for (const u of $$(".exams-url")) u.textContent = examsUrl();
  if (keep) ul.querySelector(`[aria-label="${CSS.escape(keep)}"]`)?.focus();
}
async function setPublished(x, open) {
  try {
    await api(`/api/exams/${x.id}/open`, { open });
    await loadPublished();
    toast(open ? "The exam is on the list again." : "Closed. Students already writing carry on.");
  } catch (e) { toast((open ? "Not opened. " : "Not closed. ") + e.message, true); }
}
async function removePublished(x) {
  if (!await confirmDo(`Remove “${x.title || x.paper_id}” from the exam list?`, "Students can no longer pick it. Answer papers already written are kept under Answer papers.", "Remove")) return;
  try {
    await api(`/api/exams/${x.id}`, undefined, "DELETE");
    await loadPublished();
    toast("Removed from the exam list.");
  } catch (e) { toast("Not removed. " + e.message, true); }
}
// The address students' laptops open. A teacher's own typed address wins, then the one the server found
// (or was given), then the address this page was opened on, unless that is "localhost" (no use to a laptop).
const ADDR_KEY = "ezhuthu:address";
const isLocalHost = () => /^(localhost|127\.|\[::1\])/.test(location.hostname);
function savedAddress() { try { return localStorage.getItem(ADDR_KEY) || ""; } catch (_) { return ""; } }
function joinUrl() {
  const a = savedAddress();
  if (a) return `http://${a}/join`;
  if (cfg.lan_url) return `${cfg.lan_url}/join`;
  if (!isLocalHost()) return `${location.origin}/join`;
  return null;
}
const joinText = () => joinUrl() || `http://<this computer's Wi-Fi address>:${location.port || 3000}/join`;
let addrKeep = false;  // the box stays after a successful save, so the teacher reads the answer
function showJoin() {
  for (const x of $$(".join-url")) x.textContent = joinText();
  const need = joinUrl() === null;
  $("addr-box").hidden = !(radio("who") === "class" && (need || addrKeep));
  $("addr-saved").hidden = !(savedAddress() && !addrKeep) || radio("who") !== "class";
}
const ADDR_OK = /^(\d{1,3}(\.\d{1,3}){3}|[a-z0-9.-]+)(:\d{2,5})?$/;
async function checkAddress() {
  const msg = $("addr-msg");
  const a = $("addr-in").value.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/\/.*$/, "");
  if (!ADDR_OK.test(a)) { msg.textContent = "Type only the address, for example 192.168.1.20."; $("addr-in").focus(); return; }
  const hostport = /:\d+$/.test(a) ? a : `${a}:${location.port || 3000}`;
  msg.textContent = "Checking…";
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 3000);
  try {
    await fetch(`http://${hostport}/healthz`, { mode: "no-cors", signal: ctl.signal, cache: "no-store" });
  } catch (_) {
    msg.textContent = `Nothing answered at http://${hostport}. Check the number and that this computer is on the Wi-Fi.`;
    return;
  } finally { clearTimeout(timer); }
  try { localStorage.setItem(ADDR_KEY, hostport); } catch (_) { /* private window: used for this visit only */ cfg.lan_url = `http://${hostport}`; }
  addrKeep = true;
  msg.textContent = `Saved. Student laptops open http://${hostport}/join. This computer answers there; the laptops must be on the same Wi-Fi.`;
  showJoin();
}

// ---------------------------------------------------------------- 2. question papers: the list
function paperCard(p) {
  const langs = (p.langs || ["ta"]).map((l) => (l === "en" ? "English" : "Tamil")).join(" and ");
  const use = el("button", { type: "button", class: "btn small", "aria-label": `Use ${p.title} for an exam`, onclick: () => { fillPaperSelect(p.id); showTab("exam"); $("paper").focus(); } }, "Use for an exam");
  const actions = [use];
  if (p.by_teacher) actions.unshift(el("button", { type: "button", class: "btn small", "aria-label": `Edit ${p.title}`, onclick: () => openEditor(p.id) }, "Edit"));
  if (cfg.paper_builder) actions.push(el("button", { type: "button", class: "btn small", "aria-label": `Make a copy of ${p.title} to change`, onclick: () => openEditor(p.id, true) }, "Make a copy"));
  actions.push(el("button", { type: "button", class: "btn small", "aria-label": `Print ${p.title}`, onclick: () => printPaper(p) }, "Print"));
  if (p.by_teacher) actions.push(el("button", { type: "button", class: "link danger", "aria-label": `Delete ${p.title}`, onclick: () => deletePaper(p.id, p.title) }, "Delete"));
  return el("article", { class: "paper-card" },
    el("h3", taProps(p.title), p.title),
    el("div", { class: "facts" }, el("span", {}, `${p.items ?? p.questions} question${(p.items ?? p.questions) === 1 ? "" : "s"}`),
      el("span", {}, p.minutes ? `${p.minutes} minutes` : "No time limit"), el("span", {}, langs)),
    el("div", { class: "card-actions" }, ...actions));
}
function drawPaperList() {
  const mine = papers.filter((p) => p.by_teacher), samples = papers.filter((p) => !p.by_teacher);
  $("my-papers").replaceChildren(...(mine.length ? mine.map(paperCard)
    : [el("div", { class: "empty-card" }, el("p", {}, "You have not made a question paper yet. Press “+ New question paper” to make one, or paste one you already have."),
      cfg.paper_builder ? el("button", { type: "button", class: "btn primary", onclick: () => openEditor() }, "+ New question paper") : null) ]));
  $("sample-papers").replaceChildren(...samples.map(paperCard));
}
async function loadPapers(keep) {
  papers = await api("/api/papers");
  fillPaperSelect(keep);
  drawPaperList();
  fillMarksSelect();
}
function fillMarksSelect() {
  const ml = $("mlpaper");
  const k = ml.value;
  ml.length = 1;
  for (const p of papers) ml.append(el("option", taProps(p.title, { value: p.id }), `${p.title} (a column for each question)`));
  if (sittings.length) {
    const g = el("optgroup", { label: "One class exam" });
    for (const s of sittings) g.append(el("option", { value: "s:" + s.id }, sittingLabel(s)));
    ml.append(g);
  }
  ml.value = [...ml.options].some((o) => o.value === k) ? k : "";
  $("marks-print").disabled = !ml.value;
}
// "paper_id=..." or "sitting=..." for the mark list the teacher chose
const marksQuery = (v) => (v.startsWith("s:") ? "sitting=" + encodeURIComponent(v.slice(2)) : "paper_id=" + encodeURIComponent(v));
async function printPaper(p) {
  const langs = p.langs || ["ta"];
  const lang = el("select", { id: "print-lang", "aria-label": "Language" },
    ...langs.map((l) => el("option", { value: l }, l === "en" ? "English" : "Tamil")));
  if (langs.includes(radio("lang"))) lang.value = radio("lang");
  const key = el("input", { type: "checkbox", id: "print-key" });
  const ok = await dialog({
    title: `Print “${p.title}”`,
    body: [
      "Opens the question paper ready to print, for the invigilator to follow along or for the school's file.",
      langs.length > 1 ? el("label", { class: "field-inline" }, "Language ", lang) : null,
      el("label", { class: "check" }, key, " Include the answers (only for teachers: keep this copy away from students)"),
    ].filter(Boolean),
    ok: "Open to print", cancel: "Cancel",
  });
  if (!ok) return;
  window.open(`/paper/${encodeURIComponent(p.id)}/print?lang=${lang.value || langs[0]}${key.checked ? "&answers=1" : ""}`, "_blank", "noopener");
}
async function deletePaper(id, title) {
  if (!await confirmDo(`Delete “${title}”?`, "Students who already took this paper keep their answer papers.", "Delete paper")) return false;
  try {
    await api(`/api/papers/${id}`, undefined, "DELETE");
    await loadPapers();
    toast(`“${title}” deleted.`);
    return true;
  } catch (e) { toast("Not deleted. " + e.message, true); return false; }
}

// ---------------------------------------------------------------- 2. question papers: the editor
// The form is the paper. A pasted paper is first turned into questions for the form, then the
// teacher checks and corrects it before saving.
const KINDS = [["blank", "Fill in the blank"], ["choose", "Choose the answer"], ["match", "Match the following"], ["short", "Short answer"], ["long", "Long answer"]];
const DEFAULT_MARKS = { blank: 1, choose: 1, short: 2, long: 5, match: 1 };
const LETTERS = "ABCDEF";
let PQ = [];
let editingId = null;
let dirty = false;

const blankQ = (type = "short") => ({ type, text: "", marks: DEFAULT_MARKS[type], options: type === "choose" ? ["", "", "", ""] : [],
  correct: type === "match" ? [null, null] : null, accept: [], key_terms: [], model_answer: "",
  left: type === "match" ? ["", ""] : [], right: type === "match" ? ["", ""] : [] });

function readForm() {  // the DOM into PQ (the form is re-drawn from PQ after structural changes)
  $$("#pqs fieldset.pq").forEach((fs, i) => {
    const q = PQ[i];
    if (!q) return;
    q.text = fs.querySelector(".pq-text").value;
    q.marks = fs.querySelector(".pq-marks").value;
    if (q.type === "blank") q.accept = fs.querySelector(".pq-accept").value.split(",").map((x) => x.trim()).filter(Boolean);
    if (q.type === "choose") {
      q.options = $$(".pq-opt", fs).map((x) => x.value);
      const r = fs.querySelector(".pq-correct:checked");
      q.correct = r ? Number(r.value) : null;
    }
    if (q.type === "match") {
      q.left = $$(".pq-left", fs).map((x) => x.value);
      q.right = $$(".pq-right", fs).map((x) => x.value);
      q.correct = $$(".pq-match", fs).map((x) => (x.value === "" ? null : Number(x.value)));
    }
    if (q.type === "short" || q.type === "long") {
      q.key_terms = fs.querySelector(".pq-keys").value.split(",").map((x) => x.trim()).filter(Boolean);
      q.model_answer = fs.querySelector(".pq-model").value;
    }
  });
}

// one icon family: 20px, 1.75 stroke, round caps
const ICONS = {
  up: '<path d="M10 15V5M5.5 9.5 10 5l4.5 4.5"/>',
  down: '<path d="M10 5v10M5.5 10.5 10 15l4.5-4.5"/>',
  remove: '<path d="M6 6l8 8M14 6l-8 8"/>',
  trash: '<path d="M4 6h12M8 6V4.5h4V6M6 6l.7 9.5h6.6L14 6"/>',
};
function icon(name) {
  const span = document.createElement("span");
  span.className = "ico";
  span.setAttribute("aria-hidden", "true");
  span.innerHTML = `<svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`;
  return span;
}
function iconBtn(label, name, fn, disabled) {
  return el("button", { type: "button", class: "icon-btn" + (name === "trash" || name === "remove" ? " danger" : ""), "aria-label": label, title: label, disabled: !!disabled,
    onclick: () => { readForm(); dirty = true; fn(); } }, icon(name));
}

function drawForm(focus) {
  const box = $("pqs");
  box.innerHTML = "";
  PQ.forEach((q, i) => {
    const n = i + 1;
    const kind = el("select", { class: "pq-kind" }, ...KINDS.map(([v, t]) => el("option", { value: v, selected: q.type === v }, t)));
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
    const tools = el("div", { class: "pq-tools" },
      iconBtn(`Move question ${n} up`, "up", () => { [PQ[i - 1], PQ[i]] = [PQ[i], PQ[i - 1]]; drawForm(`#pq${i - 1} .pq-text`); }, i === 0),
      iconBtn(`Move question ${n} down`, "down", () => { [PQ[i + 1], PQ[i]] = [PQ[i], PQ[i + 1]]; drawForm(`#pq${i + 1} .pq-text`); }, i === PQ.length - 1),
      iconBtn(`Delete question ${n}`, "trash", async () => {
        if ((PQ[i].text || "").trim() && !await confirmDo(`Delete question ${n}?`, null, "Delete question")) return;
        PQ.splice(i, 1);
        drawForm();
        toast(`Question ${n} deleted.`);
      }));
    const fs = el("fieldset", { class: "pq", id: `pq${i}` },
      el("legend", {}, el("span", { class: "pq-num" }, `Question ${n}`)),
      el("div", { class: "pq-head" },
        el("div", {}, el("label", { for: `pq${i}-kind` }, "Kind of question"), Object.assign(kind, { id: `pq${i}-kind` })),
        el("div", {}, el("label", { for: `pq${i}-marks` }, q.type === "match" ? "Marks for each pair" : "Marks"),
          el("input", { class: "pq-marks", id: `pq${i}-marks`, type: "number", min: 1, max: 100, inputmode: "numeric", value: q.marks ?? "" })),
        tools),
      el("label", { for: `pq${i}-text` }, q.type === "blank" ? "Question (type ____ where the blank is)"
        : q.type === "match" ? "Instruction (optional)" : "Question"),
      el("textarea", { class: "pq-text", id: `pq${i}-text`, rows: 2, value: q.text || "",
        placeholder: q.type === "blank" ? "The gas we breathe in is ____." : q.type === "match" ? "Match the inventors with their inventions." : "" }));
    if (q.type === "blank") {
      fs.append(el("label", { for: `pq${i}-acc` }, "Correct answer ", el("span", { class: "hint" }, "(more than one? separate with commas, e.g. oxygen, ", el("span", { lang: "ta" }, "ஆக்சிஜன்"), ")")),
        el("input", { class: "pq-accept", id: `pq${i}-acc`, value: (q.accept || []).join(", ") }));
    } else if (q.type === "choose") {
      const ol = el("ol", { class: "pq-opts" });
      q.options.forEach((o, k) => {
        ol.append(el("li", {}, el("div", { class: "pq-row-opt" },
          el("span", { class: "let", "aria-hidden": "true" }, LETTERS[k]),
          el("input", { class: "pq-opt", value: o, "aria-label": `Question ${n}, option ${LETTERS[k]}`, placeholder: `Option ${LETTERS[k]}` }),
          el("label", { class: "pq-ok" }, el("input", { type: "radio", class: "pq-correct", name: `pq-correct-${i}`, value: k, checked: q.correct === k }),
            "Correct", el("span", { class: "sr-only" }, ` answer: option ${LETTERS[k]}`)),
          iconBtn(`Remove option ${LETTERS[k]}`, "remove", () => {
            q.options.splice(k, 1);
            if (q.correct === k) q.correct = null; else if (q.correct > k) q.correct--;
            drawForm(`#pq${i} .pq-add-opt`);
          }, q.options.length <= 2))));
      });
      fs.append(el("p", { class: "pq-label" }, "Options ", el("span", { class: "hint" }, "(tick the correct one)")), ol,
        el("button", { type: "button", class: "btn small pq-add-opt", disabled: q.options.length >= 6,
          onclick: () => { readForm(); q.options.push(""); drawForm(`#pq${i} .pq-opts li:last-child .pq-opt`); } }, "+ Add an option"));
    } else if (q.type === "match") {
      const right = el("ol", { class: "pq-opts" });
      q.right.forEach((o, k) => {
        right.append(el("li", {}, el("div", { class: "pq-row-opt" },
          el("span", { class: "let", "aria-hidden": "true" }, LETTERS[k]),
          el("input", { class: "pq-right", value: o, "aria-label": `Question ${n}, right item ${LETTERS[k]}` }),
          iconBtn(`Remove right item ${LETTERS[k]}`, "remove", () => {
            q.right.splice(k, 1);
            q.correct = q.correct.map((c) => (c === k ? null : c > k ? c - 1 : c));
            drawForm(`#pq${i} .pq-add-right`);
          }, q.right.length <= q.left.length))));
      });
      const left = el("ol", { class: "pq-opts" });
      q.left.forEach((o, k) => {
        const sel = el("select", { class: "pq-match", "aria-label": `Question ${n}, item ${k + 1}: its match` },
          el("option", { value: "", selected: !Number.isInteger(q.correct[k]) }, "Matches…"),
          ...q.right.map((r, j) => el("option", { value: j, selected: q.correct[k] === j }, `${LETTERS[j]}  ${r}`)));
        left.append(el("li", {}, el("div", { class: "pq-row-opt" },
          el("span", { class: "let", "aria-hidden": "true" }, String(k + 1)),
          el("input", { class: "pq-left", value: o, "aria-label": `Question ${n}, left item ${k + 1}` }), sel,
          iconBtn(`Remove left item ${k + 1}`, "remove", () => { q.left.splice(k, 1); q.correct.splice(k, 1); drawForm(`#pq${i} .pq-add-left`); }, q.left.length <= 2))));
      });
      fs.append(el("div", { class: "pq-cols" },
        el("div", { class: "pq-block" }, el("p", { class: "pq-label" }, "Left column ", el("span", { class: "hint" }, "(each item and its match)")), left,
          el("button", { type: "button", class: "btn small pq-add-left", disabled: q.left.length >= 6, onclick: () => {
            readForm(); q.left.push(""); q.correct.push(null); if (q.right.length < q.left.length) q.right.push("");
            drawForm(`#pq${i} .pq-left:last-of-type`);
            const ls = $$(`#pq${i} .pq-left`); ls[ls.length - 1].focus();
          } }, "+ Add a row")),
        el("div", { class: "pq-block" }, el("p", { class: "pq-label" }, "Right column ", el("span", { class: "hint" }, "(the choices, as on your paper)")), right,
          el("button", { type: "button", class: "btn small pq-add-right", disabled: q.right.length >= 6, onclick: () => {
            readForm(); q.right.push(""); drawForm(); const rs = $$(`#pq${i} .pq-right`); rs[rs.length - 1].focus();
          } }, "+ Add a choice"))));
      fs.addEventListener("input", (ev) => {  // keep the "matches…" lists in step with the right column
        if (!ev.target.classList.contains("pq-right")) return;
        const j = $$(".pq-right", fs).indexOf(ev.target);
        $$(".pq-match", fs).forEach((s) => { if (s.options[j + 1]) s.options[j + 1].textContent = `${LETTERS[j]}  ${ev.target.value}`; });
      });
    } else {
      fs.append(el("label", { for: `pq${i}-keys` }, "Key points to look for ", el("span", { class: "hint" }, "(optional, only you see these; separate with commas)")),
        el("input", { class: "pq-keys", id: `pq${i}-keys`, value: (q.key_terms || []).join(", ") }),
        el("label", { for: `pq${i}-model` }, "Model answer ", el("span", { class: "hint" }, "(optional, only you see this)")),
        el("textarea", { class: "pq-model", id: `pq${i}-model`, rows: 2, value: q.model_answer || "" }));
    }
    box.append(fs);
  });
  if (!PQ.length) box.append(el("div", { class: "empty-card" }, "No questions yet. Add one below, or paste a paper above."));
  summarise();
  if (focus) { const f = document.querySelector(focus); if (f) f.focus(); }
}
function summarise() {
  const marks = PQ.reduce((a, q) => a + (Number(q.marks) || 0) * (q.type === "match" ? (q.left || []).length : 1), 0);
  $("q-summary").textContent = PQ.length ? `· ${PQ.length} question${PQ.length === 1 ? "" : "s"}, ${marks} mark${marks === 1 ? "" : "s"}` : "";
}

function addQuestion(type) {
  readForm();
  dirty = true;
  PQ.push(blankQ(type));
  drawForm(`#pq${PQ.length - 1} .pq-text`);
  $(`pq${PQ.length - 1}`).scrollIntoView({ behavior: "smooth", block: "center" });
}

// messages: a box at the top, and the error shown on the question it belongs to
function notice(msg, kind = "", notes = []) {
  const m = $("pmsg");
  m.className = "notice" + (kind ? " " + kind : "");
  m.replaceChildren(el("p", {}, msg));
  if (notes.length) m.append(el("ul", {}, ...notes.map((x) => el("li", {}, /^question \d+/i.test(x)
    ? el("button", { type: "button", class: "link", onclick: () => focusQuestionIn(x) }, x) : x))));
  m.hidden = !msg;
}
function clearQuestionErrors() {
  $$("#pqs .pq-err").forEach((x) => x.remove());
  $$("#pqs .has-error").forEach((x) => x.classList.remove("has-error"));
}
function markQuestion(message) {
  const k = /question (\d+)/i.exec(message);
  const fs = k && $(`pq${Number(k[1]) - 1}`);
  if (!fs) return false;
  fs.classList.add("has-error");
  fs.append(el("p", { class: "pq-err" }, message.replace(/^question \d+\s*(\([^)]*\))?\s*:?\s*/i, "").replace(/^./, (c) => c.toUpperCase())));
  return true;
}
function focusQuestionIn(message) {  // "question 3: …" → put the cursor in the right box of question 3
  const k = /question (\d+)/i.exec(message);
  const fs = k && $(`pq${Number(k[1]) - 1}`);
  if (!fs) return;
  const m = message.toLowerCase();
  const pick = [[/matching item|same match/, ".pq-match"], [/items on the left/, ".pq-left"], [/items on the right/, ".pq-right"],
    [/correct option|which option is correct/, ".pq-correct"], [/answer for the blank/, ".pq-accept"],
    [/options?\b/, ".pq-opt"], [/marks/, ".pq-marks"]].find(([re]) => re.test(m));
  const f = pick && (pick[1] === ".pq-match" ? $$(".pq-match", fs).find((s) => s.value === "") || fs.querySelector(".pq-match") : fs.querySelector(pick[1]));
  fs.scrollIntoView({ behavior: "smooth", block: "center" });
  (f || fs.querySelector(".pq-text") || fs).focus({ preventScroll: true });
}

function paperBody() {
  for (const x of ["ptitle", "pminutes"]) $(x).removeAttribute("aria-invalid");
  if (!$("ptitle").value.trim()) { $("ptitle").setAttribute("aria-invalid", "true"); $("ptitle").focus(); throw new Error("Give the paper a title."); }
  const mins = $("pminutes");
  if (mins.validity.badInput || (mins.value && !mins.checkValidity())) {
    mins.setAttribute("aria-invalid", "true"); mins.focus();
    throw new Error("Time allowed should be a number of minutes from 1 to 300, or leave it empty for no limit.");
  }
  readForm();
  if (!PQ.length) throw new Error("Add at least one question.");
  PQ.forEach((q, i) => {
    if (q.type === "blank" && (q.text || "").trim() && !/_{2,}|\.{3,}|\bblank\b|கோடிட்ட/i.test(q.text))
      throw new Error(`question ${i + 1}: show where the blank is by typing ____ (four underscores) in the question.`);
  });
  return {
    title: $("ptitle").value.trim(), lang: radio("plang"), minutes: Number(mins.value) || null,
    questions: PQ.map((q) => ({ ...q, marks: q.marks === "" ? null : Number(q.marks) })),
    replace: editingId,
  };
}
function showPreview(lines) {
  $("pview").replaceChildren(...lines.map((l) => el("li", {}, l)));
  $("preview").hidden = !lines.length;
}
function problem(e) {
  clearQuestionErrors();
  const onQ = markQuestion(e.message);
  notice(onQ ? "Please fix the question marked in red, then try again." : e.message, "bad");
  if (onQ) focusQuestionIn(e.message);
}

async function openEditor(id, copy = false) {
  editingId = copy ? null : id || null;
  dirty = false;
  clearQuestionErrors();
  notice("");
  showPreview([]);
  $("paste-body").hidden = true;
  $("paste-toggle").setAttribute("aria-expanded", "false");
  $("ppastetext").value = "";
  $("pdelete").hidden = !id || copy;
  $("editor-h").textContent = copy ? "Copy of a question paper" : id ? "Edit question paper" : "New question paper";
  if (!id) {
    $("ptitle").value = $("pminutes").value = "";
    setRadio("plang", radio("lang") || "ta");
    PQ = [blankQ("blank")];
  } else {
    try {
      const d = await api(`/api/papers/${id}/source` + (copy ? `?lang=${radio("lang") || "ta"}` : ""));
      $("ptitle").value = copy ? `Copy of ${d.title}`.slice(0, 120) : d.title;
      $("pminutes").value = d.minutes || ""; setRadio("plang", d.lang);
      PQ = d.questions || [];
      notice(copy ? "This is your own copy. Change what you like and press Save; the original paper stays as it was."
        : "Students who already took this paper keep the old version. Your changes apply to new exams.");
      if (copy) dirty = true;
    } catch (e) { return toast("Could not open the paper. " + e.message, true); }
  }
  drawForm();
  $("papers-list").hidden = true;
  $("editor").hidden = false;
  window.scrollTo(0, 0);
  $("ptitle").focus();
}
async function closeEditor() {
  if (dirty && !await confirmDo("Leave without saving?", "Your changes to this paper will be lost.", "Leave without saving")) return;
  dirty = false;
  $("editor").hidden = true;
  $("papers-list").hidden = false;
  window.scrollTo(0, 0);
}
async function fromPaste() {
  const text = $("ppastetext").value;
  if (!text.trim()) { $("ppastetext").focus(); return notice("Paste the paper into the box first.", "warn"); }
  readForm();
  if (PQ.some((q) => (q.text || "").trim()) && !await confirmDo("Replace the questions?", "The questions already in the form will be replaced by the pasted paper.", "Replace", false)) return;
  try {
    const r = await api("/api/papers/parse", { text, lang: radio("plang"), kind: "paste" });
    PQ = r.questions;
    drawForm();
    clearQuestionErrors();
    for (const x of r.notes) markQuestion(x);
    const needs = r.notes.filter((x) => !/^\d+ questions? (was|were) found/.test(x));
    $("paste-body").hidden = true;
    $("paste-toggle").setAttribute("aria-expanded", "false");
    notice(`We found ${PQ.length} question${PQ.length === 1 ? "" : "s"}.` + (needs.length ? " A few still need something from you:" : " Check each one against your paper, then save:"),
      needs.length ? "warn" : "", r.notes);
    dirty = true;
    $("pmsg").focus();
  } catch (e) { notice("We could not read that paper. " + e.message, "bad"); }
}
const UPLOAD_MAX = 10 * 1024 * 1024;
async function fromFile() {
  const input = $("pfile");
  const f = input.files[0];
  if (!f) return;
  try {
    if (f.size > UPLOAD_MAX) return notice("The file is larger than 10 MB. Upload only the question paper, or paste the questions.", "bad");
    readForm();
    if (PQ.some((q) => (q.text || "").trim()) && !await confirmDo("Replace the questions?", "The questions already in the form will be replaced by the questions in the file.", "Replace", false)) return;
    notice(`Reading “${f.name}”…`);
    let res;
    try {
      res = await fetch(`/api/papers/upload?lang=${radio("plang")}&name=${encodeURIComponent(f.name)}`,
        { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: f });
    } catch (_) {
      return notice("Ezhuthu is not answering. Check that it is still running on the teacher's computer.", "bad");
    }
    const r = await res.json().catch(() => ({}));
    if (!res.ok) return notice("We could not use that file. " + (typeof r.detail === "string" ? r.detail : "Try the .docx or paste the questions."), "bad");
    PQ = r.questions;
    drawForm();
    clearQuestionErrors();
    for (const x of r.notes) markQuestion(x);
    const needs = r.notes.filter((x) => !/^\d+ questions? (was|were) found/.test(x));
    $("paste-body").hidden = true;
    $("paste-toggle").setAttribute("aria-expanded", "false");
    notice(`From “${f.name}”: we found ${PQ.length} question${PQ.length === 1 ? "" : "s"}.` + (needs.length ? " A few still need something from you:" : " Check each one against your paper, then save:"),
      needs.length ? "warn" : "", r.notes);
    dirty = true;
    $("pmsg").focus();
  } finally { input.value = ""; }
}
async function checkPaper() {
  try {
    const r = await api("/api/papers/preview", paperBody());
    clearQuestionErrors();
    showPreview(r.lines);
    notice(`Looks good: ${PQ.length} question${PQ.length === 1 ? "" : "s"}, ${r.marks} mark${r.marks === 1 ? "" : "s"} in all. Read the preview below, then save.`);
    $("preview").scrollIntoView({ behavior: "smooth", block: "start" });
    $("pview").focus({ preventScroll: true });
  } catch (e) { showPreview([]); problem(e); }
}
async function savePaper() {
  try {
    const r = await api("/api/papers", paperBody());
    clearQuestionErrors();
    dirty = false;
    editingId = r.id;  // a second Save updates this paper, never makes a copy
    await loadPapers(r.id).catch(() => {});
    toast(`Saved “${$("ptitle").value.trim()}”. You can now use it for an exam.`);
    $("editor").hidden = true;
    $("papers-list").hidden = false;
    window.scrollTo(0, 0);
  } catch (e) { problem(e); }
}

// ---------------------------------------------------------------- 3. answer papers
const fmt = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
const fmtT = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
// a class exam: every student of one "Make exam codes" press, kept together
let sittings = [];
let sittingsAt = 0;
const sittingLabel = (s) => {
  const d = new Date(s.created * 1000);
  return `${s.class_name || "Class exam"} · ${s.title} · ${fmt.format(d)}, ${fmtT.format(d)} (${s.students})`;
};
async function loadSittings(force = false) {
  if (!force && Date.now() - sittingsAt < 14000) return;
  sittingsAt = Date.now();
  try { sittings = await api("/api/sittings"); } catch (_) { return; }
  const sel = $("sitting");
  const keep = sel.value;
  sel.length = 1;
  for (const s of sittings) sel.append(el("option", { value: s.id }, sittingLabel(s)));
  sel.value = sittings.some((s) => s.id === keep) ? keep : "";
  fillMarksSelect();
}
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
function sittingSummary(rows) {
  const n = { code: 0, laptop: 0, none: 0, lobby: 0, writing: 0, done: 0, mark: 0 };
  for (const r of rows) {
    if (r.integrity === undefined && LOBBY_TEXT[r.lobby]) n.lobby++;
    else if (r.integrity === undefined) { if (r.code) n.code++; else if (r.joined) n.laptop++; else n.none++; }
    else if (r.finished) { n.done++; if (r.to_mark) n.mark++; }
    else n.writing++;
  }
  return [plural(rows.length, "student", "students"),
    n.code && `${plural(n.code, "code", "codes")} not used yet`,
    n.laptop && `${n.laptop} on the laptop, not started`,
    n.none && `${plural(n.none, "student has", "students have")} no working code`,
    n.lobby && `${n.lobby} checked in, not writing yet`,
    n.writing && `${n.writing} writing`,
    n.done && `${n.done} submitted` + (n.mark ? `, ${n.mark} to mark` : "")].filter(Boolean).join(" · ");
}
async function followSitting(id) {
  await loadSittings(true);
  $("sitting").value = sittings.some((s) => s.id === id) ? id : "";
  $("find").value = "";
  setRadio("filter", "all");
  showTab("results");
}
async function showSittingCodes() {
  const id = $("sitting").value;
  const s = sittings.find((x) => x.id === id);
  if (!id) return;
  try {
    const codes = await api(`/api/sittings/${encodeURIComponent(id)}/codes`);
    if (!codes.length) { toast("Every code of this exam has been used."); return; }
    lastCodes = codes;
    const grid = $("code-grid");
    grid.innerHTML = "";
    for (const x of codes) grid.append(el("div", { class: "code-card" }, el("div", { class: "who" }, x.student), el("div", { class: "code" }, x.code)));
    $("codes-h").textContent = `Exam codes not used yet: ${s ? s.class_name || "this class exam" : "this class exam"}`;
    $("codes-follow").hidden = true;
    $("codes").hidden = false;
    showTab("exam");
    $("codes").focus();
    $("codes").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { toast("Could not get the codes. " + e.message, true); }
}
const LOBBY_TEXT = { joined: "Checked in", ready: "Ready, waiting to start", started: "Starting the exam" };
function rowStatus(r) {
  if (r.damaged) return ["File damaged", "bad"];
  if (r.integrity === undefined && LOBBY_TEXT[r.lobby]) return [LOBBY_TEXT[r.lobby], "idle"];
  if (r.integrity === undefined && r.code) return ["Code not used yet", "idle"];
  if (r.integrity === undefined && r.joined) return ["On the laptop, not started", "idle"];
  if (r.integrity === undefined) return ["Not started", "idle"];
  if (!r.integrity) return ["Needs checking", "bad"];
  if (!r.finished && r.paused) return ["Paused", "paused"];
  if (!r.finished) return ["Still writing", "writing"];
  if (r.to_mark) return [`${r.to_mark} answer${r.to_mark === 1 ? "" : "s"} to mark`, "mark"];
  return ["Marked", "done"];
}
// a "More" menu: a button that opens a short list of the rarely needed actions (native <details>: keyboard and screen readers work)
function moreMenu(id, who, items) {
  return el("details", { class: "more-menu", "data-id": id },
    el("summary", { class: "btn small", "aria-label": `More actions for ${who}` }, "More"),
    el("div", { class: "menu" }, ...items));
}
document.addEventListener("click", (e) => {  // a click elsewhere closes an open menu (the focus stays on its item while a dialog is open)
  for (const m of $$("details.more-menu[open]")) if (!m.contains(e.target)) m.open = false;
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  const m = document.querySelector("details.more-menu[open]");
  if (m && !document.querySelector("dialog[open]")) { m.open = false; m.querySelector("summary").focus(); }
});
let loadSeq = 0;
let lastOkAt = 0, staleSaid = false;
const STALE_BOXES = () => [$("updated"), $("live"), document.querySelector("#view-results .table-wrap")];
function listStale(e) {
  const msg = e && e.message ? e.message : "Ezhuthu is not answering.";
  $("updated").textContent = lastOkAt ? `Not updated since ${fmtT.format(new Date(lastOkAt))}. ${msg}` : `Not loaded. ${msg}`;
  for (const x of STALE_BOXES()) x.classList.add("stale");
  if (!lastOkAt) $("rows").replaceChildren(el("tr", {}, el("td", { colSpan: 5, class: "empty" }, `Could not load the answer papers. ${msg}`)));
  if (!staleSaid) { staleSaid = true; toast("The answer papers list is not up to date. " + msg, true); }
}
function listFresh() {
  lastOkAt = Date.now();
  for (const x of STALE_BOXES()) x.classList.remove("stale");
  if (staleSaid) { staleSaid = false; toast("Ezhuthu is answering again. The list is up to date."); }
}
// /teacher?only=<id> (used by the demo stage) lists one answer paper and hides the rest
const ONLY = (new URLSearchParams(location.search).get("only") || "").replace(/[^a-f0-9]/g, "");
async function loadSessions() {
  const tb = $("rows");
  const q = $("find").value.trim();
  await loadSittings();
  const sit = $("sitting").value;
  const mine = ++loadSeq;
  let rows;
  try { rows = await api(`/api/sessions?q=${encodeURIComponent(q)}` + (sit ? `&sitting=${encodeURIComponent(sit)}` : "")); }
  catch (e) { if (mine === loadSeq) listStale(e); return; }
  if (mine !== loadSeq) return;  // a newer load started meanwhile: never draw an older answer over it
  listFresh();
  const total = ONLY ? rows.filter((r) => r.id === ONLY).length : (lastTotal ?? rows.length);
  $("sitting-bar").hidden = !sit;
  if (sit) {
    const sum = sittingSummary(rows);
    if ($("sitting-sum").textContent !== sum) $("sitting-sum").textContent = sum;  // a screen reader hears only a real change
  }
  if (!q && !sit) {  // the badge counts every paper to mark, not only those matching a search
    const toMark = rows.filter((r) => r.finished && r.to_mark).length;
    $("results-badge").hidden = !toMark;
    $("results-badge").textContent = toMark ? String(toMark) : "";
    $("results-badge").title = `${toMark} paper${toMark === 1 ? "" : "s"} to mark`;
  }
  if (ONLY) rows = rows.filter((r) => r.id === ONLY);  // the demo stage shows just its own exam
  const f = radio("filter");
  if (f === "mark") rows = rows.filter((r) => r.damaged || (r.finished && (r.to_mark || !r.integrity)));
  if (f === "writing") rows = rows.filter((r) => !r.finished);
  rows.sort((a, b) => b.created - a.created);
  const countText = (q ? `${total} answer paper${total === 1 ? "" : "s"} for “${q}”` : `${total} answer paper${total === 1 ? "" : "s"}`) +
    (sit ? " in this class exam" : "") + (f !== "all" ? `, ${rows.length} shown` : "") + ".";
  if ($("count").textContent !== countText) $("count").textContent = countText;  // a screen reader hears only a real change
  $("updated").textContent = "Updated " + fmtT.format(new Date());
  const live = viewMode() === "live";
  $("live").hidden = !live;
  document.querySelector("#view-results .table-wrap").hidden = live;
  if (live) { drawLive(rows, sit, q, f); return; }
  const keep = tb.contains(document.activeElement) ? document.activeElement.getAttribute("aria-label") : null;
  const openMenu = (tb.querySelector("details.more-menu[open]") || {}).dataset?.id;  // a menu the teacher has open stays open
  tb.innerHTML = "";
  if (!rows.length) {
    const msg = q ? `No answer papers for “${q}”.` : sit && f === "all" ? "No answer papers in this class exam." : f === "mark" ? "Nothing to mark. Well done!" : f === "writing" ? "Nobody is writing right now."
      : "No answer papers yet. They appear here as soon as a student starts an exam.";
    tb.append(el("tr", {}, el("td", { colSpan: 5, class: "empty" }, msg)));
    return;
  }
  const byId = Object.fromEntries(papers.map((p) => [p.id, p]));
  for (const r of rows) {
    const who = (r.roll && r.name) || (r.roll ? `Roll number ${r.roll}` : r.student) || "No name"; // roll number only (13 Dec): no name
    const d = new Date(r.created * 1000);
    const p = byId[r.paper_id];
    const [st, cls] = rowStatus(r);
    const acts = el("td", { class: "act" });
    if (r.damaged) {
      acts.append(el("button", { type: "button", class: "link danger", "aria-label": `Delete the answer paper of ${who}`, onclick: () => deleteSession(r, who, d) }, "Delete"));
      tb.append(el("tr", {},
        el("td", { class: "c-who" }, el("div", { class: "who" }, who)),
        el("td", { class: "c-paper" }, el("div", {}, "This answer paper's file is damaged. Save a backup copy, then ask for help.")),
        el("td", { class: "c-status" }, el("span", { class: `pill ${cls}` }, st)),
        el("td", { class: "c-marks" }, el("span", { class: "muted" }, "—")),
        acts));
      continue;
    }
    if (r.integrity !== undefined) acts.append(el("a", { class: "btn small" + (r.finished ? " primary" : ""), href: `/sheet/${r.id}`, "aria-label": `Open the answer paper of ${who}` }, r.finished ? "Open" : "View"));
    if (r.integrity !== undefined) acts.append(el("a", { class: "btn small", href: `/print/answer-paper/${r.id}?download=1`, target: "_blank", rel: "noopener",
      "aria-label": `Download the answer sheet of ${who}${r.roll && r.name ? `, roll number ${r.roll}` : ""} as a PDF` }, "Download"));
    const more = [];
    if (!r.finished && r.mode === "exam" && r.minutes && r.started) {
      more.push(r.paused
        ? el("button", { type: "button", class: "menu-item", "aria-label": `Start the clock again for ${who}`, onclick: (e) => busy(e.currentTarget, () => pauseExam(r, who, false)) }, "Resume")
        : el("button", { type: "button", class: "menu-item", "aria-label": `Pause the exam of ${who}`, onclick: (e) => busy(e.currentTarget, () => pauseExam(r, who, true)) }, "Pause"));
    }
    if (!r.finished && !r.sitting) {
      more.push(el("button", { type: "button", class: "menu-item", "aria-label": `Open the exam of ${who} again on this computer`, onclick: (e) => busy(e.currentTarget, () => openAgain(r, who)) }, "Open again"));
    }
    if (!r.finished) more.push(el("button", { type: "button", class: "menu-item", "aria-label": `New exam code for ${who}`, onclick: () => newCode(r, who) }, "New code"));
    more.push(el("button", { type: "button", class: "menu-item danger", "aria-label": `Delete the answer paper of ${who}`, onclick: () => deleteSession(r, who, d) }, "Delete"));
    acts.append(moreMenu(r.id, who, more));
    tb.append(el("tr", {},
      el("td", { class: "c-who" }, el("div", { class: "who" }, r.roll ? (r.name || who) : who),
        r.roll && r.name ? el("div", { class: "sub roll-line" }, `Roll number ${r.roll}`) : null,
        r.code ? el("div", { class: "sub code-line" }, `Code ${r.code}`) : null),
      el("td", { class: "c-paper" }, el("div", p ? taProps(paperTitle(p, r.lang)) : {}, p ? paperTitle(p, r.lang) : (r.title ? `${r.title} (paper deleted)` : "A paper that was deleted")),
        el("div", { class: "sub" }, `${fmt.format(d)}, ${fmtT.format(d)}` + (r.class_name && !sit ? ` · ${r.class_name}` : ""))),
      el("td", { class: "c-status" }, el("span", { class: `pill ${cls}` }, st),
        r.total && !r.finished ? el("div", { class: "sub" }, `${r.answered ?? 0} of ${r.total} answered`) : null,
        !r.finished && r.mode === "exam" && r.minutes && r.started && !r.paused && r.seen_ago >= 90
          ? el("div", { class: "sub warn" }, `No contact from this laptop for ${r.seen_ago < 120 ? "over a minute" : Math.round(r.seen_ago / 60) + " minutes"}. Check its Wi-Fi and that the exam page is open.`) : null),
      el("td", { class: "c-marks" }, r.marks ? el("b", {}, el("span", { class: "m-only" }, "Marks: "), r.marks.replace("/", " / ")) : el("span", { class: "muted" }, "—")),
      acts));
  }
  if (openMenu) { const m = tb.querySelector(`details.more-menu[data-id="${openMenu}"]`); if (m) m.open = true; }
  if (keep) {  // the list was rebuilt: put the keyboard back on the same button
    const again = [...tb.querySelectorAll("[aria-label]")].find((x) => x.getAttribute("aria-label") === keep);
    if (again) again.focus();
  }
}
// ---------------------------------------------------------------- live view: one card for each student
// Only what the server's rows hold: names, positions and times. Never any answer text.
const VIEW_KEY = "ezhuthu:teacher:view";
function viewMode() {
  const r = document.querySelector('input[name="view-mode"]:checked');
  return r ? r.value : "list";
}
function setViewMode(v, remember = true) {
  setRadio("view-mode", v);
  if (remember) { try { localStorage.setItem(VIEW_KEY, v); } catch (_) { /* not remembered */ } }
}
function spokeText(r) {
  const s = r.spoke_ago;
  if (s == null) return ["Has not spoken yet", false];
  if (s < 10) return ["Spoke just now", true];
  if (s < 60) return [`Last spoke ${s} s ago`, false];
  return [`Last spoke ${Math.floor(s / 60)} min ago`, false];
}
// talk mode: how often the student asked the app something, and how often it refused to help
function talkText(t) {
  if (!t.asked) return "Talk mode on · no questions yet";
  return `Asked the app ${t.asked === 1 ? "once" : `${t.asked} times`}` + (t.refused ? ` · ${t.refused} refused` : "");
}
function liveLine(r) {
  if (r.damaged) return rowStatus(r)[0];
  if (r.integrity === false) return rowStatus(r)[0];
  if (r.finished) return "Submitted";
  if (r.integrity === undefined) return rowStatus(r)[0];
  if (r.paused) return "Paused";
  if (r.q != null && r.total) return `Question ${Math.min(r.q + 1, r.total)} of ${r.total}`;
  return rowStatus(r)[0];
}
function timeText(r) {
  if (r.mode !== "exam" || !r.minutes) return "Practice";
  if (r.seconds_left == null) return `${r.minutes} min exam`;
  if (r.seconds_left <= 0) return "Time is up";
  return r.seconds_left < 60 ? "Less than a minute left" : `${Math.ceil(r.seconds_left / 60)} min left`;
}
function liveCard(r) {
  const who = (r.roll && r.name) || (r.roll ? `Roll number ${r.roll}` : r.student) || "No name"; // roll number only (13 Dec): no name
  if (r.damaged) {
    return el("article", { class: "live-card warn", "aria-label": who === "No name" ? "A damaged answer paper" : who },
      el("h2", { class: "lname" }, "A damaged answer paper"), el("p", { class: "lq" }, "File damaged"),
      el("p", { class: "lmeta" }, "Save a backup copy, then ask for help."));
  }
  const noContact = !r.finished && r.mode === "exam" && r.minutes && r.started && !r.paused && r.seen_ago >= 90;
  const [spoke, fresh] = spokeText(r);
  const card = el("article", { class: "live-card" + (noContact || r.integrity === false ? " warn" : r.finished ? " done" : ""), "aria-label": who },
    el("div", { class: "lhead" }, el("h2", { class: "lname" }, who, r.code ? el("span", { class: "lcode" }, r.code) : null),
      liveLine(r) === rowStatus(r)[0] ? null : el("span", { class: `pill ${rowStatus(r)[1]}` }, rowStatus(r)[0])),
    el("p", { class: "lq" }, liveLine(r)),
    r.total ? el("p", { class: "lmeta" }, `${r.answered ?? 0} of ${r.total} answered`) : null,
    el("p", { class: "lmeta" + (fresh ? " fresh" : "") }, spoke),
    r.finished ? null : el("p", { class: "lmeta" }, timeText(r)),
    r.talk ? el("p", { class: "lmeta talk" }, talkText(r.talk)) : null,
    noContact ? el("p", { class: "lmeta warn" }, `No contact from this laptop for ${r.seen_ago < 120 ? "over a minute" : Math.round(r.seen_ago / 60) + " minutes"}. Check its Wi-Fi and that the exam page is open.`) : null);
  const acts = el("div", { class: "lacts" });
  if (!r.finished && r.mode === "exam" && r.minutes && r.started) {
    acts.append(r.paused
      ? el("button", { type: "button", class: "btn small primary", "aria-label": `Start the clock again for ${who}`, onclick: (e) => busy(e.currentTarget, () => pauseExam(r, who, false)) }, "Resume")
      : el("button", { type: "button", class: "btn small", "aria-label": `Pause the exam of ${who}`, onclick: (e) => busy(e.currentTarget, () => pauseExam(r, who, true)) }, "Pause"));
  }
  if (r.integrity !== undefined) acts.append(el("a", { class: "btn small" + (r.finished ? " primary" : ""), href: `/sheet/${r.id}`, "aria-label": `Open the answer paper of ${who}` }, "Open"));
  if (acts.children.length) card.append(acts);
  return card;
}
function drawLive(rows, sit, q, f) {
  const box = $("live");
  const keep = box.contains(document.activeElement) ? document.activeElement.getAttribute("aria-label") : null;
  const name = (r) => (r.student || "").toLowerCase();
  const shown = [...rows].sort((a, b) => (!!a.finished - !!b.finished) || name(a).localeCompare(name(b), undefined, { numeric: true }));
  box.replaceChildren();
  if (!shown.length) {
    box.append(el("p", { class: "empty-live" }, q ? `No students match “${q}”.` : f === "writing" ? "Nobody is writing right now." : f === "mark" ? "Nothing to mark. Well done!"
      : sit ? "No students in this class exam." : "No students yet. They appear here as soon as an exam is started."));
    return;
  }
  for (const r of shown) box.append(liveCard(r));
  if (keep) {  // the cards were rebuilt: put the keyboard back on the same button
    const again = [...box.querySelectorAll("[aria-label]")].find((x) => x.getAttribute("aria-label") === keep);
    if (again) again.focus();
  }
}
async function pauseExam(r, who, pause) {
  if (pause && !await confirmDo(`Pause the exam of ${who}?`,
    ["The clock stops and the student hears that the exam is paused. Nothing is lost and no time is used.",
      "Press Resume when they are ready to go on."], "Pause the exam", false)) return;
  try {
    const c = await api(`/api/session/${r.id}/${pause ? "pause" : "resume"}`, {}, "POST");
    const left = c.seconds_left != null ? ` ${Math.ceil(c.seconds_left / 60)} min left.` : "";
    toast(pause ? `Paused the exam of ${who}. The clock has stopped.` : `${who} can write again.${left}`);
  } catch (e) { toast((pause ? "Not paused. " : "Not resumed. ") + e.message, true); }
  await loadSessions().catch(() => {});
}
async function newCode(r, who) {
  if (!await confirmDo(`New exam code for ${who}?`, "Use this when the student's laptop or browser tab was closed. The old code stops working; the answers so far are kept.", "Make a new code", false)) return;
  try {
    const c = await api(`/api/session/${r.id}/new-code`, {}, "POST");
    await dialog({ title: `New exam code for ${who}`, body: [el("div", { class: "big-code" }, c.code), `On the student's laptop open ${joinText()} and type this code.`], ok: "Done", cancel: null });
  } catch (e) { toast("No new code. " + e.message, true); }
}
async function openAgain(r, who) {
  if (!await confirmDo(`Open the exam of ${who} again on this computer?`,
    "Use this when this computer restarted or the exam tab was closed. The answers so far are kept and the exam continues where it stopped. If the exam is still open in another tab or laptop, that one stops saving.",
    "Open the exam", false)) return;
  try {
    const c = await api(`/api/session/${r.id}/new-code`, {}, "POST");
    const j = await api("/api/join", { code: c.code }, "POST");
    location.href = `/?session=${encodeURIComponent(j.id)}&k=${encodeURIComponent(j.token)}`;
  } catch (e) { toast("Not opened. " + e.message, true); }
}
async function deleteSession(r, who, d) {
  const writing = !r.damaged && !r.finished && r.integrity !== undefined;
  if (writing) {
    const timed = r.mode === "exam" && r.minutes && r.started;
    const cb = el("input", { type: "checkbox", id: "dlg-confirm" });
    const p = dialog({
      title: `${who} is still writing this exam. Delete it anyway?`,
      body: [
        "The student's laptop will stop saving at once, and they will hear that the exam was removed. Every answer and voice recording so far is deleted for good.",
        timed ? "To stop the clock for a while, press Pause instead. To keep a copy, press Cancel and save a backup copy first." : "To keep a copy, press Cancel and save a backup copy first.",
        el("label", {}, cb, ` I understand that ${who}'s answers so far will be lost.`),
      ],
      ok: "Delete while writing", danger: true,
    });
    $("dlg-ok").disabled = true;
    cb.onchange = () => { $("dlg-ok").disabled = !cb.checked; };
    let ok = false;
    try { ok = await p; } finally { $("dlg-ok").disabled = false; }
    if (!ok) return;
  } else if (!await confirmDo(`Delete the answer paper of ${who}?`, [`From ${fmt.format(d)}. Its answers and voice recordings are deleted for good.`, "Save a backup copy first if you may need it."], "Delete for good")) return;
  try {
    await api(`/api/session/${r.id}`, undefined, "DELETE");
    toast(`Deleted the answer paper of ${who}.`);
    await loadSittings(true);
    await loadSessions();
  } catch (e) { toast("Not deleted. " + e.message, true); }
}
async function download(url, fallbackName, what) {
  toast(`Preparing ${what}… This can take a minute.`);
  clearTimeout(toastTimer);  // stays until the download is ready
  try {
    const r = await fetch(url);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `error ${r.status}`);
    const name = /filename\*?=(?:UTF-8'')?"?([^";]+)/i.exec(r.headers.get("Content-Disposition") || "");
    const a = el("a", { href: URL.createObjectURL(await r.blob()), download: name ? decodeURIComponent(name[1]) : fallbackName });
    document.body.append(a); a.click(); a.remove();
    toast(`Downloaded ${what}. You will find it in your Downloads folder.`);
  } catch (e) {
    toast(`Could not download ${what}: ` + (e.message === "Failed to fetch" ? "Ezhuthu is not answering." : e.message), true);
  }
}

// ---------------------------------------------------------------- wiring
$("exam-form").addEventListener("submit", (e) => { e.preventDefault(); busy($("start"), () => startExam(e)); });
for (const r of $$('input[name="who"]')) r.addEventListener("change", whoChanged);
for (const r of $$('input[name="mode"]')) r.addEventListener("change", updateTime);
for (const r of $$('input[name="lang"]')) r.addEventListener("change", () => fillPaperSelect());
$("paper").addEventListener("change", paperChanged);
$("extra").addEventListener("input", updateTime);
$("cls").addEventListener("change", () => pickClass());
$("cls-names").addEventListener("input", updateStartLabel);
$("cls-del").addEventListener("click", deleteClass);
$("cls-print").addEventListener("click", () => window.print());

$("new-paper").addEventListener("click", () => openEditor());
$("back-to-papers").addEventListener("click", closeEditor);
$("paste-toggle").addEventListener("click", () => {
  const open = $("paste-body").hidden;
  $("paste-body").hidden = !open;
  $("paste-toggle").setAttribute("aria-expanded", String(open));
  if (open) $("ppastetext").focus();
});
$("pfrompaste").addEventListener("click", fromPaste);
$("pfile").addEventListener("change", () => busy($("pfile"), fromFile));
$("pcheck").addEventListener("click", checkPaper);
$("psave").addEventListener("click", () => busy($("psave"), savePaper));
$("pdelete").addEventListener("click", async () => {
  if (await deletePaper(editingId, $("ptitle").value || "this paper")) { dirty = false; closeEditor(); }
});
for (const b of $$("[data-add]")) b.addEventListener("click", () => addQuestion(b.dataset.add));
$("editor").addEventListener("input", (e) => {
  dirty = true;
  if (e.target.classList.contains("pq-marks")) { readForm(); summarise(); }
  const fs = e.target.closest(".pq.has-error");
  if (fs) { fs.classList.remove("has-error"); fs.querySelector(".pq-err")?.remove(); }
  e.target.removeAttribute("aria-invalid");
});
window.addEventListener("beforeunload", (e) => { if (dirty && !$("editor").hidden) { e.preventDefault(); e.returnValue = ""; } });

let findTimer = null;
$("find").addEventListener("input", () => { clearTimeout(findTimer); findTimer = setTimeout(() => loadSessions().catch(() => {}), 300); });
for (const r of $$('input[name="filter"]')) r.addEventListener("change", () => loadSessions().catch(() => {}));
for (const r of $$('input[name="view-mode"]')) r.addEventListener("change", () => {
  setViewMode(viewMode());
  if (location.hash.slice(1) === "live" || location.hash.slice(1) === "results") history.replaceState(null, "", viewMode() === "live" ? "#live" : "#results");
  loadSessions().catch(() => {});
});
$("addr-check").addEventListener("click", () => busy($("addr-check"), checkAddress));
$("addr-in").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); busy($("addr-check"), checkAddress); } });
$("addr-forget").addEventListener("click", () => {
  try { localStorage.removeItem(ADDR_KEY); } catch (_) { /* nothing saved */ }
  addrKeep = false;
  $("addr-msg").textContent = "";
  showJoin();
  $("addr-box").hidden = false;
  $("addr-in").value = "";
  $("addr-in").focus();
});
$("marks-open").addEventListener("click", () => {
  const open = $("marks-box").hidden;
  $("marks-box").hidden = !open;
  $("marks-open").setAttribute("aria-expanded", String(open));
  if (open) $("mlpaper").focus();
});
$("marks-csv").addEventListener("click", () => busy($("marks-csv"), () => download("/api/marks.csv" + ($("mlpaper").value ? "?" + marksQuery($("mlpaper").value) : ""), "marks.csv", "the marks")));
$("mlpaper").addEventListener("change", () => { $("marks-print").disabled = !$("mlpaper").value; });
$("marks-print").addEventListener("click", () => { if ($("mlpaper").value) window.open("/print/marks?" + marksQuery($("mlpaper").value), "_blank", "noopener"); });
$("sitting").addEventListener("change", () => loadSessions().catch((e) => toast(e.message, true)));
$("sit-codes").addEventListener("click", () => busy($("sit-codes"), showSittingCodes));
$("sit-csv").addEventListener("click", () => busy($("sit-csv"), () => download("/api/marks.csv?sitting=" + encodeURIComponent($("sitting").value), "marks.csv", "the marks")));
$("sit-marks").addEventListener("click", () => window.open("/print/marks?sitting=" + encodeURIComponent($("sitting").value), "_blank", "noopener"));
$("sit-papers").addEventListener("click", () => window.open("/print/answer-papers?sitting=" + encodeURIComponent($("sitting").value), "_blank", "noopener"));
$("follow-btn").addEventListener("click", () => { if (lastSitting) followSitting(lastSitting).catch((e) => toast(e.message, true)); });
$("export").addEventListener("click", () => busy($("export"), () => download("/api/export.zip", "ezhuthu-backup.zip", "the backup copy")));

let diskText = "";
async function checkStorage() {
  try {
    const r = await fetch("/api/storage");
    if (!r.ok) return;
    const j = await r.json();
    const w = $("disk-warn");
    let text = "", cls = "";
    if (j.level === "low") {
      cls = "notice warn";
      text = `Space is running low on this computer: ${(j.free_mb / 1024).toFixed(1)} GB free. Voice recordings use up to about 2 MB for each minute a student writes, so a class of 30 writing for an hour can need about 3.5 GB. Save a backup copy, then delete answer papers you no longer need.`;
    } else if (j.level === "very_low") {
      cls = "notice bad";
      text = `Almost no space is left on this computer: ${j.free_mb} MB free. New answers may stop saving. Free up space now (for example, empty the Trash), then save a backup copy and delete answer papers you no longer need.`;
    }
    if (!text) { w.hidden = true; diskText = ""; return; }
    w.className = cls;
    if (text !== diskText) { w.textContent = text; diskText = text; }
    w.hidden = false;
  } catch (_) { /* no banner */ }
}

fetch("/api/config").then((r) => r.json()).then(async (c) => {
  cfg = c;
  showJoin();
  try { setViewMode(localStorage.getItem(VIEW_KEY) === "live" ? "live" : "list", false); } catch (_) { /* list */ }
  if (!cfg.paper_builder) { $("new-paper").hidden = true; }
  if (cfg.talk) $("talk-field").hidden = false;
  await loadPapers();
  await loadClasses();
  whoChanged();
  loadPublished();
  loadSessions().catch(() => {});
  checkStorage();
  let start = (location.hash || "").slice(1);
  if (start === "live") { setViewMode("live", false); start = "results"; }  // opened on #live: the cards, without changing the saved choice
  showTab(TABS.includes(start) ? start : "exam");
  // Every 4 s. The live view reloads each time; otherwise the list and the "to mark" count reload
  // every 4th time (about 16 s). Never while a dialog is open or the page is hidden.
  let tick = 0;
  setInterval(() => {
    if (document.hidden || $("dlg").open) return;
    tick++;
    if (tick % 15 === 0) checkStorage();
    if (!$("view-exam").hidden && (published.length || radio("who") === "list")) loadPublished();
    const watching = viewMode() === "live" && !$("view-results").hidden;
    if (watching || tick % 4 === 0) loadSessions().catch(() => {});
  }, 4000);
}).catch((e) => toast("Ezhuthu is not answering: " + e.message, true));
