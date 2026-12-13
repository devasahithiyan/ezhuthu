// The exam list and the spoken start (round 56): everything the student hears and every decision,
// with no page and no network, so node can run the whole start of an exam (tests/test_r56_lobby.py).
// exams.js wires it to the page: the keys, the words Wispr Flow types, the voice and the server.
//
// The steps, like an invigilator's: 1. pick the exam (its number, said or pressed); 2. check in with a
// roll number only (matched with the teacher's list on the server) and say yes to it; 3. a sound
// check: say anything, hear it read back, say yes; 4. the instructions; 5. "start", a count of three,
// and the exam page opens. Everything after step 1 is in the exam's own language only.

// ---------------------------------------------------------------- what was said
const END = "(?=[\\s]|$)"; // JavaScript's \b does not work after Tamil letters
export function norm(text) {
  return String(text || "").toLowerCase().replace(/['’‘]/g, "").replace(/[.,!?;:"“”()।]+/g, " ").replace(/\s+/g, " ").trim();
}
const re = (words) => new RegExp(`^(?:(?:ok|okay|please|so|um|uh|சரி சரி)\\s+)*(?:${words})(?:ங்க|ங்கள்)?${END}`, "i");
const YES = re("yes|yeah|yep|yup|ok|okay|sure|correct|right|that's right|thats right|it is|ஆமாம்|ஆமா|ஆம்|சரி|ஓகே|ஓக்கே|எஸ்|யெஸ்|கரெக்ட்");
const NO = re("no|nope|not|wrong|incorrect|try again|again|இல்லை|இல்ல|வேண்டாம்|வேணாம்|தவறு|தப்பு|நோ|மறுபடியும்|மீண்டும்");
const START = re("start|begin|ready|i am ready|i'm ready|im ready|let's start|lets start|let's begin|go|yes|start the exam|start exam|தொடங்கு|தொடங்குங்கள்|தொடங்கலாம்|தொடங்கவும்|ஆரம்பி|ஆரம்பிக்கலாம்|ஆரம்பியுங்கள்|ஸ்டார்ட்|ரெடி|தயார்|ஆமாம்|ஆமா|சரி");
const REPEAT = re("repeat|again|say it again|say again|once more|what|pardon|sorry|மீண்டும்|திரும்ப|மறுபடியும்|ரிப்பீட்|என்ன");
const BACK = re("back|go back|change exam|change the exam|other exam|another exam|exam list|list|பின்னால்|பின்|வேறு தேர்வு|தேர்வு பட்டியல்|பட்டியல்");
const PRACTICE = /practi[cs]e|பயிற்சி/i;
const SKIP = /^(?:(?:ok|okay|please)\s+)?(?:skip|skip (?:this|it|ahead)|next|move on|ஸ்கிப்|அடுத்து|தாண்டு)(?=\s|$)/i;
export const isSkip = (t) => SKIP.test(norm(t));

// a negative anywhere in a yes ("It is not me", "ஆமா இல்ல", "Correct, no wait") is not a yes
const NEG_ANY = /(?:^|\s)(?:no|not|nope|wait|never|dont|இல்ல|இல்லை|இல்லீங்க|வேண்டாம்|வேணாம்)(?=\s|$)/i;
// "yes, one minute", "Ready? Not yet.", "சரி கொஞ்சம் இருங்க": a start word with a hold word is not a start
const HOLD_ANY = /(?:^|\s)(?:no|not|nope|wait|hold|yet|later|minute|moment|never|dont|இல்ல|இல்லை|வேண்டாம்|வேணாம்|கொஞ்சம்|நிமிஷம்|நிமிடம்|இருங்க|இருங்கள்|பொறுங்க|பொறுங்கள்|காத்திருங்க|நிறுத்து)(?=\s|$)/i;
const BACK_ANY = /(?:^|\s)(?:back|list)(?=\s|$)|பட்டியல்|பின்னால்/i;
export const yesNo = (t) => (YES.test(norm(t)) ? (NEG_ANY.test(norm(t)) ? "no" : "yes") : NO.test(norm(t)) ? "no" : null);
export const isStart = (t) => START.test(norm(t)) && !HOLD_ANY.test(norm(t));
export const isRepeat = (t) => REPEAT.test(norm(t));
export const isBack = (t) => BACK.test(norm(t));

const NUMS = {
  1: ["one", "first", "ஒன்று", "ஒண்ணு", "ஒன்னு", "முதல்", "முதலாவது", "முதலாம்", "ஒன்றாவது"],
  2: ["two", "second", "இரண்டு", "ரெண்டு", "இரண்டாவது", "ரெண்டாவது", "இரண்டாம்"],
  3: ["three", "third", "மூன்று", "மூணு", "மூன்றாவது", "மூணாவது", "மூன்றாம்"],
  4: ["four", "fourth", "நான்கு", "நாலு", "நான்காவது", "நாலாவது", "நான்காம்"],
  5: ["five", "fifth", "ஐந்து", "அஞ்சு", "ஐந்தாவது", "அஞ்சாவது", "ஐந்தாம்"],
  6: ["six", "sixth", "ஆறு", "ஆறாவது", "ஆறாம்"],
  7: ["seven", "seventh", "ஏழு", "ஏழாவது", "ஏழாம்"],
  8: ["eight", "eighth", "எட்டு", "எட்டாவது", "எட்டாம்"],
  9: ["nine", "ninth", "ஒன்பது", "ஒன்பதாவது", "ஒன்பதாம்"],
};
// words Wispr may type for a number said alone, which are ordinary words inside a sentence
const SOUNDALIKE = { won: 1, to: 2, too: 2, tree: 3, for: 4, fore: 4, ate: 8 };

// Which exam (0-based) the words pick: a number ("2", "two", "exam number two", "இரண்டாவது"), or a word
// of the title that only one exam has ("science"). null when nothing, or more than one, fits.
export function pickFrom(text, exams) {
  const t = norm(text);
  if (!t || !exams.length) return null;
  const n = exams.length;
  const ok = (k) => (k >= 1 && k <= n ? k - 1 : null);
  const digits = t.match(/\d+/g);
  if (digits) return new Set(digits).size === 1 ? ok(Number(digits[0])) : null;
  const raw = t.split(" ");
  const toks = raw.map((w) => w.replace(/-?(வது|ஆவது)$/, ""));
  const found = new Set();
  for (const [k, words] of Object.entries(NUMS)) if (raw.some((w, i) => words.includes(w) || words.includes(toks[i]))) found.add(Number(k));
  if (!found.size && toks.length <= 2) for (const w of toks) if (SOUNDALIKE[w]) found.add(SOUNDALIKE[w]);
  if (found.size === 1) return ok([...found][0]);
  if (found.size > 1) return null;
  // a title word: at least 4 letters and in exactly one exam's title
  const words = (s) => norm(s).split(" ").filter((w) => w.length >= 4);
  const hits = exams.map((e, i) => (words(e.title).some((w) => toks.includes(w)) ? i : -1)).filter((i) => i >= 0);
  return hits.length === 1 ? hits[0] : null;
}

// ---------------------------------------------------------------- what the student hears
const howTa = (input, key) => (input === "voice" ? "ஸ்பேஸ் பட்டனை அழுத்திப் பிடித்தபடி"
  : key === "mac" ? "fn விசையை அழுத்திப் பிடித்தபடி" : key === "windows" ? "Ctrl மற்றும் Windows விசைகளை அழுத்திப் பிடித்தபடி" : "விஸ்பர் விசையை அழுத்திப் பிடித்தபடி");
const howEn = (input, key) => (input === "voice" ? "Hold the space bar"
  : key === "mac" ? "Hold the fn key" : key === "windows" ? "Hold Ctrl and the Windows key" : "Hold the Wispr key");
// said once before a timed exam (round 59): the camera takes 3 photos, which only the teacher sees
export const PHOTO_NOTICE = {
  en: "During this exam, the computer's camera takes 3 photos at random times, so your teacher knows it is you.",
  ta: "இந்தத் தேர்வின்போது, கணினியின் கேமரா சீரற்ற நேரங்களில் மூன்று புகைப்படங்களை எடுக்கும். தேர்வு எழுதுவது நீங்கள்தான் என்று உங்கள் ஆசிரியருக்குத் தெரிவதற்காக இது.",
};
const facts = (e) => ({
  en: `${e.questions} ${e.questions === 1 ? "question" : "questions"}, ${e.marks} ${e.marks === 1 ? "mark" : "marks"}` +
    (e.minutes ? `, ${e.minutes} minutes` : ", no time limit"),
  ta: `${e.questions} கேள்விகள், ${e.marks} மதிப்பெண்கள்` + (e.minutes ? `, ${e.minutes} நிமிடங்கள்` : ", நேரக் கட்டுப்பாடு இல்லை"),
});

export const L = {
  none: {
    en: "Ezhuthu. There is no exam for you right now. Please ask your teacher. To practise on your own, press P.",
    ta: "எழுத்து. இப்போது உங்களுக்குத் தேர்வு எதுவும் இல்லை. உங்கள் ஆசிரியரிடம் கேளுங்கள். தனியாகப் பயிற்சி செய்ய P அழுத்துங்கள்.",
  },
  listIntro: (n) => ({
    en: n === 1 ? "Ezhuthu. One exam is ready for you." : `Ezhuthu. ${n} exams are ready for you.`,
    ta: n === 1 ? "எழுத்து. உங்களுக்கு ஒரு தேர்வு தயாராக உள்ளது." : `எழுத்து. உங்களுக்கு ${n} தேர்வுகள் தயாராக உள்ளன.`,
  }),
  // the number, the title and the language, then the facts ("Press 2: Class 10 Science. English exam. 5 questions, ...")
  item: (i, e) => ({
    en: `Press ${i}: ${e.title}. ${e.lang === "en" ? "English" : "Tamil"} exam. ${facts(e).en}.`,
    ta: `${i} அழுத்துங்கள்: ${e.title}. ${e.lang === "en" ? "ஆங்கிலத் தேர்வு" : "தமிழ்த் தேர்வு"}. ${facts(e).ta}.`,
  }),
  listEnd: {
    en: "Press the number of your exam, or say it. To hear the list again, press R.",
    ta: "உங்கள் தேர்வின் எண்ணை அழுத்துங்கள், அல்லது சொல்லுங்கள். பட்டியலை மீண்டும் கேட்க R அழுத்துங்கள்.",
  },
  notCaught: { en: "Sorry, I did not catch which exam.", ta: "மன்னிக்கவும், எந்தத் தேர்வு என்று புரியவில்லை." },
  askName: (e, input, key) => ({
    en: `${e.title}. First, tell me who you are. ${howEn(input, key)}, say your roll number, then let go.`,
    ta: `${e.title}. முதலில், நீங்கள் யார் என்று சொல்லுங்கள். ${howTa(input, key)} உங்கள் பதிவு எண்ணைச் சொல்லி, விடுங்கள்.`,
  }),
  noName: { en: "I did not hear a number. Please say your roll number.", ta: "எண் எதுவும் கேட்கவில்லை. உங்கள் பதிவு எண்ணைச் சொல்லுங்கள்." },
  notOnList: (roll) => { const n = String(roll).trim().replace(/[.!?।]+$/, ""); return {
    en: `Roll number ${n} is not on the class list. Please say your roll number again.`,
    ta: `பதிவு எண் ${n} வகுப்புப் பட்டியலில் இல்லை. உங்கள் பதிவு எண்ணை மீண்டும் சொல்லுங்கள்.`,
  }; },
  callTeacher: { en: "If it still does not work, please call your teacher.", ta: "அப்படியும் முடியவில்லை என்றால், ஆசிரியரை அழையுங்கள்." },
  taken: (roll) => ({
    en: `Roll number ${roll} has already started this exam. Please call your teacher.`,
    ta: `பதிவு எண் ${roll} ஏற்கெனவே இந்தத் தேர்வைத் தொடங்கிவிட்டது. ஆசிரியரை அழையுங்கள்.`,
  }),
  confirm: (roll) => ({ en: `Roll number ${roll}. Is that right? Say yes or no.`, ta: `பதிவு எண் ${roll}. சரியா? ஆமாம் அல்லது இல்லை என்று சொல்லுங்கள்.` }),
  yesOrNo: { en: "Please say yes or no.", ta: "ஆமாம் அல்லது இல்லை என்று சொல்லுங்கள்." },
  nameAgain: { en: "All right. Please say your roll number again.", ta: "சரி. உங்கள் பதிவு எண்ணை மீண்டும் சொல்லுங்கள்." },
  sound: (roll, input, key) => ({
    en: `Welcome, roll number ${roll}. Now a quick sound check. ${howEn(input, key)}, say any sentence, then let go. I will read it back to you. ` +
      "If my voice is too soft or too loud, change the volume now.",
    ta: `வணக்கம், பதிவு எண் ${roll}. இப்போது ஒரு சிறிய ஒலிச் சோதனை. ${howTa(input, key)} ஏதாவது ஒரு வாக்கியத்தைச் சொல்லி, விடுங்கள். நான் அதைத் திரும்பப் படிப்பேன். ` +
      "என் குரல் மிகவும் மெதுவாகவோ சத்தமாகவோ இருந்தால், இப்போதே ஒலி அளவை மாற்றுங்கள்.",
  }),
  heardBack: (said) => { const text = String(said).trim().replace(/[.!?।]+$/, ""); return {
    en: `I heard: ${text}. If that is right and my voice is clear, say yes. To try again, say no.`,
    ta: `நான் கேட்டது: ${text}. சரியாக இருந்து, என் குரல் தெளிவாகக் கேட்டால், ஆமாம் என்று சொல்லுங்கள். மீண்டும் முயல, இல்லை என்று சொல்லுங்கள்.`,
  }; },
  soundAgain: { en: "All right. Say any sentence again.", ta: "சரி. ஏதாவது ஒரு வாக்கியத்தை மீண்டும் சொல்லுங்கள்." },
  soundHelp: {
    en: "If the words keep coming out wrong, please call your teacher to check the microphone.",
    ta: "சொற்கள் தொடர்ந்து தவறாக வந்தால், மைக்கைச் சரிபார்க்க ஆசிரியரை அழையுங்கள்.",
  },
  instructions: (e) => ({
    en: `Good. Here is your exam. ${e.title}. ${e.questions} ${e.questions === 1 ? "question" : "questions"}, ${e.marks} ${e.marks === 1 ? "mark" : "marks"} in all. ` +
      (e.minutes ? `You have ${e.minutes} minutes. The clock starts after you say start, and your answers are submitted by themselves when time is up. `
        : e.mode === "practice" ? "This is a practice exam, with no time limit. " : "There is no time limit. ") +
      "While you write, you can say: repeat the question, next question, read my answer, where am I, and help. " +
      (e.mode === "exam" ? PHOTO_NOTICE.en + " " : "") +
      "When you are ready, say start.",
    ta: `நல்லது. உங்கள் தேர்வு: ${e.title}. மொத்தம் ${e.questions} கேள்விகள், ${e.marks} மதிப்பெண்கள். ` +
      (e.minutes ? `உங்களுக்கு ${e.minutes} நிமிடங்கள் உள்ளன. நீங்கள் தொடங்கு என்று சொன்ன பிறகுதான் நேரம் தொடங்கும். நேரம் முடிந்ததும் பதில்கள் தானாகச் சமர்ப்பிக்கப்படும். `
        : e.mode === "practice" ? "இது ஒரு பயிற்சித் தேர்வு, நேரக் கட்டுப்பாடு இல்லை. " : "நேரக் கட்டுப்பாடு இல்லை. ") +
      "எழுதும்போது நீங்கள் சொல்லலாம்: கேள்வியை மீண்டும் படி, அடுத்த கேள்வி, என் பதிலைப் படி, நான் எங்கே இருக்கேன், உதவி. " +
      (e.mode === "exam" ? PHOTO_NOTICE.ta + " " : "") +
      "தயாரானதும், தொடங்கு என்று சொல்லுங்கள்.",
  }),
  readyAgain: {
    en: "When you are ready, say start. To hear the instructions again, say repeat.",
    ta: "தயாரானதும், தொடங்கு என்று சொல்லுங்கள். வழிமுறைகளை மீண்டும் கேட்க, மீண்டும் என்று சொல்லுங்கள்.",
  },
  opening: {
    en: "Your exam starts after the count. If it is quiet after that, press any key.",
    ta: "எண்ணி முடித்ததும் உங்கள் தேர்வு தொடங்கும். அதன் பிறகு எதுவும் கேட்கவில்லை என்றால், ஏதேனும் ஒரு விசையை அழுத்துங்கள்.",
  },
  count: [{ en: "3.", ta: "மூன்று." }, { en: "2.", ta: "இரண்டு." }, { en: "1.", ta: "ஒன்று." }],
  closed: { en: "This exam has just been closed. Please ask your teacher.", ta: "இந்தத் தேர்வு இப்போது மூடப்பட்டுள்ளது. உங்கள் ஆசிரியரிடம் கேளுங்கள்." },
  offline: { en: "The exam computer did not answer. Please call your teacher.", ta: "தேர்வுக் கணினி பதில் தரவில்லை. ஆசிரியரை அழையுங்கள்." },
};

// ---------------------------------------------------------------- the steps
// io: speak(line, lang) -> Promise (a new line cuts the one playing), api(method, path, body) -> Promise of
// the JSON reply (rejects with {status, detail}), go(url), handoff(sid), practised(student), wait(ms),
// show(state, line, lang) (the screen), platform ("mac" | "windows" | "other").
export function createLobby(io) {
  const lb = {
    state: "loading", exams: [], exam: null, lang: "en", student: null, session: null, tries: 0, soundTries: 0,
    pending: null, gen: 0,
  };
  const key = io.platform || "other";
  const langs = () => [...new Set(lb.exams.map((e) => e.lang))];

  // one line, in one language; returns once it has been spoken (or cut by a newer line)
  function say(line, lang = lb.lang) {
    io.show && io.show(lb.state, line, lang);
    return io.speak(line, lang);
  }
  // several lines, each in its own language; stops when anything newer is said
  async function sayAll(parts) {
    const g = ++lb.gen;
    for (const [line, lang] of parts) {
      if (g !== lb.gen) return;
      await say(line, lang);
    }
  }
  const sayOne = (line, lang) => { lb.gen++; return say(line, lang); };

  function readList() {
    if (!lb.exams.length) {
      lb.state = "none";
      return sayAll([[L.none, "en"], [L.none, "ta"]]);
    }
    lb.state = "list";
    const ls = langs();
    if (ls.length === 1) { // one language: everything in it
      const l = ls[0];
      const all = { en: "", ta: "" };
      for (const part of [L.listIntro(lb.exams.length), ...lb.exams.map((e, i) => L.item(i + 1, e)), L.listEnd]) {
        all.en += (all.en ? " " : "") + part.en;
        all.ta += (all.ta ? " " : "") + part.ta;
      }
      lb.lang = l;
      return sayAll([[all, l]]);
    }
    // Tamil and English exams: each exam is read in its own language
    lb.lang = "en";
    return sayAll([[L.listIntro(lb.exams.length), "en"], ...lb.exams.map((e, i) => [L.item(i + 1, e), e.lang]),
      [L.listEnd, "en"], [L.listEnd, "ta"]]);
  }

  async function call(method, path, body) {
    try {
      return await io.api(method, path, body);
    } catch (e) {
      if (e && e.status === 409 && /closed/.test(e.detail || "")) {
        await sayOne(L.closed);
        await load();
        readList();
        return null;
      }
      if (!e || !e.status) sayOne(L.offline);
      throw e;
    }
  }

  async function load() {
    try {
      lb.exams = await io.api("GET", "/api/exams");
    } catch (_) {
      lb.exams = [];
    }
    if (lb.exams.length && langs().length === 1) lb.lang = lb.exams[0].lang;
    return lb.exams;
  }

  async function choose(i) {
    lb.exam = lb.exams[i];
    lb.lang = lb.exam.lang;
    lb.state = "name";
    lb.tries = 0;
    lb.student = null;
    lb.session = null;
    sayOne(L.askName(lb.exam, lb.exam.input, key));
  }

  async function checkin(text) {
    let r;
    try { r = await call("POST", `/api/exams/${lb.exam.id}/checkin`, { said: text }); } catch (_) { return; }
    if (!r) return;
    if (!r.name) {
      lb.tries++;
      const line = r.roll && lb.exam.on_list ? L.notOnList(r.roll) : L.noName;
      return sayAll([[line, lb.lang], ...(lb.tries >= 3 ? [[L.callTeacher, lb.lang]] : [])]);
    }
    if (r.taken) {
      lb.tries++;
      return sayOne(L.taken(r.roll || r.name));
    }
    lb.pending = r.name;
    lb.roll = r.roll || r.name; // only the roll number is ever said (13 Dec)
    lb.state = "confirm";
    sayOne(L.confirm(lb.roll));
  }

  async function join() {
    let r;
    try { r = await call("POST", `/api/exams/${lb.exam.id}/join`, { student: lb.pending }); } catch (e) {
      if (e && e.status === 409) { lb.state = "name"; return sayOne(L.taken(lb.roll || lb.pending)); }
      if (e && e.status) { lb.state = "name"; return sayOne(L.nameAgain); }
      return;
    }
    if (!r) return;
    lb.student = r.student;
    lb.session = { id: r.id, token: r.token };
    lb.state = "sound";
    lb.soundTries = 0;
    sayOne(L.sound(lb.roll || lb.student, lb.exam.input, key));
  }

  async function instructions() {
    lb.state = "ready";
    try { await io.api("POST", `/api/session/${lb.session.id}/lobby`, { stage: "ready" }, lb.session.token); } catch (_) { /* the teacher's view only */ }
    sayOne(L.instructions(lb.exam));
  }

  async function countdown() {
    lb.state = "countdown";
    const g = ++lb.gen;
    try { await io.api("POST", `/api/session/${lb.session.id}/lobby`, { stage: "started" }, lb.session.token); } catch (_) { /* the teacher's view only */ }
    await say(L.opening);
    for (const n of L.count) {
      if (g !== lb.gen) return;
      await say(n);
      await io.wait(600);
    }
    if (g !== lb.gen) return;
    return enter();
  }

  function enter() {
    lb.gen++;
    lb.state = "gone";
    io.practised && io.practised(lb.student);
    io.handoff && io.handoff(lb.session.id);
    io.go(`/?session=${encodeURIComponent(lb.session.id)}&k=${encodeURIComponent(lb.session.token)}`);
  }

  // "Skip": move on one step without waiting for the lines (the demo has no 4 minutes). Check-in is the one step
  // that cannot be skipped: the exam needs a roll number. Returns true when it did something.
  lb.canSkip = () => (["confirm", "sound", "heard", "ready", "countdown"].includes(lb.state)
    || (["idle", "list"].includes(lb.state) && lb.exams.length === 1));
  lb.skip = () => {
    switch (lb.state) {
      case "idle": case "list":
        if (lb.exams.length !== 1) return false; // which exam? only the student can say
        choose(0);
        return true;
      case "confirm": join(); return true;
      case "sound": case "heard": instructions(); return true;
      case "ready": // straight in: the teacher is still told the exam started
        lb.state = "countdown";
        (async () => {
          try { await io.api("POST", `/api/session/${lb.session.id}/lobby`, { stage: "started" }, lb.session.token); } catch (_) { /* the teacher's view only */ }
          enter();
        })();
        return true;
      case "countdown": enter(); return true;
      default: return false;
    }
  };

  function back() {
    lb.exam = null;
    lb.pending = null;
    readList();
  }

  // ---- events from the page
  lb.start = async () => {
    await load();
    lb.state = lb.exams.length ? "idle" : "idle-none";
    io.show && io.show(lb.state, lb.exams.length ? L.listIntro(lb.exams.length) : L.none, lb.lang);
  };

  // the first key or tap: browsers let a page speak only after one
  lb.wake = () => {
    if (lb.state === "idle" || lb.state === "idle-none") readList();
  };

  // a key the page did not let into the text box (it returns true when the key was used)
  lb.key = (k) => {
    if (lb.state === "countdown" || lb.state === "gone" || lb.state === "loading") return false;
    if (lb.state === "idle" || lb.state === "idle-none") {
      if (/^[1-9]$/.test(k) && lb.exams[Number(k) - 1]) { choose(Number(k) - 1); return true; }
      readList();
      return true;
    }
    if (lb.state === "none") {
      if (k.toLowerCase() === "p") { io.go("/?practice=1"); return true; }
      readList();
      return true;
    }
    if (lb.state === "list") {
      if (/^[1-9]$/.test(k)) {
        if (lb.exams[Number(k) - 1]) choose(Number(k) - 1);
        else sayAll([[L.notCaught, lb.lang], ...listEndParts()]);
        return true;
      }
      if (k.toLowerCase() === "r" || k === "Enter") { readList(); return true; }
      return false;
    }
    if (k === "Enter") return lb.said(lb.state === "confirm" || lb.state === "heard" ? "yes" : lb.state === "ready" ? "start" : ""), true;
    return false;
  };
  const listEndParts = () => (langs().length === 1 ? [[L.listEnd, lb.lang]] : [[L.listEnd, "en"], [L.listEnd, "ta"]]);

  // words the student said (Wispr typed them, or Chrome heard them), or typed and sent with Enter
  lb.said = async (text) => {
    let t = String(text || "").trim();
    // one letter typed and sent: the keys the lines name (R: the list again, P: practice, Y / N)
    const one = /^[a-z][.]?$/i.test(t) ? t[0].toLowerCase() : "";
    if (one === "y" || one === "n") t = one === "y" ? "yes" : "no";
    else if (one === "r" && ["list", "none", "idle", "idle-none"].includes(lb.state)) return readList();
    else if (one === "p" && ["none", "idle-none"].includes(lb.state)) return io.go("/?practice=1");
    if (isSkip(t) && !["name", "none", "idle-none", "loading", "gone"].includes(lb.state) && lb.skip()) return undefined;
    switch (lb.state) {
      case "idle": case "idle-none": {
        const i = lb.state === "idle" ? pickFrom(t, lb.exams) : null;
        return i === null ? readList() : choose(i);
      }
      case "none":
        if (PRACTICE.test(t)) return io.go("/?practice=1");
        return readList();
      case "list": {
        if (!t || isRepeat(t)) return readList();
        const i = pickFrom(t, lb.exams);
        if (i === null) return sayAll([[L.notCaught, lb.lang], ...listEndParts()]);
        return choose(i);
      }
      case "name":
        if (!t) return sayOne(L.noName);
        if (isBack(t)) return back();
        return checkin(t);
      case "confirm": {
        const yn = yesNo(t);
        if (yn === "yes") return join();
        if (yn === "no") {
          lb.state = "name";
          lb.pending = null;
          // "no, 13": the right roll number came with the no
          const rest = norm(t).replace(NO, "").trim();
          return /[\p{L}\p{M}\d]/u.test(rest) && yesNo(rest) === null && !isBack(rest) ? checkin(rest) : sayOne(L.nameAgain);
        }
        if (isBack(t)) return back();
        return sayOne(L.yesOrNo);
      }
      case "sound":
        if (!t) return sayOne(L.soundAgain);
        lb.heard = t;
        lb.state = "heard";
        return sayOne(L.heardBack(t));
      case "heard": {
        const yn = yesNo(t);
        if (yn === "yes") return instructions();
        if (yn === "no") {
          lb.soundTries++;
          lb.state = "sound";
          return sayAll([[L.soundAgain, lb.lang], ...(lb.soundTries >= 2 ? [[L.soundHelp, lb.lang]] : [])]);
        }
        return sayOne(L.yesOrNo);
      }
      case "ready":
        if (isBack(t) || BACK_ANY.test(norm(t))) return back();
        if (isStart(t)) return countdown();
        if (isRepeat(t)) return sayOne(L.instructions(lb.exam));
        return sayOne(L.readyAgain);
      default:
        return undefined;
    }
  };
  return lb;
}
