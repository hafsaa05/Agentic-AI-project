"""Lesson resources expose saved history with account checks and safe errors."""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import sys
from datetime import datetime

import pytest
from mcp.client import Client
from mcp.server.mcpserver import MCPServer

from backend import history_store, mcp_history


@pytest.fixture
def server() -> MCPServer:
    server = MCPServer("t")
    mcp_history.register(server, user_id_provider=lambda: "u1")
    return server


@pytest.mark.asyncio
async def test_lists_both_json_templates(server: MCPServer) -> None:
    async with Client(server) as client:
        result = await client.list_resource_templates()
        assert {item.uri_template: item.mime_type for item in result.resource_templates} == {
            "lesson://{session_id}": "application/json",
            "lesson://{session_id}/full": "application/json",
        }


@pytest.mark.parametrize("full", [False, True])
@pytest.mark.asyncio
async def test_lesson_json_and_full_routing(server: MCPServer, monkeypatch: pytest.MonkeyPatch,
                                           full: bool) -> None:
    calls = []

    async def get_session(session_id: str, user_id: str, *, timeout_seconds: float) -> dict:
        calls.append((session_id, user_id, timeout_seconds))
        return {"_id": "private", "user_id": "u1", "session_id": "s1", "topic": "اردو",
                "language": "urdu", "created_at": datetime(2026, 1, 1),
                "transcript": [{"text": "hello"}], "quiz_results": {"score": 2},
                "canvas_steps": [{"draw": "array"}]}

    monkeypatch.setattr(history_store, "get_session", get_session)
    async with Client(server) as client:
        result = await client.read_resource("lesson://s1/full" if full else "lesson://s1")
    content = result.contents[0]
    assert content.mime_type == "application/json"
    assert "اردو" in content.text
    expected = {"session_id": "s1", "topic": "اردو", "language": "urdu",
                "created_at": "2026-01-01 00:00:00", "transcript": [{"text": "hello"}],
                "quiz_results": {"score": 2}}
    if full:
        expected["canvas_steps"] = [{"draw": "array"}]
    assert json.loads(content.text) == expected
    assert calls == [("s1", "u1", 5.0)]


def test_summary_missing_fields() -> None:
    assert mcp_history.lesson_summary({}, full=False) == {
        "session_id": None, "topic": None, "language": None, "created_at": None,
        "transcript": [], "quiz_results": None,
    }
    assert mcp_history.lesson_summary({}, full=True)["canvas_steps"] is None


@pytest.mark.parametrize("suffix", ["", "/full"])
@pytest.mark.parametrize(
    ("error", "message"),
    [(history_store.SessionNotFound(), "no saved lesson"),
     (history_store.SessionForbidden(), "another account"),
     (asyncio.TimeoutError(), "not reachable"),
     (RuntimeError("mongodb://user:SECRETPASS@host"), "not reachable")],
)
@pytest.mark.asyncio
async def test_resource_errors_are_safe(server: MCPServer, monkeypatch: pytest.MonkeyPatch,
                                        caplog: pytest.LogCaptureFixture, suffix: str,
                                        error: Exception, message: str) -> None:
    async def get_session(*args: object, **kwargs: object) -> dict:
        raise error

    monkeypatch.setattr(history_store, "get_session", get_session)
    with caplog.at_level(logging.WARNING, logger="backend.mcp_history"):
        async with Client(server) as client:
            with pytest.raises(Exception, match=message) as caught:
                await client.read_resource("lesson://s1" + suffix)
    assert "SECRETPASS" not in str(caught.value)
    assert "SECRETPASS" not in caplog.text
    if message == "not reachable":
        assert any(record.name == "backend.mcp_history" and record.levelno == logging.WARNING
                   for record in caplog.records)


@pytest.mark.parametrize("session_id", ["a b", "x" * 200, "bad%2Fid", "bad%0Aid"])
@pytest.mark.parametrize("suffix", ["", "/full"])
@pytest.mark.asyncio
async def test_bad_ids_do_not_query_database(server: MCPServer, monkeypatch: pytest.MonkeyPatch,
                                            session_id: str, suffix: str) -> None:
    calls = []

    async def get_session(*args: object, **kwargs: object) -> dict:
        calls.append(args)
        return {}

    monkeypatch.setattr(history_store, "get_session", get_session)
    async with Client(server) as client:
        with pytest.raises(Exception, match="no saved lesson"):
            await client.read_resource("lesson://" + session_id + suffix)
    assert calls == []


@pytest.mark.asyncio
async def test_default_identity_is_read_at_call_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MCP_USER_ID", raising=False)
    server = MCPServer("t")
    mcp_history.register(server)
    calls = []

    async def get_session(session_id: str, user_id: str, *, timeout_seconds: float) -> dict:
        calls.append(user_id)
        return {"session_id": session_id}

    monkeypatch.setattr(history_store, "get_session", get_session)
    async with Client(server) as client:
        await client.read_resource("lesson://s1")
        monkeypatch.setenv("MCP_USER_ID", "u2")
        await client.read_resource("lesson://s1/full")
        monkeypatch.setenv("MCP_USER_ID", "")
        await client.read_resource("lesson://s1")
    assert calls == ["anonymous", "u2", "anonymous"]


def test_imports_do_not_load_database_or_lesson_generator() -> None:
    script = """
import sys
import backend.history_store
import backend.mcp_history
assert not ({'backend.database', 'backend.main', 'backend.lesson_generator', 'motor'} & sys.modules.keys())
"""
    result = subprocess.run([sys.executable, "-B", "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
