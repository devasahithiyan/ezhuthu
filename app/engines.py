"""External voice and AI engines. Every engine checks for its key and fails softly,
so the app always starts and runs without any keys (browser speech is the fallback)."""
import json
import time
import os
import urllib.error
import urllib.request

from pydantic import BaseModel
from typing import Literal, Optional

WISPR_URL = os.environ.get("WISPR_API_URL", "https://platform-api.wisprflow.ai/api/v1/dash/api")


class EngineError(RuntimeError):
    pass


def wispr_enabled() -> bool:
    return bool(os.environ.get("WISPR_API_KEY", "").strip())


def claude_enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def stt_wispr(wav_b64: str, dictionary: list, before_text: str) -> dict:
    """Wispr Flow Voice Interface API (REST). Audio: base64 16 kHz mono 16-bit WAV.
    Tamil is forced with language=['ta']; question key terms and command words go in as a
    dictionary, and the answer so far as surrounding text, to help recognition."""
    key = os.environ.get("WISPR_API_KEY", "").strip()
    if not key:
        raise EngineError("WISPR_API_KEY not set")
    if os.environ.get("WISPR_BODY_STYLE", "context") == "properties":
        body = {"audio": wav_b64, "properties": {
            "language": "ta", "app_type": "other", "dictionary": dictionary, "before_text": before_text}}
    else:
        body = {"audio": wav_b64, "language": ["ta"], "context": {
            "app": {"name": "Ezhuthu", "type": "other"},
            "dictionary_context": dictionary,
            "textbox_contents": {"before_text": before_text, "selected_text": "", "after_text": ""}}}
    req = urllib.request.Request(WISPR_URL, json.dumps(body).encode(),
                                 {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise EngineError(f"Wispr HTTP {e.code}: {e.read()[:200]!r}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise EngineError(f"Wispr unreachable: {e}")
    return {"text": (data.get("text") or "").strip(), "language": data.get("detected_language"),
            "engine": "wispr", "ms": data.get("total_time")}


class EditCommand(BaseModel):
    action: Literal["replace", "insert_after", "delete", "undo", "unknown"]
    sentence: Optional[int] = None
    position: Optional[Literal["number", "last", "current", "end"]] = None


CLAUDE_SYSTEM = (
    "You map a blind student's spoken edit command (Tamil, English or mixed) to a structured action. "
    "Actions: replace a sentence, insert_after a sentence (or at the end), delete a sentence, undo the "
    "last change, or unknown. Sentences are numbered from 1. Set position to 'number' with sentence=N, "
    "or 'last', 'current' (this/that sentence) or 'end'. If the command is unclear, return unknown. "
    "Never invent or rewrite answer text; you only classify the command."
)


def claude_parse_command(text: str, n_sentences: int):
    """Fallback for edit commands the rule parser could not read. Returns {'op','target'} or None."""
    if not claude_enabled():
        return None
    import anthropic

    client = anthropic.Anthropic(timeout=20.0, max_retries=1)
    try:
        resp = client.messages.parse(
            model=os.environ.get("CLAUDE_MODEL", "claude-opus-5-5"),
            max_tokens=2000,
            output_config={"effort": "low"},
            system=CLAUDE_SYSTEM,
            messages=[{"role": "user",
                       "content": f"The answer has {n_sentences} sentences. Spoken command: {text}"}],
            output_format=EditCommand,
        )
    except anthropic.APIConnectionError:
        return None
    except anthropic.APIStatusError:
        return None
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        return None
    c = resp.parsed_output
    if c.action == "unknown":
        return None
    if c.action == "undo":
        return {"op": "undo", "target": None}
    target = c.sentence if c.position == "number" and c.sentence else c.position
    if c.action == "insert_after":
        return {"op": "append", "target": target if isinstance(target, int) else "end"}
    if target in (None, "end"):
        return None
    return {"op": c.action, "target": target}


# ---------------------------------------------------------------- Groq: understanding unsure phrases
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_INTENTS = ["start", "finish", "clear", "edit", "undo", "spell", "status", "time", "help", "readback", "repeat",
                "slower", "faster", "prev", "next", "goto", "wait", "brief", "full", "flag", "unflag", "review", "stop"]

GROQ_SYSTEM = """You help a BLIND Class 10 student who is writing an exam by voice, in Tamil or English
(exam_language says which).
Each message is one short thing the student just said (Tamil, English or mixed), plus the app's
current situation. Decide what they meant. Output ONLY a JSON object.

Situations:
- "answer": the student is dictating exam answers. Decide whether the words are ANSWER TEXT
  (part of their science answer) or a COMMAND to the app. Commands: start, finish (submit exam),
  clear (delete the WHOLE answer to this question to say it again: "I want to change my answer",
  "let me answer this again", "பதிலை மாத்தணும்"), edit (wants to correct one sentence), undo, spell (spell a sentence), status (where am I),
  time (time left), help, readback (read my answer), repeat (read the question again), slower,
  faster, prev / next (question), goto (a question number), wait, brief (short read-backs from
  now on), full (full read-backs from now on), flag (mark this question to come back to it:
  "flag this", "I'll come back to this", "இதை அப்புறம் பார்க்கணும்"), unflag (remove that mark),
  review (go over unanswered and flagged questions before submitting), stop (stop talking: "stop",
  "நிறுத்துங்க", "stop reading" — it ONLY silences the app and is NEVER finish/submit).
  Science words like நிலை (state), படி (step), நேரம் (time), உதவி (help) inside a factual
  phrase are ANSWER TEXT. Only call it a command if the student is clearly talking TO THE APP.
  The words come from speech recognition, which often MIS-HEARS: judge by how the words SOUND.
  "முதற்கல்வியைப் படிங்க" is "முதல் கேள்வியைப் படிங்க" (read question 1: goto, n=1);
  "கேள்வியை படிங்க" / "question read pannunga" = repeat.
  CHATTER is speech that is neither answer content nor a command: greetings ("வணக்கம்"),
  acknowledgements ("ஆமாம் சரி", "ok", "சரி சரி"), asking to begin when the exam is already
  running ("தொடங்கு", "start pannalaama"), thinking aloud ("ம்ம்", "ஒரு நிமிஷம் யோசிக்கிறேன்"),
  talking to someone else, remarks about what they will do ("I will repeat the answer again",
  "let me think"). Use "chatter" for these; never "answer".
  question_type: "blank" (fill in the blank), "choose" (pick one option), "short" or "long".
  In blank and choose questions a single word, a number, a letter (A-D, அ ஆ இ ஈ) or one of the
  options IS the answer ("answer"), never chatter.
  If they want to change, delete or add to ONE sentence of their answer ("I want to change the
  second sentence", "remove the last line", "இரண்டாவது வாக்கியத்தை மாத்தணும்"), reply with the
  edit shape: {"kind":"edit","op":...,"target":...}.
  Questions or requests TO THE APP are commands: "can you summarize my answer so far" = readback.
- "edit": the student is giving an edit command. op: delete | replace | append | undo;
  target: a sentence number, "last", "current" (this/that sentence) or "end".
- "confirm": the app asked a yes/no question about an action. reply: yes | no | unclear.
  Tamil puts negation at the end ("நீக்காதீங்க" = don't delete = no). If unsure, "unclear".

JSON shapes:
{"kind":"answer"}
{"kind":"chatter"}
{"kind":"command","intent":"<one of the commands>","n":<number or null>,"confidence":0.0-1.0}
{"kind":"edit","op":"delete|replace|append|undo","target":<number>|"last"|"current"|"end"}
{"kind":"reply","reply":"yes|no|unclear"}
{"kind":"unclear"}
Never rewrite, translate or correct the student's words."""


def groq_enabled() -> bool:
    return bool(os.environ.get("GROQ_API_KEY", "").strip())


def groq_understand(text: str, situation: str, question: str = "", pending: str = "", lang: str = "ta",
                    qtype: str = "short", options=None):
    """Ask a Groq-hosted model what an unsure phrase meant. Returns a dict (see GROQ_SYSTEM) or
    None on any failure, so the app simply keeps using its rules."""
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        return None
    user = json.dumps({"situation": situation, "exam_language": "English" if lang == "en" else "Tamil",
                       "question_type": qtype, "options": [o[:80] for o in (options or [])][:6],
                       "said": text[:400], "exam_question": question[:300],
                       "pending_question": pending[:200]}, ensure_ascii=False)
    body = {"model": os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b"),
            "messages": [{"role": "system", "content": GROQ_SYSTEM}, {"role": "user", "content": user}],
            "temperature": 0, "max_tokens": 300, "response_format": {"type": "json_object"}}
    cache_key = (user, body["model"])
    if cache_key in _GROQ_CACHE:
        return _GROQ_CACHE[cache_key]  # "அடுத்த கேள்வி" said again costs nothing
    req = urllib.request.Request(GROQ_URL, json.dumps(body).encode(), {
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "ezhuthu/0.4"})
    out = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=float(os.environ.get("GROQ_TIMEOUT", "4"))) as r:
                data = json.load(r)
            out = json.loads(data["choices"][0]["message"]["content"])
            break
        except urllib.error.HTTPError as e:
            # free tier: about 10 calls a minute. One short wait, then fall back to the rules.
            wait = float(e.headers.get("retry-after", "1") or 1) if e.code == 429 else 99
            if attempt or wait > 1.5:
                return None
            time.sleep(min(wait, 1.0))
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError, OSError):
            return None
    out = _valid_groq(out)
    if out is not None:
        if len(_GROQ_CACHE) > 500:
            _GROQ_CACHE.pop(next(iter(_GROQ_CACHE)))
        _GROQ_CACHE[cache_key] = out
    return out


_GROQ_CACHE: dict = {}


def _valid_groq(out):
    if not isinstance(out, dict) or out.get("kind") not in ("answer", "chatter", "command", "edit", "reply", "unclear"):
        return None
    if out["kind"] == "command" and out.get("intent") not in GROQ_INTENTS:
        return None
    if out["kind"] == "edit" and out.get("op") not in ("delete", "replace", "append", "undo"):
        return None
    if out["kind"] == "reply" and out.get("reply") not in ("yes", "no", "unclear"):
        return None
    return out
