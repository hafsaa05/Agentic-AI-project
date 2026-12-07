from __future__ import annotations

import asyncio
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.a2a_agents import lesson_agent
from backend.a2a_agents.protocol import SkillCall, SkillError


def run(coro): return asyncio.run(coro)


def call(payload, trusted=True, caller="sirjee-internal"):
    return SkillCall("teach", payload, lambda e: None, "task-1", "ctx", caller, trusted)


@pytest.fixture
def teach_edges(monkeypatch):
    seen, prewarm = [], []
    async def generate(**kw): seen.append(kw); return {"lesson_id": "a" * 64, "request_id": "r", "steps": [], "title": "T"}
    monkeypatch.setattr("backend.lesson_generator.generate_lesson", generate)
    monkeypatch.setattr("backend.observability.create_trace", lambda *a, **k: None)
    monkeypatch.setattr("backend.observability.flush", lambda: None)
    monkeypatch.setattr("backend.a2a_agents.hops.prewarm_narration", lambda *a, **k: prewarm.append((a, k)))
    @contextmanager
    def misses():
        values = ["x", "x", "y"]
        yield values
    monkeypatch.setattr("backend.models.glyphs.collect_glyph_misses", misses)
    return seen, prewarm


def test_teach_validates_enums_and_defaults_name(monkeypatch, teach_edges):
    seen, _ = teach_edges
    result = run(lesson_agent.teach(call({"topic": "tides"})))
    assert result["title"] == "T" and seen[0]["name"] == "Learner"


@pytest.mark.parametrize("field,value", [("age_group", "5-9"), ("difficulty", "expert"), ("language", "fr"), ("length", "huge")])
def test_teach_rejects_invalid_enums(monkeypatch, teach_edges, field, value):
    with pytest.raises(SkillError) as exc:
        run(lesson_agent.teach(call({"topic": "tides", field: value})))
    assert exc.value.status == 400


def test_teach_passes_valid_options_to_generator(teach_edges):
    seen, _ = teach_edges
    run(lesson_agent.teach(call({"topic": "tides", "name": "Ali", "age_group": "10-18", "difficulty": "advanced", "language": "urdu", "length": "short", "include_quiz": False})))
    assert seen[0]["name"] == "Ali" and seen[0]["include_quiz"] is False and seen[0]["language"] == "urdu"


def test_teach_maps_value_error_to_422(monkeypatch, teach_edges):
    async def fail(**kw): raise ValueError("unsuitable")
    monkeypatch.setattr("backend.lesson_generator.generate_lesson", fail)
    with pytest.raises(SkillError) as exc: run(lesson_agent.teach(call({"topic": "tides"})))
    assert exc.value.status == 422 and "unsuitable" in str(exc.value)


def test_teach_does_not_swallow_unexpected_crash(monkeypatch, teach_edges):
    async def fail(**kw): raise RuntimeError("crash")
    monkeypatch.setattr("backend.lesson_generator.generate_lesson", fail)
    with pytest.raises(RuntimeError): run(lesson_agent.teach(call({"topic": "tides"})))


def test_teach_deduplicates_glyph_misses_and_prewarms(teach_edges):
    _seen, prewarm = teach_edges
    result = run(lesson_agent.teach(call({"topic": "tides", "request_id": "r"})))
    assert result["glyph_misses"] == ["x", "y"]
    assert prewarm == [( ("a" * 64,), {"request_id": "r"})]


def test_outside_teach_sanitizes_and_disables_search(monkeypatch, teach_edges):
    seen, _ = teach_edges
    monkeypatch.setattr("backend.a2a_agents.lesson_agent.clean_text", lambda x: f"clean:{x}")
    monkeypatch.setattr("backend.a2a_agents.lesson_agent.guard_outside_caller", lambda call: None)
    monkeypatch.delenv("MCP_ALLOW_WEB_SEARCH", raising=False)
    run(lesson_agent.teach(call({"topic": "tides", "name": "Ali", "web_search": True}, False, "user:a")))
    assert seen[0]["topic"] == "clean:tides" and seen[0]["name"] == "clean:Ali" and seen[0]["web_search"] is False


