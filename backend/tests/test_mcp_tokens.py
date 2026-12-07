"""Personal MCP tokens from the "Connect your AI" page.

The store keeps only hashes, a user sees and revokes only their own tokens, a
live token signs an MCP HTTP call in as its owner, a revoked or made-up one is
refused, and nobody can claim an account by sending the internal header.
No test touches MongoDB: the token collection is an in-memory fake.
"""

# ruff: noqa: F811 - fixtures imported from other test modules are taken by name
from __future__ import annotations

import asyncio
import copy
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

from backend import admin_auth, mcp_access, mcp_tokens
from backend.auth import create_token
from backend.tests.test_mcp_authoring import LESSON, no_ai_credits  # noqa: F401 - fixture
from backend.tests.test_mcp_http import running_server
from backend.tests.test_mcp_submissions import _FakeCollection, fake_db  # noqa: F401 - fixture

ADMIN_PASSWORD = "test-admin-password"
QUESTION = {"question": "What is 2 + 2?", "options": {"A": "4", "B": "3", "C": "5", "D": "22"},
            "answer": "A", "explanation": "Two and two make four."}


class _Tokens(_FakeCollection):
    async def count_documents(self, query: dict) -> int:
        return sum(1 for d in self.docs if self._match(d, query))



@pytest.fixture()
def store(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Tokens]:
    col = _Tokens()
    monkeypatch.setattr(mcp_tokens, "_collection", lambda: col)
    mcp_tokens.clear_cache()
    yield col
    mcp_tokens.clear_cache()


