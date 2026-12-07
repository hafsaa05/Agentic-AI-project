"""A Gemini call that goes silent must give up, not hold the lesson forever.

Seen live: a streaming lesson call sent its request and then nothing arrived for
minutes; the lesson agent's task never finished and the caller timed out.
"""

from __future__ import annotations

import asyncio
import itertools
from types import SimpleNamespace

import pytest

import backend.lesson_generator as lg
from backend import config

PRIMARY, DOWNGRADE = "gemini-3.5-flash", "gemini-2.5-flash"


def _event(text: str):
    return SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(text=text, thought=False)]),
                           partial=False, usage_metadata=None)


def _runner(model: str, key: str, behaviour: str, calls: list):
    async def run_async(**_kw):
        calls.append((model, key))
        if behaviour == "stall":
            yield _event("")
            await asyncio.sleep(3600)
        yield _event("lesson text")

    return SimpleNamespace(agent=SimpleNamespace(model=SimpleNamespace(model=model, api_key=key)),
                           run_async=run_async)


@pytest.fixture(autouse=True)
def _quick(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_STALL_SECONDS", 0.2)
    monkeypatch.setattr(lg, "_key_cursor", itertools.count())
    monkeypatch.setattr(lg, "_key_cooldowns", {})

    class Sessions:
        async def create_session(self, **_kw):
            return None

    monkeypatch.setattr(lg, "_session_service", Sessions())


def drive(runners):
    return asyncio.run(asyncio.wait_for(
        lg._drive_gemini(runners, user_id="u", content=None), timeout=10))


def test_a_stalled_model_is_abandoned_and_the_downgrade_answers() -> None:
    calls: list = []
    runners = [_runner(PRIMARY, "a", "stall", calls), _runner(PRIMARY, "b", "stall", calls),
               _runner(DOWNGRADE, "a", "ok", calls)]
    text, _usage, _count = drive(runners)
    assert text == "lesson text"
    # The stall is model-wide: the primary's second key is skipped, not waited on too.
    assert calls == [(PRIMARY, "a"), (DOWNGRADE, "a")]


def test_when_every_model_stalls_the_call_fails_instead_of_hanging() -> None:
    calls: list = []
    with pytest.raises(lg.GeminiStalled):
        drive([_runner(PRIMARY, "a", "stall", calls), _runner(DOWNGRADE, "a", "stall", calls)])
    assert len(calls) == 2


def test_a_steady_answer_is_untouched() -> None:
    calls: list = []
    assert drive([_runner(PRIMARY, "a", "ok", calls)])[0] == "lesson text"
