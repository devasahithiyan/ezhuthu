"""Round 43, item 3: /api/storage reports low disk space (read-only)."""
import collections

import pytest

from tests.test_api import client  # noqa: F401  (the fixture)

Usage = collections.namedtuple("Usage", "total used free")
MB = 1024 * 1024


def fake_free(mb):
    return lambda _p: Usage(100 * 1024 * MB, 0, mb * MB)


@pytest.mark.parametrize("mb,level", [(10 * 1024, "ok"), (1024, "low"), (100, "very_low"),
                                      (2048, "ok"), (2047, "low"), (500, "low"), (499, "very_low")])
def test_levels(client, monkeypatch, mb, level):
    c, m = client
    monkeypatch.setattr(m.shutil, "disk_usage", fake_free(mb))
    j = c.get("/api/storage").json()
    assert j == {"free_mb": mb, "level": level}


def test_oserror_is_unknown(client, monkeypatch):
    c, m = client

    def boom(_p):
        raise OSError("no disk")
    monkeypatch.setattr(m.shutil, "disk_usage", boom)
    r = c.get("/api/storage")
    assert r.status_code == 200
    assert r.json() == {"free_mb": None, "level": "unknown"}


def test_real_call(client):
    c, _m = client
    j = c.get("/api/storage").json()
    assert isinstance(j["free_mb"], int) and j["free_mb"] >= 0
    assert j["level"] in ("ok", "low", "very_low")


def test_storage_unknown_on_vercel(client, monkeypatch):
    c, _m = client
    monkeypatch.setenv("VERCEL", "1")
    assert c.get("/api/storage").json() == {"free_mb": None, "level": "unknown"}
