"""Spoken results: after the teacher has marked a paper and released it, the student hears the marks
and the teacher's note read aloud, at /results with a short results code. On by default since the finale
build (round 55c); EZHUTHU_RESULTS=0 turns it off.

Every line is built here from the teacher's marks and the student's own words, in Tamil and English,
so the page only has to speak them. Nothing from the answer key is read out."""
import os

from .scribe_core import option_letter, option_texts, resolve_choice_any


def enabled() -> bool:
    return os.environ.get("EZHUTHU_RESULTS", "").strip().lower() not in ("0", "off", "false", "no")


NOTE_MAX = 1000


def _n(x) -> str:
    return f"{x:g}" if isinstance(x, (int, float)) else "0"


def _qtext(q: dict, lang: str) -> str:
    t = (q.get(f"text_{lang}") or q.get("text_ta") or q.get("text_en") or "").strip()
    return t + "." if t and t[-1] not in ".?!।:" else t  # a pause before "You wrote"


def _said(q: dict, ans: list, lang: str) -> tuple:
    """What the student answered, as (English line, Tamil line)."""
    if not ans:
        return "No answer.", "பதில் இல்லை."
    said = " ".join(ans)
    if len(said) > 1500:
        said = said[:1500].rsplit(" ", 1)[0] + "…"
    if q.get("type") == "choose":
        opts, alt = option_texts(q, lang)
        k = resolve_choice_any(said, opts, alt)
        if k is not None:
            return (f"You chose option {option_letter(k, 'en')}, {opts[k]}.",
                    f"நீங்கள் தேர்ந்தெடுத்தது: ({option_letter(k, 'ta')}) {opts[k]}.")
    return f"You wrote: {said}", f"நீங்கள் எழுதியது: {said}"


def lines(paper: dict, answers: list, per: dict, total, out_of, lang: str, student: str = "", note: str = "") -> list:
    """The results as spoken lines, [{"en", "ta", "kind", "q"?}], in order: who and the total, the teacher's
    note, each question with the student's answer and its mark, then how to hear it again."""
    title_en = paper.get("title_en") or paper.get("title", "")
    title = paper.get("title", "") if lang == "ta" else title_en
    who_en = f"Results for {student}." if student else "Your results."
    who_ta = f"{student}, உங்கள் தேர்வு முடிவுகள்." if student else "உங்கள் தேர்வு முடிவுகள்."
    out = [{"kind": "total",
            "en": f"{who_en} {title_en}. You got {_n(total)} out of {_n(out_of)} marks.",
            "ta": f"{who_ta} {title}. மொத்தம் {_n(out_of)} மதிப்பெண்களில் {_n(total)} பெற்றுள்ளீர்கள்."}]
    note = " ".join((note or "").split())[:NOTE_MAX]
    if note:
        out.append({"kind": "note", "en": f"Your teacher's note: {note}", "ta": f"ஆசிரியரின் குறிப்பு: {note}"})
    for i, q in enumerate(paper["questions"]):
        ans = answers[i] if i < len(answers) and isinstance(answers[i], list) else []
        got, _how = per.get(i, (None, ""))
        top = q.get("marks", 0)
        s_en, s_ta = _said(q, ans, lang)
        m_en = f"{_n(got)} out of {_n(top)}." if got is not None else "Not marked yet."
        m_ta = f"{_n(top)}-க்கு {_n(got)}." if got is not None else "இன்னும் மதிப்பிடவில்லை."
        out.append({"kind": "question", "q": i + 1,
                    "en": f"Question {i + 1}: {_qtext(q, lang)} {s_en} {m_en}",
                    "ta": f"கேள்வி {i + 1}: {_qtext(q, lang)} {s_ta} {m_ta}"})
    out.append({"kind": "end",
                "en": "That is the end of your results. Press R to hear them again, or the arrow keys to move between questions.",
                "ta": "முடிவுகள் முடிந்தன. மீண்டும் கேட்க R அழுத்துங்கள். கேள்விகளுக்கு இடையே நகர அம்புக்குறி விசைகளை அழுத்துங்கள்."})
    return out
