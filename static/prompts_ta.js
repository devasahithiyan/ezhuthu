// Every sentence the app speaks, in Tamil (spoken) with an English gloss (shown on screen).
// Keep all spoken wording here so a Tamil speaker can review it in one place.

const bare = (s) => s.replace(/[.?!।]+$/, "");
const endMark = (t) => { t = (t || "").trim(); return /[.?!।:]$/.test(t) ? t : t + "."; };
export const LETTERS_TA = ["அ", "ஆ", "இ", "ஈ", "உ", "ஊ"];
export const LETTERS_EN = ["A", "B", "C", "D", "E", "F"];
const numbered = (sents, from = 1) =>
  sents.map((s, i) => `வாக்கியம் ${from + i}: ${s}`).join(" ");
const numberedEn = (sents, from = 1) =>
  sents.map((s, i) => `Sentence ${from + i}: ${s}`).join(" ");

// Time left in words, from seconds: never "1 minutes", never "0 minutes" in the grace period.
function leftEn(secs) {
  if (secs <= 0) return "Time is up.";
  if (secs < 90) return secs < 50 ? `${secs} ${secs === 1 ? "second" : "seconds"} left.` : "1 minute left.";
  return `${Math.round(secs / 60)} minutes left.`;
}
function leftTa(secs) {
  if (secs <= 0) return "நேரம் முடிந்துவிட்டது.";
  if (secs < 90) return secs < 50 ? `இன்னும் ${secs} ${secs === 1 ? "விநாடி உள்ளது" : "விநாடிகள் உள்ளன"}.` : "இன்னும் ஒரு நிமிடம் உள்ளது.";
  return `இன்னும் ${Math.round(secs / 60)} நிமிடங்கள் உள்ளன.`;
}

// Every command named in the help lines, one list per group (same order in both languages):
// move, hear, fix, come back later, speed, finish. tests/test_help_fit.py checks that each one is understood.
export const HELP_COMMANDS = {
  en: [["next question", "previous question", "question 3"], ["repeat", "read my answer", "time left", "where am I"],
    ["delete the last sentence", "change sentence 2", "undo", "change my answer"], ["flag this", "review"],
    ["slower", "faster", "brief", "full"], ["I am done"]],
  ta: [["அடுத்த கேள்வி", "முந்தைய கேள்வி", "கேள்வி மூன்று"], ["மறுபடி", "என் பதிலைப் படி", "நேரம்", "நிலை"],
    ["கடைசி வாக்கியத்தை நீக்கு", "இரண்டாவது வாக்கியத்தை மாற்று", "பழையபடி", "பதிலை மாத்தணும்"], ["குறியிடு", "சரிபார்"],
    ["மெதுவா", "வேகமா", "சுருக்கமா", "முழுசா"], ["முடிஞ்சது"]],
};

