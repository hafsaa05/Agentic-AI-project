from __future__ import annotations

import asyncio
import json

import pytest

from backend import fact_check, lesson_generator


LESSON = {"steps": [{"narration": "The Moon orbits Earth in 365 days."}, {"narration": "Hello {{name}}."}, {"narration": ""}]}


def run(coro): return asyncio.run(coro)


def test_narration_lines_skips_missing_non_dict_and_blank_steps():
    lesson = {"steps": [None, {}, {"narration": "  hi  "}, {"narration": 0}]}
    assert fact_check.narration_lines(lesson) == [{"step": 2, "text": "hi"}]


@pytest.mark.parametrize("raw", ["```json\n{\"corrections\": []}\n```", "Here is the answer: {\"corrections\": []} thanks", "{\"corrections\": \"no\"}", "[]", "not json"])
def test_parse_handles_fences_prose_and_wrong_top_level_shapes(raw):
    assert fact_check._parse(raw, {0: "original"}) == []


def test_parse_keeps_only_the_first_fix_for_a_line():
    raw = json.dumps({"corrections": [{"step": 0, "problem": "p", "fixed": "The Moon orbits Earth in about 27 days."}, {"step": 0, "problem": "p2", "fixed": "The Moon circles Earth in about 27 days."}]})
    result = fact_check._parse(raw, {0: "The Moon orbits Earth in 365 days."})
    assert [x["problem"] for x in result] == ["p"]


def test_parse_caps_corrections_at_maximum():
    original = "x" * 10
    n = fact_check.MAX_CORRECTIONS + 3
    raw = json.dumps({"corrections": [{"step": i, "fixed": "y" * 6} for i in range(n)]})
    assert len(fact_check._parse(raw, {i: original for i in range(n)})) == fact_check.MAX_CORRECTIONS


def test_parse_accepts_exact_ratio_bounds():
    original = "x" * 10
    min_fixed = "y" * 5
    max_fixed = "z" * 18
    assert fact_check._parse(json.dumps({"corrections": [{"step": 0, "fixed": min_fixed}]}), {0: original})
    assert fact_check._parse(json.dumps({"corrections": [{"step": 0, "fixed": max_fixed}]}), {0: original})


def test_parse_refuses_just_outside_ratio_bounds():
    original = "x" * 10
    assert fact_check._parse(json.dumps({"corrections": [{"step": 0, "fixed": "y" * 4}]}), {0: original}) == []
    assert fact_check._parse(json.dumps({"corrections": [{"step": 0, "fixed": "y" * 19}]}), {0: original}) == []


def test_parse_refuses_unknown_steps_and_truncates_problem():
    raw = {"corrections": [{"step": 7, "fixed": "changed", "problem": "x" * 500}]}
    assert fact_check._parse(json.dumps(raw), {0: "original"}) == []


def test_check_lesson_skips_model_for_empty_inputs(monkeypatch):
    called = []
    async def chat(*a, **k): called.append(True); return "{}", {}
    monkeypatch.setattr("backend.fallback_llm._chat", chat)
    assert run(fact_check.check_lesson(topic="t", research="", lines=[{"step": 0, "text": "x"}]))["checked"] == 0
    assert run(fact_check.check_lesson(topic="t", research="facts", lines=[]))["checked"] == 0
    assert called == []


def test_check_lesson_trims_research_and_records_usage(monkeypatch):
    sent, usage_rows = [], []
    async def chat(messages, **kw): sent.append(messages); return '{"corrections": []}', {"input": 1, "output": 2, "total": 3, "cached": 0, "model": "fake"}
    async def record(*args, **kwargs): usage_rows.append((args, kwargs))
    monkeypatch.setattr("backend.fallback_llm._chat", chat)
    monkeypatch.setattr("backend.usage_store.record_agent_run", record)
    result = run(fact_check.check_lesson(topic="t", research="r" * 10000, lines=[{"step": 2, "text": "line"}], request_id="req"))
    assert result["checked"] == 1 and usage_rows
    assert len(sent[0][1]["content"]) < 11000 and "2: line" in sent[0][1]["content"]


def test_check_lesson_provider_failure_returns_empty_without_raising(monkeypatch):
    async def fail(*a, **k): raise RuntimeError("provider")
    monkeypatch.setattr("backend.fallback_llm._chat", fail)
    result = run(fact_check.check_lesson(topic="t", research="facts", lines=[{"step": 0, "text": "x"}]))
    assert result["corrections"] == [] and result["checked"] == 0 and "error" in result


