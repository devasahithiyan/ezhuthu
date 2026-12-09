// Pure verdicts for the "Test this computer" page: no page, no network, so node can test them.
// Every verdict is {code, level: "ok"|"warn"|"fix", title, text}.

// The exam's own thresholds for "the microphone heard something" (app.js uploadCut).
export const REC_MIN_SECONDS = 0.6;
export const REC_MIN_RMS = 0.002;

const TA = /[஀-௿]/g;
const LATIN = /[A-Za-z]/g;
const count = (s, re) => ((s || "").match(re) || []).length;
const v = (code, level, title, text) => ({ code, level, title, text });
const langName = (lang) => (lang === "en" ? "English" : "Tamil");

export function netVerdict({ ok, ms, local, origin }) {
  const T = "Exam computer";
  if (!ok) {
    return v("N_DOWN", "fix", T, "The exam computer did not answer. Check that this laptop is on the same Wi-Fi as the exam computer and that Ezhuthu is still running there, then press Test again.");
  }
  if (ms > 1000) {
    return v("N_SLOW", "warn", T, `The exam computer answered, but slowly (${ms} ms). Students may wait after each answer. Move this laptop or the exam computer closer to the Wi-Fi router.`);
  }
  return v("N_OK", "ok", T, `The exam computer answered in ${ms} ms.` +
    (local ? " This laptop is the exam computer itself." : ` This laptop reaches it at ${origin}.`));
}

export function voiceVerdict({ lang, server, fetched, played, heard, browserTamil }) {
  const T = "Voice";
  if (heard === false) {
    return v("V_NOT_HEARD", "fix", T, "Nothing was heard. Turn the volume up, check that the headphones are plugged in and chosen as this laptop's sound output, then press Play again.");
  }
  if (server) {
    if (!fetched) return v("V_NO_AUDIO", "fix", T, "The exam computer did not send its voice within 12 seconds. Restart Ezhuthu on the exam computer, then press Test again.");
    if (!played) return v("V_NOT_PLAYED", "fix", T, "This laptop could not play the exam computer's voice. Check the sound output, then press Play again.");
    if (heard) return v("V_OK", "ok", T, `The speakers work, and the exam computer's ${langName(lang)} voice speaks.`);
    return v("V_NOT_HEARD", "fix", T, "Nothing was heard. Turn the volume up, check that the headphones are plugged in and chosen as this laptop's sound output, then press Play again.");
  }
  if (lang !== "en") {
    if (!browserTamil) {
      return v("V_NO_TAMIL", "fix", T, "No Tamil voice: the exam computer cannot make Tamil speech, and this laptop's browser has no Tamil voice, so the questions would not be read in Tamil. On the exam computer (a Mac), add the Tamil voice Vani (System Settings › Accessibility › Spoken Content › System voice › Manage Voices), then restart Ezhuthu.");
    }
    if (heard) {
      return v("V_BROWSER_TA", "warn", T, "The Tamil voice comes from this laptop's own browser, because the exam computer has no Tamil voice of its own. It works here, but read-backs may sound different. To use the exam computer's voice, add the Tamil voice Vani on it (a Mac) and restart Ezhuthu.");
    }
  } else if (heard) {
    return v("V_BROWSER_EN", "warn", T, "The English voice comes from this laptop's own browser, because the exam computer has no voice of its own. It works here.");
  }
  return v("V_NOT_HEARD", "fix", T, "Nothing was heard. Turn the volume up, check that the headphones are plugged in and chosen as this laptop's sound output, then press Play again.");
}

// With Flow skipped, only a working microphone gives the student any voice input.
export function skippedFlowLeavesNoVoice(micCode) {
  return micCode !== "M_OK" && micCode !== "M_SILENT"; // M_ERROR: the microphone never started, so no voice
}