@pytest.fixture(autouse=True)
def http_settings(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MCP_HTTP_ENABLED", "true")
    monkeypatch.setenv("MCP_API_TOKENS", "")
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("MCP_ALLOWED_ORIGINS", raising=False)
    mcp_access.reset_limits()
    yield
    mcp_access.reset_limits()


def _jwt(user_id: str = "u-alice", email: str = "alice@example.com") -> dict:
    return {"Authorization": f"Bearer {create_token(user_id, 'Alice', email)}"}


@pytest.fixture()
def api(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from backend import main

    monkeypatch.setattr(admin_auth, "ADMIN_PASSWORD", ADMIN_PASSWORD)
    return TestClient(main.app)


# ── The store ─────────────────────────────────────────────────────────


def test_only_the_hash_is_stored_and_the_token_is_recognisable(store: _Tokens) -> None:
    token, row = asyncio.run(mcp_tokens.create("u1", "a@x", "Claude Code"))
    assert token.startswith("sj_mcp_") and len(token) > 40
    (doc,) = store.docs
    assert token not in repr(doc) and doc["token_hash"] != token
    assert row["hint"].startswith("sj_mcp_") and row["hint"].endswith(token[-4:])
    assert "token_hash" not in row


def test_verify_accepts_live_tokens_and_refuses_revoked_and_made_up_ones(store: _Tokens) -> None:
    async def run() -> None:
        token, row = await mcp_tokens.create("u1", "a@x", "")
        assert await mcp_tokens.verify(token) == "u1"
        assert await mcp_tokens.verify(token[:-2] + "zz") is None
        assert await mcp_tokens.verify("not-a-token") is None
        assert await mcp_tokens.revoke(row["token_id"])
        assert await mcp_tokens.verify(token) is None          # the cached "u1" is gone at once
        assert store.docs[0]["last_used_at"] is not None

    asyncio.run(run())


def test_verify_with_the_store_down_is_a_refusal_not_a_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    class Down:
        async def find_one(self, *_a: Any, **_k: Any) -> None:
            raise ConnectionError("db down")

    monkeypatch.setattr(mcp_tokens, "_collection", lambda: Down())
    mcp_tokens.clear_cache()
    assert asyncio.run(mcp_tokens.verify("sj_mcp_" + "x" * 43)) is None


def test_an_account_has_at_most_ten_live_tokens(store: _Tokens) -> None:
    async def run() -> None:
        for _ in range(mcp_tokens.MAX_ACTIVE_PER_USER):
            await mcp_tokens.create("u1", "", "t")
        with pytest.raises(mcp_tokens.TooManyTokens):
            await mcp_tokens.create("u1", "", "t")
        await mcp_tokens.create("u2", "", "someone else is unaffected")

    asyncio.run(run())


# ── The endpoints ─────────────────────────────────────────────────────


def test_a_user_creates_lists_and_revokes_their_own_tokens(api: TestClient, store: _Tokens) -> None:
    made = api.post("/api/mcp/tokens", headers=_jwt(), json={"name": "Claude Code"}).json()
    assert made["token"].startswith("sj_mcp_") and made["name"] == "Claude Code"
    listing = api.get("/api/mcp/tokens", headers=_jwt()).json()["tokens"]
    assert [t["token_id"] for t in listing] == [made["token_id"]]
    assert "token" not in listing[0] and "token_hash" not in listing[0]
    # Someone else neither sees nor revokes it.
    bob = _jwt("u-bob", "bob@example.com")
    assert api.get("/api/mcp/tokens", headers=bob).json()["tokens"] == []
    assert api.delete(f"/api/mcp/tokens/{made['token_id']}", headers=bob).status_code == 404
    assert api.delete(f"/api/mcp/tokens/{made['token_id']}", headers=_jwt()).status_code == 200
    assert api.get("/api/mcp/tokens", headers=_jwt()).json()["tokens"][0]["revoked_at"]


def test_token_endpoints_need_a_sign_in(api: TestClient, store: _Tokens) -> None:
    assert api.get("/api/mcp/tokens").status_code == 401
    assert api.post("/api/mcp/tokens", json={}).status_code == 401
    assert api.get("/api/mcp/tokens", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_the_eleventh_token_is_a_409(api: TestClient, store: _Tokens) -> None:
    for _ in range(mcp_tokens.MAX_ACTIVE_PER_USER):
        assert api.post("/api/mcp/tokens", headers=_jwt(), json={}).status_code == 200
    assert api.post("/api/mcp/tokens", headers=_jwt(), json={}).status_code == 409


def test_the_admin_sees_everyones_tokens_and_revokes_any(api: TestClient, store: _Tokens) -> None:
    made = api.post("/api/mcp/tokens", headers=_jwt(), json={"name": "Cursor"}).json()
    admin = {"Authorization": f"Bearer {ADMIN_PASSWORD}"}
    assert api.get("/api/admin/mcp-tokens").status_code == 401
    assert api.get("/api/admin/mcp-tokens", headers=_jwt()).status_code == 403
    (row,) = api.get("/api/admin/mcp-tokens", headers=admin).json()["tokens"]
    assert row["user_email"] == "alice@example.com" and "token_hash" not in row
    assert api.post(f"/api/admin/mcp-tokens/{made['token_id']}/revoke", headers=admin).status_code == 200
    assert api.post(f"/api/admin/mcp-tokens/{made['token_id']}/revoke", headers=admin).status_code == 404


def test_info_says_where_to_connect(api: TestClient) -> None:
    info = api.get("/api/mcp/info").json()
    assert info["http_enabled"] is True and info["path"] == "/mcp" and info["max_tokens"] == 10


# ── Over real MCP HTTP ────────────────────────────────────────────────


@asynccontextmanager
async def _transport(url: str, headers: dict):
    async with (httpx2.AsyncClient(headers=headers, follow_redirects=True) as http,
                streamable_http_client(url, http_client=http) as streams):
        yield streams[:2]


async def _quiz_as(url: str, headers: dict) -> Any:
    async with Client(_transport(url, headers)) as client:
        return await client.call_tool("submit_quiz", {"topic": "sums", "questions": [copy.deepcopy(QUESTION)]})


def _status_of(url: str, headers: dict) -> int:
    import httpx

    body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    return httpx.post(url + "/", json=body, headers={**headers, "Accept": "application/json, text/event-stream"}).status_code


def test_a_personal_token_signs_the_call_in_as_its_owner(store: _Tokens, mcp_log: list[dict]) -> None:
    token, _ = asyncio.run(mcp_tokens.create("u-alice", "alice@example.com", "Claude Code"))
    with running_server() as url:
        result = asyncio.run(_quiz_as(url, {"Authorization": f"Bearer {token}"}))
    assert not result.is_error
    row = next(r for r in mcp_log if r["tool"] == "submit_quiz")
    assert row["user"] == "u-alice" and row["authenticated"] is True and row["transport"] == "http"


def test_revoked_and_made_up_tokens_get_401(store: _Tokens) -> None:
    async def make() -> tuple[str, str]:
        token, row = await mcp_tokens.create("u-alice", "", "")
        await mcp_tokens.revoke(row["token_id"])
        return token, row["token_id"]

    revoked, _ = asyncio.run(make())
    with running_server() as url:
        assert _status_of(url, {"Authorization": f"Bearer {revoked}"}) == 401
        assert _status_of(url, {"Authorization": "Bearer sj_mcp_" + "q" * 43}) == 401


def test_nobody_can_claim_an_account_with_the_internal_header(store: _Tokens, mcp_log: list[dict]) -> None:
    with running_server() as url:
        result = asyncio.run(_quiz_as(url, {"X-Sirjee-Mcp-User": "u-alice"}))
    assert not result.is_error
    row = next(r for r in mcp_log if r["tool"] == "submit_quiz")
    assert row["user"] == "anonymous" and row["authenticated"] is False


def test_a_forged_header_next_to_a_real_token_cannot_switch_accounts(store: _Tokens, mcp_log: list[dict]) -> None:
    token, _ = asyncio.run(mcp_tokens.create("u-alice", "", ""))
    with running_server() as url:
        result = asyncio.run(_quiz_as(url, {"Authorization": f"Bearer {token}", "X-Sirjee-Mcp-User": "u-bob"}))
    assert not result.is_error
    assert next(r for r in mcp_log if r["tool"] == "submit_quiz")["user"] == "u-alice"


def test_whoami_checks_a_token(api: TestClient, store: _Tokens) -> None:
    made = api.post("/api/mcp/tokens", headers=_jwt(), json={}).json()
    assert api.get("/api/mcp/whoami", headers={"Authorization": f"Bearer {made['token']}"}).json() == {"valid": True}
    assert api.get("/api/mcp/whoami", headers={"Authorization": "Bearer sj_mcp_" + "n" * 43}).status_code == 401
    assert api.get("/api/mcp/whoami").status_code == 401


def test_lessons_an_ai_made_are_listed_for_their_owner_only(
        api: TestClient, store: _Tokens, fake_db: _FakeCollection, no_ai_credits: dict) -> None:
    token, _ = asyncio.run(mcp_tokens.create("u-alice", "alice@example.com", "Claude Code"))
    lesson = {**copy.deepcopy(LESSON), "title": "Alice's sort"}

    async def submit(url: str) -> Any:
        async with Client(_transport(url, {"Authorization": f"Bearer {token}"})) as client:
            return await client.call_tool("submit_lesson", {"topic": "bubble sort", "lesson": lesson})

    with running_server() as url:
        done = asyncio.run(submit(url))
    assert done.structured_content["stored"] is True
    (mine,) = api.get("/api/mcp/my-lessons", headers=_jwt()).json()["lessons"]
    assert mine["lesson_id"] == done.structured_content["lesson_id"] and mine["title"] == "Alice's sort"
    assert "lesson" not in mine and "submitted" not in mine          # light rows only
    assert api.get("/api/mcp/my-lessons", headers=_jwt("u-bob", "b@x")).json()["lessons"] == []
    assert api.get("/api/mcp/my-lessons").status_code == 401