export const P = {
  // said once before a timed exam that did not start from the exam list (round 59)
  photoNotice: {
    ta: "இந்தத் தேர்வின்போது, கணினியின் கேமரா சீரற்ற நேரங்களில் மூன்று புகைப்படங்களை எடுக்கும். தேர்வு எழுதுவது நீங்கள்தான் என்று உங்கள் ஆசிரியருக்குத் தெரிவதற்காக இது.",
    en: "During this exam, the computer's camera takes 3 photos at random times, so your teacher knows it is you.",
  },
  welcome: (mode, input, key) => ({
    ta: "வணக்கம். இது எழுத்து. உங்கள் குரலால், யாருடைய உதவியும் இல்லாமல் தேர்வு எழுதலாம். " +
      (mode === "exam" ? "இது தேர்வு முறை. " : "இது பயிற்சி முறை. ") +
      (input === "wispr-app"
        ? "நான் பேசி முடித்ததும் ஒரு மெல்லிய ஒலி கேட்கும். அதன் பிறகு விஸ்பர் ஃப்ளோ விசையை அழுத்திப் பிடித்தபடி பேசுங்கள், முடித்ததும் விடுங்கள். " +
          (key === "mac" ? "Mac கணினியில் அது கீழ் இடது மூலையில் உள்ள fn விசை. "
            : key === "windows" ? "Windows கணினியில் Ctrl மற்றும் Windows விசைகளை ஒன்றாக அழுத்திப் பிடியுங்கள். " : "") +
          "உதவிக்கு 'உதவி' என்று சொல்லுங்கள். "
        : "ஸ்பேஸ் பட்டனை அழுத்திப் பிடித்தபடி பேசுங்கள், பேசி முடித்ததும் விடுங்கள். ") +
      "தொடங்க 'தொடங்கு' என்று சொல்லுங்கள்.",
    en: "Hello. This is Ezhuthu. You can write your exam by voice, with no one's help. " +
      (mode === "exam" ? "This is exam mode. " : "This is practice mode. ") +
      (input === "wispr-app"
        ? "When I finish speaking you will hear a short beep. Then hold the Wispr Flow key while you speak, and release it when you finish. " +
          (key === "mac" ? "On a Mac it is the fn key at the bottom left. "
            : key === "windows" ? "On Windows, hold Ctrl and the Windows key together. " : "") +
          "Say 'help' for help. "
        : "Hold the space bar while you speak and release it when you finish. ") +
      "Say 'start' to begin.",
  }),
  // Spoken once, right after the first key press: how to answer, then the exam starts.
  welcomeGo: (mode, input, key) => {
    const kTa = key === "mac" ? "fn விசையை" : key === "windows" ? "Ctrl மற்றும் Windows விசைகளை" : "விஸ்பர் விசையை";
    const kEn = key === "mac" ? "the fn key" : key === "windows" ? "Ctrl and the Windows key" : "the Wispr key";
    return {
      ta: "எழுத்துக்கு வருக. இந்தத் தேர்வை உங்கள் குரலால், யாருடைய உதவியும் இல்லாமல் எழுதுவீர்கள். " +
        (input === "wispr-app" ? `ஒவ்வொரு சிறிய ஒலிக்குப் பிறகும் ${kTa} அழுத்திப் பிடித்தபடி பேசுங்கள், பிறகு விடுங்கள். `
          : "ஒவ்வொரு சிறிய ஒலிக்குப் பிறகும் ஸ்பேஸ் பட்டனை அழுத்திப் பிடித்தபடி பேசுங்கள், பிறகு விடுங்கள். ") +
        "கட்டளைகளைக் கேட்க எப்போது வேண்டுமானாலும் 'உதவி' என்று சொல்லுங்கள். தொடங்கலாம்.",
      en: "Welcome to Ezhuthu. You will write this exam by voice, with no one's help. " +
        (input === "wispr-app" ? `After each short beep, hold ${kEn}, speak, and let go. `
          : "After each short beep, hold the space bar, speak, and let go. ") +
        "Say 'help' at any time to hear the commands. Let's begin.",
    };
  },
  commandsHtmlEn: "<p><b>Answer:</b> just speak. For a choice, say A, B, C or D.</p>" +
    "<p><b>Move:</b> next question · previous question · question 5</p>" +
    "<p><b>Hear:</b> repeat · read my answer · time left · where am I</p>" +
    "<p><b>Fix:</b> delete the last sentence · change sentence 2 · undo · change my answer</p>" +
    "<p><b>Come back later:</b> flag this · unflag · review</p>" +
    "<p><b>Speed:</b> slower · faster · brief · full</p><p><b>Finish:</b> I am done</p>" +
    "<p><b>Stop the voice:</b> press any key, or just start speaking</p>",
  commandsHtmlTa: "<p><b>விடை:</b> நேரடியாகச் சொல்லுங்கள். தேர்வுக் கேள்விக்கு அ, ஆ, இ, ஈ.</p>" +
    "<p><b>நகர:</b> அடுத்த கேள்வி · முந்தைய கேள்வி · கேள்வி 5</p>" +
    "<p><b>கேட்க:</b> மறுபடி · என் பதிலைப் படி · நேரம் · நிலை</p>" +
    "<p><b>திருத்த:</b> கடைசி வாக்கியத்தை நீக்கு · இரண்டாவது வாக்கியத்தை மாற்று · பழையபடி · பதிலை மாத்தணும்</p>" +
    "<p><b>பின்னர் வர:</b> குறியிடு · அன்ஃபிளாக் · சரிபார்</p>" +
    "<p><b>வேகம்:</b> மெதுவா · வேகமா · சுருக்கமா · முழுசா</p><p><b>முடிக்க:</b> முடிஞ்சது</p>" +
    "<p><b>குரலை நிறுத்த:</b> ஏதேனும் விசையை அழுத்துங்கள், அல்லது பேசத் தொடங்குங்கள்</p>",
  examIntro: (title, n, minutes, mode) => ({
    ta: `${title}. மொத்தம் ${n} கேள்விகள்.` +
      (minutes ? ` நேரம் ${minutes} நிமிடங்கள். நேரம் முடிந்ததும் பதில்கள் தானாகச் சமர்ப்பிக்கப்படும்.` :
        mode === "practice" ? " பயிற்சி முறையில் நேரக் கட்டுப்பாடு இல்லை." : "") +
      "",
    en: `${title}. ${n} questions.` +
      (minutes ? ` Time: ${minutes} minutes. Answers are submitted automatically when time is up.` :
        mode === "practice" ? " Practice mode has no time limit." : "") +
      "",
  }),
  welcomeBack: {
    ta: "மீண்டும் வருக. உங்கள் பதில்கள் பாதுகாப்பாக உள்ளன. நீங்கள் விட்ட இடத்திலிருந்து தொடரலாம்.",
    en: "Welcome back. Your answers are safe. Continue from where you stopped.",
  },
  spell: (n, sentence) => {
    const seg = new Intl.Segmenter("ta", { granularity: "grapheme" });
    const ws = sentence.replace(/[.?!।,]/g, "").split(/\s+/).filter(Boolean);
    const letters = (w) => [...seg.segment(w)].map((g) => g.segment).join(", ");
    return {
      student: true,
      ta: `வாக்கியம் ${n}, எழுத்துக்கூட்டி. ` + ws.map((w, i) => `சொல் ${i + 1}: ${w}. ${letters(w)}.`).join(" "),
      en: `Sentence ${n}, spelled out. ` + ws.map((w, i) => `Word ${i + 1}: ${w} (${letters(w)})`).join(" "),
    };
  },
  question: (i, q, input, how = true) => {
    const type = q.type || "short";
    const blankTa = (t) => (t || "").replace(/\s*_{3,}\s*/g, " கோடிட்ட இடம் ");
    const blankEn = (t) => (t || "").replace(/\s*_{3,}\s*/g, " blank ");
    const opts = q.options || [];
    const optsTa = opts.map((o, k) => `${LETTERS_TA[k]}, ${o.ta}.`).join(" ");
    const optsEn = opts.map((o, k) => `${LETTERS_EN[k]}, ${o.en}.`).join(" ");
    const marksTa = q.marks === 1 ? "1 மதிப்பெண்." : `${q.marks} மதிப்பெண்கள்.`;
    const marksEn = q.marks === 1 ? "1 mark." : `${q.marks} marks.`;
    const howTa = type === "choose" ? "சரியான விடையின் எழுத்தைச் சொல்லுங்கள், உதாரணம் ஆ."
      : type === "blank" ? "கோடிட்ட இடத்திற்கான சொல்லைச் சொல்லுங்கள்."
      : input === "wispr-app" ? "தயாரானதும் விஸ்பர் விசையை அழுத்திப் பேசுங்கள்."
      : "பதில் சொல்லத் தயாரானதும் பட்டனை அழுத்திப் பேசுங்கள்.";
    const howEn = type === "choose" ? "Say the letter of the right answer, for example B."
      : type === "blank" ? "Say the word that fills the blank."
      : input === "wispr-app" ? "Hold the Wispr key and speak when you are ready."
      : "Hold the button and speak when you are ready.";
    return {
      // (not used any more: see stripLeadingEcho, which keeps any words from the paper itself)
      echo: input === "wispr-app" ? howTa : null,
      ta: `கேள்வி ${i}. ${endMark(blankTa(q.text_ta))}` + (opts.length ? ` விடைகள்: ${optsTa}` : "") + ` ${marksTa}` + (how ? ` ${howTa}` : ""),
      en: `Question ${i}. ${endMark(blankEn(q.text_en))}` + (opts.length ? ` Options: ${optsEn}` : "") + ` ${marksEn}` + (how ? ` ${howEn}` : ""),
    };
  },
  // marks is null when the questions in the section carry different marks (then the total is said)
  section: (sec, count, marks, total = marks) => ({
    ta: count === 1 ? `${sec.title_ta}. ஒரு கேள்வி, ${marks} மதிப்பெண்.`
      : marks == null ? `${sec.title_ta}. ${count} கேள்விகள், மொத்தம் ${total} மதிப்பெண்.`
      : `${sec.title_ta}. ${count} கேள்விகள், ஒவ்வொன்றுக்கும் ${marks} மதிப்பெண்.`,
    en: count === 1 ? `${sec.title_en}. One question, ${marks} ${marks === 1 ? "mark" : "marks"}.`
      : marks == null ? `${sec.title_en}. ${count} questions, ${total} marks in all.`
      : `${sec.title_en}. ${count} questions, ${marks} ${marks === 1 ? "mark" : "marks"} each.`,
  }),
  chose: (k, o, last = false) => ({
    student: true,
    ta: `நீங்கள் தேர்ந்தெடுத்தது ${LETTERS_TA[k]}: ${o.ta}. மாற்ற வேறு எழுத்தைச் சொல்லுங்கள், அல்லது ` +
      (last ? "முடிக்க 'முடிஞ்சது' என்று சொல்லுங்கள்." : "'அடுத்த கேள்வி' என்று சொல்லுங்கள்."),
    en: `You chose ${LETTERS_EN[k]}: ${o.en}. Say another letter to change it, or ` +
      (last ? "say 'I am done' to finish." : "say 'next question'."),
  }),
  whichOption: (n) => ({
    ta: `எந்த விடை என்று புரியவில்லை. ${LETTERS_TA.slice(0, n).join(", ")} என்று ஒரு எழுத்தைச் சொல்லுங்கள்.`,
    en: `I did not catch which option. Say one letter: ${LETTERS_EN.slice(0, n).join(", ")}. Or say 'option C', or the answer's own words.`,
  }),
  // One English word: its letters too, so a word the speech engine heard wrongly ("ice" for "eyes") is caught
  // by ear. The student can then say the letters to correct it: "E, Y, E, S".
  filled: (w, last = false) => {
    const one = bare(w).trim();
    const letters = /^[A-Za-z]{2,14}$/.test(one) ? one.toUpperCase().split("").join(", ") : "";
    return {
      student: true,
      ta: `கோடிட்ட இடத்தில் எழுதியது: ${one}. மாற்ற வேறு சொல்லைச் சொல்லுங்கள், அல்லது ` +
        (last ? "முடிக்க 'முடிஞ்சது' என்று சொல்லுங்கள்." : "'அடுத்த கேள்வி' என்று சொல்லுங்கள்."),
      en: `Blank filled with: ${one}.` + (letters ? ` Spelled: ${letters}.` : "") +
        ` Say another word, or the letters one by one, to change it, or ` +
        (last ? "say 'I am done' to finish." : "say 'next question'."),
    };
  },
  editOneAnswer: { ta: "இந்தக் கேள்விக்கு, புதிய விடையைச் சொன்னாலே போதும்; பழையது மாறிவிடும்.",
    en: "For this question, just say the new answer; it replaces the old one." },
  whichQuestion: (n) => ({ ta: `எந்தக் கேள்வி? 1 முதல் ${n} வரை ஒரு எண்ணைச் சொல்லுங்கள், உதாரணம் 'கேள்வி மூன்று'.`,
    en: `Which question? Say a number from 1 to ${n}, for example 'question three'.` }),
  alreadyStarted: { ta: "தேர்வு ஏற்கனவே தொடங்கிவிட்டது. உங்கள் விடையைச் சொல்லுங்கள்.",
    en: "The exam has already started. Say your answer." },
  nowEmpty: { ta: "சரி. இந்தக் கேள்விக்கு இப்போது விடை இல்லை.", en: "Done. This question has no answer now." },
  noChoiceYet: { ta: "இந்தக் கேள்விக்கு இன்னும் விடை தேர்ந்தெடுக்கவில்லை.", en: "You have not chosen an answer for this question yet." },
  heard: (sents, from) => ({
    student: true,
    ta: `நான் கேட்டது. ${numbered(sents, from)}`,
    en: `I heard: ${numberedEn(sents, from)}`,
  }),
  guardFallback: {
    ta: "நீங்கள் சொன்ன சொற்களை மாற்றாமல் அப்படியே வைத்திருக்கிறேன்.",
    en: "I have kept your words exactly as you said them.",
  },
  notHeard: {
    ta: "சரியாகக் கேட்கவில்லை. மைக்கை அருகில் வைத்து மீண்டும் சொல்லுங்கள்.",
    en: "I didn't hear that clearly. Hold the mic closer and say it again.",
  },
  wrongLang: {
    ta: "நீங்கள் தமிழில் பேசியது போல் தெரியவில்லை. மீண்டும் தமிழில் சொல்லுங்கள்.",
    en: "That did not sound like the exam's language. Please say it again.",
  },
  netError: {
    ta: "குரல் சேவையுடன் இணைப்பில் பிழை. மீண்டும் சொல்லுங்கள்.",
    en: "Could not reach the speech service. Please say it again.",
  },
  switchedToBrowser: {
    ta: "விஸ்பர் சேவை வேலை செய்யவில்லை. இனி Chrome குரல் வசதியைப் பயன்படுத்துகிறேன். பட்டனை அழுத்திப் பேசுங்கள்.",
    en: "The Wispr service is not working. Switching to Chrome's voice typing. Hold the button to speak.",
  },
  noStt: {
    ta: "இந்த உலாவியில் குரல் வசதி இல்லை. ஆசிரியரிடம் Chrome அல்லது விஸ்பர் ஃப்ளோ அமைக்கச் சொல்லுங்கள்.",
    en: "This browser has no voice typing. Ask your teacher to set up Chrome or Wispr Flow.",
  },
  micDenied: {
    ta: "மைக் அனுமதி இல்லை. ஆசிரியரிடம் இந்தப் பக்கத்திற்கு மைக் அனுமதி கொடுக்கச் சொல்லுங்கள்.",
    en: "Microphone permission is off. Ask your teacher to allow the microphone for this page.",
  },
  closed: {
    ta: "இந்தத் தேர்வு ஏற்கனவே முடிந்துவிட்டது. இனி மாற்ற முடியாது.",
    en: "This exam is already over. No more changes can be made.",
  },
  editClosed: {
    ta: "சரி, திருத்தம் முடிந்தது. பதிலைத் தொடர்ந்து சொல்லலாம்.",
    en: "OK, leaving edit. You can keep answering.",
  },
  editPrompt: {
    ta: "திருத்தம். என்ன மாற்ற வேண்டும்? உதாரணம்: இரண்டாவது வாக்கியத்தை மாற்று, கடைசி வாக்கியத்தை நீக்கு, இதற்குப் பிறகு சேர், அல்லது பழையபடி. திருத்தத்திலிருந்து வெளியேற 'இல்லை' என்று சொல்லுங்கள்.",
    en: "Edit. What should change? For example: change sentence 2, delete the last sentence, add after this, or undo. Say 'no' to leave edit.",
  },
  notUnderstood: {
    ta: "புரியவில்லை. இப்படிச் சொல்லுங்கள்: இரண்டாவது வாக்கியத்தை மாற்று, கடைசி வாக்கியத்தை நீக்கு, அல்லது ஒரு வரி சேர். வெளியேற 'இல்லை'.",
    en: "I didn't understand. Try: change sentence 2, delete the last sentence, or add a line. Say 'no' to leave.",
  },
  keepAsIs: {
    ta: "மூன்று முறை புரியவில்லை. பதிலை அப்படியே வைக்கிறேன். மீண்டும் முயல 'திருத்தம்' என்று சொல்லுங்கள்.",
    en: "Three tries without understanding. I'll keep the answer as it is. Say 'edit' to try again.",
  },
  noSuchSentence: (n, total) => ({
    ta: `வாக்கியம் ${n} இல்லை. இந்தப் பதிலில் ${total} ${total === 1 ? "வாக்கியம் உள்ளது" : "வாக்கியங்கள் உள்ளன"}.`,
    en: `There is no sentence ${n}. This answer has ${total} sentences.`,
  }),
  emptyAnswer: {
    ta: "இந்தக் கேள்விக்கு இன்னும் பதில் இல்லை. முதலில் பதிலைச் சொல்லுங்கள்.",
    en: "This question has no answer yet. Say your answer first.",
  },
  sayReplacement: (n, s) => ({
    student: true,
    ta: `வாக்கியம் ${n}: ${bare(s)}. இதற்குப் பதிலாகப் புதிய வாக்கியத்தைச் சொல்லுங்கள்.`,
    en: `Sentence ${n}: ${bare(s)}. Say the new sentence to replace it.`,
  }),
  sayInsert: (after) => ({
    ta: (after ? `வாக்கியம் ${after} க்குப் பிறகு ` : "தொடக்கத்தில் ") + "சேர்க்க வேண்டியதைச் சொல்லுங்கள்.",
    en: (after ? `After sentence ${after}: ` : "At the start: ") + "say what you want to add.",
  }),
  confirmReplace: (n, s) => ({
    student: true,
    ta: `வாக்கியம் ${n} இப்படி மாறும்: ${bare(s)}. சரியா?`,
    en: `Sentence ${n} will become: ${bare(s)}. Correct?`,
  }),
  confirmDelete: (n, s) => ({
    student: true,
    ta: `வாக்கியம் ${n}: ${bare(s)}. இதை நீக்கவா?`,
    en: `Sentence ${n}: ${bare(s)}. Delete it?`,
  }),
  // Before submit: a word the speech engine probably heard wrongly (it sounds like the word the model thinks was said).
  mishear: (q, heard, alt) => ({
    student: true,
    ta: `சமர்ப்பிக்கும் முன்: கேள்வி ${q}. நான் கேட்டது '${heard}'. நீங்கள் சொன்னது '${alt}' தானா? ஆமாம் அல்லது இல்லை என்று சொல்லுங்கள்.`,
    en: `Before you submit: question ${q}. I heard '${heard}'. Did you mean '${alt}'? Say yes or no.`,
  }),
  screenTalk: (q, n, s) => ({
    student: true,
    ta: `சமர்ப்பிக்கும் முன்: கேள்வி ${q}, வாக்கியம் ${n}: ${bare(s)}. இது பதில் இல்லாமல் என்னிடம் பேசியது போல் இருக்கிறது. இதை நீக்கவா? ஆமாம் அல்லது இல்லை என்று சொல்லுங்கள்.`,
    en: `Before you submit: question ${q}, sentence ${n} says: '${bare(s)}'. That sounds like you were talking to me, not answering. Shall I delete it? Say yes or no.`,
  }),
  confirmInsert: (s) => ({
    student: true,
    ta: `இதைச் சேர்க்கவா: ${bare(s)}?`,
    en: `Add this: ${bare(s)}?`,
  }),
  confirmUndo: (desc) => ({
    student: true,
    ta: `கடைசி மாற்றம்: ${desc ? desc.ta : ""}. அதைத் திரும்பப் பெற்று பழையபடி வைக்கவா?`,
    en: `Last change: ${desc ? desc.en : ""}. Undo it?`,
  }),
  descAdded: (s) => ({ ta: `சேர்த்தது: ${bare(s)}`, en: `added "${bare(s)}"` }),
  descDeleted: (n, s) => ({ ta: `வாக்கியம் ${n} நீக்கியது: ${bare(s)}`, en: `deleted sentence ${n}, "${bare(s)}"` }),
  descReplaced: (n, old) => ({ ta: `வாக்கியம் ${n} மாற்றியது; முன்பு அது: ${bare(old)}`, en: `changed sentence ${n}; it was "${bare(old)}"` }),
  didYouMean: (intent, t) => ({
    student: true,
    ta: `"${bare(t)}" என்று கேட்டேன். ${CMD_TA[intent] || "கட்டளை"} வேண்டுமா? ஆமாம் என்றால் செய்கிறேன்; இல்லை என்றால் இதைப் பதிலாக எழுதுகிறேன்.`,
    en: `I heard "${bare(t)}". Did you mean ${CMD_EN[intent] || "a command"}? Yes, and I will do it; no, and I will write it into your answer.`,
  }),
  confirmAsAnswer: (t) => ({
    student: true,
    ta: `"${bare(t)}" என்று கேட்டேன். இது கட்டளை போல் உள்ளது. இதைப் பதிலாக எழுதவா?`,
    en: `I heard "${bare(t)}". It sounds like a command. Shall I write it into your answer?`,
  }),
  writeThis: (t) => ({
    student: true,
    ta: `"${bare(t)}" என்று கேட்டேன். இது பதில் போல் இல்லை. இதைப் பதிலில் எழுதவா?`,
    en: `I heard "${bare(t)}". That does not sound like answer text. Shall I write it into your answer?`,
  }),
  heardShort: (t) => ({ student: true, ta: `"${bare(t)}" என்று கேட்டேன்.`, en: `I heard "${bare(t)}".` }),
  heldDropped: (t) => ({
    student: true,
    ta: `"${bare(t)}" என்பதைப் பதிலில் சேர்க்கவில்லை.`,
    en: `I did not add "${bare(t)}" to your answer.`,
  }),
  changeSkipped: {
    ta: "சரி, அந்த மாற்றத்தைச் செய்யவில்லை.",
    en: "OK, I did not make that change.",
  },
  brief: {
    ta: "சரி, இனி சுருக்கமாகச் சொல்கிறேன். முழு பதிலைக் கேட்க 'படி' என்று சொல்லுங்கள். முழுதாகக் கேட்க 'முழுசா' என்று சொல்லுங்கள்.",
    en: "OK, I will keep read-backs short from now on. Say 'read' to hear the whole answer, or 'full' for full read-backs.",
  },
  full: {
    ta: "சரி, இனி நீங்கள் சொன்னதை முழுதாகப் படித்துக் காட்டுகிறேன்.",
    en: "OK, from now on I will read back everything you say.",
  },
  added: (from, count) => ({
    ta: count > 1 ? `வாக்கியங்கள் ${from} முதல் ${from + count - 1} வரை சேர்ந்தன.` : `வாக்கியம் ${from} சேர்ந்தது.`,
    en: count > 1 ? `Sentences ${from} to ${from + count - 1} added.` : `Sentence ${from} added.`,
  }),
  onQuestion: (i) => ({ ta: `நாம் கேள்வி ${i} இல் இருக்கிறோம்.`, en: `We are on question ${i}.` }),
  waiting: { ta: "சரி. தயாரானதும் பேசுங்கள்.", en: "OK. Speak when you are ready." },
  quickHelp: (input, key) => ({
    ta: (input === "wispr-app"
      ? (key === "mac" ? "பதில் சொல்ல fn விசையை அழுத்திப் பிடியுங்கள். " : key === "windows" ? "பதில் சொல்ல Ctrl மற்றும் Windows விசைகளை அழுத்திப் பிடியுங்கள். " : "பதில் சொல்ல விஸ்பர் விசையை அழுத்திப் பிடியுங்கள். ")
      : "பதில் சொல்ல ஸ்பேஸ் பட்டனை அழுத்திப் பிடியுங்கள். ") + "எப்போதும் 'உதவி' என்று சொல்லலாம்.",
    en: (input === "wispr-app" ? "To answer, hold the Wispr key. " : "To answer, hold space. ") + "You can say 'help' at any time.",
  }),
  echoRemoved: (removed, kept = "") => {
    const n = removed.split(/\s+/).filter(Boolean).length;
    const r = removed.replace(/[.\s]+$/, "");
    if (kept && n > 6) return { // a long stretch of the question: name it briefly, keep moving
      student: true,
      ta: `நான் வாசித்த கேள்வியின் ${n} ${n === 1 ? "சொல்லை" : "சொற்களை"} விட்டுவிட்டேன், அவை தொடங்கியது: ${removed.split(/\s+/).slice(0, 3).join(" ")}. அவை உங்கள் சொற்கள் என்றால் மீண்டும் சொல்லுங்கள்.`,
      en: `I left out ${n} words of my own voice, starting "${removed.split(/\s+/).slice(0, 3).join(" ")}". If they were yours, say them again.`,
    };
    return {
      student: true,
      ta: `என் குரலில் இருந்து வந்தது போல் இருந்த இந்தச் சொற்களை நீக்கினேன்: ${r}. அவை உங்கள் சொற்கள் என்றால் மீண்டும் சொல்லுங்கள்.` +
        (kept ? "" : " மெல்லிய ஒலிக்குப் பிறகு பேசுங்கள்."),
      en: `I removed these words because they seemed to come from my own voice: ${r}. If they were yours, say them again.` +
        (kept ? "" : " Speak after the short beep."),
    };
  },
  connection: {
    ta: "இணைப்பில் சிக்கல். கடைசியாகச் சொன்னதை மீண்டும் சொல்லுங்கள்.",
    en: "Connection problem. Please say your last words again.",
  },
  pendingDropped: {
    ta: "நேரம் முடிந்ததால், உறுதி செய்யப்படாத கடைசி மாற்றம் சேர்க்கப்படவில்லை.",
    en: "Time is up, so the last change you had not confirmed was not applied.",
  },
  recordingsOff: {
    ta: "மைக் அனுமதி கிடைக்காததால் பதிவுகள் சேமிக்கப்படாது. தேர்வு வழக்கம்போல் தொடரும்.",
    en: "Without microphone permission, recordings will not be kept. The exam continues as normal.",
  },
  practiceOffer: {
    ta: "தேர்வுக்கு முன் ஒரு நிமிடப் பயிற்சி வேண்டுமா? பயிற்சியில் சொல்வது எதுவும் தேர்வில் சேராது. ஆமாம் அல்லது வேண்டாம் என்று சொல்லுங்கள்.",
    en: "Before the exam, would you like a one-minute practice? Nothing you say in practice goes into your exam. Say yes or no.",
  },
  practiceOfferAgain: {
    ta: "பயிற்சி வேண்டுமென்றால் 'ஆமாம்' என்று சொல்லுங்கள். நேரடியாகத் தேர்வுக்குச் செல்ல 'வேண்டாம்' என்று சொல்லுங்கள்.",
    en: "Say 'yes' for the practice, or 'no' to go straight to the exam.",
  },
  practiceSay: {
    noEcho: true,
    ta: "சரி. ஒலிக்குப் பின், ஏதேனும் ஒரு வாக்கியம் சொல்லுங்கள். உதாரணம்: என் பெயர் ரவி. எப்போது வேண்டுமானாலும் 'ஸ்கிப்' என்று சொன்னால் தேர்வு தொடங்கும்.",
    en: "OK. After the beep, say any sentence, for example: My name is Ravi. Say 'skip' at any time to start the exam.",
  },
  practiceDelete: {
    noEcho: true,
    ta: "இப்படித்தான் ஒவ்வொரு விடையும் படித்துக் காட்டப்படும். இப்போது சொல்லுங்கள்: கடைசி வாக்கியத்தை நீக்கு.",
    en: "That is how every answer is read back to you. Now say: delete the last sentence.",
  },
  practiceTryDelete: (t) => ({
    noEcho: true,
    ta: `அதை விடையாக எடுத்துக்கொண்டேன். மீண்டும் முயலுங்கள்: கடைசி வாக்கியத்தை நீக்கு.`,
    en: `I would have written that as an answer. Try again: delete the last sentence.`,
  }),
  practiceConfirmDelete: (t) => ({
    noEcho: true,
    ta: `இந்த வாக்கியத்தை நீக்கவா: ${t}? தேர்வில் எதையும் மாற்றும் முன் இப்படித்தான் கேட்பேன். 'ஆமாம்' அல்லது 'இல்லை' என்று சொல்லுங்கள்.`,
    en: `Shall I delete this sentence: ${t}? In the exam I always ask like this before I change anything. Say yes or no.`,
  }),
  practiceDeleteOk: {
    noEcho: true,
    ta: "சரி, நீக்கிவிட்டேன். தேர்வில் ஒவ்வொரு மாற்றமும் நீங்கள் 'ஆமாம்' சொன்ன பிறகுதான் நடக்கும்.",
    en: "Done, deleted. In the exam, every change waits for your yes, just like that.",
  },
  practiceKept: {
    noEcho: true,
    ta: "சரி, நீக்கவில்லை. தேர்வில் 'இல்லை' என்று சொன்னால் உங்கள் பதில் அப்படியே இருக்கும்.",
    en: "OK, I kept it. In the exam, saying no leaves your answer as it was.",
  },
  practiceMoveOn: {
    noEcho: true,
    ta: "பரவாயில்லை. தேர்வில் 'உதவி' என்று சொன்னால் எல்லா கட்டளைகளையும் கேட்கலாம்.",
    en: "That's fine. In the exam, say 'help' to hear all the commands.",
  },
  practiceRepeat: {
    noEcho: true,
    ta: "கடைசியாக, கேள்வியை மீண்டும் கேட்கச் சொல்லுங்கள்: என்ன கேள்வி?",
    en: "Last one. Ask me to repeat the question: say, what was the question?",
  },
  practiceRepeated: {
    noEcho: true,
    ta: "சரி. தேர்வில், 'என்ன கேள்வி' என்று சொன்னால் இப்படி கேள்வியை மீண்டும் படிப்பேன்.",
    en: "Right. In the exam, that is how you hear the question again.",
  },
  practiceTryRepeat: {
    noEcho: true,
    ta: "மீண்டும் முயலுங்கள்: என்ன கேள்வி?",
    en: "Try again: what was the question?",
  },
  practiceDone: {
    ta: "நன்று, பயிற்சி முடிந்தது. நான் பேசும்போது ஏதேனும் விசையை அழுத்தினால் நிறுத்துவேன். இப்போது தேர்வு தொடங்குகிறது.",
    en: "Well done, practice is over. Press any key while I am talking and I will stop. Your exam starts now.",
  },
  yesNo: {
    ta: "'ஆமாம்' அல்லது 'இல்லை' என்று சொல்லுங்கள்.",
    en: "Please say 'yes' or 'no'.",
  },
  applied: { ta: "சரி, மாற்றிவிட்டேன்.", en: "Done, changed." },
  confirmClear: (q, n) => ({
    ta: `கேள்வி ${q} க்கான முழு பதிலையும், ${n} வாக்கியங்களையும், நீக்கவா? பிறகு புதிதாகச் சொல்லலாம். தேவைப்பட்டால் 'பழையபடி' என்று சொல்லித் திரும்பப் பெறலாம்.`,
    en: `Delete your whole answer to question ${q}${n === 1 ? "" : `, all ${n} sentences,`} so you can say it again? You can say 'undo' to get it back.`,
  }),
  cleared: (q) => ({
    ta: `கேள்வி ${q} க்கான பதில் நீக்கப்பட்டது. இப்போது புதிய பதிலைச் சொல்லுங்கள்.`,
    en: `Your answer to question ${q} is deleted. Say your new answer now.`,
  }),
  descCleared: (n) => ({ ta: `முழு பதிலும் நீக்கியது, ${n} ${n === 1 ? "வாக்கியம்" : "வாக்கியங்கள்"}`, en: `deleted the whole answer, ${n} sentences` }),
  cancelled: { ta: "சரி, எதையும் மாற்றவில்லை.", en: "OK, nothing changed." },
  nothingToUndo: { ta: "திரும்பப் பெற மாற்றம் எதுவும் இல்லை.", en: "There is no change to undo." },
  readAnswer: (i, sents) => ({
    student: true,
    ta: sents.length ? `கேள்வி ${i} க்கான உங்கள் பதில். ${numbered(sents)}` : `கேள்வி ${i} க்கு இன்னும் பதில் இல்லை.`,
    en: sents.length ? `Your answer to question ${i}. ${numberedEn(sents)}` : `Question ${i} has no answer yet.`,
  }),
  help: (input) => ({
    ta: (input === "wispr-app" ? "விஸ்பர் விசையை அழுத்திப் பதிலைச் சொல்லுங்கள். " : "ஸ்பேஸ் பட்டனை அழுத்திப் பதிலைச் சொல்லுங்கள். ") +
      "கட்டளைகள்: மறுபடி, படி, நிலை, திருத்தம், பதிலை மாத்தணும், எழுத்துக்கூட்டு இரண்டு, சுருக்கமா, முழுசா, அடுத்த கேள்வி, முந்தைய கேள்வி, கேள்வி மூன்று, நேரம், மெதுவா, வேகமா, குறியிடு, சரிபார், முடிஞ்சது. நான் பேசும்போது ஏதேனும் விசையை அழுத்தினால் நிறுத்துவேன்.",
    en: (input === "wispr-app" ? "Hold the Wispr key and speak your answer. " : "Hold space and speak your answer. ") +
      "Commands: repeat, read, status, edit, change my answer, spell 2, brief, full, next question, previous question, question 3, time, slower, faster, flag this, review, done. Press any key while I am talking to stop me.",
  }),
  // help that fits the question: a short list first, the full list when 'help' is said again
  helpFor: (type, input) => {
    const again = { ta: " எல்லாக் கட்டளைகளுக்கும் மீண்டும் 'உதவி' என்று சொல்லுங்கள்.", en: " Say help again for all commands." };
    const t = type === "blank" ? {
      ta: "கோடிட்ட இடத்திற்கான சொல்லைச் சொல்லுங்கள்; மாற்ற, புதிய சொல்லைச் சொல்லுங்கள். மற்ற கட்டளைகள்: மறுபடி, அடுத்த கேள்வி, என் பதிலைப் படி, நேரம், முடிஞ்சது.",
      en: "Say the word for the blank; say a new word to change it. Also: repeat, next question, read my answer, time left, I am done.",
    } : type === "choose" ? {
      ta: "விடையின் எழுத்தைச் சொல்லுங்கள், உதாரணம் ஆ, அல்லது விடையின் சொற்களைச் சொல்லுங்கள். மாற்ற வேறு எழுத்தைச் சொல்லுங்கள். மற்ற கட்டளைகள்: விடைகளைக் கேட்க மறுபடி, அடுத்த கேள்வி, நேரம், முடிஞ்சது.",
      en: "Say the letter, for example B, or the words of the option. Say another letter to change it. Also: repeat to hear the options, next question, time left, I am done.",
    } : {
      ta: "உங்கள் பதிலைச் சொல்லுங்கள்; ஒவ்வொரு வாக்கியத்தையும் திரும்பப் படிப்பேன். திருத்த: கடைசி வாக்கியத்தை நீக்கு, இரண்டாவது வாக்கியத்தை மாற்று, பழையபடி. மற்ற கட்டளைகள்: என் பதிலைப் படி, அடுத்த கேள்வி, நேரம், முடிஞ்சது.",
      en: "Speak your answer; I read each sentence back. To fix it: delete the last sentence, change sentence 2, undo. Also: read my answer, next question, time left, I am done.",
    };
    return { ta: t.ta + again.ta, en: t.en + again.en };
  },
  helpFull: (input) => ({
    ta: "எல்லாக் கட்டளைகளும். " +
      ["நகர", "கேட்க", "திருத்த", "பின்னர் வர", "வேகம்", "முடிக்க"].map((g, k) => `${g}: ${HELP_COMMANDS.ta[k].join(", ")}.`).join(" ") +
      " நான் பேசும்போது ஏதேனும் விசையை அழுத்தினால் நிறுத்துவேன்.",
    en: "All commands. " +
      ["To move", "To hear", "To fix", "To come back later", "Speed", "To finish"].map((g, k) => `${g}: ${HELP_COMMANDS.en[k].join(", ")}.`).join(" ") +
      " Press any key while I am talking to stop me.",
  }),
  timeBack: (mins, secsLeft) => ({
    important: true,
    ta: `தேர்வுக் கணினி ${mins} ${mins === 1 ? "நிமிடம்" : "நிமிடங்கள்"} இயங்கவில்லை. அந்த நேரம் உங்களுக்குத் திரும்பத் தரப்பட்டது. ${leftTa(secsLeft)}`,
    en: `The exam computer was off for ${mins} ${mins === 1 ? "minute" : "minutes"}. That time has been given back to you. ${leftEn(secsLeft)}`,
  }),
  timeCheck: {
    important: true,
    ta: "உங்கள் நேரம் முடிந்திருக்கலாம், ஆனால் சரிபார்க்கத் தேர்வுக் கணினியை அடைய முடியவில்லை. உங்கள் பதில்கள் இந்தக் கணினியில் பாதுகாப்பாக உள்ளன. ஆசிரியரை அழையுங்கள்.",
    en: "Your time may be over, but I cannot reach the exam computer to check. Your answers are kept on this computer. Please call your teacher.",
  },
  status: (q, total, answered, sents, mins) => ({
    ta: `நீங்கள் கேள்வி ${q} இல் இருக்கிறீர்கள். மொத்தம் ${total} ${total === 1 ? "கேள்வி" : "கேள்விகள்"}. ${answered} ${answered === 1 ? "கேள்விக்கு" : "கேள்விகளுக்கு"}ப் பதில் உள்ளது. ` +
      `இந்தப் பதிலில் ${sents} ${sents === 1 ? "வாக்கியம்" : "வாக்கியங்கள்"}.` + (mins !== null ? ` ${leftTa(mins)}` : ""),
    en: `You are on question ${q} of ${total}. ${answered} answered. This answer has ${sents} ${sents === 1 ? "sentence" : "sentences"}.` +
      (mins !== null ? ` ${leftEn(mins)}` : ""),
  }),
  timeLeft: (secs) => ({ ta: leftTa(secs), en: leftEn(secs) }), // seconds left: "1 minute", "30 seconds"
  timeWarn: (secs) => {  // seconds left: "1 minute", "30 seconds", never "1 minutes" with 30 s to go
    const m = Math.round(secs / 60);
    return secs >= 90
      ? { important: true, ta: `இன்னும் ${m} நிமிடங்கள் மட்டுமே உள்ளன.`, en: `Only ${m} minutes left.` }
      : secs >= 50
        ? { important: true, ta: "இன்னும் ஒரு நிமிடம் மட்டுமே உள்ளது.", en: "Only 1 minute left." }
        : { important: true, ta: `இன்னும் ${secs} ${secs === 1 ? "விநாடி மட்டுமே உள்ளது" : "விநாடிகள் மட்டுமே உள்ளன"}.`, en: `Only ${secs} seconds left.` };
  },
  paused: {
    important: true,
    ta: "உங்கள் ஆசிரியர் தேர்வை இடைநிறுத்தியுள்ளார். நேரம் நின்றுவிட்டது; உங்கள் நேரம் வீணாகாது. ஆசிரியர் மீண்டும் தொடங்கும் வரை காத்திருங்கள்.",
    en: "Your teacher has paused the exam. The clock has stopped, so you lose no time. Please wait until your teacher starts it again.",
  },
  stillPaused: {
    ta: "தேர்வு இன்னும் இடைநிறுத்தத்தில் உள்ளது; நீங்கள் சொன்னது எழுதப்படவில்லை. ஆசிரியர் மீண்டும் தொடங்கிய பின் சொல்லுங்கள்.",
    en: "The exam is still paused, so that was not written. Please say it again after your teacher starts the exam again.",
  },
  resumed: (secs, q) => ({
    important: true,
    ta: `தேர்வு மீண்டும் தொடங்கியது. ${leftTa(secs)} நீங்கள் கேள்வி ${q}-இல் இருக்கிறீர்கள்.`,
    en: `The exam has started again. ${leftEn(secs)} You are on question ${q}.`,
  }),
  timeUp: { ta: "நேரம் முடிந்தது. உங்கள் பதில்களைச் சமர்ப்பிக்கிறேன்.", en: "Time is up. Submitting your answers." },
  noTimer: { ta: "இந்தத் தேர்வுக்கு நேரக் கட்டுப்பாடு இல்லை.", en: "This paper has no time limit." },
  firstQuestion: { ta: "இதுதான் முதல் கேள்வி.", en: "This is the first question." },
  lastQuestion: {
    ta: "இதுதான் கடைசி கேள்வி. தேர்வை முடிக்க 'முடிஞ்சது' என்று சொல்லுங்கள்.",
    en: "This is the last question. Say 'I am done' to finish the exam.",
  },
  noSuchSection: (n, have) => ({
    ta: `பகுதி ${LETTERS_TA[n - 1]} இல்லை. இந்தத் தேர்வில் உள்ள பகுதிகள்: ${have.map((k) => LETTERS_TA[k - 1]).join(", ")}.`,
    en: `There is no section ${LETTERS_EN[n - 1]}. This paper has sections ${have.map((k) => LETTERS_EN[k - 1]).join(", ")}.`,
  }),
  noSuchQuestion: (n, total) => ({
    ta: `கேள்வி ${n} இல்லை. மொத்தம் ${total} கேள்விகள்.`,
    en: `There is no question ${n}. There are ${total} questions.`,
  }),
  speed: (r) => ({ ta: `வேகம் ${r}.`, en: `Speed ${r}.` }),
  confirmFinish: (answered, total, empty = [], flagged = []) => {
    const list = (xs, and) => (xs.length > 1 ? xs.slice(0, -1).join(", ") + ` ${and} ` + xs[xs.length - 1] : String(xs[0]));
    return {
      ta: `${total} ${total === 1 ? "கேள்வியில்" : "கேள்விகளில்"} ${answered} ${answered === 1 ? "கேள்விக்கு" : "கேள்விகளுக்கு"}ப் பதில் சொல்லியுள்ளீர்கள். ` +
        (empty.length ? `கேள்வி ${list(empty, "மற்றும்")} க்கு இன்னும் விடை இல்லை. ` : "") +
        (flagged.length ? `கேள்வி ${list(flagged, "மற்றும்")} குறியிடப்பட்டுள்ளது. ` : "") +
        "தேர்வை முடித்துச் சமர்ப்பிக்கவா? சமர்ப்பிக்க 'ஆமாம்', தொடர்ந்து எழுத 'இல்லை' என்று சொல்லுங்கள்.",
      en: `You have answered ${answered} of ${total} questions. ` +
        (empty.length ? `Question${empty.length > 1 ? "s" : ""} ${list(empty, "and")} ${empty.length > 1 ? "have" : "has"} no answer yet. ` : "") +
        (flagged.length ? `You flagged question${flagged.length > 1 ? "s" : ""} ${list(flagged, "and")} to come back to. ` : "") +
        "Finish and submit the exam? Say yes to submit, or no to keep writing.",
    };
  },
  flagged: (n) => ({
    ta: `கேள்வி ${n} குறியிடப்பட்டது. பின்னர் திரும்ப வர 'சரிபார்' என்று சொல்லுங்கள்.`,
    en: `Question ${n} flagged. Say 'review' later to come back to it.`,
  }),
  unflagged: (n) => ({ ta: `கேள்வி ${n} இன் குறி நீக்கப்பட்டது.`, en: `Flag removed from question ${n}.` }),
  notFlagged: (n) => ({ ta: `கேள்வி ${n} குறியிடப்படவில்லை.`, en: `Question ${n} is not flagged.` }),
  review: (empty, flagged, total, current = 0) => {
    const list = (xs, and) => (xs.length > 1 ? xs.slice(0, -1).join(", ") + ` ${and} ` + xs[xs.length - 1] : String(xs[0]));
    if (!empty.length && !flagged.length) return {
      ta: `எல்லா ${total} கேள்விகளுக்கும் பதில் உள்ளது, எதுவும் குறியிடப்படவில்லை. முடிக்க 'முடிஞ்சது' என்று சொல்லுங்கள்.`,
      en: `All ${total} questions have an answer and none are flagged. Say 'I am done' to finish.`,
    };
    const todo = [...new Set([...empty, ...flagged])].sort((a, b) => a - b);
    const first = todo.find((x) => x !== current) || todo[0];
    return {
      ta: (empty.length ? `விடை இல்லாத கேள்வி: ${list(empty, "மற்றும்")}. ` : "") +
        (flagged.length ? `குறியிட்ட கேள்வி: ${list(flagged, "மற்றும்")}. ` : "") +
        (first === current ? `நீங்கள் இப்போது கேள்வி ${first} இல் இருக்கிறீர்கள்.` : `கேள்வி ${first} க்குச் செல்ல 'கேள்வி ${first}' என்று சொல்லுங்கள்.`),
      en: (empty.length ? `No answer yet: question${empty.length > 1 ? "s" : ""} ${list(empty, "and")}. ` : "") +
        (flagged.length ? `Flagged: question${flagged.length > 1 ? "s" : ""} ${list(flagged, "and")}. ` : "") +
        (first === current ? `You are on question ${first} now.` : `Say 'question ${first}' to go there.`),
    };
  },
  finished: (words, ok) => ok === null ? ({
    ta: `தேர்வு முடிந்தது. மொத்தம் ${words} ${words === 1 ? "சொல்" : "சொற்கள்"}. உங்கள் விடைத்தாளைச் சரிபார்க்க ஆசிரியரிடம் தெரிவியுங்கள்.`,
    en: `The exam is closed. ${words} ${words === 1 ? "word" : "words"} in total. Please tell your teacher, so they can check your answer paper.`,
  }) : ({
    ta: `தேர்வு சமர்ப்பிக்கப்பட்டது. மொத்தம் ${words} ${words === 1 ? "சொல்" : "சொற்கள்"}. ` +
      (ok ? "உங்கள் பதில்கள் சரியாகச் சேமிக்கப்பட்டன. முடித்துவிட்டதை ஆசிரியரிடம் தெரிவியுங்கள்." : "சேமிப்பில் சிக்கல் உள்ளது. ஆசிரியரிடம் தெரிவியுங்கள்."),
    en: `Exam submitted. ${words} ${words === 1 ? "word" : "words"} in total. ` +
      (ok ? "Your answers were saved correctly. Please tell your teacher that you have finished." : "There was a problem saving. Tell your teacher."),
  }),
  saveError: {
    ta: "இப்போது சேமிக்க முடியவில்லை. இந்தக் கணினியில் ஒரு நகல் வைத்துள்ளேன்; நானே மீண்டும் முயற்சிக்கிறேன். இந்தப் பக்கத்தை மூட வேண்டாம்.",
    en: "Could not save just now. I kept a copy on this computer and will keep trying by myself. Do not close this page.",
  },
  saveRecovered: { ta: "சேமித்துவிட்டேன். உங்கள் பதில்கள் இப்போது பாதுகாப்பாக உள்ளன.", en: "Saved. Your answers are safe now." },
  submitPending: {
    ta: "தேர்வுக் கணினியுடன் இணைப்பு கிடைக்கவில்லை, அதனால் தேர்வு இன்னும் சமர்ப்பிக்கப்படவில்லை. உங்கள் பதில்கள் இந்தக் கணினியில் பாதுகாப்பாக உள்ளன; நானே தொடர்ந்து முயற்சிக்கிறேன். இந்தப் பக்கத்தை மூட வேண்டாம். நேரம் ஆனால் ஆசிரியரை அழையுங்கள்.",
    en: "I could not reach the exam computer, so your exam is not submitted yet. Your answers are safe on this computer and I will keep trying. Do not close this page. If it takes long, call your teacher.",
  },
  submitWaiting: { ta: "இன்னும் சமர்ப்பிக்க முயற்சிக்கிறேன். காத்திருங்கள், அல்லது ஆசிரியரை அழையுங்கள்.", en: "Still trying to submit your exam. Please wait, or call your teacher." },
  resubmitting: { ta: "நீங்கள் தேர்வைச் சமர்ப்பிக்கச் சொல்லியிருந்தீர்கள். இப்போது சமர்ப்பிக்கிறேன்.", en: "You had asked to submit your exam. Submitting it now." },
  openedElsewhere: {
    ta: "இந்தத் தேர்வு வேறு கணினியில் திறக்கப்பட்டுள்ளது, அதனால் இந்தப் பக்கம் இனி சேமிக்காது. ஆசிரியரை அழையுங்கள்.",
    en: "This exam was opened on another computer, so this page can no longer save. Please call your teacher.",
  },
  examRemoved: {
    ta: "இந்தத் தேர்வு தேர்வுக் கணினியிலிருந்து நீக்கப்பட்டது, அதனால் இந்தப் பக்கம் இனி சேமிக்காது. ஆசிரியரை அழையுங்கள்.",
    en: "This exam was removed from the exam computer, so this page can no longer save. Please call your teacher.",
  },
  sayStart: { ta: "தொடங்க 'தொடங்கு' என்று சொல்லுங்கள்.", en: "Say 'start' to begin." },
};

