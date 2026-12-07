"""The lesson agent: turns a topic into a whiteboard lesson with a quiz.

Skill `teach`. It works with the other two agents over A2A:

  1. asks the research agent (`research`) for the facts,
  2. writes the lesson from them (Claude, then Gemini, then Groq) and validates it,
  3. while the quiz is being written, asks the research agent (`check`) to read
     the narration against its findings, and swaps in any corrected lines,
  4. caches the lesson, then hands it to the narration agent (`prerender`) so
     the first lines of the tutor's voice are recorded before the learner presses play.

Progress (stages, scene titles, board points, facts) streams back as A2A
`working` updates, which the website relays to the loading screen unchanged.

Serve it with:  python -m backend.a2a_agents lesson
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
    SkillError,
    SkillExecutor,
    build_card,
    make_agent_app,
    skill,
)
from backend.a2a_agents.runtime import (
    SkillInput,
    agent_lifespan,
    clean_text,
    guard_outside_caller,
    parse_input,
)

NAME = "lesson"


class LessonInput(SkillInput):
    topic: str = Field(..., min_length=2, max_length=200)
    name: str = Field(default="Learner", min_length=1, max_length=50)
    age_group: Literal["1-5", "6-10", "10-18", "18-25", "18-40", "40-60", "60+"] = "18-25"
    difficulty: Literal["beginner", "intermediate", "advanced"] = "beginner"
    language: Literal["english", "urdu"] = "english"
    length: Literal["micro", "short", "detailed", "max"] = "detailed"
    include_quiz: bool = True
    web_search: bool = False
    request_id: str = Field(default="", max_length=80)


async def teach(call: SkillCall) -> dict:
    from backend.a2a_agents.hops import prewarm_narration, remote_check, remote_research
    from backend.lesson_generator import generate_lesson
    from backend.models.glyphs import collect_glyph_misses
    from backend.observability import create_trace
    from backend.observability import flush as flush_traces

    ask = parse_input(LessonInput, call, text_field="topic")
    topic, name = ask.topic, ask.name
    web_search = ask.web_search
    if not call.trusted:
        topic, name = clean_text(topic), clean_text(name)
        guard_outside_caller(call)
        if os.getenv("MCP_ALLOW_WEB_SEARCH", "false").lower() != "true":
            web_search = False

    trace = create_trace("a2a-lesson", metadata={
        "topic": topic, "caller": call.caller, "task": call.task_id, "age_group": ask.age_group,
        "difficulty": ask.difficulty, "language": ask.language, "length": ask.length,
        "include_quiz": ask.include_quiz, "web_search": web_search,
    })
    try:
        with collect_glyph_misses() as misses:
            lesson = await generate_lesson(
                topic=topic,
                name=name,
                age_group=ask.age_group,
                difficulty=ask.difficulty,
                language=ask.language,
                length=ask.length,
                include_quiz=ask.include_quiz,
                web_search=web_search,
                trace=trace,
                progress=call.emit,
                research_fn=remote_research,
                review_fn=remote_check if config.A2A_FACT_CHECK else None,
                request_id=ask.request_id or None,
            )
    except ValueError as e:
        raise SkillError(str(e), status=422) from e
    finally:
        flush_traces()

    # Drawings the lesson wanted and the library lacks. The website owns the
    # glyph queue, so the names travel back with the lesson.
    lesson["glyph_misses"] = list(dict.fromkeys(misses))
    prewarm_narration(lesson.get("lesson_id", ""), request_id=lesson.get("request_id", ""))
    return lesson


CARD = build_card(
    name="Sir Jee Lesson Agent",
    description=(
        "Sir Jee, the whiteboard tutor: turns any topic into a visual, narrated chalkboard lesson "
        "pitched at the learner's age and level, with quiz checkpoints. Works with the Sir Jee "
        "research agent for facts and fact-checking, and the narration agent for the voice."
    ),
    url=config.A2A_LESSON_URL,
    skills=[
        skill(
            "teach",
            "Teach a topic",
            "Input: {topic, name?, age_group?, difficulty?, language?, length?, include_quiz?, web_search?}. "
            "Output: the lesson JSON (title, steps with narration and board drawings, quizzes, lesson_id). "
            "Streams `stage`, `facts`, `title`, `scene`, `point` and `visual` progress events.",
            ["lesson", "education", "whiteboard", "quiz", "tutor"],
            [
                '{"skill": "teach", "topic": "photosynthesis", "age_group": "10-18", "length": "short"}',
                "Teach me how a rainbow forms",
            ],
        )
    ],
)


async def warm_up() -> None:
    import backend.lesson_generator  # noqa: F401 - model clients and prompts, ~7 s
    from backend import glyph_store

    # Synthesised drawings live in Mongo and must be in memory before a lesson
    # can use one (the website does the same at startup).
    await glyph_store.load_ready()


def create_app(task_store: TaskStore | None = None) -> Starlette:
    return make_agent_app(
        agent=NAME,
        card=CARD,
        executor=SkillExecutor(NAME, {"teach": teach}),
        task_store=task_store,
        lifespan=agent_lifespan(NAME, warm_up),
    )
