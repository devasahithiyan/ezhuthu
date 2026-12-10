#!/usr/bin/env python3
"""Run one corpus through two revisions of Ezhuthu's text logic and print every case that changed.

    python tools/guard_diff.py d28b5be HEAD             # two git revisions
    python tools/guard_diff.py d28b5be WORKTREE         # a revision against the files on disk
    python tools/guard_diff.py ../old_copy ../new_copy  # any two folders that hold the app
    python tools/guard_diff.py d28b5be HEAD --seed 7 --json changes.json

What runs (Groq, Wispr and Anthropic keys empty, so rules only; nothing leaves this computer):
  /api/intent    every text x {blank, choose, short, long} x {ta, en} in the answer state, and the confirm
                 state with the actions "", "finish" and "delete"  (the endpoint function, called directly)
  clean_utterance, blank_answer     every text
  import_pasted                     every multi-line text, and generated papers
The corpus is: every string literal in tests/ (found with ast), the lines of tests/fixtures/demo_freeze.json,
the round 53 answer-safety corpus (tests/gen.py, fixed seed) and generated pasted papers.

Each revision is exported with `git archive` into a scratch folder and run in its own Python process, so
the two versions never share modules. The folders are removed afterwards (--keep keeps them).
Exit status: 0 when nothing changed, 1 when something did, 2 on a usage error.

Use it in the scratch clone, never in the live folder: a change to a frozen output has to be listed, case by
case, and justified in the round's ledger (see the round 53 plan, "How findings are handled")."""
import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QTYPES = ("blank", "choose", "short", "long")
LANGS = ("ta", "en")
ACTIONS = ("", "finish", "delete")
OPTIONS = {"ta": (["அமிலம்", "காரம்", "உப்பு", "நீர்"], ["acid", "base", "salt", "water"]),
           "en": (["acid", "base", "salt", "water"], ["அமிலம்", "காரம்", "உப்பு", "நீர்"])}  # class10_science, question 2
WORKTREE = "WORKTREE"


# ---------------------------------------------------------------- the corpus (parent process)
def literals(tests_dir: Path, limit: int) -> list:
    """Every string constant in the tests that could be something a student says (deduplicated, in order)."""
    seen, out = set(), []
    for f in sorted(tests_dir.rglob("*.py")):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            s = node.value
            if not (1 <= len(s) <= 300) or s in seen or not any(c.isalpha() for c in s):
                continue
            if s.isascii() and (" " not in s) and any(c in s for c in "_/#[]{}=<>\\:") or s.startswith(("http", "/")):
                continue  # identifiers, paths, selectors
            if s.endswith((".py", ".json", ".html", ".js", ".css", ".txt", ".wav", ".zip")):
                continue
            seen.add(s)
            out.append(s)
    return out[:limit] if limit else out


def freeze_lines(path: Path) -> list:
    if not path.exists():
        return []
    d = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(d, dict) and isinstance(d.get("lines"), list):
        return [x["text"] if isinstance(x, dict) else x for x in d["lines"] if isinstance(x, (dict, str))]
    found = []

    def walk(v):
        if isinstance(v, str) and len(v) <= 300:
            found.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(d)
    return found


def build_corpus(seed: int, k3: int, papers: int, limit: int) -> dict:
    os.environ["EZHUTHU_SEED"] = str(seed)
    sys.path.insert(0, str(ROOT))
    from tests import gen  # the checkout this tool lives in: only to GENERATE texts
    r = gen.rng("guard-k3")
    k3_items = []
    for _ in range(k3):
        text, lang, qtype, _h, _t = gen.answer_case(r)
        k3_items.append({"text": text, "lang": lang, "qtype": qtype})
    rp = gen.rng("guard-papers")
    paper_items = []
    for _ in range(papers):
        text, lang, _n = gen.paper_case(rp)
        paper_items.append({"text": text, "lang": lang})
    lits = literals(ROOT / "tests", limit)
    fz = freeze_lines(ROOT / "tests/fixtures/demo_freeze.json")
    texts, seen = [], set()
    for src, items in (("literal", lits), ("freeze", fz), ("k3", [x["text"] for x in k3_items])):
        for t in items:
            if t not in seen:
                seen.add(t)
                texts.append({"text": t, "src": src})
    pasted = [{"text": t, "lang": lang, "src": "literal"} for t in lits if "\n" in t for lang in LANGS] + \
             [{**p, "src": "papers"} for p in paper_items]
    return {"seed": seed, "texts": texts, "papers": pasted,
            "counts": {"literals": len(lits), "freeze": len(fz), "k3": len(k3_items), "papers": len(paper_items)}}


