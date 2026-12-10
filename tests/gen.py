"""Seeded generators for the round 53 property tests (stdlib `random` only: no hypothesis).

One master seed, EZHUTHU_SEED (default 53). Every random draw comes from `rng(salt)`, so a test is
repeatable and a failure can be replayed. A failing case is always reported as

    seed=<seed> case=<index> <what failed>: input=<repr(input)>

through `Collector`, which keeps going after a failure so one run shows a whole class of cases.

The vocabulary is built from the product's own files (the bundled paper, the run sheets, the accuracy
references) and the lexicons in app.scribe_core, so a renamed command word moves the corpus with it.
The mutators reproduce what Wispr Flow does to a line: double spaces, newlines, decomposed Tamil
(NFD), joiner characters, a trailing "?", "3-க்கு", Tamil-script English, polite prefixes, thanks."""
import json
import os
import random
import re
import unicodedata
from collections import Counter
from pathlib import Path

from app import scribe_core as sc

ROOT = Path(__file__).resolve().parent.parent
SEED = int(os.environ.get("EZHUTHU_SEED", "53"))


def rng(salt) -> random.Random:
    """A generator that depends only on the master seed and a name."""
    return random.Random(f"ezhuthu:{SEED}:{salt}")


class Collector:
    """Collects failures instead of stopping at the first, then fails once with the seed, the case
    index and repr(input) of the first few of each kind."""

    def __init__(self, name):
        self.name, self.fails, self.n = name, {}, 0

    def check(self, ok, i, inp, what, detail=""):
        self.n += 1
        if not ok:
            self.fails.setdefault(what, []).append((i, inp, detail))

    def done(self, show=4):
        if not self.fails:
            return
        lines = [f"{self.name}: {sum(map(len, self.fails.values()))} failed of {self.n} checks (seed={SEED})"]
        for what, cases in self.fails.items():
            lines.append(f"  [{what}] {len(cases)} cases")
            for i, inp, detail in cases[:show]:
                lines.append(f"    seed={SEED} case={i} input={inp!r}" + (f"  -> {detail}" if detail else ""))
        raise AssertionError("\n".join(lines))


# ---------------------------------------------------------------- vocabulary from the product's files
PAPER = json.loads((ROOT / "data/papers/class10_science.json").read_text(encoding="utf-8"))


def _ref(lang, tag):
    p = ROOT / f"tools/accuracy/reference_{lang}.txt"
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith(tag + ":"):
            out.append(line[len(tag) + 1:].strip())
    return out


SENTENCES = {lang: _ref(lang, "A") for lang in ("ta", "en")}
REF_COMMANDS = {lang: [c.split("|")[0].strip() for c in _ref(lang, "C")] for lang in ("ta", "en")}
def _sheet(lang):
    # committed sources only (a local sheet_*.txt dump must not change the cases): the sample paper's text
    # and model answers, and the accuracy reference sentences
    key = "text_" + lang
    parts = list(SENTENCES[lang])
    for q in PAPER["questions"]:
        for k, v in q.items():
            if isinstance(v, str) and (k == key or k.endswith("_" + lang) or k in ("model", "model_" + lang)):
                parts.append(v)
    return " ".join(parts)


SHEET = {lang: _sheet(lang) for lang in ("ta", "en")}
SHEET_WORDS = {lang: [w for w in re.findall(r"[\w஀-௿']+", SHEET[lang]) if not w.isdigit()] for lang in SHEET}


def _paper_terms(lang):
    key = "text_" + lang
    out = set()
    for q in PAPER["questions"]:
        out.update(q.get("key_terms", []))
        out.update(q.get("accept", []))
        for o in q.get("options", []):
            out.add(o[lang])
    return sorted(t for t in out if t.strip())


TERMS = {lang: _paper_terms(lang) for lang in ("ta", "en")}
QUESTION_TEXT = {lang: [q["text_" + lang] for q in PAPER["questions"]] for lang in ("ta", "en")}

