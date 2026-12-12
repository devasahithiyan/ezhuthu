// Three photos during a timed exam (round 59). Only the teacher sees them, on the answer paper.
// The camera is opened for one frame and closed at once; nothing is said or shown to the student,
// no sound is made, and a camera that is missing, blocked or slow never stops the exam: the failure
// is told to the server as a note and the exam carries on. The microphone is never touched.
//
//   const ph = createPhotos({ sid, token, minutes, state: () => ({ running, elapsed }), focus, plan });
//   ph.tick()          every second while the exam page is up
//   await ph.last()    at "I am done": one photo if none was taken yet, at most about 2 seconds
export const PHOTO_COUNT = 3;
export const MAX_WIDTH = 640;
export const QUALITY = 0.6;
export const CAPTURE_TIMEOUT_MS = 8000;
export const LAST_TIMEOUT_MS = 2000;

// One moment in each third of the allowed time, skipping the first and the last 5%.
export function planMoments(totalSeconds, rand = Math.random) {
  const bounds = [0.05, 1 / 3, 2 / 3, 0.95];
  return [0, 1, 2].map((i) => Math.round(totalSeconds * (bounds[i] + (bounds[i + 1] - bounds[i]) * rand())));
}

export function createPhotos({ sid, token, minutes, state, focus, plan, spacingMs = 20000, fetchImpl, now = () => Date.now() }) {
  const key = `ezhuthu:${sid}:photos`;
  const post = fetchImpl || ((url, init) => fetch(url, init));
  let mem = null;
  try { mem = JSON.parse(localStorage.getItem(key) || "null"); } catch (_) { mem = null; }
  const total = (minutes ? minutes * 60 : 1800);
  const ph = {
    plan: plan || (mem && Array.isArray(mem.plan) && mem.plan.length === PHOTO_COUNT ? mem.plan : planMoments(total)),
    done: mem && Array.isArray(mem.done) ? mem.done.slice(0, PHOTO_COUNT) : [],
    ok: (mem && mem.ok) || 0, fail: (mem && mem.fail) || 0, busy: false, lastAt: 0, active: 0, finalTried: false,
  };
  const save = () => { try { localStorage.setItem(key, JSON.stringify({ plan: ph.plan, done: ph.done, ok: ph.ok, fail: ph.fail })); } catch (_) { /* off */ } };
  save();
  const hdr = (type) => ({ "Content-Type": type, "X-Session-Token": token });

  // a reload keeps what the server holds: slots already used are not taken again
  fetch(`/api/session/${sid}/photo-count`, { headers: { "X-Session-Token": token } }).then((r) => (r.ok ? r.json() : null)).then((c) => {
    if (!c) return;
    ph.ok = Math.max(ph.ok, c.taken);
    const used = Math.min(PHOTO_COUNT, c.total);
    for (let i = 0; i < used; i++) ph.done[i] = true;
    save();
  }).catch(() => {});

  async function frame(deadline) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw Object.assign(new Error("no camera"), { reason: "camera not available" });
    let stream = null;
    let cancelled = false;
    const video = document.createElement("video");
    video.muted = true;
    video.playsInline = true;
    const work = (async () => {
      stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      if (cancelled) { stream.getTracks().forEach((t) => t.stop()); throw new Error("late"); }
      video.srcObject = stream;
      await video.play();
      for (let i = 0; i < 100 && !(video.videoWidth > 0 && video.readyState >= 2); i++) await new Promise((r) => setTimeout(r, 50));
      if (!video.videoWidth) throw Object.assign(new Error("no picture"), { reason: "camera gave no picture" });
      await new Promise((r) => setTimeout(r, 250)); // the first frames of a camera are dark
      const w = Math.min(MAX_WIDTH, video.videoWidth);
      const c = document.createElement("canvas");
      c.width = w;
      c.height = Math.max(1, Math.round(video.videoHeight * (w / video.videoWidth)));
      c.getContext("2d").drawImage(video, 0, 0, c.width, c.height);
      return await new Promise((res, rej) => c.toBlob((b) => (b ? res(b) : rej(new Error("no blob"))), "image/jpeg", QUALITY));
    })();
    work.catch(() => {});
    let timer;
    try {
      return await Promise.race([work, new Promise((_, rej) => { timer = setTimeout(() => rej(Object.assign(new Error("timeout"), { reason: "camera took too long" })), deadline); })]);
    } finally {
      clearTimeout(timer);
      cancelled = true;
      if (stream) stream.getTracks().forEach((t) => t.stop());
      try { video.srcObject = null; } catch (_) { /* gone */ }
    }
  }

  const reasonOf = (e) => (e && e.reason) || (e && e.name === "NotAllowedError" ? "camera blocked" : e && e.name === "NotFoundError" ? "no camera found"
    : e && e.name === "NotReadableError" ? "camera busy" : "camera not available");

  async function capture(deadline = CAPTURE_TIMEOUT_MS) {
    if (ph.busy) return false;
    ph.busy = true;
    ph.lastAt = now();
    let sent = false;
    try {
      let blob = null;
      let why = "";
      try { blob = await frame(deadline); } catch (e) { why = reasonOf(e); }
      try {
        const r = blob
          ? await post(`/api/session/${sid}/photo`, { method: "POST", headers: hdr("image/jpeg"), body: blob })
          : await post(`/api/session/${sid}/photo`, { method: "POST", headers: hdr("application/json"), body: JSON.stringify({ ok: false, reason: why }) });
        sent = !!(r && r.ok);
      } catch (_) { /* the exam carries on */ }
      if (blob && sent) ph.ok++; else if (!blob) ph.fail++;
      save();
      return !!blob && sent;
    } finally {
      ph.busy = false;
      try { focus && focus(); } catch (_) { /* ignore */ }
    }
  }

  return {
    ph,
    capture,
    tick() {
      const s = state();
      if (!s || !s.running || ph.busy) return;
      ph.active++;
      const el = s.elapsed == null ? ph.active : s.elapsed;
      if (now() - ph.lastAt < spacingMs) return;
      const i = ph.plan.findIndex((t, idx) => !ph.done[idx] && el >= t);
      if (i < 0) return;
      ph.done[i] = true; // marked first: a reload never takes the same one twice
      save();
      capture();
    },
    // at "I am done": a photo if none was taken yet, never holding the student more than about 2 seconds
    async last() {
      if (ph.ok > 0 || ph.finalTried) return;
      ph.finalTried = true;
      await Promise.race([capture(LAST_TIMEOUT_MS), new Promise((r) => setTimeout(r, LAST_TIMEOUT_MS + 300))]);
    },
  };
}
