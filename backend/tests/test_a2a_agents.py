"""The three agents working together over real A2A, all served in memory.

Each agent's app is mounted at its own URL (config.A2A_*_URL) on an httpx ASGI
transport, so every hop is a genuine A2A call (agent card, JSON-RPC, SSE) with
no sockets, no MongoDB and no model calls. The model-facing work is faked at
the edges: generate_lesson, run_research, check_lesson and the TTS step.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from a2a.server.tasks import InMemoryTaskStore
from fastapi import HTTPException

from backend import config
from backend.a2a_agents import (
    hops,
    lesson_agent,
    narration_agent,
    protocol,
    research_agent,
)

LESSON_ID = "a" * 64


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def agents(monkeypatch: pytest.MonkeyPatch):
    from backend import lesson_generator, observability

    monkeypatch.setattr(config, "A2A_ENABLED", True)
    monkeypatch.setattr(config, "A2A_TOKEN", "")
    monkeypatch.setattr(config, "A2A_FACT_CHECK", True)
    monkeypatch.setattr(config, "NARRATION_TTS_ENABLED", True)
    monkeypatch.setattr(observability, "create_trace", lambda *a, **k: None)
    protocol._down_until.clear()
    apps = {
        config.A2A_RESEARCH_URL: research_agent.create_app(InMemoryTaskStore()),
        config.A2A_LESSON_URL: lesson_agent.create_app(InMemoryTaskStore()),
        config.A2A_NARRATION_URL: narration_agent.create_app(InMemoryTaskStore()),
    }
    monkeypatch.setattr(protocol, "http_mounts", {url: httpx.ASGITransport(app=app) for url, app in apps.items()})

    log: dict[str, list] = {"research": [], "check": [], "record": [], "generate": []}

    async def fake_research(topic: str, **kw: Any) -> dict:
        log["research"].append(topic)
        progress = kw.get("progress")
        progress({"type": "stage", "stage": "research", "status": "start", "web_search": kw.get("web_search")})
        progress({"type": "facts", "items": ["Light splits into colours."]})
        progress({"type": "stage", "stage": "research", "status": "done", "ms": 3, "skipped": False})
        return {"text": "Rainbows: sunlight refracts, reflects inside drops and disperses.", "grounded": True,
                "cached": False, "model": "fake", "ms": 3, "facts": ["Light splits into colours."]}

    async def fake_check(**kw: Any) -> dict:
        log["check"].append(kw)
        return {"corrections": [{"step": 1, "problem": "Wrong order of colours.",
                                 "fixed": "Red is on the outside of the bow and violet is inside."}],
                "checked": len(kw["lines"]), "model": "fake", "ms": 2}

    async def fake_generate(**kw: Any) -> dict:
        """generate_lesson's contract: research, write, review in parallel with the quiz."""
        log["generate"].append(kw)
        progress = kw["progress"]
        research = await kw["research_fn"](kw["topic"], web_search=kw["web_search"], length=kw["length"],
                                           age_group=kw["age_group"], difficulty=kw["difficulty"],
                                           language=kw["language"], request_id="req-1", progress=progress)
        progress({"type": "stage", "stage": "lesson", "status": "start"})
        progress({"type": "scene", "index": 0, "title": "Light Meets Water"})
        lesson = {"title": "How Rainbows Form", "steps": [
            {"scene": 0, "narration": "Sunlight enters a raindrop."},
            {"scene": 0, "narration": "Violet is on the outside of the bow and red is inside."},
        ], "scene_count": 1, "quizzes": [], "lesson_id": LESSON_ID, "request_id": "req-1", "from_cache": False}
        from backend.fact_check import apply_corrections, narration_lines
        from backend.models.glyphs import note_glyph_miss

        note_glyph_miss("raindrop_prism")
        if kw.get("review_fn") and research.get("grounded"):
            review = await kw["review_fn"](topic=kw["topic"], research=research["text"],
                                           lines=narration_lines(lesson), language=kw["language"], request_id="req-1")
            apply_corrections(lesson, review)
        lesson["research_via"] = research.get("via")
        return lesson

    async def fake_render(lesson_id: str, step: int, rid: str | None = None, doc: dict | None = None, **_: Any):
        log["record"].append(step)
        await asyncio.sleep(0.05)
        return b"RIFF", False

    async def fake_peek(lesson_id: str) -> dict:
        return {"lesson": {"steps": [{"narration": "a"}, {"narration": "b"}, {"narration": "c"}]}, "topic": "t"}

    from backend import fact_check, lesson_cache, narration_api

    monkeypatch.setattr(lesson_generator, "run_research", fake_research)
    monkeypatch.setattr(lesson_generator, "generate_lesson", fake_generate)
    monkeypatch.setattr(fact_check, "check_lesson", fake_check)
    monkeypatch.setattr(narration_api, "render_step", fake_render)
    monkeypatch.setattr(lesson_cache, "peek_lesson", fake_peek)
    return log