# ---------------------------------------------------------------- one revision (worker process)
def worker(tree: str, corpus_path: str, out_path: str):
    sys.path.insert(0, tree)
    os.chdir(tree)
    tmp = tempfile.mkdtemp(prefix="guard_data_")
    os.environ.update(DATA_DIR=tmp, PAPER_BUILDER="1", GROQ_API_KEY="", WISPR_API_KEY="", ANTHROPIC_API_KEY="")
    from app import engines
    engines.groq_enabled = lambda: False
    import app.main as m
    from app.papers import PaperError, import_pasted
    from app.scribe_core import blank_answer, clean_utterance
    corpus = json.loads(Path(corpus_path).read_text(encoding="utf-8"))

    def call(fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001  (a crash is a result too)
            return f"{type(e).__name__}: {e}"[:300]

    def intent(text, state, qtype, lang, action=""):
        o, alt = OPTIONS[lang]
        body = m.TextIn(text=text, state=state, qtype=qtype, lang=lang, action=action,
                        options=o if qtype == "choose" else [], alt_options=alt if qtype == "choose" else [])
        r = m.intent(body)
        r.pop("source", None)
        return r

    with open(out_path, "w", encoding="utf-8") as out:
        for i, item in enumerate(corpus["texts"]):
            t = item["text"]
            res = {"clean": call(lambda: {k: v for k, v in clean_utterance(t).items() if k != "raw"}),
                   "blank": call(lambda: blank_answer(t))}
            for lang in LANGS:
                for qtype in QTYPES:
                    res[f"intent|answer|{qtype}|{lang}"] = call(lambda: intent(t, "answer", qtype, lang))
                for act in ACTIONS:
                    res[f"intent|confirm|{act or '-'}|{lang}"] = call(lambda: intent(t, "confirm", "blank", lang, act))
            out.write(json.dumps({"k": f"text:{i}", "r": res}) + "\n")
        for i, item in enumerate(corpus["papers"]):
            def imp():
                try:
                    r = import_pasted(item["text"], item["lang"])
                except PaperError as e:
                    return f"PaperError: {e}"
                return {"questions": r["questions"], "notes": r["notes"]}
            out.write(json.dumps({"k": f"paper:{i}", "r": {"import": call(imp)}}) + "\n")


# ---------------------------------------------------------------- revisions and the diff (parent process)
def export(rev: str, dest: Path, repo: Path) -> Path:
    """The tree of `rev`: WORKTREE or a folder as it is, a git revision exported with `git archive`."""
    if rev == WORKTREE:
        return ROOT
    p = Path(rev)
    if p.is_dir():
        return p.resolve()
    d = dest / rev.replace("/", "_")
    d.mkdir(parents=True)
    git = subprocess.Popen(["git", "-C", str(repo), "archive", "--format=tar", rev], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE)
    try:
        with tarfile.open(fileobj=git.stdout, mode="r|") as tar:
            try:
                tar.extractall(d, filter="data")
            except TypeError:  # Python before 3.12 has no extraction filters
                tar.extractall(d)
    except tarfile.TarError:
        pass
    err = git.stderr.read().decode("utf-8", "replace").strip()
    if git.wait() != 0 or not (d / "app").is_dir():
        raise SystemExit(f"guard_diff: cannot export revision {rev!r} from {repo}: {err or 'no app/ folder in it'}")
    return d


def rev_name(rev: str, repo: Path) -> str:
    if rev == WORKTREE or Path(rev).is_dir():
        return rev
    p = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", rev], capture_output=True, text=True)
    return f"{rev} ({p.stdout.strip()})" if p.returncode == 0 else rev


def run_worker(tree: Path, corpus: Path, out: Path):
    return subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker", str(tree), str(corpus), str(out)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(tree))


def load(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            j = json.loads(line)
            out[j["k"]] = j["r"]
    return out


def short(v, n=260):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, sort_keys=True)
    return s if len(s) <= n else s[:n] + "…"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run one corpus through two revisions and print every changed case.")
    ap.add_argument("old", help="a git revision, a folder, or WORKTREE")
    ap.add_argument("new", help="a git revision, a folder, or WORKTREE")
    ap.add_argument("--repo", default=str(ROOT), help="the git repository (default: the one this tool is in)")
    ap.add_argument("--seed", type=int, default=int(os.environ.get("EZHUTHU_SEED", "53")))
    ap.add_argument("--k3", type=int, default=4000, help="answer-safety cases (default 4000)")
    ap.add_argument("--papers", type=int, default=300, help="generated pasted papers (default 300)")
    ap.add_argument("--limit", type=int, default=0, help="at most this many test literals (default: all)")
    ap.add_argument("--quick", action="store_true", help="a small corpus: 150 literals, 100 K3 cases, 20 papers")
    ap.add_argument("--max-print", type=int, default=200, help="print at most this many changed cases (default 200)")
    ap.add_argument("--json", help="write every changed case to this file")
    ap.add_argument("--keep", action="store_true", help="keep the exported folders and say where they are")
    ap.add_argument("--work-dir", help="where to export the revisions (default: a new temporary folder)")
    args = ap.parse_args(argv)
    if args.quick:
        args.k3, args.papers, args.limit = 100, 20, 150
    repo = Path(args.repo).resolve()
    work = Path(args.work_dir) if args.work_dir else Path(tempfile.mkdtemp(prefix="guard_diff_"))
    work.mkdir(parents=True, exist_ok=True)
    try:
        old_tree = export(args.old, work / "old", repo)
        new_tree = export(args.new, work / "new", repo)
        corpus = build_corpus(args.seed, args.k3, args.papers, args.limit)
        cp = work / "corpus.json"
        cp.write_text(json.dumps(corpus), encoding="utf-8")  # ASCII escapes: a test literal may hold a lone surrogate
        outs = [work / "old.jsonl", work / "new.jsonl"]
        procs = [run_worker(old_tree, cp, outs[0]), run_worker(new_tree, cp, outs[1])]
        for name, p in zip(("old", "new"), procs):
            _, err = p.communicate()
            if p.returncode != 0:
                raise SystemExit(f"guard_diff: the {name} revision's worker failed:\n{err[-1500:]}")
        a, b = load(outs[0]), load(outs[1])
    finally:
        if args.keep:
            print(f"kept: {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
    texts, papers = corpus["texts"], corpus["papers"]
    changed = []
    for k in a:
        for surface in a[k]:
            if a[k][surface] != b.get(k, {}).get(surface):
                kind, i = k.split(":")
                item = (texts if kind == "text" else papers)[int(i)]
                changed.append({"surface": surface, "input": item["text"], "source": item["src"], "old": a[k][surface],
                                "new": b.get(k, {}).get(surface)})
    n_results = sum(len(r) for r in a.values())
    c = corpus["counts"]
    print(f"guard_diff {rev_name(args.old, repo)} -> {rev_name(args.new, repo)}  seed={args.seed}")
    print(f"corpus: {c['literals']} test literals, {c['freeze']} freeze lines, {c['k3']} answer-safety cases, "
          f"{c['papers']} generated papers; {n_results} results per revision")
    for ch in changed[:args.max_print]:
        print(f"\nCHANGED [{ch['surface']}] ({ch['source']}) input={ch['input']!r}\n  old: {short(ch['old'])}\n  new: {short(ch['new'])}")
    if len(changed) > args.max_print:
        print(f"\n... and {len(changed) - args.max_print} more (use --json to list them all)")
    by = {}
    for ch in changed:
        key = ch["surface"].split("|")[0] if ch["surface"] != "import" else "import"
        by[key] = by.get(key, 0) + 1
    print(f"\n{len(changed)} of {n_results} results changed" + (f" ({', '.join(f'{k}: {v}' for k, v in sorted(by.items()))})" if by else ""))
    if args.json:
        Path(args.json).write_text(json.dumps(changed, indent=1), encoding="utf-8")
    return 1 if changed else 0


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--worker":
        worker(*sys.argv[2:])
    else:
        sys.exit(main())