const CMD_TA = { time: "நேரம்", status: "நிலை", help: "உதவி", repeat: "கேள்வியை மீண்டும் கேட்க", readback: "உங்கள் பதிலைக் கேட்க",
  edit: "திருத்தம்", spell: "எழுத்துக்கூட்டல்", next: "அடுத்த கேள்வி", prev: "முந்தைய கேள்வி", finish: "தேர்வை முடிக்க", goto: "வேறு கேள்விக்குச் செல்ல", clear: "முழு பதிலையும் நீக்கி மீண்டும் சொல்ல",
  slower: "மெதுவாகப் பேச", faster: "வேகமாகப் பேச", undo: "பழையபடி", wait: "காத்திருக்க",
  stop: "நான் பேசுவதை நிறுத்த", brief: "சுருக்கமாகப் படிக்க", full: "முழுமையாகப் படிக்க", flag: "இந்தக் கேள்வியைக் குறியிட", unflag: "குறியை நீக்க", review: "மீதமுள்ள கேள்விகளைக் கேட்க" };
const CMD_EN = { time: "the time left", status: "where you are", help: "help", repeat: "the question again", readback: "your answer read out",
  edit: "edit", spell: "spelling", next: "the next question", prev: "the previous question", finish: "to finish the exam", goto: "to go to another question", clear: "to delete your whole answer and say it again",
  slower: "slower speech", faster: "faster speech", undo: "undo", wait: "wait",
  stop: "stop talking", brief: "short read-backs", full: "full read-backs", flag: "to flag this question", unflag: "to remove the flag", review: "to hear which questions are left" };