def test_apply_corrections_ignores_bad_steps_and_non_dict_steps():
    lesson = {"steps": ["not a dict", {"narration": "old"}]}
    result = fact_check.apply_corrections(lesson, {"checked": 3, "corrections": [None, {"step": 0, "fixed": "new"}, {"step": 1, "fixed": "new"}, {"step": 99, "fixed": "x"}]})
    assert result == 1 and lesson["steps"][1]["narration"] == "new"


def test_apply_corrections_writes_summary_fields_and_caps_problems():
    lesson = {"steps": [{"narration": "old"}]}
    review = {"checked": "4", "corrections": [{"step": 0, "fixed": "new", "problem": "p"}] * 20}
    fact_check.apply_corrections(lesson, review)
    assert lesson["fact_check"] == {"checked": 4, "corrected": 20, "problems": ["p"] * fact_check.MAX_CORRECTIONS}


def test_apply_corrections_does_not_require_problem_field():
    lesson = {"steps": [{"narration": "old"}]}
    fact_check.apply_corrections(lesson, {"corrections": [{"step": 0, "fixed": "new"}]})
    assert lesson["steps"][0]["narration"] == "new"


def test_generate_lesson_review_overlaps_quiz_and_caches_corrected_copy(monkeypatch):
    stored = {}
    events = []
    lesson_json = {"title": "Tides", "scenes": [{"scene_title": "Moon", "steps": [{"narration": "The Moon pulls oceans.", "blocks": [{"block": "heading", "text": "Moon"}]}]}]}
    async def no_cache(*a, **k): return None
    async def put(key, value, meta): stored["lesson"] = json.loads(json.dumps(value))
    async def research(*a, **k): events.append("research"); return {"text": "facts", "grounded": True}
    async def fallback(**kw): return json.dumps(lesson_json), {"input": 1, "output": 1, "total": 2, "cached": 0, "model": "fake"}
    async def review(**kw): events.append("review-start"); await asyncio.sleep(0); events.append("review-done"); return {"checked": 1, "corrections": [{"step": 0, "fixed": "The Moon pulls oceans strongly.", "problem": "p"}]}
    async def quiz(*a, **k): events.append("quiz-start"); await asyncio.sleep(0); events.append("quiz-done"); return [{"scene": 0}]
    monkeypatch.setattr(lesson_generator, "get_lesson", no_cache); monkeypatch.setattr(lesson_generator, "put_lesson", put)
    monkeypatch.setattr(lesson_generator, "generate_lesson_fallback", fallback); monkeypatch.setattr(lesson_generator, "generate_quizzes", quiz)
    monkeypatch.setattr(lesson_generator, "record_agent_run", lambda *a, **k: asyncio.sleep(0))
    monkeypatch.setattr(lesson_generator, "attach_live_glyphs", lambda *a, **k: asyncio.sleep(0))
    result = run(lesson_generator.generate_lesson(topic="tides", name="Ali", include_quiz=True, research_fn=research, review_fn=review, request_id="r"))
    assert result["fact_check"]["corrected"] == 1 and "strongly" in result["steps"][0]["narration"]
    assert "strongly" in stored["lesson"]["steps"][0]["narration"] and events.index("quiz-start") < events.index("review-start") < events.index("quiz-done")


def test_generate_lesson_skips_review_for_ungrounded_research(monkeypatch):
    monkeypatch.setattr(lesson_generator, "get_lesson", lambda *a, **k: asyncio.sleep(0, result=None))
    monkeypatch.setattr(lesson_generator, "generate_lesson_fallback", lambda **kw: asyncio.sleep(0, result=(json.dumps({"title": "T", "scenes": [{"scene_title": "S", "steps": [{"narration": "Fact.", "blocks": [{"block": "heading", "text": "S"}]}]}]}), {"model": "x"})))
    monkeypatch.setattr(lesson_generator, "generate_quizzes", lambda *a, **k: asyncio.sleep(0, result=[]))
    monkeypatch.setattr(lesson_generator, "record_agent_run", lambda *a, **k: asyncio.sleep(0)); monkeypatch.setattr(lesson_generator, "attach_live_glyphs", lambda *a, **k: asyncio.sleep(0)); monkeypatch.setattr(lesson_generator, "put_lesson", lambda *a, **k: asyncio.sleep(0))
    reviews = []
    async def review(**kw): reviews.append(kw); return {}
    async def research(*a, **k): return {"text": "stub", "grounded": False}
    result = run(lesson_generator.generate_lesson(topic="t", include_quiz=False, research_fn=research, review_fn=review))
    assert reviews == [] and "fact_check" not in result
