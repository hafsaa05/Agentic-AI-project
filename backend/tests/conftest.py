"""Test-session setup that has to run before backend modules are imported."""

import os

# Keep the suite out of the app's log file. Importing backend.main attaches the
# LOG_FILE handler, so without this a test run interleaves warnings from fake
# providers ("[CLAUDE] timed out after 240s") with the real ones an incident gets
# read from. Set here rather than in pyproject.toml, which would need pytest-env.
os.environ["LOG_FILE"] = ""
# The choosing call before a drawing (backend/trace_tools) is a real model call;
# the tests that exercise it switch it on themselves with a fake model.
os.environ["LIVE_GLYPH_TOOLS"] = "false"
# Never reach a real A2A agent that happens to be running on this machine; the
# A2A tests mount their agents in memory and switch this on themselves.
os.environ["A2A_ENABLED"] = "false"
os.environ["A2A_TOKEN"] = ""
os.environ.setdefault("OTEL_INSTRUMENTATION_A2A_SDK_ENABLED", "false")  # test files import a2a first


from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def mcp_log() -> Iterator[list[dict]]:
    """Keep the MCP admin log in memory: no test writes to the real database.

    Restores by hand instead of taking `monkeypatch`: an autouse conftest fixture
    that takes it sets monkeypatch up first, so it would undo env patches only
    AFTER test files' own teardown fixtures (test_fallback_chain reloads config
    there, and must see the real environment again).
    """
    from backend import mcp_submissions

    rows: list[dict] = []

    async def insert(entry: dict) -> None:
        rows.append(entry)

    real = mcp_submissions._insert
    mcp_submissions._insert = insert
    try:
        yield rows
    finally:
        mcp_submissions._insert = real


@pytest.fixture(autouse=True)
def _fresh_a2a_auth_state() -> Iterator[None]:
    """Wrong-token counts and cached agent cards are per process; no test inherits them."""
    import sys

    yield
    protocol = sys.modules.get("backend.a2a_agents.protocol")
    if protocol is not None:
        protocol._bad_tokens.clear()
        protocol._cards.clear()
