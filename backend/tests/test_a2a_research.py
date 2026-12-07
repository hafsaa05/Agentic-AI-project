"""The research agent over real A2A (JSON-RPC + SSE), served in memory.

No network, no MongoDB and no model calls: the agent's app runs on an httpx
ASGI transport with an in-memory task store, and run_research is faked.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from a2a.server.tasks import InMemoryTaskStore

from backend import config
from backend.a2a_agents import hops, protocol, research_agent
from backend.a2a_agents.protocol import AgentTaskFailed, call_agent


def fake_research(calls: list[dict]):
    async def run(topic: str, **kw: Any) -> dict:
        calls.append({"topic": topic, **{k: v for k, v in kw.items() if k not in ("progress", "trace")}})
        progress = kw.get("progress")
        if progress:
            progress({"type": "stage", "stage": "research", "status": "start", "web_search": kw.get("web_search")})
            progress({"type": "facts", "items": ["Plants make sugar from light."]})
            progress({"type": "stage", "stage": "research", "status": "done", "ms": 5, "skipped": False})
        return {"text": f"Facts about {topic}", "grounded": True, "cached": False, "model": "fake",
                "ms": 5, "facts": ["Plants make sugar from light."]}
    return run


@pytest.fixture
def agent(monkeypatch: pytest.MonkeyPatch):
    from backend import lesson_generator, observability

    calls: list[dict] = []
    monkeypatch.setattr(lesson_generator, "run_research", fake_research(calls))
    monkeypatch.setattr(observability, "create_trace", lambda *a, **k: None)
    monkeypatch.setattr(config, "A2A_TOKEN", "")
    app = research_agent.create_app(task_store=InMemoryTaskStore())
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8101", timeout=30)
    return app, http, calls


def run(coro):
    return asyncio.run(coro)


def test_the_agent_card_is_public_and_describes_the_skill(agent) -> None:
    _, http, _ = agent

    async def go():
        async with http:
            return (await http.get("/.well-known/agent-card.json")).json()
    card = run(go())
    assert card["name"] == "Sir Jee Research Agent"
    assert card["capabilities"]["streaming"] is True
    assert [s["id"] for s in card["skills"]] == ["research", "check"]
    assert card["supportedInterfaces"][0]["url"] == config.A2A_RESEARCH_URL + "/"
    assert "bearer" in card["securitySchemes"]


def test_research_streams_progress_and_returns_the_findings(agent) -> None:
    _, http, calls = agent
    seen: list[dict] = []

    async def go():
        async with http:
            return await call_agent("http://127.0.0.1:8101", "research",
                                    {"topic": "photosynthesis", "web_search": True, "request_id": "r-1"},
                                    on_progress=seen.append, http=http)
    result = run(go())
    assert result["text"] == "Facts about photosynthesis"
    assert result["facts"] == ["Plants make sugar from light."]
    assert [e["type"] for e in seen] == ["stage", "facts", "stage"]
    assert calls[0]["topic"] == "photosynthesis"
    assert calls[0]["web_search"] is True
    assert calls[0]["request_id"] == "r-1"


def test_a_plain_text_message_is_read_as_the_topic(agent) -> None:
    _, http, calls = agent

    async def go():
        async with http:
            return await call_agent("http://127.0.0.1:8101", "research", {"text": "How do vaccines work?"}, http=http)
    run(go())
    assert calls[0]["topic"] == "How do vaccines work?"


def test_an_unknown_skill_is_rejected(agent) -> None:
    _, http, _ = agent

    async def go():
        async with http:
            await call_agent("http://127.0.0.1:8101", "paint", {"topic": "x"}, http=http)
    with pytest.raises(AgentTaskFailed) as e:
        run(go())
    assert e.value.state == "rejected"
    assert "research" in str(e.value)


def test_bad_input_fails_the_task_with_a_400(agent) -> None:
    _, http, _ = agent

    async def go():
        async with http:
            await call_agent("http://127.0.0.1:8101", "research", {"topic": "x"}, http=http)
    with pytest.raises(AgentTaskFailed) as e:
        run(go())
    assert e.value.status == 400 and "topic" in str(e.value)


def test_strangers_get_the_card_but_not_the_skill(agent, monkeypatch: pytest.MonkeyPatch) -> None:
    app, _, _ = agent
    stranger = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("203.0.113.9", 5000)), base_url="http://127.0.0.1:8101",
    )

    async def go():
        async with stranger:
            card = await stranger.get("/.well-known/agent-card.json")
            rpc = await stranger.post("/", json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}})
            return card.status_code, rpc.status_code
    assert run(go()) == (200, 401)


def test_the_shared_token_lets_another_host_in(agent, monkeypatch: pytest.MonkeyPatch) -> None:
    app, _, _ = agent
    monkeypatch.setattr(config, "A2A_TOKEN", "s3cret-token-for-agents")
    remote = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("203.0.113.9", 5000)), base_url="http://127.0.0.1:8101",
        headers=protocol.auth_headers(), timeout=30,
    )

    async def go():
        async with remote:
            return await call_agent("http://127.0.0.1:8101", "research", {"topic": "tides"}, http=remote)
    assert run(go())["text"] == "Facts about tides"


def test_outside_agents_never_trigger_a_web_search(agent, monkeypatch: pytest.MonkeyPatch) -> None:
    app, _, calls = agent
    monkeypatch.setenv("MCP_API_TOKENS", "outside-agent-token-0123456789=acct-7")
    monkeypatch.delenv("MCP_ALLOW_WEB_SEARCH", raising=False)
    from backend import mcp_access

    mcp_access.reset_limits()
    outside = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("203.0.113.9", 5000)), base_url="http://127.0.0.1:8101",
        headers={"Authorization": "Bearer outside-agent-token-0123456789"}, timeout=30,
    )

    async def go():
        async with outside:
            return await call_agent("http://127.0.0.1:8101", "research",
                                    {"topic": "volcanoes", "web_search": True}, http=outside)
    run(go())
    assert calls[0]["web_search"] is False


def test_a_crash_shows_outside_agents_a_reference_not_the_error(agent, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import lesson_generator, mcp_access
    from backend.a2a_agents.protocol import AgentTaskFailed

    app, _, _ = agent

    async def crash(*a, **k):
        raise RuntimeError("upstream 500 at https://provider.example/v1?key=SECRET123")
    monkeypatch.setattr(lesson_generator, "run_research", crash)
    monkeypatch.setenv("MCP_API_TOKENS", "outside-agent-token-0123456789=acct-7")
    mcp_access.reset_limits()

    def ask(headers: dict, client) -> AgentTaskFailed:
        async def go():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=client),
                                         base_url="http://127.0.0.1:8101", headers=headers, timeout=30) as http:
                await call_agent("http://127.0.0.1:8101", "research", {"topic": "tides"}, http=http)
        with pytest.raises(AgentTaskFailed) as e:
            run(go())
        return e.value

    outside = ask({"Authorization": "Bearer outside-agent-token-0123456789"}, ("203.0.113.9", 5000))
    assert outside.status == 500 and "SECRET123" not in str(outside) and "Reference: task" in str(outside)
    local = ask({}, ("127.0.0.1", 5000))  # Sir Jee itself still sees what went wrong
    assert "upstream 500" in str(local)


def test_the_lesson_side_hop_falls_back_in_process_when_the_agent_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import lesson_generator

    calls: list[dict] = []
    monkeypatch.setattr(lesson_generator, "run_research", fake_research(calls))
    monkeypatch.setattr(config, "A2A_ENABLED", True)
    monkeypatch.setattr(config, "A2A_RESEARCH_URL", "http://127.0.0.1:9")  # nothing listens on port 9
    protocol._down_until.clear()
    result = run(hops.remote_research("magnets", web_search=False, length="short"))
    assert result["via"] == "in-process"
    assert result["text"] == "Facts about magnets"
    assert protocol.marked_down("http://127.0.0.1:9")


# ── the task store ────────────────────────────────────────────────────────────

class FakeTasks:
    def __init__(self, fail: bool = False) -> None:
        self.docs: dict[str, dict] = {}
        self.writes = 0
        self.fail = fail

    async def replace_one(self, q: dict, doc: dict, upsert: bool = False) -> None:
        self.writes += 1
        if self.fail:
            raise TimeoutError("mongo down")
        self.docs[q["_id"]] = doc

    async def find_one(self, q: dict) -> dict | None:
        return self.docs.get(q["_id"])


def _task(state, n_history: int = 1):
    from a2a.types import Message, Part, Role, Task, TaskStatus

    return Task(id="t1", context_id="c1", status=TaskStatus(state=state), history=[
        Message(message_id=f"m{i}", role=Role.ROLE_AGENT, parts=[Part(text=str(i))]) for i in range(n_history)
    ])


def test_the_task_store_writes_mongo_once_per_state_not_per_progress_line() -> None:
    from a2a.server.context import ServerCallContext
    from a2a.types import Task, TaskState
    from google.protobuf.json_format import Parse

    from backend.a2a_agents.protocol import MongoTaskStore

    col = FakeTasks()
    store = MongoTaskStore("research", collection=col)
    ctx = ServerCallContext()

    async def go():
        await store.save(_task(TaskState.TASK_STATE_SUBMITTED), ctx)
        for n in range(2, 40):  # progress lines while working
            await store.save(_task(TaskState.TASK_STATE_WORKING, n), ctx)
        await store.save(_task(TaskState.TASK_STATE_COMPLETED, 40), ctx)
        await store.flush()
        store.memory = type(store.memory)()  # as after a restart
        return await store.get("t1", ctx)
    task = run(go())
    assert col.writes == 3  # submitted, working, completed
    assert task is not None and task.status.state == TaskState.TASK_STATE_COMPLETED
    saved = Parse(next(iter(col.docs.values()))["task"], Task())
    assert len(saved.history) == MongoTaskStore.HISTORY_KEPT  # the request plus the latest updates


def test_a_down_database_is_skipped_instead_of_slowing_every_task() -> None:
    from a2a.server.context import ServerCallContext
    from a2a.types import TaskState

    from backend.a2a_agents.protocol import MongoTaskStore

    col = FakeTasks(fail=True)
    store = MongoTaskStore("research", collection=col)
    ctx = ServerCallContext()

    async def go():
        await store.save(_task(TaskState.TASK_STATE_SUBMITTED), ctx)
        await store.flush()
        await store.save(_task(TaskState.TASK_STATE_WORKING), ctx)
        await store.save(_task(TaskState.TASK_STATE_COMPLETED), ctx)
        await store.flush()
        return await store.get("t1", ctx)
    task = run(go())
    assert col.writes == 1  # the breaker kept the next two writes away
    assert task is not None and task.status.state == TaskState.TASK_STATE_COMPLETED
