"""Round 53 K13: tools/guard_diff.py reports a changed case, and nothing when nothing changed."""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import guard_diff  # noqa: E402


def _copy(dest):
    """A tree of its own for app/ (so a test can edit it); data/ and static/ are linked, not copied."""
    dest.mkdir(parents=True)
    shutil.copytree(ROOT / "app", dest / "app", ignore=shutil.ignore_patterns("__pycache__"))
    for d in ("data", "static"):
        (dest / d).symlink_to(ROOT / d, target_is_directory=True)
    return dest


def test_same_tree_reports_no_change(tmp_path, capsys):
    assert guard_diff.main(["WORKTREE", str(_copy(tmp_path / "same")), "--quick", "--work-dir", str(tmp_path / "w")]) == 0
    assert "0 of" in capsys.readouterr().out


def test_a_changed_command_word_is_reported(tmp_path, capsys):
    new = _copy(tmp_path / "new")
    core = new / "app/scribe_core.py"
    src = core.read_text(encoding="utf-8")
    old = '"next": {"அடுத்த", "அடுத்தது", "நெக்ஸ்ட்", "next"}'
    assert old in src
    core.write_text(src.replace(old, '"next": {"அடுத்த", "அடுத்தது", "நெக்ஸ்ட்"}'), encoding="utf-8")
    out = tmp_path / "changes.json"
    assert guard_diff.main(["WORKTREE", str(new), "--quick", "--json", str(out), "--work-dir", str(tmp_path / "w")]) == 1
    changed = json.loads(out.read_text(encoding="utf-8"))
    assert changed and all({"surface", "input", "old", "new", "source"} <= set(c) for c in changed)
    assert any(c["surface"].startswith("intent|answer") and "next" in str(c["old"]) for c in changed)
    assert "changed" in capsys.readouterr().out