# the lexicons themselves, so the generator follows the product
FILLERS = sorted(sc.FILLER_TOKENS)
LEADING_PHRASES = [" ".join(p) for p in sc.LEADING_FILLER_PHRASES]
RESTART = [" ".join(c) for c in sc.RESTART_CUES]
ALL_COMMAND_WORDS = set().union(*sc.INTENT_WORDS.values())
POLITE_PREFIX = ["Sir,", "Ma'am,", "Please", "Kindly", "சார்,", "மேடம்,", "please", "Excuse me,", "Um,", "Okay,"]
THANKS = ["thank you", "Thank you.", "thanks", "Thank you so much", "நன்றி", "நன்றி."]
TA_SCRIPT_ENGLISH = {"sentence": "சென்டென்ஸ்", "delete": "டிலீட்", "acid": "ஆசிட்", "question": "கொஸ்டின்",
                     "next": "நெக்ஸ்ட்", "answer": "ஆன்சர்", "option": "ஆப்ஷன்", "line": "லைன்"}
ORDINAL_SUFFIX = ["-க்கு", "-வது", "-ஐ", "-ல"]
DECIMALS = ["9.8", "3.14", "0.5", "6.022", "2.5", "100.5"]
ABBREVS = ["எ.கா.", "கி.மீ.", "Dr.", "e.g.", "i.e.", "Mr."]
# U+0085, U+2028 and U+2029 are left out on purpose: str.splitlines() treats them as line ends, and the
# server stores one utterance per line, so such a character loses the utterance on reload (R53-C5, see
# tests/test_r53_found.py). They are exercised there, not here, so one finding does not hide the rest.
LINE_BREAKERS = "\x85\u2028\u2029"
CONTROL = ["\t", "\x00", "\x07", "\x1b", "\r", "\x0b", "\x0c", "\u200e", "\u200f", "\ufeff", "\u202e"]
EMOJI = ["😀", "👍🏽", "🇮🇳", "❤️", "🧑‍🔬"]


# ---------------------------------------------------------------- mutators (what Flow does to a line)
def m_double_space(r, s):
    return re.sub(r" ", lambda m: "  " if r.random() < .3 else " ", s)


def m_newline(r, s):
    return re.sub(r" ", lambda m: "\n" if r.random() < .2 else " ", s)


def m_nfd(r, s):
    return unicodedata.normalize("NFD", s)


def m_joiners(r, s):
    out = []
    for c in s:
        out.append(c)
        if c.isalpha() and r.random() < .06:
            out.append(r.choice("‌‍"))
    return "".join(out)


def m_question_mark(r, s):
    return s.rstrip(".!? ") + "?"


def m_ordinal(r, s):
    ws = s.split()
    if ws:
        k = r.randrange(len(ws))
        ws[k] = f"{r.randint(1, 12)}{r.choice(ORDINAL_SUFFIX)}"
    return " ".join(ws)


def m_ta_english(r, s):
    return " ".join(TA_SCRIPT_ENGLISH.get(w.lower().strip(".,?!"), w) for w in s.split())


def m_polite_prefix(r, s):
    return r.choice(POLITE_PREFIX) + " " + s


def m_thanks(r, s):
    return s + r.choice(["", ".", ",", " "]) + " " + r.choice(THANKS)


def m_punct(r, s):
    ws = s.split()
    return " ".join(w + (r.choice([",", ";", "...", "!", "?", ".", " —", "।", ":"]) if r.random() < .25 else "") for w in ws)


def m_case(r, s):
    return r.choice([s.upper(), s.lower(), s.capitalize(), s.title()])


MUTATORS = [m_double_space, m_newline, m_nfd, m_joiners, m_question_mark, m_ordinal, m_ta_english,
            m_polite_prefix, m_thanks, m_punct, m_case]


def mutate(r, s, k=None):
    """Apply 0-3 random mutators."""
    for m in r.sample(MUTATORS, k if k is not None else r.choice([0, 0, 1, 1, 2, 3])):
        s = m(r, s)
    return s


# ---------------------------------------------------------------- K1: arbitrary spoken-text utterances
def pick_sentence(r, lang=None):
    lang = lang or r.choice(("ta", "en"))
    return r.choice(SENTENCES[lang] + QUESTION_TEXT[lang])


def word_salad(r, lang=None, lo=1, hi=14):
    lang = lang or r.choice(("ta", "en"))
    return " ".join(r.choice(SHEET_WORDS[lang]) for _ in range(r.randint(lo, hi)))


