"""Measure Ezhuthu with real speech through Wispr Flow: word error rate on answers, and how many
spoken commands were understood. Nothing is invented: every number comes from your own session.

1. Start the app, open http://localhost:3000/?debug=1 (debug keeps the words in the log), press E or T.
2. Wait for question 1, say "question three" (the 2-mark question), then read every line of reference_<lang>.txt in order:
   A lines exactly as written, C lines as written. Answer the app's questions if it asks any ("no").
3. Run:  python3 tools/accuracy/wispr_accuracy.py --lang en   (or ta)  [--session ID] [--data DIR]
   It reads the newest session's log (or --session) and writes tools/accuracy/results_<lang>.md.
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from app.scribe_core import words  # noqa: E402


def wer(ref: str, hyp: str) -> tuple:
    r, h = words(ref), words(hyp)
    d = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        d[i][0] = i
    for j in range(len(h) + 1):
        d[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(r)][len(h)], len(r)


def load(lang):
    items = []
    for line in (HERE / f"reference_{lang}.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("A:"):
            items.append(("A", line[2:].strip(), None))
        elif line.startswith("C:"):
            text, want = [x.strip() for x in line[2:].split("|")]
            items.append(("C", text, want))
    return items


def session_log(data: Path, sid):
    rows = []
    for f in sorted((data / "_logs").glob("*.jsonl")):
        rows += [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    sids = [r["sid"] for r in rows if r["e"] == "utterance" and not str(r["d"].get("text", "")).startswith("[")]
    sid = sid or (sids[-1] if sids else None)
    if not sid:
        sys.exit("no debug session found: open the app with ?debug=1")
    out, pending = [], None
    for r in (x for x in rows if x["sid"] == sid):
        if r["e"] == "utterance" and r["d"].get("text"):
            pending = {"text": r["d"]["text"], "intent": None, "near": None}
            out.append(pending)
        elif r["e"] == "classified" and pending is not None and pending["intent"] is None:
            pending["intent"], pending["near"] = r["d"].get("intent"), r["d"].get("near")
    return sid, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["en", "ta"], required=True)
    ap.add_argument("--session")
    ap.add_argument("--data", default=os.environ.get("DATA_DIR", "sessions"))
    a = ap.parse_args()
    items = load(a.lang)
    sid, said = session_log(Path(a.data), a.session)
    rows, errs, total, ok, asked = [], 0, 0, 0, 0
    k = 0
    for kind, ref, want in items:
        # find this line among the next few utterances (tolerates an extra "no" or a repeat)
        best = None
        for j in range(k, min(k + 4, len(said))):
            e, n = wer(ref, said[j]["text"])
            if best is None or e / max(n, 1) < best[1] / max(best[2], 1):
                best = (j, e, n)
        if best is None or best[1] / max(best[2], 1) > 0.8:
            # never drop a bad line: it counts as fully wrong (or a missed command)
            if kind == "A":
                n_ref = len(words(ref))
                errs, total = errs + n_ref, total + n_ref
            rows.append(f"| {kind} | {ref} | (no matching utterance) | counted as all wrong | |")
            continue
        j, e, n = best
        k = j + 1
        u = said[j]
        if kind == "A":
            errs, total = errs + e, total + n
            app = ("taken as " + u["intent"]) if u["intent"] else (f"asked first ({u['near']})" if u["near"] else "written")
            rows.append(f"| A | {ref} | {u['text']} | {e}/{n} words wrong | {app} |")
        else:
            hit = u["intent"] == want
            near = u["near"] == want
            ok += hit
            asked += near and not hit
            rows.append(f"| C | {ref} | {u['text']} | expected {want} | {'✓ done' if hit else 'asked first' if near else '✗ ' + str(u['intent'] or u['near'] or 'written')} |")
    n_cmd = sum(1 for i in items if i[0] == "C")
    report = [f"# Ezhuthu accuracy with Wispr Flow ({'English' if a.lang == 'en' else 'Tamil'})", "",
              f"Session `{sid}`. Measured on real speech through the Wispr Flow app; nothing estimated.", "",
              f"- **Wispr Flow word error rate on answers** (what Wispr typed vs what was read): {100 * errs / max(total, 1):.1f}% ({errs} of {total} words)",
              f"- **Answers the app wrote straight away:** {sum(1 for r in rows if r.startswith('| A |') and r.rstrip().endswith('| written |'))}/{sum(1 for i in items if i[0] == 'A')}",
              f"- **Commands understood straight away:** {ok}/{n_cmd}" + (f" (+{asked} after a 'did you mean…?')" if asked else ""),
              "- Every answer is read back aloud, so recognition errors are heard and fixed by voice.", "",
              "| | Read | Wispr typed | Result | App |", "|---|---|---|---|---|", *rows]
    out = HERE / f"results_{a.lang}.md"
    out.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report[:7]))
    print(f"\nFull table: {out}")


if __name__ == "__main__":
    main()
