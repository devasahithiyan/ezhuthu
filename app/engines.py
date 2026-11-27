"""External voice and AI engines. Every engine checks for its key and fails softly,
so the app always starts and runs without any keys (browser speech is the fallback)."""
import json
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
