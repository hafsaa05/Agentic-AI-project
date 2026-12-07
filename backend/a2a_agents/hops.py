"""Calling one Sir Jee agent from another (or from the website).

Each hop tries the agent over A2A first. If the agent cannot be reached at all
it is marked down for A2A_DOWN_SECONDS and the same work runs in-process, so a
stopped agent costs one failed connect, not a broken lesson. An agent that ran
and refused (bad input, rate limit) is not retried in-process: its answer stands.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from backend import config
from backend.a2a_agents.protocol import (
    AgentTaskFailed,
    AgentUnreachable,
    call_agent,
    mark_down,
    marked_down,
)

logger = logging.getLogger(__name__)

# Fire-and-forget narration hand-offs, held so they are not garbage-collected.
_background: set[asyncio.Task] = set()


def _enabled() -> bool:
    return config.A2A_ENABLED


async def remote_research(topic: str, *, progress=None, trace=None, claude_model=None, **kwargs: Any) -> dict:
    """`research_fn` for generate_lesson: the research agent, else in-process."""
    from backend.lesson_generator import ResearchResult, run_research

    url = config.A2A_RESEARCH_URL
    if _enabled() and not marked_down(url):
        try:
            result = await call_agent(url, "research", {"topic": topic, **kwargs}, on_progress=progress)
            result.setdefault("via", "a2a")
            return ResearchResult(result)
        except AgentUnreachable as e:
            mark_down(url)
            logger.warning("[A2A] research agent unreachable (%s): researching in-process", e)
        except AgentTaskFailed as e:
            if e.status < 500:
                raise ValueError(str(e)) from e
            logger.warning("[A2A] research agent failed (%s): researching in-process", e)
    result = await run_research(topic, progress=progress, trace=trace, claude_model=claude_model, **kwargs)
    result["via"] = "in-process"
    return result


async def remote_check(**kwargs: Any) -> dict:
    """`review_fn` for generate_lesson: the research agent checks the lesson's facts."""
    from backend.fact_check import check_lesson

    url = config.A2A_RESEARCH_URL
    if _enabled() and not marked_down(url):
        try:
            result = await call_agent(url, "check", kwargs, timeout=180.0)
            result.setdefault("via", "a2a")
            return result
        except AgentUnreachable as e:
            mark_down(url)
            logger.warning("[A2A] research agent unreachable (%s): checking in-process", e)
        except AgentTaskFailed as e:
            logger.warning("[A2A] fact-check by the research agent failed (%s): checking in-process", e)
    result = await check_lesson(**kwargs)
    result["via"] = "in-process"
    return result


async def ask_lesson_agent(payload: dict[str, Any], *, progress=None) -> dict | None:
    """A whole lesson from the lesson agent, or None when it is not reachable.

    None tells the caller to generate in-process. A refusal from the agent
    (unsuitable topic, bad input) is raised as ValueError, like generate_lesson.
    """
    url = config.A2A_LESSON_URL
    if not _enabled() or marked_down(url):
        return None
    try:
        lesson = await call_agent(url, "teach", payload, on_progress=progress, timeout=900.0)
    except AgentUnreachable as e:
        mark_down(url)
        logger.warning("[A2A] lesson agent unreachable (%s): generating in-process", e)
        return None
    except AgentTaskFailed as e:
        if e.status < 500:
            raise ValueError(str(e)) from e
        raise RuntimeError(str(e)) from e
    problem = lesson_problem(lesson)
    if problem:
        # A finished task with an unusable lesson (a different or broken agent
        # behind the URL): the learner gets an in-process lesson instead.
        raise RuntimeError(f"the lesson agent returned an unusable lesson: {problem}")
    return lesson


