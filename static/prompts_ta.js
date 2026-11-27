// Every sentence the app speaks, in Tamil (spoken) with an English gloss (shown on screen).
// Keep all spoken wording here so a Tamil speaker can review it in one place.

const bare = (s) => s.replace(/[.?!।]+$/, "");
const numbered = (sents, from = 1) =>
  sents.map((s, i) => `வாக்கியம் ${from + i}: ${s}`).join(" ");
const numberedEn = (sents, from = 1) =>
  sents.map((s, i) => `Sentence ${from + i}: ${s}`).join(" ");

export const P = {
  welcome: (mode, input) => ({
    ta: "வணக்கம். இது எழுத்து. உங்கள் குரலால், யாருடைய உதவியும் இல்லாமல் தேர்வு எழுதலாம். " +
      (mode === "exam" ? "இது தேர்வு முறை. " : "இது பயிற்சி முறை. ") +
      (input === "wispr-app"
        ? "நான் பேசி முடித்ததும் ஒரு மெல்லிய ஒலி கேட்கும். அதன் பிறகு விஸ்பர் ஃப்ளோ பட்டனை அழுத்திப் பிடித்தபடி பேசுங்கள், முடித்ததும் விடுங்கள். "
        : "ஸ்பேஸ் பட்டனை அழுத்திப் பிடித்தபடி பேசுங்கள், பேசி முடித்ததும் விடுங்கள். ") +
      "தொடங்க 'தொடங்கு' என்று சொல்லுங்கள்.",
    en: "Hello. This is Ezhuthu. You can write your exam by voice, with no one's help. " +
      (mode === "exam" ? "This is exam mode. " : "This is practice mode. ") +
      (input === "wispr-app"
        ? "When I finish speaking you will hear a low tone. Then hold the Wispr Flow key while you speak, and release it when you finish. "
        : "Hold the space bar while you speak and release it when you finish. ") +
      "Say 'start' to begin.",
  }),
  examIntro: (title, n, minutes, mode) => ({
    ta: `${title}. மொத்தம் ${n} கேள்விகள்.` +
      (minutes ? ` நேரம் ${minutes} நிமிடங்கள். நேரம் முடிந்ததும் பதில்கள் தானாகச் சமர்ப்பிக்கப்படும்.` :
        mode === "practice" ? " பயிற்சி முறையில் நேரக் கட்டுப்பாடு இல்லை." : "") +
      " எப்போது வேண்டுமானாலும் 'உதவி' என்று சொல்லலாம்.",
    en: `${title}. ${n} questions.` +
      (minutes ? ` Time: ${minutes} minutes. Answers are submitted automatically when time is up.` :
        mode === "practice" ? " Practice mode has no time limit." : "") +
      " Say 'help' at any time.",
  }),
  resumed: {
    ta: "மீண்டும் வருக. உங்கள் பதில்கள் பாதுகாப்பாக உள்ளன. நீங்கள் விட்ட இடத்திலிருந்து தொடரலாம்.",
    en: "Welcome back. Your answers are safe. Continue from where you stopped.",
  },
  spell: (n, sentence) => {
    const seg = new Intl.Segmenter("ta", { granularity: "grapheme" });
    const ws = sentence.replace(/[.?!।,]/g, "").split(/\s+/).filter(Boolean);
    const letters = (w) => [...seg.segment(w)].map((g) => g.segment).join(", ");
    return {
      ta: `வாக்கியம் ${n}, எழுத்துக்கூட்டி. ` + ws.map((w, i) => `சொல் ${i + 1}: ${w}. ${letters(w)}.`).join(" "),
      en: `Sentence ${n}, spelled out. ` + ws.map((w, i) => `Word ${i + 1}: ${w} (${letters(w)})`).join(" "),
    };
  },
  question: (i, q, input) => ({
    ta: `கேள்வி ${i}. ${q.text_ta} ${q.marks} மதிப்பெண்கள். ` + (input === "wispr-app"
      ? "தயாரானதும் விஸ்பர் பட்டனை அழுத்திப் பேசுங்கள்."
      : "பதில் சொல்லத் தயாரானதும் பட்டனை அழுத்திப் பேசுங்கள்."),
    en: `Question ${i}. ${q.text_en || ""} ${q.marks} marks. ` + (input === "wispr-app"
      ? "Hold the Wispr key and speak when you are ready."
      : "Hold the button and speak when you are ready."),
  }),
  heard: (sents, from) => ({
    ta: `நான் கேட்டது. ${numbered(sents, from)}`,
    en: `I heard: ${numberedEn(sents, from)}`,
  }),
  guardFallback: {
    ta: "சுத்தம் செய்ததில் புதிய சொல் வந்ததால், நீங்கள் சொன்னபடியே வைத்திருக்கிறேன்.",
    en: "The cleanup produced a word you did not say, so I kept your exact words instead.",
  },
  notHeard: {
    ta: "சரியாகக் கேட்கவில்லை. மைக்கை அருகில் வைத்து மீண்டும் சொல்லுங்கள்.",
    en: "I didn't hear that clearly. Hold the mic closer and say it again.",
  },
  wrongLang: {
    ta: "நீங்கள் தமிழில் பேசியது போல் தெரியவில்லை. மீண்டும் தமிழில் சொல்லுங்கள்.",
    en: "That did not sound like Tamil. Please say it again in Tamil.",
  },
  netError: {
    ta: "குரல் சேவையுடன் இணைப்பில் பிழை. மீண்டும் சொல்லுங்கள்.",
    en: "Could not reach the speech service. Please say it again.",
  },
  switchedToBrowser: {
    ta: "விஸ்பர் சேவை வேலை செய்யவில்லை. இனி உலாவியின் குரல் அறிதலைப் பயன்படுத்துகிறேன்.",
    en: "The Wispr service is not working. Switching to the browser's speech recognition.",
  },
  noStt: {
    ta: "இந்த உலாவியில் குரல் அறிதல் இல்லை. Chrome உலாவியைப் பயன்படுத்துங்கள்.",
    en: "This browser has no speech recognition. Please use Chrome.",
  },
  editPrompt: {
    ta: "திருத்தம். என்ன மாற்ற வேண்டும்? உதாரணம்: இரண்டாவது வாக்கியத்தை மாற்று, கடைசி வாக்கியத்தை நீக்கு, இதற்குப் பிறகு சேர், அல்லது ரத்து.",
    en: "Edit. What should change? For example: change sentence 2, delete the last sentence, add after this, or undo.",
  },
  notUnderstood: {
    ta: "புரியவில்லை. இப்படிச் சொல்லுங்கள்: இரண்டாவது வாக்கியத்தை மாற்று, கடைசி வாக்கியத்தை நீக்கு, அல்லது ஒரு வரி சேர்.",
    en: "I didn't understand. Try: change sentence 2, delete the last sentence, or add a line.",
  },
  keepAsIs: {
    ta: "மூன்று முறை புரியவில்லை. பதிலை அப்படியே வைக்கிறேன். மீண்டும் முயல 'திருத்தம்' என்று சொல்லுங்கள்.",
    en: "Three tries without understanding. I'll keep the answer as it is. Say 'edit' to try again.",
  },
  noSuchSentence: (n, total) => ({
    ta: `வாக்கியம் ${n} இல்லை. இந்தப் பதிலில் ${total} வாக்கியங்கள் உள்ளன.`,
    en: `There is no sentence ${n}. This answer has ${total} sentences.`,
  }),
  emptyAnswer: {
    ta: "இந்தக் கேள்விக்கு இன்னும் பதில் இல்லை. முதலில் பதிலைச் சொல்லுங்கள்.",
    en: "This question has no answer yet. Say your answer first.",
  },
  sayReplacement: (n, s) => ({
    ta: `வாக்கியம் ${n}: ${bare(s)}. இதற்குப் பதிலாகப் புதிய வாக்கியத்தைச் சொல்லுங்கள்.`,
    en: `Sentence ${n}: ${bare(s)}. Say the new sentence to replace it.`,
  }),
  sayInsert: {
    ta: "சேர்க்க வேண்டியதைச் சொல்லுங்கள்.",
    en: "Say what you want to add.",
  },
  confirmReplace: (n, s) => ({
    ta: `வாக்கியம் ${n} இப்படி மாறும்: ${bare(s)}. சரியா?`,
    en: `Sentence ${n} will become: ${bare(s)}. Correct?`,
  }),
  confirmDelete: (n, s) => ({
    ta: `வாக்கியம் ${n}: ${bare(s)}. இதை நீக்கவா?`,
    en: `Sentence ${n}: ${bare(s)}. Delete it?`,
  }),
  confirmInsert: (s) => ({
    ta: `இதைச் சேர்க்கவா: ${bare(s)}`,
    en: `Add this: ${bare(s)}?`,
  }),
  confirmUndo: {
    ta: "கடைசி மாற்றத்தை ரத்து செய்யவா?",
    en: "Undo the last change?",
  },
  yesNo: {
    ta: "'ஆமாம்' அல்லது 'இல்லை' என்று சொல்லுங்கள்.",
    en: "Please say 'yes' or 'no'.",
  },
  applied: { ta: "சரி, மாற்றிவிட்டேன்.", en: "Done, changed." },
  cancelled: { ta: "சரி, எதையும் மாற்றவில்லை.", en: "OK, nothing changed." },
  nothingToUndo: { ta: "ரத்து செய்ய மாற்றம் எதுவும் இல்லை.", en: "There is no change to undo." },
  readAnswer: (i, sents) => ({
    ta: sents.length ? `கேள்வி ${i} க்கான உங்கள் பதில். ${numbered(sents)}` : `கேள்வி ${i} க்கு இன்னும் பதில் இல்லை.`,
    en: sents.length ? `Your answer to question ${i}. ${numberedEn(sents)}` : `Question ${i} has no answer yet.`,
  }),
  help: {
    ta: "பட்டனை அழுத்திப் பதிலைச் சொல்லுங்கள். கட்டளைகள்: மறுபடி, படி, நிலை, திருத்தம், எழுத்துக்கூட்டு இரண்டு, அடுத்த கேள்வி, முந்தைய கேள்வி, கேள்வி மூன்று, நேரம், மெதுவா, வேகமா, முடிஞ்சது.",
    en: "Hold the button and speak your answer. Commands: repeat, read, status, edit, spell 2, next question, previous question, question 3, time, slower, faster, done.",
  },
  status: (q, total, answered, sents, mins) => ({
    ta: `நீங்கள் கேள்வி ${q} இல் இருக்கிறீர்கள். மொத்தம் ${total} கேள்விகள். ${answered} கேள்விகளுக்குப் பதில் உள்ளது. ` +
      `இந்தப் பதிலில் ${sents} வாக்கியங்கள்.` + (mins !== null ? ` இன்னும் ${mins} நிமிடங்கள் உள்ளன.` : ""),
    en: `You are on question ${q} of ${total}. ${answered} answered. This answer has ${sents} sentences.` +
      (mins !== null ? ` ${mins} minutes left.` : ""),
  }),
  timeLeft: (m) => ({ ta: `இன்னும் ${m} நிமிடங்கள் உள்ளன.`, en: `${m} minutes left.` }),
  timeWarn: { ta: "இன்னும் ஐந்து நிமிடங்கள் மட்டுமே உள்ளன.", en: "Only five minutes left." },
  timeUp: { ta: "நேரம் முடிந்தது. உங்கள் பதில்களைச் சமர்ப்பிக்கிறேன்.", en: "Time is up. Submitting your answers." },
  noTimer: { ta: "இந்தத் தேர்வுக்கு நேரக் கட்டுப்பாடு இல்லை.", en: "This paper has no time limit." },
  firstQuestion: { ta: "இதுதான் முதல் கேள்வி.", en: "This is the first question." },
  lastQuestion: {
    ta: "இதுதான் கடைசி கேள்வி. தேர்வை முடிக்க 'முடிஞ்சது' என்று சொல்லுங்கள்.",
    en: "This is the last question. Say 'done' to finish the exam.",
  },
  noSuchQuestion: (n, total) => ({
    ta: `கேள்வி ${n} இல்லை. மொத்தம் ${total} கேள்விகள்.`,
    en: `There is no question ${n}. There are ${total} questions.`,
  }),
  speed: (r) => ({ ta: `வேகம் ${r}.`, en: `Speed ${r}.` }),
  confirmFinish: (answered, total) => ({
    ta: `${total} கேள்விகளில் ${answered} கேள்விகளுக்குப் பதில் சொல்லியுள்ளீர்கள். தேர்வை முடித்துச் சமர்ப்பிக்கவா?`,
    en: `You have answered ${answered} of ${total} questions. Finish and submit the exam?`,
  }),
  finished: (words, ok) => ({
    ta: `தேர்வு சமர்ப்பிக்கப்பட்டது. மொத்தம் ${words} சொற்கள். ` +
      (ok ? "நேர்மைச் சோதனை வெற்றி." : "நேர்மைச் சோதனையில் பிழை உள்ளது. ஆசிரியரிடம் தெரிவியுங்கள்."),
    en: `Exam submitted. ${words} words in total. ` +
      (ok ? "Integrity check passed." : "The integrity check found a problem. Tell your teacher."),
  }),
  saveError: {
    ta: "சேமிப்பதில் பிழை. உங்கள் பதில்கள் இந்தத் திரையில் உள்ளன.",
    en: "Could not save. Your answers are still on this screen.",
  },
  sayStart: { ta: "தொடங்க 'தொடங்கு' என்று சொல்லுங்கள்.", en: "Say 'start' to begin." },
};

// Words sent to Wispr as a dictionary so commands are recognised reliably.
export const COMMAND_WORDS = [
  "தொடங்கு", "மறுபடி", "படி", "திருத்தம்", "அடுத்த கேள்வி", "முந்தைய கேள்வி", "நேரம்", "மெதுவா",
  "வேகமா", "முடிஞ்சது", "ஆமாம்", "இல்லை", "ரத்து", "மாற்று", "நீக்கு", "சேர்", "வாக்கியம்", "உதவி",
  "எழுத்துக்கூட்டு",
];
