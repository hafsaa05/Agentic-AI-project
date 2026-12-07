"""Deep research when Gemini's grounded search is out of quota.

Seen live with LLM_PRIMARY=groq: every Gemini key returned 429, research fell
through to Groq (which cannot search the web), and the "max effort, web search"
lesson was written from model memory with no sign of it in the MCP reply.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from backend import lesson_generator as lg


@pytest.fixture
def providers(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"calls": [], "claude": "Grounded findings about the heart.", "stored": []}

    async def no_cache(*_a: Any, **_k: Any) -> None:
        return None

    async def put_research(key: str, topic: str, text: str) -> None:
        state["stored"].append(text)

    async def gemini(*_a: Any, **_k: Any):
        state["calls"].append("gemini")
        raise RuntimeError("429 RESOURCE_EXHAUSTED on every key")

    async def fallback(**kw: Any):
        rung = kw.get("rungs")
        state["calls"].append(rung)
        if rung == "claude":
            if isinstance(state["claude"], Exception):
                raise state["claude"]
            return state["claude"], {"input": 1, "output": 1, "total": 2, "model": "claude"}
        return "Groq findings from memory.", {"input": 1, "output": 1, "total": 2, "model": "groq"}

    async def record(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(lg, "_GROQ_FIRST", True)
    monkeypatch.setattr(lg, "get_research", no_cache)
    monkeypatch.setattr(lg, "put_research", put_research)
    monkeypatch.setattr(lg, "_drive_gemini", gemini)
    monkeypatch.setattr(lg, "generate_research_fallback", fallback)
    monkeypatch.setattr(lg, "record_agent_run", record)
    return state


def research(**kw: Any) -> dict:
    return asyncio.run(lg.run_research("how the heart pumps blood", length="max", **kw))


def test_claudes_web_search_answers_before_groq_when_gemini_is_spent(providers) -> None:
    result = research(web_search=True)
    assert providers["calls"] == ["gemini", "claude"]
    assert result["grounded"] is True and providers["stored"] == ["Grounded findings about the heart."]


def test_with_claude_down_too_research_is_ungrounded_and_says_so(providers) -> None:
    providers["claude"] = RuntimeError("no credit")
    result = research(web_search=True)
    assert providers["calls"] == ["gemini", "claude", "openai"]
    # Ungrounded research is never cached, so the next request searches again.
    assert result["grounded"] is False and providers["stored"] == []


def test_without_web_search_no_provider_is_asked(providers) -> None:
    result = research(web_search=False)
    assert providers["calls"] == [] and result["grounded"] is False
