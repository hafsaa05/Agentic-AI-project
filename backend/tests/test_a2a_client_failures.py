"""call_agent when the far side breaks: every failure ends in a fallback, never a crash."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from a2a.server.tasks import InMemoryTaskStore

from backend import config
from backend.a2a_agents import hops, protocol, research_agent

URL = "http://127.0.0.1:8101"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def research(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    from backend import lesson_generator, observability

    monkeypatch.setattr(config, "A2A_ENABLED", True)
    monkeypatch.setattr(config, "A2A_TOKEN", "")
    monkeypatch.setattr(config, "A2A_RESEARCH_URL", URL)
    monkeypatch.setattr(observability, "create_trace", lambda *a, **k: None)
    protocol._down_until.clear()
    seen: dict[str, Any] = {"remote": 0, "local": 0}

    async def fake_research(topic: str, **kw: Any) -> dict:
        seen["remote"] += 1
        return {"text": f"agent facts on {topic}", "grounded": True}
    monkeypatch.setattr(lesson_generator, "run_research", fake_research)
    seen["app"] = research_agent.create_app(InMemoryTaskStore())
    return seen


class _CardThenBreak(httpx.AsyncBaseTransport):
    """Serves the agent card, then fails every JSON-RPC call the given way."""

    def __init__(self, app: Any, error: Exception | None = None, status: int | None = None) -> None:
        self.inner = httpx.ASGITransport(app=app)
        self.error, self.status = error, status

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == protocol.AGENT_CARD_PATH:
            return await self.inner.handle_async_request(request)
        if self.error is not None:
            raise self.error
        return httpx.Response(self.status or 500, json={"error": "nope"})


def _local_fallback(monkeypatch: pytest.MonkeyPatch, seen: dict) -> None:
    async def local(topic: str, **kw: Any) -> dict:
        seen["local"] += 1
        return {"text": "local facts"}
    # remote_research imports run_research from lesson_generator when it falls back
    from backend import lesson_generator

    monkeypatch.setattr(lesson_generator, "run_research", local)


@pytest.mark.parametrize("error,expected", [
    (httpx.ConnectError("refused"), protocol.AgentUnreachable),        # restarted since its card was read
    (httpx.ReadError("connection reset"), protocol.AgentTaskFailed),   # dropped mid-stream
    (httpx.RemoteProtocolError("peer closed"), protocol.AgentTaskFailed),
    (httpx.ReadTimeout("slow"), protocol.AgentTaskFailed),
])
def test_a_broken_call_becomes_a_typed_error(research, monkeypatch, error, expected) -> None:
    monkeypatch.setattr(protocol, "http_mounts", {URL: _CardThenBreak(research["app"], error=error)})
    with pytest.raises(expected) as e:
        run(protocol.call_agent(URL, "research", {"topic": "tides"}))
    if expected is protocol.AgentTaskFailed:
        assert e.value.status >= 500  # never blamed on the caller
    if isinstance(error, httpx.TimeoutException):
        assert e.value.status == 504 and e.value.state == "timeout"  # alive but slow: card kept
    else:
        assert URL not in protocol._cards  # the card is read again next time


@pytest.mark.parametrize("status", [401, 403, 404, 500, 503])
def test_an_http_error_from_the_agent_is_never_the_learners_fault(research, monkeypatch, status) -> None:
    """A token the agent rejects (a config mistake) must not refuse the learner's topic."""
    monkeypatch.setattr(protocol, "http_mounts", {URL: _CardThenBreak(research["app"], status=status)})
    with pytest.raises(protocol.AgentTaskFailed) as e:
        run(protocol.call_agent(URL, "research", {"topic": "tides"}))
    assert e.value.status == 502


@pytest.mark.parametrize("error", [httpx.ReadError("reset"), httpx.ConnectError("refused")])
def test_the_research_hop_falls_back_when_the_agent_drops(research, monkeypatch, error) -> None:
    monkeypatch.setattr(protocol, "http_mounts", {URL: _CardThenBreak(research["app"], error=error)})
    _local_fallback(monkeypatch, research)
    result = run(hops.remote_research("tides", web_search=False))
    assert result["text"] == "local facts" and result["via"] == "in-process"


def test_the_card_is_read_once_and_reused(research, monkeypatch) -> None:
    reads = {"card": 0}
    inner = httpx.ASGITransport(app=research["app"])

    class Counting(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == protocol.AGENT_CARD_PATH:
                reads["card"] += 1
            return await inner.handle_async_request(request)
    monkeypatch.setattr(protocol, "http_mounts", {URL: Counting()})

    async def go():
        for topic in ("tides", "volcanoes", "rainbows"):
            await protocol.call_agent(URL, "research", {"topic": topic})
    run(go())
    assert research["remote"] == 3 and reads["card"] == 1
