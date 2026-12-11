// Talk mode (served only when the server runs with EZHUTHU_TALK=1; see app/talk.py).
//
// The student asks the app about the exam in their own words ("what did I write for question 2?",
// "how many questions are left?", "is it correct?"). The server answers in /api/intent with the
// command "wait" and the reply in `talk`. The exam page says one line for "wait" (P.waiting) and
// does nothing else, so this add-on puts the reply into that line just before the page speaks it.
// The reply then goes through the page's own voice: queued, cut off by a key or by speaking,
// kept out of the recordings, brought back by "repeat", followed by the "your turn" tone.
//
// app.js and prompts_ta.js are not changed: the same module instance of P is shared through the
// import map, and every other /api/intent answer puts the usual "wait" line back.
import { P } from "./prompts_ta.js";

const WAIT = P.waiting;
const LABEL = {
  answered: { ta: "பேச்சு: உங்கள் கேள்விக்கு பதில்", en: "Talk: answered your question" },
  refused: { ta: "பேச்சு: பதிலுக்கு உதவ முடியாது", en: "Talk: no help with the answer" },
};
let label = null;
const realFetch = window.fetch.bind(window);

window.fetch = async (input, init) => {
  const res = await realFetch(input, init);
  const url = typeof input === "string" ? input : (input && input.url) || "";
  if (!/\/api\/intent(\?|$)/.test(url.replace(location.origin, ""))) return res;
  try {
    const data = await res.clone().json();
    const t = data && data.talk;
    if (t && typeof t.ta === "string" && typeof t.en === "string") {
      P.waiting = t.noEcho ? { ta: t.ta, en: t.en, noEcho: true } : { ta: t.ta, en: t.en };
      label = LABEL[t.kind] || LABEL.answered;
    } else {
      P.waiting = WAIT;
      label = null;
    }
  } catch (_) {
    P.waiting = WAIT; // never leave a talk reply in place of the usual line
    label = null;
  }
  return res;
};

// "Understood as" shows "Command: wait" for a talk reply; say what really happened instead.
function relabel() {
  const u = document.getElementById("understood");
  if (!u) return;
  new MutationObserver(() => {
    if (!label) return;
    const l = label;
    label = null;
    const lang = document.documentElement.lang === "en" || !document.getElementById("understood-en").textContent ? "en" : "ta";
    u.textContent = l[lang];
    const ue = document.getElementById("understood-en");
    if (ue) ue.textContent = lang === "ta" ? l.en : "";
  }).observe(u, { childList: true, characterData: true, subtree: true });
}
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", relabel);
else relabel();
