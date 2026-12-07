"""The narration agent confirms a stored line without downloading it or counting a play."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from backend import narration_api

LESSON = {"lesson": {"steps": [{"narration": "Cells copy their DNA in the S phase."}]}, "topic": "cells"}


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"stored": True, "reads": 0, "lookups": 0, "synth": 0}

    async def has_audio(key: str) -> bool:
        state["lookups"] += 1
        return state["stored"]

    async def get_audio(key: str) -> bytes | None:
        state["reads"] += 1  # a full download, and a "hit" in the stats
        return b"RIFF-audio" if state["stored"] else None

    async def synthesize(text: str, **kw: Any):
        state["synth"] += 1
        return b"RIFF-new", {"input": 1, "output": 1, "total": 2}

    async def nothing(*a: Any, **k: Any) -> None:
        return None
    monkeypatch.setattr(narration_api, "has_audio", has_audio)
    monkeypatch.setattr(narration_api, "get_audio", get_audio)
    monkeypatch.setattr(narration_api, "synthesize", synthesize)
    monkeypatch.setattr(narration_api, "put_audio", nothing)
    monkeypatch.setattr(narration_api, "record_agent_run", nothing)
    return state


def test_a_stored_line_is_confirmed_without_reading_it(store) -> None:
    audio, stored = asyncio.run(narration_api.render_step("a" * 64, 0, None, LESSON, want_audio=False))
    assert stored and audio == b"" and store["reads"] == 0 and store["synth"] == 0


def test_a_missing_line_is_still_recorded(store) -> None:
    store["stored"] = False
    audio, stored = asyncio.run(narration_api.render_step("a" * 64, 0, None, LESSON, want_audio=False))
    assert not stored and audio == b"RIFF-new" and store["synth"] == 1


def test_playback_still_reads_the_audio(store) -> None:
    audio, stored = asyncio.run(narration_api.render_step("a" * 64, 0, None, LESSON))
    assert stored and audio == b"RIFF-audio" and store["lookups"] == 0


def test_the_agent_records_with_want_audio_off(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.a2a_agents import narration_agent

    seen: list[dict] = []

    async def render(*a: Any, **k: Any):
        seen.append(k)
        return b"", True
    monkeypatch.setattr(narration_api, "render_step", render)
    assert asyncio.run(narration_agent.record("a" * 64, 0, None, LESSON)) is True
    assert seen == [{"want_audio": False}]