def test_outside_teach_rate_limit_is_enforced(monkeypatch, teach_edges):
    monkeypatch.setattr("backend.a2a_agents.lesson_agent.guard_outside_caller", lambda call: (_ for _ in ()).throw(SkillError("limited", 429)))
    with pytest.raises(SkillError) as exc: run(lesson_agent.teach(call({"topic": "tides"}, False, "user:a")))
    assert exc.value.status == 429


def test_fact_check_hook_is_selected_only_when_enabled(monkeypatch, teach_edges):
    seen, _ = teach_edges
    monkeypatch.setattr(config, "A2A_FACT_CHECK", True)
    run(lesson_agent.teach(call({"topic": "tides"})))
    assert seen[0]["review_fn"] is not None
    seen.clear(); monkeypatch.setattr(config, "A2A_FACT_CHECK", False)
    run(lesson_agent.teach(call({"topic": "tides"})))
    assert seen[0]["review_fn"] is None


def test_website_uses_a2a_lesson_and_consumes_glyph_misses(monkeypatch):
    from backend import glyph_queue, main
    monkeypatch.setattr(main.limiter, "enabled", False)
    monkeypatch.setattr(config, "A2A_ENABLED", True)
    async def a2a(payload, progress=None): return {"title": "A2A", "steps": [], "glyph_misses": ["circle", "circle"], "lesson_id": "a" * 64}
    queued = []
    async def submit(name, **kw): queued.append((name, kw))
    monkeypatch.setattr(main.a2a_hops, "ask_lesson_agent", a2a); monkeypatch.setattr(glyph_queue, "submit", submit)
    response = TestClient(main.app).post("/api/generate-lesson", json={"topic": "tides", "name": "Ali"})
    assert response.status_code == 200 and "glyph_misses" not in response.json() and [x[0] for x in queued] == ["circle", "circle"]


def test_website_falls_back_when_lesson_agent_unreachable(monkeypatch):
    from backend import main
    monkeypatch.setattr(main.limiter, "enabled", False)
    async def none(*a, **k): return None
    async def local(**kw): return {"title": "local", "steps": []}
    monkeypatch.setattr(main.a2a_hops, "ask_lesson_agent", none); monkeypatch.setattr("backend.lesson_generator.generate_lesson", local)
    response = TestClient(main.app).post("/api/generate-lesson", json={"topic": "tides", "name": "Ali"})
    assert response.status_code == 200 and response.json()["title"] == "local"


def test_website_falls_back_when_lesson_agent_crashes(monkeypatch):
    from backend import main
    monkeypatch.setattr(main.limiter, "enabled", False)
    async def crash(*a, **k): raise RuntimeError("down")
    async def local(**kw): return {"title": "local", "steps": []}
    monkeypatch.setattr(main.a2a_hops, "ask_lesson_agent", crash); monkeypatch.setattr("backend.lesson_generator.generate_lesson", local)
    assert TestClient(main.app).post("/api/generate-lesson", json={"topic": "tides", "name": "Ali"}).json()["title"] == "local"


def test_website_4xx_refusal_surfaces_422(monkeypatch):
    from backend import main
    monkeypatch.setattr(main.limiter, "enabled", False)
    async def refuse(*a, **k): raise ValueError("refused")
    monkeypatch.setattr(main.a2a_hops, "ask_lesson_agent", refuse)
    response = TestClient(main.app).post("/api/generate-lesson", json={"topic": "tides", "name": "Ali"})
    assert response.status_code == 422


def test_stream_relays_progress_and_hides_glyph_misses(monkeypatch):
    import json

    from backend import glyph_queue, main
    monkeypatch.setattr(main.limiter, "enabled", False)
    async def a2a(payload, progress=None):
        progress({"type": "stage", "stage": "lesson"})
        return {"title": "A2A", "steps": [], "glyph_misses": ["x"]}
    monkeypatch.setattr(main.a2a_hops, "ask_lesson_agent", a2a)
    monkeypatch.setattr(glyph_queue, "submit", lambda *a, **k: asyncio.sleep(0))
    response = TestClient(main.app).post("/api/generate-lesson/stream", json={"topic": "tides", "name": "Ali"})
    events = [json.loads(line) for line in response.text.splitlines() if line]
    assert response.status_code == 200 and [e["type"] for e in events] == ["stage", "lesson"] and "glyph_misses" not in events[-1]["lesson"]