// What Wispr Flow did: typed something, nothing (timeout) or was skipped.
// micCode: the microphone verdict's code. Skipping Flow leaves Chrome speech (hold Esc), which needs the microphone.
export function flowVerdict({ text, skipped, seconds, micCode }) {
  const T = "Wispr Flow";
  if (skipped) {
    if (skippedFlowLeavesNoVoice(micCode)) {
      return v("F_SKIPPED_NO_VOICE", "fix", T, "No voice input on this laptop: without Wispr Flow the student uses Chrome's own speech (hold Esc), which needs the microphone, and the microphone is not available here (see Microphone recordings below). Install and sign in to Wispr Flow, or fix the microphone, then press Test again.");
    }
    return v("F_SKIPPED", "warn", T, "Not tested: you chose to skip Wispr Flow. Without it the student holds Esc to use Chrome's own speech, which needs the microphone.");
  }
  if ((text || "").trim()) return v("F_OK", "ok", T, `Wispr Flow typed “${text.trim()}” into Ezhuthu.`);
  return v("F_NONE", "fix", T, `Nothing was typed in ${seconds} seconds. Check that Wispr Flow is open and signed in on this laptop, and hold its key the whole time you speak (fn on a Mac; Ctrl and the Windows key on Windows). Then press Try again.`);
}

// Is what Flow typed in the exam's language?
export function langVerdict(text, lang) {
  const T = "Flow's language";
  const t = (text || "").trim();
  if (!t) return v("L_UNTESTED", "warn", T, "Not tested: nothing was typed.");
  const ta = count(t, TA);
  const en = count(t, LATIN);
  if (!ta && !en) return v("L_NONE", "warn", T, `Flow typed no letters (“${t}”). Press Try again and say the word clearly.`);
  if (ta && en) return v("L_MIXED", "warn", T, `Flow typed both Tamil and English letters (“${t}”). Check that Wispr Flow's language is ${langName(lang)}, with auto-detect off.`);
  if (lang === "en") {
    if (!en) return v("L_WANT_EN", "fix", T, `Flow typed Tamil letters (“${t}”). For an English exam, set Wispr Flow's language to English and turn auto-detect off. Then press Try again.`);
    return v("L_OK", "ok", T, "Flow typed English letters, as an English exam needs.");
  }
  if (!ta) return v("L_WANT_TA", "fix", T, `Flow typed English letters (“${t}”). For a Tamil exam, open Wispr Flow's settings, set the language to Tamil, and turn auto-detect off. Then press Try again.`);
  return v("L_OK", "ok", T, "Flow typed Tamil letters, as a Tamil exam needs.");
}

export function micVerdict({ secure, origin, error, seconds, rms }) {
  const T = "Microphone recordings";
  if (!secure) {
    return v("M_INSECURE", "warn", T, `Recordings are off on this laptop. Chrome lets a page use the microphone only at “localhost” or over https, and this laptop opened Ezhuthu at ${origin}. The exam works, but no recordings are kept. To keep them: in Chrome open chrome://flags/#unsafely-treat-insecure-origin-as-secure, type ${origin} in the box, set it to Enabled, press Relaunch, then test again.`);
  }
  if (error === "NotAllowedError" || error === "SecurityError") {
    return v("M_DENIED", "warn", T, "Microphone access is blocked for Ezhuthu in Chrome. The exam works, but no recordings are kept. Click the icon to the left of the address, set Microphone to Allow, then press Test again.");
  }
  if (error === "NoAnswer") {
    return v("M_NO_ANSWER", "warn", T, "Chrome's microphone question was not answered in time. Press Test again and choose Allow when Chrome asks.");
  }
  if (error === "NotFoundError" || error === "OverconstrainedError") {
    return v("M_NO_DEVICE", "warn", T, "No microphone was found on this laptop. The exam works, but no recordings are kept. Plug in the headset, then press Test again.");
  }
  if (error) {
    return v("M_ERROR", "warn", T, "The microphone could not be started (another app may be using it). The exam works, but no recordings are kept. Close other apps that use the microphone, then press Test again.");
  }
  if (!(seconds >= REC_MIN_SECONDS) || !(rms >= REC_MIN_RMS)) {
    return v("M_SILENT", "warn", T, "The microphone is on, but it recorded only silence while you spoke. The exam works, but recordings may be empty. Check that Chrome uses the headset microphone (Chrome › Settings › Privacy and security › Site settings › Microphone), then press Test again.");
  }
  const s = Math.round(seconds * 10) / 10;
  return v("M_OK", "ok", T, `The microphone recorded ${s} seconds while you spoke, so recordings will be kept.`);
}

// rows: [{level}] -> {level, text}
export function summary(rows) {
  const levels = rows.map((r) => r.level);
  if (levels.includes("fix")) return { level: "fix", text: "Fix the items marked Fix, then press Test again." };
  if (levels.includes("warn")) return { level: "warn", text: "Ready for the exam. Read the items marked Check." };
  return { level: "ok", text: "Ready for the exam." };
}