// Words sent to Wispr as a dictionary so commands are recognised reliably.
export const COMMAND_WORDS = [
  "தொடங்கு", "மறுபடி", "படி", "திருத்தம்", "அடுத்த கேள்வி", "முந்தைய கேள்வி", "நேரம்", "மெதுவா",
  "வேகமா", "முடிஞ்சது", "ஆமாம்", "இல்லை", "பழையபடி", "மாற்று", "நீக்கு", "சேர்", "வாக்கியம்", "உதவி",
  "எழுத்துக்கூட்டு", "நிலை",
];

// The voice-first start (the home page with no exam open, and the exam list's wake line): spoken
// in English and then in Tamil, as the language chooser is.
export const HOME = {
  wake: { en: "Press any key to begin.", ta: "தொடங்க ஏதேனும் ஒரு விசையை அழுத்துங்கள்." },
  none: {
    en: "Ezhuthu. No exam is open right now. To practise, say practice, English or Tamil, or press E or T.",
    ta: "எழுத்து. இப்போது தேர்வு எதுவும் திறக்கப்படவில்லை. பயிற்சி செய்ய, பயிற்சி, ஆங்கிலம் அல்லது தமிழ் என்று சொல்லுங்கள், அல்லது E அல்லது T அழுத்துங்கள்.",
  },
  choices: {
    en: "Ezhuthu. For an English exam, press E. For a Tamil exam, press T.",
    ta: "எழுத்து. ஆங்கிலத் தேர்வுக்கு E அழுத்துங்கள். தமிழ்த் தேர்வுக்கு T அழுத்துங்கள்.",
  },
};
