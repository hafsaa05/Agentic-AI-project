"""The research agent's fact-check of a finished lesson (backend/fact_check.py)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from backend import fact_check

LESSON = {"steps": [
    {"narration": "Hi {{name}}, let's look at the Moon."},
    {"narration": "The Moon orbits the Earth once every 365 days."},
    {"narration": ""},
    {"narration": "Its gravity pulls on the oceans and makes tides."},
]}


@pytest.fixture
def chat(monkeypatch: pytest.MonkeyPatch):
    from backend import fallback_llm, usage_store

    sent: list[list[dict]] = []
    answer: dict[str, Any] = {"text": json.dumps({"corrections": []})}

    async def fake_chat(messages, **kw):
        sent.append(messages)
        if isinstance(answer.get("error"), Exception):
            raise answer["error"]
        return answer["text"], {"input": 900, "output": 60, "total": 960, "cached": 0, "model": "claude-x"}

    async def record(*a: Any, **k: Any) -> None:
        return None
    monkeypatch.setattr(fallback_llm, "_chat", fake_chat)
    monkeypatch.setattr(usage_store, "record_agent_run", record)
    return sent, answer


def check(**kw: Any) -> dict:
    return asyncio.run(fact_check.check_lesson(
        topic="the Moon", research="The Moon orbits Earth about every 27.3 days.",
        lines=fact_check.narration_lines(LESSON), **kw,
    ))


def test_lines_are_numbered_by_step_and_blanks_are_skipped() -> None:
    assert [line["step"] for line in fact_check.narration_lines(LESSON)] == [0, 1, 3]


def test_a_wrong_line_comes_back_corrected(chat) -> None:
    sent, answer = chat
    answer["text"] = json.dumps({"corrections": [
        {"step": 1, "problem": "The orbit takes about 27 days, not 365.",
         "fixed": "The Moon orbits the Earth about once every 27 days."},
    ]})
    result = check()
    assert result["checked"] == 3
    assert result["corrections"] == [{"step": 1, "problem": "The orbit takes about 27 days, not 365.",
                                      "fixed": "The Moon orbits the Earth about once every 27 days."}]
    prompt = sent[0][1]["content"]
    assert "27.3 days" in prompt and "1: The Moon orbits the Earth once every 365 days." in prompt


@pytest.mark.parametrize("bad", [
    {"step": 9, "fixed": "No such line."},                    # not a line of this lesson
    {"step": 1, "fixed": ""},                                 # empty fix
    {"step": 1, "fixed": "The Moon orbits the Earth once every 365 days."},  # unchanged
    {"step": 1, "fixed": "x" * 400},                          # a rewrite, not a fix
    {"step": "one", "fixed": "The Moon takes 27 days."},      # unreadable step
])
def test_corrections_that_are_not_small_fixes_are_refused(chat, bad: dict) -> None:
    _, answer = chat
    answer["text"] = json.dumps({"corrections": [bad]})
    assert check()["corrections"] == []


def test_a_broken_answer_or_a_dead_provider_leaves_the_lesson_alone(chat) -> None:
    _, answer = chat
    answer["text"] = "Sure! Here are my thoughts..."
    assert check()["corrections"] == []
    answer["error"] = RuntimeError("all providers down")
    assert check()["corrections"] == []


def test_nothing_to_check_makes_no_model_call(chat) -> None:
    sent, _ = chat
    result = asyncio.run(fact_check.check_lesson(topic="t", research="", lines=[{"step": 0, "text": "x"}]))
    assert result["checked"] == 0 and sent == []


def test_corrections_are_applied_and_summarised() -> None:
    lesson = json.loads(json.dumps(LESSON))
    applied = fact_check.apply_corrections(lesson, {"checked": 3, "corrections": [
        {"step": 1, "problem": "Wrong period.", "fixed": "The Moon orbits the Earth about once every 27 days."},
        {"step": 50, "problem": "x", "fixed": "y"},
    ]})
    assert applied == 1
    assert lesson["steps"][1]["narration"] == "The Moon orbits the Earth about once every 27 days."
    assert lesson["steps"][0]["narration"] == LESSON["steps"][0]["narration"]
    assert lesson["fact_check"]["checked"] == 3 and lesson["fact_check"]["corrected"] == 1
