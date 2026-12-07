"""generate_lesson itself with the agent hooks: research_fn and review_fn.

Only the model's answer and the cache are faked; the real pipeline parses,
validates, runs the review alongside the (skipped) quiz, applies corrections
and caches the corrected lesson.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from backend import lesson_generator

LESSON_JSON = {
    "title": "How Tides Work",
    "scenes": [
        {"scene_title": "The Moon's Pull", "steps": [
            {"narration": "The Moon's gravity pulls on Earth's oceans.",
             "blocks": [{"block": "heading", "text": "The Moon's Pull"}]},
            {"narration": "That pull raises a bulge of water once every 365 days.",
             "blocks": [{"block": "bullet", "text": "Gravity makes a bulge", "emphasis": "none", "indent": 0}]},
        ]},
        {"scene_title": "Two High Tides", "steps": [
            {"narration": "Most coasts see two high tides a day.",
             "blocks": [{"block": "heading", "text": "Two High Tides"}]},
        ]},
    ],
}


@pytest.fixture
def pipeline(monkeypatch: pytest.MonkeyPatch):
    stored: dict[str, Any] = {}

    async def none(*a: Any, **k: Any) -> None:
        return None

    async def put_lesson(key: str, lesson: dict, meta: dict) -> None:
        stored["lesson"] = json.loads(json.dumps(lesson))
        stored["key"] = key

    async def write(**kw: Any):
        return json.dumps(LESSON_JSON), {"input": 1, "output": 1, "total": 2, "cached": 0, "model": "fake"}

    async def no_glyphs(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(lesson_generator, "get_lesson", none)
    monkeypatch.setattr(lesson_generator, "put_lesson", put_lesson)
    monkeypatch.setattr(lesson_generator, "record_agent_run", none)
    monkeypatch.setattr(lesson_generator, "generate_lesson_fallback", write)
    monkeypatch.setattr(lesson_generator, "attach_live_glyphs", no_glyphs)
    return stored


def research_fn(grounded: bool, seen: list):
    async def fn(topic: str, **kw: Any) -> dict:
        seen.append(kw)
        return {"text": "Tides: the Moon's gravity raises two bulges; a lunar day is about 24 h 50 min.",
                "grounded": grounded, "cached": False, "model": "fake", "ms": 1, "facts": []}
    return fn


def run_generate(**kw: Any) -> dict:
    return asyncio.run(lesson_generator.generate_lesson(
        topic="how tides work", name="Sara", length="short", include_quiz=False, web_search=True, **kw,
    ))


def test_the_review_corrects_the_lesson_before_it_is_cached(pipeline) -> None:
    seen: list = []
    reviews: list[dict] = []

    async def review_fn(**kw: Any) -> dict:
        reviews.append(kw)
        wrong = next(line for line in kw["lines"] if "365" in line["text"])
        return {"checked": len(kw["lines"]), "corrections": [
            {"step": wrong["step"], "problem": "Tides follow the Moon daily, not yearly.",
             "fixed": "That pull raises a bulge of water that moves round as Earth turns each day."}]}

    lesson = run_generate(research_fn=research_fn(True, seen), review_fn=review_fn, request_id="req-42")

    assert seen and seen[0]["request_id"] == "req-42" and seen[0]["web_search"] is True
    assert reviews and "24 h 50 min" in reviews[0]["research"]
    narrations = [s["narration"] for s in lesson["steps"]]
    assert not any("365" in n for n in narrations)
    assert "moves round as Earth turns each day" in " ".join(narrations)
    assert lesson["fact_check"]["corrected"] == 1
    assert lesson["request_id"] == "req-42"
    # the CACHED copy is the corrected one too
    assert not any("365" in s["narration"] for s in pipeline["lesson"]["steps"])


def test_ungrounded_research_is_not_reviewed(pipeline) -> None:
    reviews: list = []

    async def review_fn(**kw: Any) -> dict:
        reviews.append(kw)
        return {"corrections": []}

    lesson = run_generate(research_fn=research_fn(False, []), review_fn=review_fn)
    assert reviews == []
    assert "fact_check" not in lesson


def test_a_failing_review_leaves_the_lesson_as_written(pipeline) -> None:
    async def review_fn(**kw: Any) -> dict:
        raise RuntimeError("checker crashed")

    lesson = run_generate(research_fn=research_fn(True, []), review_fn=review_fn)
    assert any("365" in s["narration"] for s in lesson["steps"])


def test_a_slow_review_does_not_hold_the_lesson(pipeline, monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from backend import config

    monkeypatch.setattr(config, "FACT_CHECK_WAIT_SECONDS", 0.2)

    async def slow_review(**kw: Any) -> dict:
        await asyncio.sleep(30)
        return {"checked": 1, "corrections": [{"step": 1, "fixed": "never applied"}]}
    t0 = time.monotonic()
    lesson = run_generate(research_fn=research_fn(True, []), review_fn=slow_review)
    assert time.monotonic() - t0 < 5
    assert "365 days" in lesson["steps"][1]["narration"]  # shipped as written
    assert "fact_check" not in lesson


@pytest.mark.parametrize("grounded", [True, False])
def test_a_search_lesson_is_cached_under_the_key_its_research_earned(pipeline, grounded: bool) -> None:
    # Seen live: every search provider was out of quota, and the ungrounded
    # lesson was cached as a web-search lesson, so later search requests would
    # have been served it from cache and never researched again.
    lesson = run_generate(research_fn=research_fn(grounded, []))
    asked = {k: lesson_generator.lesson_key(
        topic="how tides work", age_group="18-25", difficulty="beginner", language="english", length="short",
        include_quiz=False, dsl_version=lesson_generator.LESSON_DSL_VERSION,
        prompt_fingerprint=lesson_generator.LESSON_FINGERPRINT,
        name_bucket_value=lesson_generator.name_bucket("Sara", "how tides work"), web_search=k,
    ) for k in (True, False)}
    assert pipeline["key"] == asked[grounded] == lesson["lesson_id"]
    assert lesson["research"] == {"web_search": True, "grounded": grounded, "cached": False,
                                  "model": "fake" if grounded else None}
