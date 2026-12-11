// How the voices should say a few words they get wrong. Speech only: the screen still shows the
// word as written. English voices read "Ezhuthu" as something like "Isvadur"; spelling it the way
// it sounds (எழுத்து: e-zhu-thu) fixes that. The same list is applied on the server for /api/tts
// (app/tts.py, SAY_AS), so a Mac or Docker voice says it the same way.
//
// Loaded before the page's own scripts. The exam page (app.js, voice.js) is not changed: this
// wraps the browser's SpeechSynthesisUtterance, which voice.js looks up each time it speaks.
export const SAY_AS = [[/\bEzhuthu\b/gi, "Eh-zhoo-thoo"]];

export function sayAs(text) {
  let t = String(text ?? "");
  for (const [re, said] of SAY_AS) t = t.replace(re, said);
  return t;
}

const Real = globalThis.SpeechSynthesisUtterance;
if (Real && !Real.__sayAs) {
  class Utterance extends Real {
    constructor(text) {
      super(sayAs(text));
    }
  }
  Utterance.__sayAs = true;
  globalThis.SpeechSynthesisUtterance = Utterance;
}