async def _settle() -> None:
    """Let the fire-and-forget narration hand-off finish."""
    for _ in range(100):
        if not hops._background:
            return
        await asyncio.sleep(0.02)


def test_each_agent_publishes_its_own_card(agents) -> None:
    async def go():
        cards = {}
        async with httpx.AsyncClient(mounts=dict(protocol.http_mounts)) as http:
            for url in (config.A2A_RESEARCH_URL, config.A2A_LESSON_URL, config.A2A_NARRATION_URL):
                cards[url] = (await http.get(url + protocol.AGENT_CARD_PATH)).json()
        return cards
    cards = run(go())
    assert [c["name"] for c in cards.values()] == [
        "Sir Jee Research Agent", "Sir Jee Lesson Agent", "Sir Jee Narration Agent"]
    assert {s["id"] for s in cards[config.A2A_RESEARCH_URL]["skills"]} == {"research", "check"}
    assert {s["id"] for s in cards[config.A2A_LESSON_URL]["skills"]} == {"teach"}
    assert {s["id"] for s in cards[config.A2A_NARRATION_URL]["skills"]} == {"prerender", "speak"}
    for url, card in cards.items():
        assert card["supportedInterfaces"][0]["url"] == url + "/"
        assert card["capabilities"]["streaming"] is True


def test_a_lesson_travels_through_all_three_agents(agents) -> None:
    seen: list[dict] = []

    async def go():
        lesson = await hops.ask_lesson_agent(
            {"topic": "how rainbows form", "name": "Ali", "web_search": True, "length": "short"},
            progress=seen.append,
        )
        await _settle()
        return lesson
    lesson = run(go())

    # research agent: asked for facts by the lesson agent, over A2A
    assert agents["research"] == ["how rainbows form"]
    assert lesson["research_via"] == "a2a"
    # its progress crossed two hops (research -> lesson -> us) in order
    assert [e.get("stage") or e["type"] for e in seen] == ["research", "facts", "research", "lesson", "scene"]
    # research agent's `check` skill corrected the wrong line, the right one stayed
    assert len(agents["check"]) == 1
    assert lesson["steps"][1]["narration"] == "Red is on the outside of the bow and violet is inside."
    assert lesson["steps"][0]["narration"] == "Sunlight enters a raindrop."
    assert lesson["fact_check"] == {"checked": 2, "corrected": 1, "problems": ["Wrong order of colours."],
                                    "via": "a2a"}
    # the drawing it could not make came back for the website's glyph queue
    assert lesson["glyph_misses"] == ["raindrop_prism"]
    # narration agent pre-recorded the opening (3 steps in this lesson, prewarm 4)
    assert agents["record"] == [0, 1, 2]


