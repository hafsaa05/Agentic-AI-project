from __future__ import annotations

import asyncio

import httpx
import pytest
from a2a.server.tasks import InMemoryTaskStore

from backend import config
from backend.a2a_agents import hops, protocol


async def _no_card():
    return None


def run(coro): return asyncio.run(coro)


@pytest.fixture(autouse=True)
def reset_a2a_state():
    protocol._down_until.clear()
    hops._background.clear()
    yield
    protocol._down_until.clear()


def app_for(handler):
    card = protocol.build_card(name="Client QA", description="client", url="http://qa", skills=[protocol.skill("x", "X", "x", ["qa"], ["x"])])
    return protocol.make_agent_app(agent="qa", card=card, executor=protocol.SkillExecutor("qa", {"x": handler}), task_store=InMemoryTaskStore())


async def call(app, payload=None, progress=None, http=None):
    if http is None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa") as client:
            return await protocol.call_agent("http://qa", "x", payload or {}, on_progress=progress, http=client)
    return await protocol.call_agent("http://qa", "x", payload or {}, on_progress=progress, http=http)


def test_streaming_status_progress_and_artifact_are_collected():
    async def handler(call):
        call.emit({"stage": "one"}); call.emit({"stage": "two"}); return {"value": 7}
    seen = []
    assert run(call(app_for(handler), progress=seen.append)) == {"value": 7}
    assert seen == [{"stage": "one"}, {"stage": "two"}]


@pytest.mark.parametrize("skill_error,status", [("bad", 400), ("gone", 404), ("busy", 503)])
def test_terminal_failures_expose_status_and_state(skill_error, status):
    async def handler(call): raise protocol.SkillError(skill_error, status=status)
    with pytest.raises(protocol.AgentTaskFailed) as exc:
        run(call(app_for(handler)))
    assert exc.value.status == status and exc.value.state == "failed"


def test_progress_sink_failure_is_swallowed_by_client():
    async def handler(call): call.emit({"x": 1}); return {"ok": True}
    def fail(_): raise RuntimeError("consumer failed")
    assert run(call(app_for(handler), progress=fail)) == {"ok": True}


def test_passed_client_is_not_closed_by_call_agent():
    async def handler(call): return {"ok": True}
    async def go():
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_for(handler)), base_url="http://qa")
        result = await call(app_for(handler), http=http)
        closed = http.is_closed
        await http.aclose()
        return result, closed
    assert run(go()) == ({"ok": True}, False)


def test_auth_headers_use_shared_token(monkeypatch):
    monkeypatch.setattr(config, "A2A_TOKEN", "abc")
    assert protocol.auth_headers() == {"Authorization": "Bearer abc"}
    monkeypatch.setattr(config, "A2A_TOKEN", "")
    assert protocol.auth_headers() == {}


def test_unreachable_is_distinct_from_task_failure(monkeypatch):
    async def fail(*a, **k): raise httpx.ConnectError("down")
    monkeypatch.setattr(protocol, "create_client", fail)
    monkeypatch.setattr(protocol, "_card_for", lambda *a, **k: _no_card())
    with pytest.raises(protocol.AgentUnreachable):
        run(protocol.call_agent("http://unreachable", "x", {}, http=httpx.AsyncClient()))


def test_missing_artifact_is_agent_task_failed(monkeypatch):
    class FakeClient:
        async def send_message(self, request):
            if False: yield None
    async def fake_create(*a, **k): return FakeClient()
    monkeypatch.setattr(protocol, "create_client", fake_create)
    monkeypatch.setattr(protocol, "_card_for", lambda *a, **k: _no_card())
    with pytest.raises(protocol.AgentTaskFailed) as exc:
        run(protocol.call_agent("http://qa", "x", {}))
    assert exc.value.state == "unknown"


