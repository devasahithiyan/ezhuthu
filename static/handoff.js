// Opened from the exam list (/exams) right after the student said "start" and heard the countdown:
// begin the exam at once, as if the student had pressed a key on this page, so there is no second
// "press any key". Only for that one session (the list leaves its id here, for 2 minutes), and only
// when this browser lets the page speak without a new key press; otherwise the page waits for a key
// as it always did, and the list has already told the student to press one.
(() => {
  const KEY = "ezhuthu:handoff";
  let h = null;
  try { h = JSON.parse(sessionStorage.getItem(KEY) || "null"); sessionStorage.removeItem(KEY); } catch (_) { return; }
  const sid = new URLSearchParams(location.search).get("session");
  if (!h || !sid || h.sid !== sid || !(Date.now() - h.at < 120000)) return;

  // Can this page make sound without a gesture? (Chrome carries the list page's key press across to a
  // page of the same site; Safari does not.) A sound context that runs at once says yes.
  function canSpeak() {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return Promise.resolve(false);
    let ctx;
    try { ctx = new AC(); } catch (_) { return Promise.resolve(false); }
    const done = (ok) => { try { ctx.close(); } catch (_) { /* gone */ } return ok; };
    if (ctx.state === "running") return Promise.resolve(done(true));
    return Promise.race([ctx.resume().then(() => ctx.state === "running"), new Promise((r) => setTimeout(() => r(false), 600))])
      .then(done, () => done(false));
  }

  // The exam page listens for its first key only once it has loaded the exam, and it shows nothing
  // when that happens, so the key is offered every 200 ms (a key before then reaches no one) until
  // the page has begun: its "press any key" panel hides at once.
  let tries = 0;
  function go() {
    const intro = document.getElementById("intro");
    if (!intro || intro.hidden || ++tries > 100) return;
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", bubbles: true }));
    setTimeout(go, 200);
  }
  canSpeak().then((ok) => { if (ok) go(); });
})();