def test_no_fact_check_without_grounded_research(agents, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import lesson_generator

    async def ungrounded(topic: str, **kw: Any) -> dict:
        return {"text": "stub", "grounded": False, "cached": False, "model": "x", "ms": 0, "facts": []}
    monkeypatch.setattr(lesson_generator, "run_research", ungrounded)
    lesson = run(hops.ask_lesson_agent({"topic": "how rainbows form"}))
    assert agents["check"] == []
    assert "fact_check" not in lesson


def test_an_unsuitable_topic_comes_back_as_a_value_error(agents, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import lesson_generator

    async def refuse(**kw: Any) -> dict:
        raise ValueError("This topic isn't suitable for an educational lesson.")
    monkeypatch.setattr(lesson_generator, "generate_lesson", refuse)
    with pytest.raises(ValueError, match="isn't suitable"):
        run(hops.ask_lesson_agent({"topic": "something"}))


def test_the_research_hop_falls_back_when_only_the_research_agent_is_down(agents, monkeypatch) -> None:
    mounts = dict(protocol.http_mounts)
    del mounts[config.A2A_RESEARCH_URL]
    monkeypatch.setattr(protocol, "http_mounts", mounts)
    monkeypatch.setattr(config, "A2A_RESEARCH_URL", "http://127.0.0.1:9")
    lesson = run(hops.ask_lesson_agent({"topic": "how rainbows form", "web_search": True}))
    assert lesson["research_via"] == "in-process"
    assert agents["research"] == ["how rainbows form"]


# ── the website ──────────────────────────────────────────────────────────────

def _stream(monkeypatch: pytest.MonkeyPatch, body: dict) -> tuple[list[dict], list]:
    from fastapi.testclient import TestClient

    from backend import glyph_queue, main

    queued: list = []

    async def submit(wanted: str, **kw: Any) -> None:
        queued.append((wanted, kw.get("lesson_key")))
    monkeypatch.setattr(glyph_queue, "submit", submit)
    monkeypatch.setattr(main.limiter, "enabled", False)
    res = TestClient(main.app).post("/api/generate-lesson/stream", json=body)
    assert res.status_code == 200
    return [json.loads(line) for line in res.text.splitlines() if line and '"ping"' not in line], queued


def test_the_website_asks_the_lesson_agent(agents, monkeypatch: pytest.MonkeyPatch) -> None:
    events, queued = _stream(monkeypatch, {"topic": "how rainbows form", "name": "Ali", "web_search": True})
    assert [e["type"] for e in events] == ["stage", "facts", "stage", "stage", "scene", "lesson"]
    lesson = events[-1]["lesson"]
    assert lesson["title"] == "How Rainbows Form"
    assert "glyph_misses" not in lesson  # consumed by the website, not sent to the browser
    assert queued == [("raindrop_prism", LESSON_ID)]
    assert len(agents["generate"]) == 1


def test_the_website_generates_in_process_when_the_lesson_agent_is_down(agents, monkeypatch) -> None:

    monkeypatch.setattr(config, "A2A_LESSON_URL", "http://127.0.0.1:9")
    calls: list[dict] = []

    async def local_generate(**kw: Any) -> dict:
        calls.append(kw)
        return {"title": "Local", "steps": [], "lesson_id": LESSON_ID, "request_id": "r"}
    monkeypatch.setattr("backend.lesson_generator.generate_lesson", local_generate)
    events, _ = _stream(monkeypatch, {"topic": "how rainbows form", "name": "Ali"})
    assert events[-1]["lesson"]["title"] == "Local"
    # the in-process pipeline still uses the research agent and its fact-check
    assert calls[0]["research_fn"] is hops.remote_research
    assert calls[0]["review_fn"] is hops.remote_check


@pytest.mark.parametrize("broken", [
    {"steps": [{"narration": "x"}], "lesson_id": LESSON_ID},           # no title
    {"title": "T", "steps": [], "lesson_id": LESSON_ID},               # no steps
    {"title": "T", "steps": [{"narration": "x"}], "lesson_id": "nope"},  # bad id
    {"title": "T", "steps": ["text"], "lesson_id": LESSON_ID},         # malformed step
])
def test_an_unusable_lesson_from_the_agent_is_replaced_in_process(agents, monkeypatch, broken) -> None:
    from backend import lesson_generator

    async def broken_generate(**kw: Any) -> dict:
        return dict(broken)
    monkeypatch.setattr(lesson_generator, "generate_lesson", broken_generate)

    async def local_generate(**kw: Any) -> dict:
        return {"title": "Local", "steps": [{"narration": "ok"}], "lesson_id": LESSON_ID, "request_id": "r"}
    monkeypatch.setattr("backend.lesson_generator.generate_lesson", local_generate)
    events, _ = _stream(monkeypatch, {"topic": "how rainbows form", "name": "Ali"})
    assert events[-1]["type"] == "lesson" and events[-1]["lesson"]["title"] == "Local"


def test_lesson_problem_accepts_a_real_lesson_shape() -> None:
    lesson = {"title": "T", "steps": [{"narration": "a", "draws": []}], "lesson_id": LESSON_ID,
              "quizzes": [], "glyph_misses": ["x"]}
    assert hops.lesson_problem(lesson) is None
    assert hops.lesson_problem([lesson]) == "not a JSON object"


# ── narration ────────────────────────────────────────────────────────────────

def test_two_requests_for_the_same_line_record_it_once(agents) -> None:
    async def go():
        return await asyncio.gather(
            hops.narration_speak(LESSON_ID, 1, "r"),
            hops.narration_speak(LESSON_ID, 1, "r"),
        )
    assert run(go()) == [True, True]
    assert agents["record"] == [1]


def test_the_audio_route_hands_a_missing_line_to_the_narration_agent(agents, monkeypatch) -> None:
    """Website /api/narration: not stored yet -> narration agent records -> served from the store."""
    from fastapi.testclient import TestClient

    from backend import main, narration_api

    store: dict[str, bytes] = {}
    spoke: list[int] = []

    async def peek(lesson_id: str) -> dict:
        return {"lesson": {"steps": [{"narration": "Hello"}]}, "language": "english", "topic": "t"}

    async def get_audio(key: str) -> bytes | None:
        return store.get(key)

    async def agent_speak(lesson_id: str, step: int, rid: str | None = None) -> bool:
        spoke.append(step)
        store[narration_api.audio_key("Hello", config.TTS_VOICE, config.GEMINI_TTS_MODEL, "english")] = b"WAVE"
        return True

    async def never(*a: Any, **k: Any):
        raise AssertionError("the website must not record a line the agent recorded")

    from backend.a2a_agents import hops as hops_module

    monkeypatch.undo()  # drop the agents fixture's fake render_step: use the real one here
    monkeypatch.setattr(config, "NARRATION_TTS_ENABLED", True)
    monkeypatch.setattr(narration_api, "NARRATION_TTS_ENABLED", True)
    monkeypatch.setattr(narration_api, "peek_lesson", peek)
    monkeypatch.setattr(narration_api, "get_audio", get_audio)
    monkeypatch.setattr(narration_api, "synthesize", never)
    monkeypatch.setattr(hops_module, "narration_speak", agent_speak)
    res = TestClient(main.app).get(f"/api/narration/{LESSON_ID}/0")
    assert res.status_code == 200 and res.content == b"WAVE"
    assert spoke == [0]


def test_prerender_stops_when_tts_is_down(agents, monkeypatch) -> None:
    from backend import narration_api

    async def down(*a: Any, **k: Any):
        raise HTTPException(status_code=503, detail="Narration synthesis unavailable")
    monkeypatch.setattr(narration_api, "render_step", down)

    async def go():
        return await protocol.call_agent(config.A2A_NARRATION_URL, "prerender", {"lesson_id": LESSON_ID, "steps": 3})
    result = run(go())
    assert result["failed"] == 1 and result["rendered"] == 0  # stopped after the first 503


# ── protocol: tasks/get and tasks/cancel ─────────────────────────────────────

def test_a_running_task_can_be_canceled_and_a_finished_one_read_back(agents, monkeypatch) -> None:
    from a2a.client import ClientConfig, create_client
    from a2a.types import (
        CancelTaskRequest,
        GetTaskRequest,
        ListTasksRequest,
        Message,
        Role,
        SendMessageRequest,
        TaskState,
    )

    from backend import lesson_generator

    started = asyncio.Event()

    async def slow(topic: str, **kw: Any) -> dict:
        started.set()
        await asyncio.sleep(30)
        return {}
    monkeypatch.setattr(lesson_generator, "run_research", slow)

    async def go():
        async with httpx.AsyncClient(mounts=dict(protocol.http_mounts), timeout=30) as http:
            client = await create_client(config.A2A_RESEARCH_URL,
                                         client_config=ClientConfig(httpx_client=http, streaming=True))
            msg = Message(message_id="m1", role=Role.ROLE_USER,
                          parts=[protocol.json_part({"skill": "research", "topic": "slow topic"})])
            states: list[int] = []
            task_id = None

            async def consume():
                nonlocal task_id
                async for item in client.send_message(SendMessageRequest(message=msg)):
                    if item.HasField("task"):
                        task_id = item.task.id
                    elif item.HasField("status_update"):
                        task_id = item.status_update.task_id
                        states.append(item.status_update.status.state)
            stream = asyncio.create_task(consume())
            await asyncio.wait_for(started.wait(), 10)
            # The in-memory transport buffers a response until it ends, so the
            # stream cannot tell us the id yet: find the running task by listing.
            running = []
            for _ in range(100):  # the server saves the task just after the work starts
                listed = await client.list_tasks(ListTasksRequest())
                running = [t for t in listed.tasks if t.status.state == TaskState.TASK_STATE_WORKING]
                if running:
                    break
                await asyncio.sleep(0.02)
            assert len(running) == 1
            await client.cancel_task(CancelTaskRequest(id=running[0].id))
            await asyncio.wait_for(stream, 10)
            task = await client.get_task(GetTaskRequest(id=task_id))
            return states, task.status.state
    states, final = run(go())
    assert states[-1] == TaskState.TASK_STATE_CANCELED
    assert final == TaskState.TASK_STATE_CANCELED


# ── MCP lessons use the same agents ──────────────────────────────────────────

def _mcp_server(monkeypatch: pytest.MonkeyPatch):
    from mcp.server.mcpserver import MCPServer

    from backend import glyph_queue, mcp_lessons

    monkeypatch.setenv("MCP_LESSON_ENGINE", "server")
    monkeypatch.delenv("MCP_ALLOW_WEB_SEARCH", raising=False)
    queued: list = []

    async def submit(wanted: str, **kw: Any) -> None:
        queued.append((wanted, kw.get("lesson_key")))
    monkeypatch.setattr(glyph_queue, "submit", submit)
    server = MCPServer("t")
    mcp_lessons.register(server)
    return server, queued


@pytest.mark.asyncio
async def test_an_mcp_lesson_is_made_by_the_lesson_agent_with_research_and_fact_check(agents, monkeypatch) -> None:
    from mcp.client import Client

    server, queued = _mcp_server(monkeypatch)
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "how rainbows form", "length": "micro"})
    await _settle()
    assert not result.is_error, result.content[0].text
    out = result.structured_content
    assert out["made_by"] == "lesson-agent"
    assert out["fact_check"] == {"checked": 2, "corrected": 1, "via": "a2a"}
    assert "Red is on the outside of the bow and violet is inside." in out["scenes"][0]["points"]
    assert "Fact-checked: 2 lines, 1 corrected" in result.content[0].text
    assert agents["research"] == ["how rainbows form"]          # the research agent did the research
    assert agents["generate"][0]["name"] == "Ayaan"            # the shared-pool learner name
    assert queued == [("raindrop_prism", LESSON_ID)]           # art demand is recorded, as on the website
    assert agents["record"] == [0, 1, 2]                       # the narration agent pre-recorded the opening


