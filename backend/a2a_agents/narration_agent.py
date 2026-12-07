"""The narration agent: records the tutor's voice for a lesson.

Skills:
  `prerender`  record the opening lines of a lesson (the lesson agent asks for
               this the moment a lesson is made, so the first lines play with no wait)
  `speak`      record one line now (the website asks when a learner reaches a
               line that is not recorded yet)

It is the one place lines get recorded, so it records each line once: when the
website asks for a line the pre-render is already recording, both wait for the
same recording instead of paying for it twice. Audio goes to the shared
narration store; the website serves it from there.

The live, two-way voice session (backend/voice_agent.py) stays a direct
connection between the browser and the website: A2A carries tasks and messages,
not a real-time audio stream.

Serve it with:  python -m backend.a2a_agents narration
"""

from __future__ import annotations

import asyncio
import logging

from a2a.server.tasks import TaskStore
from fastapi import HTTPException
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
    StepIndex,
    agent_lifespan,
    guard_outside_caller,
    parse_input,
)

logger = logging.getLogger(__name__)

NAME = "narration"
LESSON_ID = r"^[0-9a-f]{64}$"

# (lesson_id, step) -> the recording in progress, shared by everyone who wants it.
_inflight: dict[tuple[str, int], asyncio.Task] = {}
# (lesson_id, start, steps) -> the pre-render in progress. A repeat request for
# the same lesson (a cache hit asks again) joins it instead of starting a second
# pass that waits on the same recordings and reports them all as its own.
_prerenders: dict[tuple[str, int, int], asyncio.Task] = {}


async def record(lesson_id: str, step: int, request_id: str | None, doc: dict | None = None) -> bool:
    """Make sure one line is recorded. Returns whether it was stored already.

    Raises HTTPException when the line cannot be recorded (see render_step).
    """
    from backend.narration_api import render_step

    key = (lesson_id, step)
    running = _inflight.get(key)
    if running is None:
        running = asyncio.create_task(render_step(lesson_id, step, request_id, doc, want_audio=False))
        _inflight[key] = running
        running.add_done_callback(lambda _t: _inflight.pop(key, None))
    # shield: a caller that gives up must not cancel a recording others wait on.
    _audio, stored = await asyncio.shield(running)
    return stored


def _require_tts() -> None:
    if not config.NARRATION_TTS_ENABLED:
        raise SkillError("Narration audio is turned off on this server (NARRATION_TTS_ENABLED=false).", status=404)


class SpeakInput(SkillInput):
    lesson_id: str = Field(..., pattern=LESSON_ID)
    step: StepIndex = Field(..., ge=0, le=1000)
    request_id: str = Field(default="", max_length=80)


async def speak(call: SkillCall) -> dict:
    _require_tts()
    ask = parse_input(SpeakInput, call)
    guard_outside_caller(call)
    try:
        was_stored = await record(ask.lesson_id, ask.step, ask.request_id or None)
    except HTTPException as e:
        raise SkillError(str(e.detail), status=e.status_code) from e
    return {"lesson_id": ask.lesson_id, "step": ask.step, "stored": True, "already_stored": was_stored}


class PrerenderInput(SkillInput):
    lesson_id: str = Field(..., pattern=LESSON_ID)
    steps: int = Field(default=4, ge=1, le=60)
    start: int = Field(default=0, ge=0, le=1000)
    request_id: str = Field(default="", max_length=80)


async def prerender(call: SkillCall) -> dict:
    from backend.lesson_cache import peek_lesson

    _require_tts()
    ask = parse_input(PrerenderInput, call)
    guard_outside_caller(call)
    doc = await peek_lesson(ask.lesson_id)
    if not doc:
        raise SkillError("Lesson not found (only cached lessons can be narrated).", status=404)
    if doc.get("author") == "mcp-client":
        # Lessons an outside model wrote are read by the browser's free voice.
        return {"lesson_id": ask.lesson_id, "rendered": 0, "stored": 0, "failed": 0, "skipped": "mcp-client lesson"}
    key = (ask.lesson_id, ask.start, ask.steps)
    running = _prerenders.get(key)
    if running is not None:
        result = dict(await asyncio.shield(running))
        result["joined"] = True
        return result
    running = asyncio.create_task(_prerender(call, ask, doc))
    _prerenders[key] = running
    running.add_done_callback(lambda _t: _prerenders.pop(key, None))
    return await asyncio.shield(running)


async def _prerender(call: SkillCall, ask: PrerenderInput, doc: dict) -> dict:
    total = len((doc.get("lesson") or {}).get("steps") or [])
    end = min(total, ask.start + ask.steps)
    rendered = stored = failed = 0
    # In order, one at a time: the opening line matters most, and TTS quotas
    # are per minute, so a burst would only get later lines rate-limited.
    for step in range(ask.start, end):
        try:
            if await record(ask.lesson_id, step, ask.request_id or None, doc):
                stored += 1
            else:
                rendered += 1
            call.emit({"type": "narration", "step": step, "status": "ready"})
        except HTTPException as e:
            failed += 1
            call.emit({"type": "narration", "step": step, "status": "failed", "detail": str(e.detail)})
            if e.status_code == 503:
                break  # TTS is down or rate-limited; the website records on demand later
    return {"lesson_id": ask.lesson_id, "steps": total, "rendered": rendered, "stored": stored, "failed": failed}


CARD = build_card(
    name="Sir Jee Narration Agent",
    description=(
        "The voice of Sir Jee: records the tutor's narration for each step of a Sir Jee lesson, "
        "once, and keeps it for every later learner. Pre-records the opening lines of a new "
        "lesson so they play the moment the board opens."
    ),
    url=config.A2A_NARRATION_URL,
    skills=[
        skill(
            "prerender",
            "Pre-record a lesson's opening",
            "Input: {lesson_id, steps?=4, start?=0}. Records those lines in order. Output: "
            "{rendered, stored, failed, steps}. Streams a `narration` event per line.",
            ["narration", "tts", "voice"],
            ['{"skill": "prerender", "lesson_id": "<64-hex lesson id>", "steps": 4}'],
        ),
        skill(
            "speak",
            "Record one line",
            "Input: {lesson_id, step}. Records that line if it is not recorded yet. Output: "
            "{stored: true, already_stored}. Audio is served at /api/narration/{lesson_id}/{step}.",
            ["narration", "tts", "voice"],
            ['{"skill": "speak", "lesson_id": "<64-hex lesson id>", "step": 0}'],
        ),
    ],
)


async def warm_up() -> None:
    import backend.narration_api  # noqa: F401 - the TTS client


def create_app(task_store: TaskStore | None = None) -> Starlette:
    return make_agent_app(
        agent=NAME,
        card=CARD,
        executor=SkillExecutor(NAME, {"prerender": prerender, "speak": speak}),
        task_store=task_store,
        lifespan=agent_lifespan(NAME, warm_up),
    )
