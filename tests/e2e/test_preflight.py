"""Round 46, item 3: the pre-flight check against the real e2e server (TTS_ENGINE=browser)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "tools"))
import preflight  # noqa: E402

pytestmark = pytest.mark.e2e


def test_preflight_against_the_real_server(base, capsys):
    get, post = preflight.make_client(base)
    res = preflight.run_checks(get, post, preflight.ROOT, url=base)
    assert ("PASS", f"Ezhuthu answers at {base}.") in res
    assert ("FAIL", "No server voice: Chrome on a Mac may not speak Tamil.") in res
    assert preflight.main(["--url", base]) == 1
    assert "Fix the FAIL lines" in capsys.readouterr().out
