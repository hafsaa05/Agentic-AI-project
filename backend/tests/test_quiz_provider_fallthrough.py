"""Quiz generation with Groq first: an incomplete Groq quiz must not cost the lesson its quiz.

Seen live: Groq answered one question for a three-question checkpoint, the
checkpoint was dropped, the lesson had no quiz and so was never cached, and the
next learner asking for the same lesson paid for a whole new one.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from backend import lesson_generator as lg

LESSON = {"title": "Why the Sky Is Blue", "scene_count": 1,
          "steps": [{"scene": 0, "scene_title": "Blue Sky", "narration": "Air scatters blue light the most."}]}


def _question(n: int) -> dict:
    return {"question": f"Question {n}?", "correct": "A", "explanation": "Because.",
            "options": [{"label": label, "text": f"Option {label}"} for label in "ABCD"]}


def quiz(questions: int) -> str:
    return json.dumps({"quizzes": [{"scene": 0, "scene_title": "Blue Sky",
                                    "questions": [_question(i) for i in range(questions)]}]})


@pytest.fixture
def providers(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"groq": [], "gemini": None, "calls": []}

    async def groq(**kw: Any):
        state["calls"].append(("groq", kw.get("max_rate_wait")))
        return state["groq"].pop(0), {"input": 1, "output": 1, "total": 2, "model": "groq"}

    async def gemini(*a: Any, **kw: Any):
        state["calls"].append(("gemini", None))
        if isinstance(state["gemini"], Exception):
            raise state["gemini"]
        return state["gemini"], None, 1

    async def record(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(lg, "_GROQ_FIRST", True)
    monkeypatch.setattr(lg, "generate_quizzes_fallback", groq)
    monkeypatch.setattr(lg, "_drive_gemini", gemini)
    monkeypatch.setattr(lg, "record_agent_run", record)
    return state


def make() -> list:
    return asyncio.run(lg.generate_quizzes(dict(LESSON), "beginner", topic="sky"))


def test_a_complete_groq_quiz_is_used_without_asking_gemini(providers) -> None:
    providers["groq"] = [quiz(3)]
    assert len(make()[0]["questions"]) == 3
    assert [c[0] for c in providers["calls"]] == ["groq"]


def test_a_short_groq_quiz_falls_through_to_gemini(providers) -> None:
    providers["groq"] = [quiz(1)]
    providers["gemini"] = quiz(3)
    quizzes = make()
    assert len(quizzes) == 1 and len(quizzes[0]["questions"]) == 3
    assert [c[0] for c in providers["calls"]] == ["groq", "gemini"]


def test_a_short_groq_quiz_is_kept_when_gemini_is_down_rather_than_waiting_on_groq_again(providers) -> None:
    providers["groq"] = [quiz(1)]
    providers["gemini"] = RuntimeError("all Gemini keys exhausted")
    assert make() == []  # the one checkpoint is still unusable, but no second paid Groq call was made
    assert [c[0] for c in providers["calls"]] == ["groq", "gemini"]


def test_a_failed_groq_and_gemini_still_retry_groq_without_a_wait_cap(providers) -> None:
    providers["groq"] = ["not json", quiz(3)]
    providers["gemini"] = RuntimeError("down")
    assert len(make()[0]["questions"]) == 3
    assert providers["calls"] == [("groq", lg._GROQ_MAX_RATE_WAIT), ("gemini", None), ("groq", None)]


@pytest.mark.parametrize("text,complete", [
    (quiz(3), True), (quiz(2), False), ("[]", False), ("not json", False),
    (json.dumps({"quizzes": []}), False),
])
def test_quiz_complete(text: str, complete: bool) -> None:
    assert lg._quiz_complete(text, 1, "beginner", [0]) is complete