async def make_lesson(
    *, topic: str, name: str, age_group: str, difficulty: str, language: str, length: str,
    include_quiz: bool, web_search: bool, progress=None, trace=None,
) -> tuple[dict, list[str], str]:
    """One lesson by the agent pipeline, whoever asks (the website or MCP).

    The lesson agent makes it when it is running: it asks the research agent for
    the facts and the fact-check, and hands the lesson to the narration agent.
    Otherwise the same pipeline runs in this process, still using the research
    agent if that one is up. Returns the lesson, the drawings it wanted and the
    library lacks, and who made it ("lesson-agent" or "in-process"). A refusal
    (unsuitable topic) is raised as ValueError.
    """
    from backend.lesson_generator import generate_lesson
    from backend.models.glyphs import collect_glyph_misses

    lesson = None
    try:
        lesson = await ask_lesson_agent(
            {"topic": topic, "name": name, "age_group": age_group, "difficulty": difficulty,
             "language": language, "length": length, "include_quiz": include_quiz,
             "web_search": web_search},
            progress=progress,
        )
    except RuntimeError as e:
        # The agent ran and crashed. The learner still gets a lesson.
        logger.warning("[A2A] lesson agent failed (%s): generating in-process", e)
    if lesson is not None:
        misses = lesson.pop("glyph_misses", None) or []
        logger.info("[A2A] lesson made by the lesson agent, %d steps", len(lesson.get("steps", [])))
        return lesson, [m for m in misses if isinstance(m, str)], "lesson-agent"
    with collect_glyph_misses() as misses:
        lesson = await generate_lesson(
            topic=topic, name=name, age_group=age_group, difficulty=difficulty, language=language,
            length=length, include_quiz=include_quiz, web_search=web_search, trace=trace,
            progress=progress, research_fn=remote_research,
            review_fn=remote_check if config.A2A_FACT_CHECK else None,
        )
    prewarm_narration(lesson.get("lesson_id", ""), request_id=lesson.get("request_id", ""))
    logger.info("[A2A] lesson generated in-process, %d steps", len(lesson.get("steps", [])))
    return lesson, list(dict.fromkeys(misses)), "in-process"


LESSON_ID_CHARS = frozenset("0123456789abcdef")


def lesson_problem(lesson: Any) -> str | None:
    """What makes a lesson from another process unfit for the board, or None.

    The in-process generator validates every lesson it makes; a lesson that
    crossed the wire is checked again here before a learner sees it.
    """
    if not isinstance(lesson, dict):
        return "not a JSON object"
    if not isinstance(lesson.get("title"), str) or not lesson["title"].strip():
        return "no title"
    lid = lesson.get("lesson_id")
    if not isinstance(lid, str) or len(lid) != 64 or not set(lid) <= LESSON_ID_CHARS:
        return "no valid lesson_id"
    steps = lesson.get("steps")
    if not isinstance(steps, list) or not steps:
        return "no steps"
    for i, step in enumerate(steps):
        if not isinstance(step, dict) or not isinstance(step.get("narration", ""), str):
            return f"step {i} is malformed"
    if not isinstance(lesson.get("quizzes", []), list):
        return "quizzes is not a list"
    if not isinstance(lesson.get("glyph_misses", []), list):
        return "glyph_misses is not a list"
    return None


async def narration_speak(lesson_id: str, step: int, request_id: str | None = None) -> bool:
    """Ask the narration agent to record one line. True once it is stored.

    False when the agent is not running or could not record it: the caller then
    records the line itself, exactly as before the agents existed.
    """
    url = config.A2A_NARRATION_URL
    if not _enabled() or marked_down(url):
        return False
    try:
        result = await call_agent(
            url, "speak", {"lesson_id": lesson_id, "step": step, "request_id": request_id or ""}, timeout=120.0,
        )
        return bool(result.get("stored"))
    except AgentUnreachable as e:
        mark_down(url)
        logger.info("[A2A] narration agent unreachable (%s): recording in-process", e)
    except AgentTaskFailed as e:
        logger.info("[A2A] narration agent could not record step %d (%s)", step, e)
    return False


def prewarm_narration(lesson_id: str, *, steps: int | None = None, request_id: str = "") -> None:
    """Hand a finished lesson to the narration agent; never waits, never raises.

    The agent records the first lines of the tutor's voice in the background, so
    they play the moment the learner opens the board instead of after a pause.
    """
    count = config.A2A_NARRATION_PREWARM_STEPS if steps is None else steps
    url = config.A2A_NARRATION_URL
    if not lesson_id or count <= 0 or not config.NARRATION_TTS_ENABLED:
        return
    if not _enabled() or marked_down(url):
        return

    async def run() -> None:
        try:
            result = await call_agent(
                url, "prerender", {"lesson_id": lesson_id, "steps": count, "request_id": request_id},
                timeout=300.0,
            )
            logger.info(
                "[A2A] narration agent pre-rendered %s new, %s already stored, %s failed for lesson %s",
                result.get("rendered"), result.get("stored"), result.get("failed"), lesson_id[:12],
            )
        except AgentUnreachable as e:
            mark_down(url)
            logger.info("[A2A] narration agent unreachable (%s): audio will be made on first play", e)
        except Exception as e:  # noqa: BLE001 - pre-rendering is an optimisation
            logger.warning("[A2A] narration pre-render failed: %s", e)

    task = asyncio.create_task(run())
    _background.add(task)
    task.add_done_callback(_background.discard)
