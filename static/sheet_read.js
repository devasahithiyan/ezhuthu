// "Read this paper aloud" on the answer paper. Reads the paper in the exam's language, in the exam's voice,
// and can play the student's recordings. Never starts by itself and never moves focus.
import "./say_as.js"; // how the voices say "Ezhuthu" (speech only)
import { Speaker } from "./voice.js";

const btn = document.getElementById("read-aloud");
const bar = document.getElementById("read-bar");
const next = document.getElementById("read-next");
const at = document.getElementById("read-at");
const voiceBox = document.getElementById("read-voice");
const blob = document.getElementById("read-data");

if (btn && bar && at && blob) {
  const data = JSON.parse(blob.textContent);
  const items = data.items;
  const last = items.length - 1;
  const speaker = new Speaker();
  speaker.lang = data.lang;
  speaker.server = data.tts !== "browser";
  speaker.rate = 1;

  let gen = 0;
  let reading = false;
  let at_q = 0; // the question item being read (0 is the start of the paper)

  const label = () => { btn.textContent = reading ? "Stop reading" : "Read this paper aloud"; };
  const status = (t) => { at.textContent = t; };
  const onKey = (ev) => { if (ev.key === "Escape") stop(); };

  function stop() {
    if (!reading) return;
    gen++;
    reading = false;
    speaker.cancel();
    document.removeEventListener("keydown", onKey);
    status(at_q > 0 ? `Stopped at question ${at_q}.` : "Stopped at the start of the paper.");
    label();
  }

  // play one recording; resolves when it ends, fails or has run for 60 s
  function clip(url, my) {
    return new Promise((resolve) => {
      const a = new Audio(url);
      let done = false;
      const finish = () => {
        if (done) return;
        done = true;
        clearTimeout(guard);
        clearInterval(watch);
        try { a.pause(); } catch (_) { /* ignore */ }
        resolve();
      };
      const guard = setTimeout(finish, 60000);
      const watch = setInterval(() => { if (my !== gen) finish(); }, 150);
      a.onended = finish;
      a.onerror = finish;
      a.play().catch(finish);
    });
  }

  async function run(from) {
    const my = ++gen;
    reading = true;
    document.addEventListener("keydown", onKey);
    label();
    let i = from;
    while (i <= last) {
      if (i < last) at_q = i;
      if (i === 0) status("Reading the start of the paper.");
      else if (i < last) status(`Reading question ${i} of ${last - 1}.`);
      const it = items[i];
      for (const line of it.say) {
        await speaker.speak({ ta: line, en: line });
        if (my !== gen) return;
      }
      if (voiceBox && voiceBox.checked) {
        for (const url of it.audio) {
          await clip(url, my);
          if (my !== gen) return;
        }
      }
      if (my !== gen) return;
      i++;
    }
    reading = false;
    document.removeEventListener("keydown", onKey);
    status("Finished reading the paper.");
    label();
  }

  btn.addEventListener("click", async () => {
    if (reading) return stop();
    bar.hidden = false;
    await speaker.ready;
    if (data.lang === "ta" && !speaker.server && !speaker.voice) {
      status("This computer has no Tamil voice, so the paper cannot be read aloud here. Open it on the exam computer, or use a screen reader.");
      return;
    }
    at_q = 0;
    run(0);
  });

  if (next) {
    next.addEventListener("click", () => {
      if (!reading) return;
      // continue from the question after the one being read (or question 1 from the start)
      const to = Math.min(at_q + 1, last);
      gen++;
      speaker.cancel();
      run(to);
    });
  }
}