def junk(r):
    """Awkward strings: empty, only spaces, control characters, emoji, a very long line."""
    kind = r.randrange(8)
    if kind == 0:
        return r.choice(["", " ", "\n", "   \n  ", ".", "...", "?", ",", "—", "।", "‍", "‌ ‍"])
    if kind == 1:
        return "".join(r.choice(CONTROL + list(" ab.க")) for _ in range(r.randint(1, 30)))
    if kind == 2:
        return " ".join(r.choice(EMOJI + ["ok", "க"]) for _ in range(r.randint(1, 8)))
    if kind == 3:
        return " ".join(word_salad(r) for _ in range(r.randint(50, 200)))[:5000]
    if kind == 4:
        return "".join(chr(r.choice([r.randint(0x20, 0x7e), r.randint(0xb80, 0xbff), r.randint(0x300, 0x36f)]))
                       for _ in range(r.randint(1, 40)))
    if kind == 5:
        return r.choice(["ம்", "ம் ம் ம்", "um uh", "Um, uh, hmm.", "அது வந்து", "அது வந்து அதாவது", "no wait", "இல்ல இல்ல"])
    if kind == 6:
        return r.choice(sc.PHRASE_INTENTS[r.choice(list(sc.PHRASE_INTENTS))])
    return "." * r.randint(1, 5) + " " + pick_sentence(r)


def utterance(r):
    """One generated line as Flow might type it. Returns the text; filler / restart / decimal
    cases are marked by what they contain, never by the caller."""
    lang = r.choice(("ta", "en"))
    mode = r.random()
    if mode < .08:
        return junk(r)
    parts = [pick_sentence(r, lang) for _ in range(r.randint(1, 3))]
    if mode < .30:
        parts = [word_salad(r, lang, 2, 12) for _ in range(r.randint(1, 3))]
    text = " ".join(parts)
    toks = text.split()
    if r.random() < .25 and toks:  # fillers
        for _ in range(r.randint(1, 3)):
            toks.insert(r.randrange(len(toks) + 1), r.choice(FILLERS))
    if r.random() < .08:
        toks = r.choice(LEADING_PHRASES).split() + toks
    if r.random() < .10 and len(toks) > 2:  # a restart: "x y z, no wait, I mean y ..."
        k = r.randrange(len(toks))
        toks[k:k] = [toks[r.randrange(len(toks))]] + r.choice(RESTART).split()
    if r.random() < .12 and toks:
        toks.insert(r.randrange(len(toks) + 1), r.choice(DECIMALS))
    if r.random() < .12 and toks:
        toks.insert(r.randrange(len(toks) + 1), r.choice(ABBREVS))
    text = " ".join(toks)
    if r.random() < .4:
        text = text.replace(" ", "\n", 1) if r.random() < .3 else text
    return mutate(r, text)


# ---------------------------------------------------------------- K2: any string at all
def any_string(r):
    k = r.random()
    if k < .35:
        return junk(r)
    if k < .6:
        return mutate(r, r.choice(sum(sc.PHRASE_INTENTS.values(), [])))
    if k < .75:
        return mutate(r, r.choice(REF_COMMANDS[r.choice(("ta", "en"))]))
    if k < .85:
        ws = sorted(ALL_COMMAND_WORDS)
        return mutate(r, " ".join(r.choice(ws) for _ in range(r.randint(1, 6))))
    return utterance(r)


# ---------------------------------------------------------------- K3: [polite?] H [sep] T [thanks?]
SEPS = ["", ".", ",", " ", "\n"]  # "" is a single space: Flow never glues two words together
COMMANDS = {
    "en": ["next question", "Next question.", "go to the next question", "previous question", "go back",
           "go to question 3", "repeat the question", "read my answer", "how much time is left", "where am I",
           "move on", "next one", "what was the question", "please repeat the question", "next"],
    "ta": ["அடுத்த கேள்வி", "முந்தைய கேள்வி", "கேள்வி 3-க்கு போங்க", "கேள்வியை மறுபடி சொல்லுங்க",
           "என் பதிலைப் படிங்க", "எவ்வளவு நேரம் இருக்கு", "நான் எங்கே இருக்கேன்", "அடுத்ததுக்கு போ", "அடுத்தது",
           "மறுபடி சொல்லுங்க", "அடுத்த கேள்விக்கு போகலாம்"],
}
LETTERS = {"en": ["A", "B", "C", "D", "Option B", "option c", "The answer is A", "It's C"],
           "ta": ["அ", "ஆ", "இ", "ஈ"]}


