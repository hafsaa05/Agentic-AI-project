from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from backend import config, narration_api
from backend.a2a_agents import narration_agent
from backend.a2a_agents.protocol import SkillCall, SkillError


LESSON_ID = "a" * 64


def run(coro): return asyncio.run(coro)


def call(skill, payload, trusted=True): return SkillCall(skill, payload, lambda e: None, "task", "ctx", "sirjee-internal", trusted)


@pytest.fixture(autouse=True)
def clear_inflight():
    narration_agent._inflight.clear()
    narration_agent._prerenders.clear()
    yield
    narration_agent._inflight.clear()
    narration_agent._prerenders.clear()


def test_speak_rejects_bad_lesson_id_and_step():
    for payload in [{"lesson_id": "bad", "step": 0}, {"lesson_id": LESSON_ID, "step": -1}, {"lesson_id": LESSON_ID, "step": 1001}]:
        with pytest.raises(SkillError) as exc: run(narration_agent.speak(call("speak", payload)))
        assert exc.value.status in (400, 404)


def test_prerender_validates_window_bounds():
    for payload in [{"lesson_id": LESSON_ID, "steps": 0}, {"lesson_id": LESSON_ID, "steps": 61}, {"lesson_id": LESSON_ID, "start": -1}]:
        with pytest.raises(SkillError) as exc: run(narration_agent.prerender(call("prerender", payload)))
        assert exc.value.status == 400


def test_tts_disabled_is_a_404(monkeypatch):
    monkeypatch.setattr(config, "NARRATION_TTS_ENABLED", False)
    with pytest.raises(SkillError) as exc: run(narration_agent.speak(call("speak", {"lesson_id": LESSON_ID, "step": 0})))
    assert exc.value.status == 404


def test_speak_records_and_reports_request_id(monkeypatch):
    seen = []
    monkeypatch.setattr(config, "NARRATION_TTS_ENABLED", True)
    async def record(lesson_id, step, request_id, doc=None): seen.append((lesson_id, step, request_id)); return False
    monkeypatch.setattr(narration_agent, "record", record)
    result = run(narration_agent.speak(call("speak", {"lesson_id": LESSON_ID, "step": 2, "request_id": "r"})))
    assert result["stored"] is True and result["already_stored"] is False and seen == [(LESSON_ID, 2, "r")]


def test_prerender_is_in_order_and_counts_stored_vs_rendered(monkeypatch):
    monkeypatch.setattr(config, "NARRATION_TTS_ENABLED", True)
    monkeypatch.setattr(narration_agent, "record", lambda *a, **k: asyncio.sleep(0, result=False))
    monkeypatch.setattr("backend.lesson_cache.peek_lesson", lambda lesson_id: asyncio.sleep(0, result={"lesson": {"steps": [{"narration": "a"}, {"narration": "b"}, {"narration": "c"}]}}))
    events = []
    result = run(narration_agent.prerender(SkillCall("prerender", {"lesson_id": LESSON_ID, "steps": 2, "start": 1}, events.append, "t", "c", "sirjee-internal", True)))
    assert result["rendered"] == 2 and [e["step"] for e in events] == [1, 2]


def test_prerender_skips_mcp_client_lessons(monkeypatch):
    monkeypatch.setattr(config, "NARRATION_TTS_ENABLED", True)
    monkeypatch.setattr("backend.lesson_cache.peek_lesson", lambda lesson_id: asyncio.sleep(0, result={"author": "mcp-client", "lesson": {"steps": [{}]}}))
    assert run(narration_agent.prerender(call("prerender", {"lesson_id": LESSON_ID})))["skipped"] == "mcp-client lesson"


def test_prerender_404s_when_lesson_missing(monkeypatch):
    monkeypatch.setattr(config, "NARRATION_TTS_ENABLED", True)
    monkeypatch.setattr("backend.lesson_cache.peek_lesson", lambda lesson_id: asyncio.sleep(0, result=None))
    with pytest.raises(SkillError) as exc: run(narration_agent.prerender(call("prerender", {"lesson_id": LESSON_ID})))
    assert exc.value.status == 404


def test_prerender_stops_after_503_but_continues_after_404(monkeypatch):
    monkeypatch.setattr(config, "NARRATION_TTS_ENABLED", True)
    monkeypatch.setattr("backend.lesson_cache.peek_lesson", lambda lesson_id: asyncio.sleep(0, result={"lesson": {"steps": [{}, {}, {}]}}))
    statuses = [503]
    async def fail(*a, **k): raise HTTPException(status_code=statuses[0], detail="down")
    monkeypatch.setattr(narration_agent, "record", fail)
    events = []
    result = run(narration_agent.prerender(SkillCall("prerender", {"lesson_id": LESSON_ID, "steps": 3}, events.append, "t", "c", "sirjee-internal", True)))
    assert result["failed"] == 1 and len(events) == 1
    statuses[0] = 404; events.clear()
    result = run(narration_agent.prerender(SkillCall("prerender", {"lesson_id": LESSON_ID, "steps": 3}, events.append, "t", "c", "sirjee-internal", True)))
    assert result["failed"] == 3 and len(events) == 3


