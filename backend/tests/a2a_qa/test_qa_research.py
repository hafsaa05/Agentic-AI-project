from __future__ import annotations

import asyncio
import inspect

import pytest

from backend.a2a_agents import protocol, research_agent


def run(coro): return asyncio.run(coro)


def call(payload, trusted=True, caller="sirjee-internal"):
    return protocol.SkillCall("research", payload, lambda e: None, "task-1", "ctx", caller, trusted)


def test_research_passes_all_fields_and_defaults_request_id(monkeypatch):
    seen = []
    async def fake(topic, **kw): seen.append((topic, kw)); return {"text": "facts", "grounded": True}
    monkeypatch.setattr("backend.lesson_generator.run_research", fake)
    monkeypatch.setattr("backend.observability.create_trace", lambda *a, **k: "trace")
    monkeypatch.setattr("backend.observability.flush", lambda: seen.append("flushed"))
    result = run(research_agent.research(call({"topic": "tides", "web_search": True, "length": "short", "age_group": "10-18", "difficulty": "advanced", "language": "urdu"})))
    assert result == {"text": "facts", "grounded": True}
    assert seen[-1] == "flushed" and seen[0][0] == "tides" and seen[0][1]["request_id"] == "task-1"


def test_research_honors_explicit_request_id(monkeypatch):
    seen = []
    async def fake(topic, **kw): seen.append(kw["request_id"]); return {}
    monkeypatch.setattr("backend.lesson_generator.run_research", fake)
    monkeypatch.setattr("backend.observability.create_trace", lambda *a, **k: None)
    monkeypatch.setattr("backend.observability.flush", lambda: None)
    run(research_agent.research(call({"topic": "xx", "request_id": "req"})))
    assert seen == ["req"]


def test_outside_research_disables_web_search_by_default(monkeypatch):
    seen = []
    async def fake(topic, **kw): seen.append(kw["web_search"]); return {}
    monkeypatch.setattr("backend.lesson_generator.run_research", fake)
    monkeypatch.setattr("backend.observability.create_trace", lambda *a, **k: None)
    monkeypatch.setattr("backend.observability.flush", lambda: None)
    monkeypatch.delenv("MCP_ALLOW_WEB_SEARCH", raising=False)
    run(research_agent.research(call({"topic": "volcanoes", "web_search": True}, False, "user:a")))
    assert seen == [False]


def test_outside_research_can_search_when_operator_allows(monkeypatch):
    seen = []
    async def fake(topic, **kw): seen.append(kw["web_search"]); return {}
    monkeypatch.setattr("backend.lesson_generator.run_research", fake)
    monkeypatch.setattr("backend.observability.create_trace", lambda *a, **k: None)
    monkeypatch.setattr("backend.observability.flush", lambda: None)
    monkeypatch.setenv("MCP_ALLOW_WEB_SEARCH", "true")
    run(research_agent.research(call({"topic": "volcanoes", "web_search": True}, False, "user:a")))
    assert seen == [True]


@pytest.mark.parametrize("payload", [{"topic": "x"}, {"topic": "a" * 201}, {"topic": "t", "length": "long"}, {"topic": "t", "difficulty": "expert"}, {"topic": "t", "language": "fr"}])
def test_research_rejects_invalid_input(payload, monkeypatch):
    monkeypatch.setattr("backend.observability.create_trace", lambda *a, **k: None)
    monkeypatch.setattr("backend.observability.flush", lambda: None)
    with pytest.raises(protocol.SkillError) as exc:
        run(research_agent.research(call(payload)))
    assert exc.value.status == 400


def test_research_rejects_unknown_fields(monkeypatch):
    monkeypatch.setattr("backend.observability.create_trace", lambda *a, **k: None)
    monkeypatch.setattr("backend.observability.flush", lambda: None)
    async def fake(*a, **k): return {"text": "ok"}
    monkeypatch.setattr("backend.lesson_generator.run_research", fake)
    with pytest.raises(protocol.SkillError):
        run(research_agent.research(call({"topic": "tides", "unexpected": True})))


def test_plain_text_research_message_is_supported(monkeypatch):
    seen = []
    async def fake(topic, **kw): seen.append(topic); return {"text": "ok"}
    monkeypatch.setattr("backend.lesson_generator.run_research", fake)
    monkeypatch.setattr("backend.observability.create_trace", lambda *a, **k: None)
    monkeypatch.setattr("backend.observability.flush", lambda: None)
    run(research_agent.research(call({"text": "How do vaccines work?"})))
    assert seen == ["How do vaccines work?"]


def test_trace_is_flushed_when_research_provider_fails(monkeypatch):
    flushed = []
    async def fail(*a, **k): raise RuntimeError("provider")
    monkeypatch.setattr("backend.lesson_generator.run_research", fail)
    monkeypatch.setattr("backend.observability.create_trace", lambda *a, **k: "trace")
    monkeypatch.setattr("backend.observability.flush", lambda: flushed.append(True))
    with pytest.raises(RuntimeError): run(research_agent.research(call({"topic": "tides"})))
    assert flushed == [True]


def test_check_emits_ordered_start_and_done(monkeypatch):
    events = []
    async def fake(**kw): return {"corrections": [{"step": 0}], "checked": 1}
    monkeypatch.setattr("backend.fact_check.check_lesson", fake)
    result = run(research_agent.check(protocol.SkillCall("check", {"topic": "tides", "research": "facts", "lines": [{"step": 0, "text": "line"}]}, events.append, "t", "c", "sirjee-internal", True)))
    assert result["checked"] == 1 and [x["status"] for x in events] == ["start", "done"]


@pytest.mark.parametrize("lines", [[], [{"step": 0, "text": "x"}] * 301])
def test_check_rejects_empty_or_too_many_lines(lines):
    with pytest.raises(protocol.SkillError) as exc:
        run(research_agent.check(call({"topic": "tides", "research": "facts", "lines": lines})))
    assert exc.value.status == 400


def test_check_rejects_empty_research():
    with pytest.raises(protocol.SkillError):
        run(research_agent.check(call({"topic": "tides", "research": "", "lines": [{"step": 0, "text": "x"}]})))


def test_check_rejects_boolean_step_index():
    # "0" and 0.0 are accepted on purpose: A2A data parts carry every number as a float.
    with pytest.raises(protocol.SkillError):
        run(research_agent.check(call({"topic": "tides", "research": "facts", "lines": [{"step": True, "text": "x"}]})))


def test_check_passes_integer_steps_to_fact_checker(monkeypatch):
    seen = []
    async def fake(**kw): seen.append(kw); return {"corrections": [], "checked": 1}
    monkeypatch.setattr("backend.fact_check.check_lesson", fake)
    run(research_agent.check(call({"topic": "tides", "research": "facts", "lines": [{"step": 3, "text": "x"}]})))
    assert seen[0]["lines"] == [{"step": 3, "text": "x"}]


def test_research_card_has_a2a_v1_required_sections():
    card = research_agent.CARD
    assert card.name and card.description and card.version
    assert card.supported_interfaces[0].protocol_binding == "JSONRPC"
    assert card.supported_interfaces[0].protocol_version == "1.0"
    assert card.default_input_modes and card.default_output_modes
    assert card.capabilities.streaming
    assert {s.id for s in card.skills} == {"research", "check"}
    assert all(s.name and s.description and s.tags and s.input_modes and s.output_modes for s in card.skills)
    assert card.security_schemes and card.security_requirements


def test_warm_up_symbol_is_async_and_declared():
    assert inspect.iscoroutinefunction(research_agent.warm_up)
