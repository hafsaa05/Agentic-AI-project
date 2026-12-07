"""Guessing tokens against an agent: refused without a lookup after a burst."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from a2a.server.tasks import InMemoryTaskStore

from backend import config
from backend.a2a_agents import protocol, research_agent

STRANGER = ("203.0.113.9", 5000)


@pytest.fixture
def agent(monkeypatch: pytest.MonkeyPatch):
    from backend import mcp_access, mcp_tokens

    monkeypatch.setattr(config, "A2A_TOKEN", "the-shared-secret")
    lookups: list[str] = []

    async def verify(token: str):
        lookups.append(token)
        return "amina" if token == "good-personal-token" else None
    monkeypatch.setattr(mcp_tokens, "verify", verify)
    monkeypatch.setattr(mcp_access, "token_user", lambda header: None)
    return research_agent.create_app(InMemoryTaskStore()), lookups


def _post(app, token: str, client=STRANGER) -> int:
    async def go() -> int:
        transport = httpx.ASGITransport(app=app, client=client)
        async with httpx.AsyncClient(transport=transport, base_url="http://agent") as http:
            r = await http.post("/", json={"jsonrpc": "2.0", "id": 1, "method": "GetTask", "params": {"id": "x"}},
                                headers={"Authorization": f"Bearer {token}"})
            return r.status_code
    return asyncio.run(go())


def test_a_burst_of_wrong_tokens_locks_the_address_out(agent) -> None:
    app, lookups = agent
    codes = [_post(app, f"guess-{i}") for i in range(protocol.BAD_TOKEN_LIMIT)]
    # the guess that reaches the limit is already answered "too many"
    assert set(codes[:-1]) == {401} and codes[-1] == 429
    assert len(lookups) == protocol.BAD_TOKEN_LIMIT
    # locked: refused with 429, and the database is no longer asked
    assert _post(app, "guess-more") == 429
    assert _post(app, "good-personal-token") == 429
    assert len(lookups) == protocol.BAD_TOKEN_LIMIT


def test_the_lockout_is_per_address_and_spares_the_shared_token(agent) -> None:
    app, _ = agent
    for i in range(protocol.BAD_TOKEN_LIMIT):
        _post(app, f"guess-{i}")
    assert _post(app, "good-personal-token", client=("198.51.100.7", 1)) != 401
    # The website and the other agents use the shared token: never locked out.
    assert _post(app, "the-shared-secret") not in (401, 429)


def test_the_lockout_ends_after_the_window(agent, monkeypatch: pytest.MonkeyPatch) -> None:
    app, _ = agent
    now = [1000.0]
    monkeypatch.setattr(protocol.time, "monotonic", lambda: now[0])
    for i in range(protocol.BAD_TOKEN_LIMIT):
        _post(app, f"guess-{i}")
    assert _post(app, "good-personal-token") == 429
    now[0] += protocol.BAD_TOKEN_WINDOW + 1
    assert _post(app, "good-personal-token") not in (401, 429)
    assert protocol._bad_tokens == {}


def test_the_log_never_contains_the_token(agent, caplog: pytest.LogCaptureFixture) -> None:
    app, _ = agent
    with caplog.at_level("WARNING"):
        _post(app, "super-secret-guess")
    assert "rejected token" in caplog.text and "super-secret-guess" not in caplog.text
