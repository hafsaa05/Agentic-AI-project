"""Exercise the mounted HTTP transport over real sockets with fresh servers."""

from __future__ import annotations

import json
import socket
import threading
from contextlib import asynccontextmanager, contextmanager

import httpx
import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

from backend import history_store, mcp_access, mcp_http, mcp_lessons, mcp_server


TOKEN = "abcdefghijklmnop"
TRACE = {"name": "sort", "args": {"algorithm": "bubble", "values": [5, 2, 9]}}


@pytest.fixture(autouse=True)
def http_settings(monkeypatch):
    monkeypatch.setenv("MCP_HTTP_ENABLED", "true")
    monkeypatch.setenv("MCP_API_TOKENS", f"{TOKEN}=u1")
    monkeypatch.setenv("MCP_TRACE_LIMIT_PER_MINUTE", "60")
    monkeypatch.setenv("MCP_LESSON_LIMIT_PER_HOUR", "5")
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("MCP_ALLOWED_ORIGINS", raising=False)
    mcp_access.reset_limits()
    yield
    mcp_access.reset_limits()


@contextmanager
def running_server():
    server = mcp_server.build_server()
    transport = mcp_http.build_mcp_http_app(server)

    @asynccontextmanager
    async def lifespan(app):
        async with server.session_manager.run():
            yield

    app = FastAPI(lifespan=lifespan)
    app.mount("/mcp", transport)
    ready = threading.Event()

    class TestServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            ready.set()

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        web = TestServer(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", ws="none"))
        thread = threading.Thread(target=web.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            assert ready.wait(10), "HTTP test server did not start"
            assert web.started
            yield f"http://127.0.0.1:{port}/mcp"
        finally:
            web.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive(), "HTTP test server did not stop"


@asynccontextmanager
async def token_transport(url, token=TOKEN):
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, follow_redirects=True) as http:
        async with streamable_http_client(url, http_client=http) as streams:
            yield streams[:2]


@pytest.mark.asyncio
async def test_anonymous_trace_and_token_required_for_paid_tools(monkeypatch):
    monkeypatch.setenv("MCP_LESSON_ENGINE", "server")

    async def forbidden(*args, **kwargs):
        pytest.fail("anonymous HTTP must never reach lesson generation")

    monkeypatch.setattr(mcp_lessons, "make_lesson", forbidden)
    with running_server() as url:
        async with Client(url) as client:
            tools = (await client.list_tools()).tools
            assert len(tools) == 12
            for tool in tools:
                assert "ctx" not in tool.input_schema.get("properties", {})
            result = await client.call_tool("trace_algorithm", TRACE)
            assert not result.is_error
            assert result.structured_content["tool"] == "sort"
            for name in ("generate_lesson", "make_quiz"):
                result = await client.call_tool(name, {"topic": "bubble sort"})
                assert result.is_error
                assert "need an API token" in result.content[0].text


@pytest.mark.asyncio
async def test_valid_token_reaches_generator_and_shares_lesson_budget(monkeypatch):
    monkeypatch.setenv("MCP_LESSON_ENGINE", "server")
    monkeypatch.setenv("MCP_LESSON_LIMIT_PER_HOUR", "1")

    async def lesson(*args, **kwargs):
        return {"lesson_id": "example", "title": "Bubble sort", "steps": [], "quizzes": []}

    monkeypatch.setattr(mcp_lessons, "make_lesson", lesson)
    with running_server() as url:
        async with Client(token_transport(url)) as client:
            result = await client.call_tool("generate_lesson", {"topic": "bubble sort"})
            assert not result.is_error
            assert result.structured_content["lesson_id"] == "example"
            result = await client.call_tool("make_quiz", {"topic": "bubble sort"})
            assert result.is_error
            assert "rate limit" in result.content[0].text


@pytest.mark.parametrize("headers,status", [
    ({"Authorization": "Bearer wrong"}, 401),
    ({"Authorization": "Basic wrong"}, 401),
    ({"Authorization": ""}, 401),
    ({"Host": "foreign.example"}, 421),
    ({"Origin": "https://foreign.example"}, 403),
])
def test_http_boundary_rejects_bad_credentials_host_and_origin(headers, status):
    with running_server() as url:
        response = httpx.post(url + "/", json={}, headers=headers)
    assert response.status_code == status
    if status == 401:
        assert response.json() == {"error": "invalid token"}
        assert response.headers["www-authenticate"] == "Bearer"


def test_disabled_http_returns_404(monkeypatch):
    monkeypatch.setenv("MCP_HTTP_ENABLED", "false")
    with running_server() as url:
        assert httpx.post(url + "/", json={}).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("name,args", [
    ("trace_algorithm", TRACE),
    ("balance_equation", {"equation": "H2 + O2 -> H2O"}),
    ("molar_mass", {"formula": "H2O"}),
    ("list_trace_tools", {}),
    ("get_skill_card", {"name": "array"}),
    ("explain_like_age", {"topic": "sorting", "age": "12"}),
])
async def test_trace_budget_covers_every_cpu_tool(monkeypatch, name, args):
    monkeypatch.setenv("MCP_TRACE_LIMIT_PER_MINUTE", "3")
    with running_server() as url:
        async with Client(url) as client:
            for _ in range(3):
                assert not (await client.call_tool(name, args)).is_error
            result = await client.call_tool(name, args)
            assert result.is_error
            assert "rate limit" in result.content[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize("authenticated,user_id", [(True, "u1"), (False, "anonymous")])
async def test_lesson_resource_uses_transport_identity(monkeypatch, authenticated, user_id):
    async def session(session_id, reader, **kwargs):
        return {"session_id": session_id, "topic": "saved by " + reader, "transcript": []}

    monkeypatch.setattr(history_store, "get_session", session)
    monkeypatch.setenv("MCP_USER_ID", "private-stdio-user")
    with running_server() as url:
        async with Client(token_transport(url) if authenticated else url) as client:
            for uri in ("lesson://saved", "lesson://saved/full"):
                result = await client.read_resource(uri)
                assert json.loads(result.contents[0].text)["topic"] == "saved by " + user_id


def test_allowed_hosts_and_origins_read_environment(monkeypatch):
    assert mcp_http.allowed_hosts() == ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    assert mcp_http.allowed_origins() == ["http://127.0.0.1:*", "http://localhost:*"]
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", " example.com, example.com:* , ")
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", "https://example.com, https://other.example ")
    assert mcp_http.allowed_hosts() == ["example.com", "example.com:*"]
    assert mcp_http.allowed_origins() == ["https://example.com", "https://other.example"]


def test_main_mounts_mcp_without_starting_lifespan():
    from backend.main import app

    assert any(getattr(route, "path", None) == "/mcp" for route in app.routes)


@pytest.mark.asyncio
async def test_bare_mount_path_is_routed_to_the_mcp_app_not_the_spa() -> None:
    # Regression: in the real app the SPA's root StaticFiles mount answered
    # "POST /mcp" with 405, because Mount("/mcp") only matches "/mcp/...".
    from starlette.routing import Route

    from backend.main import app
    from backend.mcp_http import ExactMountPath

    first = app.router.routes[0]
    assert isinstance(first, Route) and first.path == "/mcp"

    seen: dict = {}

    async def inner(scope, receive, send):
        seen.update(path=scope["path"], root_path=scope["root_path"])

    await ExactMountPath(inner, "/mcp")({"type": "http", "path": "/mcp", "root_path": ""}, None, None)
    assert seen == {"path": "/", "root_path": "/mcp"}
