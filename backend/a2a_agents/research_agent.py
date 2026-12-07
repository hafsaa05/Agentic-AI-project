"""The research agent: finds the facts a lesson will teach.

Skill `research`: a topic in, grounded research out. It runs the same provider
ladder the website always used (Claude with web search, Gemini with Google
Search, Groq, then an ungrounded stub), shares the research cache, and records
its own token usage under the caller's request id.

Skill `check`: reads a finished lesson's narration against that research and
returns a corrected line for each clear factual error (see backend/fact_check.py).

Serve it with:  python -m backend.a2a_agents research
"""

from __future__ import annotations

import os
from typing import Literal

from a2a.server.tasks import TaskStore
from pydantic import Field
from starlette.applications import Starlette

from backend import config
from backend.a2a_agents.protocol import (
    SkillCall,
    SkillExecutor,
    build_card,
    make_agent_app,
    skill,
)
from backend.a2a_agents.runtime import (
    SkillInput,
    StepIndex,
    agent_lifespan,
    clean_text,
    guard_outside_caller,
    parse_input,
)

NAME = "research"


class ResearchInput(SkillInput):
    topic: str = Field(..., min_length=2, max_length=200)
    web_search: bool = True
    length: Literal["micro", "short", "detailed", "max"] = "detailed"
    age_group: Literal["1-5", "6-10", "10-18", "18-25", "18-40", "40-60", "60+"] = "18-25"
    difficulty: Literal["beginner", "intermediate", "advanced"] = "beginner"
    language: Literal["english", "urdu"] = "english"
    request_id: str = Field(default="", max_length=80)


async def research(call: SkillCall) -> dict:
    from backend.lesson_generator import run_research
    from backend.observability import create_trace
    from backend.observability import flush as flush_traces

    ask = parse_input(ResearchInput, call, text_field="topic")
    topic = ask.topic if call.trusted else clean_text(ask.topic)
    guard_outside_caller(call)
    web_search = ask.web_search
    if not call.trusted and os.getenv("MCP_ALLOW_WEB_SEARCH", "false").lower() != "true":
        # A grounded search is the most expensive call Sir Jee makes; outside
        # agents get it only where the operator turned it on for MCP clients too.
        web_search = False

    trace = create_trace("a2a-research", metadata={"topic": topic, "caller": call.caller, "task": call.task_id})
    try:
        result = await run_research(
            topic,
            age_group=ask.age_group,
            difficulty=ask.difficulty,
            language=ask.language,
            length=ask.length,
            web_search=web_search,
            request_id=ask.request_id or call.task_id,
            trace=trace,
            progress=call.emit,
        )
    finally:
        flush_traces()
    return dict(result)


class Line(SkillInput):
    step: StepIndex = Field(..., ge=0, le=500)
    text: str = Field(..., max_length=2000)


class CheckInput(SkillInput):
    topic: str = Field(..., min_length=2, max_length=200)
    research: str = Field(..., min_length=1, max_length=40000)
    lines: list[Line] = Field(..., min_length=1, max_length=300)
    language: Literal["english", "urdu"] = "english"
    request_id: str = Field(default="", max_length=80)


async def check(call: SkillCall) -> dict:
    """Read a lesson's narration against research and correct what it gets wrong."""
    from backend.fact_check import check_lesson

    ask = parse_input(CheckInput, call)
    guard_outside_caller(call)
    call.emit({"type": "check", "status": "start", "lines": len(ask.lines)})
    result = await check_lesson(
        topic=ask.topic, research=ask.research, lines=[line.model_dump() for line in ask.lines],
        language=ask.language, request_id=ask.request_id or call.task_id,
    )
    call.emit({"type": "check", "status": "done", "corrected": len(result["corrections"])})
    return result


CARD = build_card(
    name="Sir Jee Research Agent",
    description=(
        "Researches a topic for a lesson: searches the web, then returns the key facts, "
        "definitions, examples and common misconceptions a teacher needs, plus short "
        "'did you know' facts. Audience-neutral, so one research run serves every age and level."
    ),
    url=config.A2A_RESEARCH_URL,
    skills=[
        skill(
            "research",
            "Research a topic",
            "Input: {topic, web_search?, length?}. Output: {text, grounded, cached, model, ms, facts}. "
            "Streams `stage` and `facts` progress events while it works.",
            ["research", "education", "web-search"],
            ['{"skill": "research", "topic": "photosynthesis", "web_search": true}', "How do vaccines work?"],
        ),
        skill(
            "check",
            "Fact-check lesson lines",
            "Input: {topic, research, lines: [{step, text}]}. Output: {corrections: [{step, problem, fixed}], "
            "checked}. Flags only lines that are wrong or contradict the research, and returns a corrected "
            "line of about the same length for each.",
            ["fact-check", "review", "education"],
            ['{"skill": "check", "topic": "tides", "research": "...", "lines": [{"step": 0, "text": "..."}]}'],
        ),
    ],
)


async def warm_up() -> None:
    # The model clients and prompts load on import (~7 s); do it before the
    # first task rather than inside it.
    import backend.lesson_generator  # noqa: F401


def create_app(task_store: TaskStore | None = None) -> Starlette:
    return make_agent_app(
        agent=NAME,
        card=CARD,
        executor=SkillExecutor(NAME, {"research": research, "check": check}),
        task_store=task_store,
        lifespan=agent_lifespan(NAME, warm_up),
    )