def test_mark_down_respects_monotonic_window(monkeypatch):
    now = [10.0]
    monkeypatch.setattr(protocol.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(config, "A2A_DOWN_SECONDS", 5.0)
    protocol._down_until.clear(); protocol.mark_down("u")
    assert protocol.marked_down("u")
    now[0] = 15.0
    assert not protocol.marked_down("u")


def test_remote_research_falls_back_on_unreachable(monkeypatch):
    from backend import lesson_generator
    monkeypatch.setattr(config, "A2A_ENABLED", True); protocol._down_until.clear()
    async def unreachable(*a, **k): raise protocol.AgentUnreachable("down")
    async def local(topic, **kw): return {"text": topic, "grounded": False}
    monkeypatch.setattr(hops, "call_agent", unreachable); monkeypatch.setattr(lesson_generator, "run_research", local)
    result = run(hops.remote_research("x"))
    assert result["via"] == "in-process" and protocol.marked_down(config.A2A_RESEARCH_URL)


def test_remote_research_turns_4xx_into_value_error(monkeypatch):
    from backend import lesson_generator
    async def refused(*a, **k): raise protocol.AgentTaskFailed("no", status=422)
    monkeypatch.setattr(config, "A2A_ENABLED", True); monkeypatch.setattr(hops, "call_agent", refused)
    async def local(*a, **k): return {"text": "local"}
    monkeypatch.setattr(lesson_generator, "run_research", local)
    with pytest.raises(ValueError): run(hops.remote_research("x"))


def test_remote_research_5xx_uses_local_fallback(monkeypatch):
    from backend import lesson_generator
    async def failed(*a, **k): raise protocol.AgentTaskFailed("crash", status=500)
    async def local(topic, **kw): return {"text": "local"}
    monkeypatch.setattr(config, "A2A_ENABLED", True); monkeypatch.setattr(hops, "call_agent", failed); monkeypatch.setattr(lesson_generator, "run_research", local)
    assert run(hops.remote_research("x"))["via"] == "in-process"


def test_ask_lesson_agent_disabled_returns_none(monkeypatch):
    monkeypatch.setattr(config, "A2A_ENABLED", False)
    assert run(hops.ask_lesson_agent({"topic": "x"})) is None


def test_ask_lesson_agent_4xx_refusal_is_not_retried(monkeypatch):
    monkeypatch.setattr(config, "A2A_ENABLED", True)
    async def refused(*a, **k): raise protocol.AgentTaskFailed("bad", status=422)
    monkeypatch.setattr(hops, "call_agent", refused)
    with pytest.raises(ValueError): run(hops.ask_lesson_agent({"topic": "x"}))


def test_narration_speak_returns_false_for_down_agent(monkeypatch):
    monkeypatch.setattr(config, "A2A_ENABLED", True); protocol._down_until.clear()
    async def down(*a, **k): raise protocol.AgentUnreachable("down")
    monkeypatch.setattr(hops, "call_agent", down)
    assert run(hops.narration_speak("a" * 64, 0)) is False


def test_prewarm_is_background_and_never_raises(monkeypatch):
    seen = []
    monkeypatch.setattr(config, "A2A_ENABLED", True); protocol._down_until.clear(); hops._background.clear()
    async def fail(*a, **k): seen.append(True); raise RuntimeError("boom")
    monkeypatch.setattr(hops, "call_agent", fail)
    async def go():
        hops.prewarm_narration("a" * 64, steps=2)
        await asyncio.sleep(0.02)
    run(go())
    assert seen == [True] and not hops._background


def test_marked_down_skips_client_call(monkeypatch):
    monkeypatch.setattr(config, "A2A_ENABLED", True); protocol._down_until[config.A2A_RESEARCH_URL] = 10**20
    async def bomb(*a, **k): raise AssertionError("must skip")
    monkeypatch.setattr(hops, "call_agent", bomb)
    from backend import lesson_generator
    async def local(*a, **k): return {"text": "local"}
    monkeypatch.setattr(lesson_generator, "run_research", local)
    assert run(hops.remote_research("x"))["via"] == "in-process"