# a sentence a student leaves unfinished on a function word ("Ohm's law states that. Next") is not a head
FUNCTION_WORDS = (sc.LINK_WORDS | sc.DETERMINERS | sc.LEAD_TALK | sc.BLANK_LEAD | sc.FILLER_WORDS
                  | {"is", "are", "was", "were", "and", "or", "but", "which", "that", "by", "be", "can", "will", "has", "have"})


def _head_ok(h):
    """H must be a plain content answer: no command, no chatter, no edit, no 'did you mean'."""
    ws = sc.words(h)
    return (bool(ws) and sc.parse_intent(h, "answer") is None and not sc.is_chatter(h)
            and sc.near_command(h) is None and sc.direct_edit(h) is None and not sc.lead_talk(h)
            and sc.phrase_intent(ws) is None and not (set(ws) & ALL_COMMAND_WORDS)
            and not sc.is_question_to_app(h))


def head(r, lang, qtype):
    for _ in range(50):
        if qtype == "choose":
            k = r.random()
            if k < .5:
                h = r.choice([o[lang] for q in PAPER["questions"] for o in q.get("options", [])])
            elif k < .8:
                h = r.choice(LETTERS[lang])
            else:
                h = r.choice(TERMS[lang])
        elif qtype == "blank":
            h = r.choice([t for t in TERMS[lang] if t.strip()])
        else:
            # a whole sentence or a whole clause, as a student ends an answer; never a cut in the middle of one
            sent = r.choice(SENTENCES[lang]).rstrip(".")
            h = r.choice([sent, sent.split(",")[0].strip(), sent])
        if _head_ok(h) or qtype == "choose" and h in LETTERS[lang]:
            return h
    return r.choice(TERMS[lang])


def answer_case(r):
    """(text, lang, qtype, H, T) for one K3 case."""
    lang = r.choice(("ta", "en"))
    qtype = r.choice(("blank", "choose", "short", "long"))
    h = head(r, lang, qtype)
    if r.random() < .3 and qtype != "choose":  # a head that ends in a full stop
        h = h.rstrip(".") + "."
    t = r.choice(COMMANDS[lang]) if r.random() < .93 else ""
    sep = r.choice(SEPS)
    pre = r.choice(POLITE_PREFIX) + " " if r.random() < .15 else ""
    post = " " + r.choice(THANKS) if r.random() < .12 else ""
    if r.random() < .15:
        t = m_nfd(r, t)
    elif t and r.random() < .1:
        t = m_ta_english(r, t)  # "நெக்ஸ்ட் கொஸ்டின்"
    if r.random() < .08 and qtype != "choose":
        h = h.rstrip(".?!") + "?"  # Flow adds a question mark to a statement
    gap = {"": " ", ".": ". ", ",": ", ", " ": " ", "\n": "\n"}[sep]
    text = f"{pre}{h}{gap}{t}{post}" if t else f"{pre}{h}{post}"
    if r.random() < .25:  # Flow artifacts that leave every word as it was
        for m in r.sample([m_double_space, m_newline, m_joiners, m_nfd], r.randint(1, 2)):
            text = m(r, text)
    return text, lang, qtype, h, t


def options_for(lang):
    q = next(q for q in PAPER["questions"] if q["type"] == "choose")
    return [o[lang] for o in q["options"]], [o["en" if lang == "ta" else "ta"] for o in q["options"]]


# ---------------------------------------------------------------- K5: random papers as a teacher pastes them
Q_STYLES = ["{n}. {t}", "{n}) {t}", "Q{n}. {t}", "Q.{n} {t}", "Question {n}: {t}", "{n}. {t}", "கேள்வி {n}. {t}"]
OPT_STYLES = [("({l})", "abcdef"), ("{l})", "abcdef"), ("{l}.", "abcdef"), ("({l})", ["i", "ii", "iii", "iv", "v", "vi"]),
              ("{l})", "123456"), ("{l}.", "அஆஇஈஉஊ")]
MARK_STYLES = ["({m})", "[{m} marks]", "[{m} mark]", "({m} marks)", "{m} marks", ""]
STEMS = {"en": ["Which gas do plants take in?", "State Newton's first law", "What is the capital of Tamil Nadu?",
                "Explain the water cycle", "Define work", "Name the SI unit of force", "Which is a metal?",
                "The powerhouse of the cell is", "Water boils at", "Describe photosynthesis"],
         "ta": ["தமிழ்நாட்டின் தலைநகரம் எது?", "ஒளிச்சேர்க்கை என்றால் என்ன?", "நீர் சுழற்சியை விளக்குக",
                "மின்னோட்டத்தின் அலகு எது?", "ஓம் விதியைக் கூறுக", "இதயத்தின் அறைகள் எத்தனை?",
                "கீழ்க்கண்டவற்றுள் உலோகம் எது?", "பசுங்கணிகம் காணப்படுவது", "நீர் கொதிக்கும் வெப்பநிலை"]}
