"""Round 41, A3: students' laptops get an address they can open (EZHUTHU_ADDRESS, /api/config, start-up lines)."""
import logging

import pytest

from tests.test_api import client  # noqa: F401  (the fixture)


@pytest.mark.parametrize("raw, port, want", [
    ("192.168.1.20", 3000, "http://192.168.1.20:3000"),
    ("192.168.1.20", None, "http://192.168.1.20:3000"),
    ("192.168.1.20:8080", 3000, "http://192.168.1.20:8080"),
    ("http://school-pc.local:3000/", 9999, "http://school-pc.local:3000"),
    ("https://10.0.0.5/", 3000, "http://10.0.0.5:3000"),
    ("  192.168.1.20  ", 3000, "http://192.168.1.20:3000"),
    ("http://192.168.1.20:3000/join", 3000, "http://192.168.1.20:3000"),
    ("", 3000, None), (None, 3000, None), ("   ", 3000, None),
    ("not an address", 3000, None), ("192.168.1.20:99999", 3000, None), ("http://", 3000, None),
    ("192.168.1.20:3000:1", 3000, None), ("<script>", 3000, None), ("a/b/c", 3000, None),
])
def test_env_address_is_normalised_or_ignored(client, raw, port, want):
    _, m = client
    assert m._address_from_env(raw, port) == want


def test_a_bad_address_is_logged_not_fatal(client, caplog):
    _, m = client
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        assert m._address_from_env("two words", 3000) is None
    assert "EZHUTHU_ADDRESS" in caplog.text


def test_env_address_wins_over_finding_it_and_over_docker(client, monkeypatch):
    c, m = client
    monkeypatch.setenv("EZHUTHU_ADDRESS", "192.168.1.20")
    monkeypatch.setattr(m, "in_docker", lambda: True)
    assert m.lan_url(3000) == "http://192.168.1.20:3000"
    assert c.get("/api/config").json()["lan_url"] == "http://192.168.1.20:3000"


def test_in_docker_without_an_address_there_is_none(client, monkeypatch):
    c, m = client
    monkeypatch.delenv("EZHUTHU_ADDRESS", raising=False)
    monkeypatch.setattr(m, "in_docker", lambda: True)
    assert m.lan_url(3000) is None
    j = c.get("/api/config").json()
    assert j["lan_url"] is None and j["in_docker"] is True


def test_config_says_whether_it_runs_in_docker(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m, "in_docker", lambda: False)
    assert c.get("/api/config").json()["in_docker"] is False


def test_startup_lines_with_and_without_an_address(client, monkeypatch):
    _, m = client
    monkeypatch.setenv("EZHUTHU_ADDRESS", "192.168.1.20:3000")
    a, b = m.startup_lines(3000)
    assert a == "Ezhuthu is ready. Teacher page on this computer: http://localhost:3000/teacher"
    assert b == "Student laptops: http://192.168.1.20:3000/join"
    monkeypatch.delenv("EZHUTHU_ADDRESS")
    monkeypatch.setattr(m, "in_docker", lambda: True)
    a, b = m.startup_lines(3000)
    assert b == ("Student laptops: http://<this computer's Wi-Fi address>:3000/join "
                 "(set EZHUTHU_ADDRESS to print it)")


def test_the_server_prints_them_when_it_starts(client, caplog):
    c, _ = client
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        with c:  # runs the start-up
            pass
    assert "Ezhuthu is ready. Teacher page on this computer" in caplog.text and "Student laptops:" in caplog.text


def test_the_compose_file_passes_the_address_through():
    from pathlib import Path
    t = (Path(__file__).parent.parent / "docker-compose.yml").read_text(encoding="utf-8")
    assert "- EZHUTHU_ADDRESS=${EZHUTHU_ADDRESS:-}" in t


def test_the_join_page_reads_the_code_from_the_link(client):
    c, _ = client
    t = c.get("/join").text
    assert 'get("code")' in t and 'history.replaceState(null, "", "/join")' in t
