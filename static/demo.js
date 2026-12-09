// One-click demo stage: a fresh exam in the left pane (the student, voice only), the live class in the
// right pane (the teacher). When the student submits, the right pane turns into the answer paper by itself.
(() => {
  const $ = (id) => document.getElementById(id);
  const KEY = "ezhuthu:demo";
  const params = new URLSearchParams(location.search);
  const debug = params.get("debug") === "1"; // test hook: lets a test type into the student page
  const live = (d) => `/teacher?only=${encodeURIComponent(d.id)}#live`;
  let demo = null;
  let poll = null;

  const say = (t) => { $("demo-status").textContent = t; };

  function studentUrl(d) {
    return `/?session=${encodeURIComponent(d.id)}&k=${encodeURIComponent(d.token)}${debug ? "&debug=1" : ""}`;
  }

  function show(d, teacherUrl) {
    demo = d;
    window.__demo = { id: d.id, token: d.token };
    $("student").src = studentUrl(d);
    $("teacher").src = teacherUrl || live(d);
    $("demo-back").hidden = false;
    try { sessionStorage.setItem(KEY, JSON.stringify(d)); } catch (_) { /* private mode: no restore */ }
    $("student").addEventListener("load", () => { try { $("student").contentWindow.focus(); } catch (_) { /* cross-origin */ } }, { once: true });
    watch(d);
  }

  function watch(d) {
    clearInterval(poll);
    poll = setInterval(async () => {
      try {
        const r = await fetch(`/api/sessions?q=${encodeURIComponent("Demo student")}&limit=10`);
        const rows = await r.json();
        const row = rows.find((x) => x.id === d.id);
        if (row && row.finished) {
          clearInterval(poll);
          $("teacher").src = `/sheet/${d.id}`;
          say("Answer paper ready: it appeared by itself when the student said yes.");
        }
      } catch (_) { /* try again in 2 s */ }
    }, 2000);
  }

  async function start(lang) {
    say("Setting up the exam…");
    try {
      const r = await fetch("/api/setup", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paper_id: "class10_science", mode: "exam", lang, student: "Demo student" }) });
      if (!r.ok) throw new Error(String(r.status));
      const ses = await r.json();
      // Same key as usePrefsFor("Demo student") in app.js: no practice offer, normal speed, full read-backs.
      try { localStorage.setItem("ezhuthu:prefs:demo student", JSON.stringify({ practiced: true })); } catch (_) { /* private mode */ }
      show({ id: ses.id, token: ses.token, lang });
      say(lang === "ta" ? "Tamil exam ready. Click the student pane, press any key, then speak."
        : "English exam ready. Click the student pane, press any key, then speak.");
    } catch (_) {
      say("Could not start an exam. Is the server running?");
    }
  }

  $("demo-ta").addEventListener("click", () => start("ta"));
  $("demo-en").addEventListener("click", () => start("en"));
  $("demo-back").addEventListener("click", (e) => { e.preventDefault(); if (demo) $("teacher").src = live(demo); });

  try { // a reload keeps the same exam
    const saved = JSON.parse(sessionStorage.getItem(KEY) || "null");
    if (saved && saved.id && saved.token) {
      show(saved);
      say("Exam restored.");
    }
  } catch (_) { /* nothing saved */ }
})();