OPT_TEXT = {"en": ["oxygen", "carbon dioxide", "nitrogen", "hydrogen", "Chennai", "Madurai", "iron", "sodium", "Both (1) and (2)",
                   "100 degrees", "Na+", "mitochondria", "acid", "base", "f(4)", "AB+", "O-", "grade B+", "Cl−", "x + y"],
            "ta": ["ஆக்சிஜன்", "நைட்ரஜன்", "சென்னை", "மதுரை", "இரும்பு", "அமிலம்", "காரம்", "இரண்டும்", "நான்கு", "பசுங்கணிகம்",
                   "இரண்டும் (1) மற்றும் (2)", "Na+", "O-"]}


def paper_case(r):
    """(text, lang, n_questions) for one pasted paper: the source text and how many questions it has."""
    lang = r.choice(("ta", "en"))
    lines, numbered = [], 0
    style = r.choice(Q_STYLES)  # a teacher numbers a paper one way; one in five papers mixes them
    if r.random() < .3:
        lines.append(r.choice(["Science Unit Test", "பத்தாம் வகுப்பு அறிவியல்", "Time: 1 hour    Marks: 20", "Part A (1 mark each)",
                               "பகுதி அ", "Section B - Choose the correct answer"]))
    for n in range(1, r.randint(1, 12) + 1):
        stem = r.choice(STEMS[lang])
        kind = r.choice(["short", "choose", "blank", "long", "choose2", "tf"])
        mk = r.choice(MARK_STYLES).format(m=r.randint(1, 5))
        if kind == "blank":
            stem = f"{stem} {'_' * r.randint(3, 10)}"
        if kind == "tf":
            stem += " (True / False)" if lang == "en" else " (சரி / தவறு)"
        st = r.choice(Q_STYLES) if r.random() < .2 else style
        lines.append(st.format(n=n, t=f"{stem} {mk}".strip()))
        numbered += 1
        if kind in ("choose", "choose2"):
            # Digit-labelled options ("1) x") are not generated: one per line they read as numbered questions
            # (R53-B-3), and two to a line they split at a "(1)" inside an option text (R53-B-4). Options inline
            # on the question line are not generated either ("(c) Both (1) and (2)" there: R53-B-5).
            # Minimal cases: tests/test_r53_found.py.
            ostyle, labels = r.choice([o for o in OPT_STYLES if o[1] != "123456"])
            digits = False
            pool = OPT_TEXT[lang]
            opts = [r.choice(pool) for _ in range(r.randint(2, 6))]
            lab = [ostyle.format(l=labels[k]) for k in range(len(opts))]
            if (kind == "choose2" or digits) and len(opts) >= 4:  # two to a line
                for k in range(0, len(opts), 2):
                    lines.append("   ".join(f"{lab[j]} {opts[j]}" for j in range(k, min(k + 2, len(opts)))))
            else:
                lines.extend(f"{lab[k]} {opts[k]}" for k in range(len(opts)))
        if r.random() < .25:
            lines.append(r.choice(["Ans: ", "Answer: ", "விடை: "]) + r.choice(OPT_TEXT[lang] + ["a", "b", "அ"]))
    text = "\n".join(lines)
    if r.random() < .3:
        text = m_double_space(r, text)
    if r.random() < .15:
        text = unicodedata.normalize("NFD", text)
    if r.random() < .1:
        text = text.replace("\n", "\r\n")
    return text, lang, numbered


def numbered_lines(text):
    """An independent, generous count of lines that begin like a question: an optional "Q" / "Question" /
    "கேள்வி" word, then a number ("1." "2)" "Q3." "Q.4 text" "Question 5:" "(6)")."""
    return sum(1 for ln in text.splitlines()
               if re.match(r"\s*(?:(?:q(?:uestion)?|கேள்வி)\s*\.?\s*(?:no\.?|எண்)?\s*)?\(?\d{1,3}\b", ln, re.I))


def counter(items):
    return dict(Counter(items))
