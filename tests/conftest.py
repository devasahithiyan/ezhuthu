"""Shared pytest setup: the `slow` marker.

Slow tests (the campaign's race, crash and long browser tests) are skipped unless the run asks for
them: `-m slow` (or any -m expression naming slow) or EZHUTHU_SLOW=1. This file touches nothing else:
the `e2e` marker and the end-to-end fixtures stay in tests/e2e/conftest.py."""
import os

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: long campaign tests; run with EZHUTHU_SLOW=1 or -m slow")


def pytest_collection_modifyitems(config, items):
    if os.environ.get("EZHUTHU_SLOW") == "1" or "slow" in (config.getoption("-m") or ""):
        return
    skip = pytest.mark.skip(reason="slow test: run with EZHUTHU_SLOW=1 or -m slow")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)
