"""Saved lesson access stays consistent between the store and the web route."""

from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import history_store


class FakeCollection:
    def __init__(self, docs: dict[str, dict]) -> None:
        self.docs = docs

    async def find_one(self, query: dict) -> dict | None:
        assert set(query) == {"session_id"}
        return self.docs.get(query["session_id"])


@pytest.mark.parametrize(
    ("owner", "reader", "allowed"),
    [("anonymous", "anonymous", True), ("anonymous", "u1", True),
     ("u1", "u1", True), ("u1", "u2", False), ("u1", "anonymous", False),
     (None, "anonymous", False)],
)
@pytest.mark.asyncio
async def test_session_access(owner: str | None, reader: str, allowed: bool) -> None:
    doc = {"_id": 123, "session_id": "s1", "user_id": owner, "topic": "Arrays"}
    collection = FakeCollection({"s1": doc})
    assert history_store.can_read(doc, reader) is allowed
    if allowed:
        result = await history_store.get_session("s1", reader, collection=collection)
        assert result == {"_id": "123", "session_id": "s1", "user_id": owner, "topic": "Arrays"}
        assert doc["_id"] == 123
    else:
        with pytest.raises(history_store.SessionForbidden):
            await history_store.get_session("s1", reader, collection=collection)


@pytest.mark.asyncio
async def test_missing_session() -> None:
    with pytest.raises(history_store.SessionNotFound):
        await history_store.get_session("missing", "u1", collection=FakeCollection({}))


@pytest.mark.asyncio
async def test_default_collection_is_loaded_on_demand(monkeypatch: pytest.MonkeyPatch) -> None:
    collection = FakeCollection({"s1": {"_id": 1, "user_id": "anonymous"}})
    monkeypatch.setitem(sys.modules, "backend.database", SimpleNamespace(chat_history=collection))
    assert await history_store.get_session("s1", "u1") == {"_id": "1", "user_id": "anonymous"}


@pytest.mark.asyncio
async def test_database_lookup_times_out() -> None:
    class SlowCollection:
        async def find_one(self, query: dict) -> dict | None:
            await asyncio.sleep(1)
            return None

    with pytest.raises(asyncio.TimeoutError):
        await history_store.get_session("s1", "u1", collection=SlowCollection(), timeout_seconds=0.05)


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [(None, 200, None), (history_store.SessionNotFound, 404, "Session not found"),
     (history_store.SessionForbidden, 403, "Access denied")],
)
def test_history_route(monkeypatch: pytest.MonkeyPatch, error: type[Exception] | None,
                       status: int, detail: str | None) -> None:
    from backend.main import app

    async def get_session(session_id: str, user_id: str) -> dict:
        assert (session_id, user_id) == ("s1", "anonymous")
        if error:
            raise error()
        return {"_id": "123", "session_id": session_id, "transcript": ["hello"]}

    monkeypatch.setattr(history_store, "get_session", get_session)
    client = TestClient(app)
    response = client.get("/api/history/s1")
    assert response.status_code == status
    assert response.json() == ({"detail": detail} if detail else
                               {"_id": "123", "session_id": "s1", "transcript": ["hello"]})


@pytest.mark.parametrize("valid_token", [True, False])
def test_history_route_token_identity(monkeypatch: pytest.MonkeyPatch, valid_token: bool) -> None:
    from backend import main

    calls = []

    def decode_token(token: str) -> dict:
        assert token == "test-token"
        if not valid_token:
            raise ValueError("bad token")
        return {"sub": "u1"}

    async def get_session(session_id: str, user_id: str) -> dict:
        calls.append((session_id, user_id))
        return {"session_id": session_id}

    monkeypatch.setattr(main, "decode_token", decode_token)
    monkeypatch.setattr(history_store, "get_session", get_session)
    client = TestClient(main.app)
    response = client.get("/api/history/s1", headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 200
    assert calls == [("s1", "u1" if valid_token else "anonymous")]
