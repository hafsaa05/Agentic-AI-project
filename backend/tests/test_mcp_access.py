"""Check MCP identities and rolling call budgets without external services."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from backend import mcp_access as access


TOKEN = "abcdefghijklmnop"


@pytest.fixture(autouse=True)
def clean_access(monkeypatch):
    monkeypatch.delenv("MCP_API_TOKENS", raising=False)
    monkeypatch.delenv("MCP_USER_ID", raising=False)
    monkeypatch.delenv("MCP_TRACE_LIMIT_PER_MINUTE", raising=False)
    monkeypatch.delenv("MCP_LESSON_LIMIT_PER_HOUR", raising=False)
    access.reset_limits()
    yield
    access.reset_limits()


def context(headers=None, ip="192.0.2.1"):
    return SimpleNamespace(
        headers=headers,
        request_context=SimpleNamespace(request=SimpleNamespace(client=SimpleNamespace(host=ip))),
    )


def test_token_entries_trim_whitespace_and_ignore_short_secrets(monkeypatch, caplog):
    monkeypatch.setenv("MCP_API_TOKENS", f" short=u0, {TOKEN} = u1 , , qrstuvwxyzabcdef ")
    assert access.configured_tokens() == [(TOKEN, "u1"), ("qrstuvwxyzabcdef", "mcp:dc5935")]
    assert "short" not in caplog.text
    assert TOKEN not in caplog.text
    assert "ignored" in caplog.text


@pytest.mark.parametrize("ctx", [None, context()])
def test_stdio_identity_is_authenticated(monkeypatch, ctx):
    assert access.caller_from(ctx) == access.Caller("stdio", "anonymous", True, "stdio")
    monkeypatch.setenv("MCP_USER_ID", "owner")
    assert access.caller_from(ctx) == access.Caller("stdio", "owner", True, "stdio")
    monkeypatch.setenv("MCP_USER_ID", "")
    assert access.caller_from(ctx).user_id == "anonymous"


@pytest.mark.parametrize("scheme", ["Bearer", "bearer", "BEARER"])
def test_http_token_identity(monkeypatch, scheme):
    monkeypatch.setenv("MCP_API_TOKENS", f"{TOKEN}=u1")
    caller = access.caller_from(context({"Authorization": f"{scheme} {TOKEN}"}))
    assert caller == access.Caller("http", "u1", True, "u1")


@pytest.mark.parametrize("headers", [{}, {"authorization": "Bearer wrong"}, {"Authorization": "Basic abc"}])
def test_anonymous_http_uses_client_ip(monkeypatch, headers):
    monkeypatch.setenv("MCP_USER_ID", "private-stdio-user")
    assert access.caller_from(context(headers)) == access.Caller("http", "anonymous", False, "ip:192.0.2.1")


def test_token_without_mapping_uses_digest_identity(monkeypatch):
    monkeypatch.setenv("MCP_API_TOKENS", TOKEN)
    assert access.caller_from(context({"authorization": f"Bearer {TOKEN}"})).user_id == "mcp:f39dac"


def test_trace_window_and_independent_callers():
    now = [100.0]
    caller = access.Caller("http", "anonymous", False, "ip:192.0.2.1")
    for _ in range(60):
        access.check_rate(caller, "trace", clock=lambda: now[0])
    with pytest.raises(ToolError, match="60 per minute for trace calls; try again in 60 s"):
        access.check_rate(caller, "trace", clock=lambda: now[0])
    access.check_rate(access.Caller("http", "u2", True, "u2"), "trace", clock=lambda: now[0])
    now[0] = 159.1
    with pytest.raises(ToolError, match="try again in 1 s"):
        access.check_rate(caller, "trace", clock=lambda: now[0])
    now[0] = 160.0
    access.check_rate(caller, "trace", clock=lambda: now[0])


def test_lesson_window_and_stdio_bypass():
    caller = access.Caller("http", "u1", True, "u1")
    for _ in range(5):
        access.check_rate(caller, "lesson", clock=lambda: 0.0)
    with pytest.raises(ToolError, match="5 per hour for lesson calls"):
        access.check_rate(caller, "lesson", clock=lambda: 3599.0)
    access.check_rate(caller, "lesson", clock=lambda: 3600.0)
    for _ in range(70):
        access.check_rate(access.caller_from(None), "trace", clock=lambda: 0.0)
        access.check_rate(access.caller_from(None), "lesson", clock=lambda: 0.0)


def test_lesson_requires_http_authentication():
    with pytest.raises(ToolError, match="need an API token"):
        access.require_lesson_access(access.caller_from(context({})))
    access.require_lesson_access(access.caller_from(None))
    access.require_lesson_access(access.Caller("http", "u1", True, "u1"))