@pytest.mark.asyncio
async def test_an_mcp_lesson_is_made_in_process_when_the_lesson_agent_is_down(agents, monkeypatch) -> None:
    from mcp.client import Client

    from backend import lesson_generator

    monkeypatch.setattr(config, "A2A_LESSON_URL", "http://127.0.0.1:9")
    calls: list[dict] = []

    async def local_generate(**kw: Any) -> dict:
        calls.append(kw)
        return {"title": "Local", "steps": [{"scene": 0, "narration": "ok"}], "lesson_id": LESSON_ID,
                "request_id": "r"}
    monkeypatch.setattr(lesson_generator, "generate_lesson", local_generate)
    server, _ = _mcp_server(monkeypatch)
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "how rainbows form"})
    await _settle()
    assert not result.is_error, result.content[0].text
    assert result.structured_content["made_by"] == "in-process"
    assert calls[0]["research_fn"] is hops.remote_research
    assert calls[0]["review_fn"] is hops.remote_check


@pytest.mark.asyncio
async def test_an_mcp_lesson_the_agent_refuses_is_a_clear_tool_error(agents, monkeypatch) -> None:
    from mcp.client import Client

    from backend import lesson_generator

    async def refuse(**kw: Any) -> dict:
        raise ValueError("That topic is not suitable for a lesson.")
    monkeypatch.setattr(lesson_generator, "generate_lesson", refuse)
    server, _ = _mcp_server(monkeypatch)
    async with Client(server) as client:
        result = await client.call_tool("generate_lesson", {"topic": "something unsuitable"})
    assert result.is_error
    assert "could not make a valid lesson" in result.content[0].text