def test_single_flight_shields_shared_recording_from_cancelled_waiter(monkeypatch):
    calls = []
    async def render(*a, **k): calls.append(True); await asyncio.sleep(0.03); return b"wav", False
    monkeypatch.setattr("backend.narration_api.render_step", render)
    async def go():
        first = asyncio.create_task(narration_agent.record(LESSON_ID, 0, "r"))
        await asyncio.sleep(0)
        second = asyncio.create_task(narration_agent.record(LESSON_ID, 0, "r"))
        first.cancel()
        with pytest.raises(asyncio.CancelledError): await first
        return await second
    assert run(go()) is False and len(calls) == 1


def test_concurrent_speak_and_prerender_share_one_render(monkeypatch):
    calls = []
    async def render(*a, **k): calls.append(a[1]); await asyncio.sleep(0.01); return b"wav", True
    monkeypatch.setattr("backend.narration_api.render_step", render)
    async def go():
        return await asyncio.gather(narration_agent.record(LESSON_ID, 0, "r"), narration_agent.record(LESSON_ID, 0, "r"))
    assert run(go()) == [True, True] and calls == [0]


def test_usage_request_id_accepts_uuid_and_stabilizes_bad_id():
    rid = "12345678-1234-5678-1234-567812345678"
    assert narration_api.usage_request_id(LESSON_ID, rid) == rid
    assert narration_api.usage_request_id(LESSON_ID, "bad") == f"narration:{LESSON_ID}"


def test_render_step_delegates_then_reads_stored_audio(monkeypatch):
    store = {}
    async def peek(_): return {"lesson": {"steps": [{"narration": "Hello"}]}, "language": "english"}
    async def get(key): return store.get(key)
    async def delegate(*a):
        store[narration_api.audio_key("Hello", narration_api.TTS_VOICE, narration_api.GEMINI_TTS_MODEL, "english")] = b"wav"
        return True
    monkeypatch.setattr(narration_api, "peek_lesson", peek); monkeypatch.setattr(narration_api, "get_audio", get)
    audio, already = run(narration_api.render_step(LESSON_ID, 0, delegate=delegate))
    assert audio == b"wav" and already is False


def test_render_step_falls_back_to_local_synthesis_when_delegate_false(monkeypatch):
    calls = []
    async def peek(_): return {"lesson": {"steps": [{"narration": "Hello"}]}, "language": "english"}
    async def get(_): return None
    async def synth(*a, **k): calls.append(True); return b"wav", {"total": 1}
    async def put(*a, **k): return None
    async def record(*a, **k): return None
    monkeypatch.setattr(narration_api, "peek_lesson", peek); monkeypatch.setattr(narration_api, "get_audio", get); monkeypatch.setattr(narration_api, "synthesize", synth); monkeypatch.setattr(narration_api, "put_audio", put); monkeypatch.setattr(narration_api, "record_agent_run", record)
    assert run(narration_api.render_step(LESSON_ID, 0, delegate=lambda *a: asyncio.sleep(0, result=False)))[0] == b"wav" and calls == [True]


def test_render_step_rejects_missing_lesson_and_out_of_range_step(monkeypatch):
    monkeypatch.setattr(narration_api, "peek_lesson", lambda _: asyncio.sleep(0, result=None))
    with pytest.raises(HTTPException) as exc: run(narration_api.render_step(LESSON_ID, 0))
    assert exc.value.status_code == 404


def test_render_step_rejects_mcp_client_lesson(monkeypatch):
    monkeypatch.setattr(narration_api, "peek_lesson", lambda _: asyncio.sleep(0, result={"author": "mcp-client", "lesson": {"steps": [{"narration": "x"}]}}))
    with pytest.raises(HTTPException) as exc: run(narration_api.render_step(LESSON_ID, 0))
    assert exc.value.status_code == 404
    monkeypatch.setattr(narration_api, "peek_lesson", lambda _: asyncio.sleep(0, result={"lesson": {"steps": [{"narration": "x"}]}}))
    with pytest.raises(HTTPException) as exc: run(narration_api.render_step(LESSON_ID, 1))
    assert exc.value.status_code == 404


def test_a_repeat_prerender_joins_the_running_one(monkeypatch):
    """Seen live: a cache hit asked for the same lesson's narration again while
    the first pass was running, and both passes reported the same 4 lines as new."""
    monkeypatch.setattr(config, "NARRATION_TTS_ENABLED", True)
    recorded = []

    async def record(lesson_id, step, request_id, doc=None):
        recorded.append(step)
        await asyncio.sleep(0.01)
        return False

    monkeypatch.setattr(narration_agent, "record", record)
    monkeypatch.setattr("backend.lesson_cache.peek_lesson", lambda lesson_id: asyncio.sleep(0, result={"lesson": {"steps": [{"narration": "a"}, {"narration": "b"}]}}))

    async def go():
        payload = {"lesson_id": LESSON_ID, "steps": 2}
        return await asyncio.gather(narration_agent.prerender(call("prerender", payload)),
                                    narration_agent.prerender(call("prerender", payload)))
    first, second = run(go())
    assert recorded == [0, 1]
    assert first["rendered"] == 2 and "joined" not in first
    assert second["joined"] is True
    assert narration_agent._prerenders == {}
