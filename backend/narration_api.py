"""Serve pre-rendered narration audio for a lesson step.

The board fetches ``/api/narration/{lesson_id}/{step}`` instead of having the
Live API speak the line. First request for a line synthesizes and stores it;
every later request — including every other learner taking the same lesson —
is a database read.

Why the route takes a lesson id and a step index rather than the text to speak:
a "synthesize this string" endpoint is an open invoice. Anyone could POST
arbitrary text and bill the account for it. Keying on a stored lesson means the
only text that can ever reach the TTS model is text the pipeline already
generated, so the cost is bounded by real lessons.
"""

import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, HTTPException, Response

from backend.config import GEMINI_TTS_MODEL, NARRATION_TTS_ENABLED, TTS_VOICE
from backend.lesson_cache import peek_lesson, strip_name_placeholder
from backend.narration_store import audio_key, get_audio, has_audio, put_audio
from backend.tts import WAV_MIME, synthesize
from backend.usage_store import record_agent_run

logger = logging.getLogger(__name__)

router = APIRouter()

_LESSON_ID = re.compile(r"^[0-9a-f]{64}$")

# Audio for a given lesson step is immutable — the id is derived from the lesson
# content and the step index. Letting the browser keep it removes the network
# round trip entirely on replay.
_CACHE_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}


def usage_request_id(lesson_id: str, rid: str | None) -> str:
    """The usage_events request_id a narration synthesis is filed under.

    The learner's own lesson request id when the client sent a well-formed one,
    so the admin dashboard shows narration inside that session's row. Otherwise
    one stable id per lesson — never a fresh id per step, which turned every
    spoken line into its own "session" and counted it as a lesson asked.
    """
    try:
        if rid:
            return str(uuid.UUID(rid))
    except ValueError:
        pass
    return f"narration:{lesson_id}"


async def render_step(
    lesson_id: str,
    step_index: int,
    rid: str | None = None,
    doc: dict | None = None,
    *,
    delegate: "Callable[[str, int, str | None], Awaitable[bool]] | None" = None,
    want_audio: bool = True,
) -> tuple[bytes, bool]:
    """WAV audio for one step of a cached lesson, synthesizing it on first request.

    Returns (audio, already_stored). Shared by the /api/narration route and the
    narration agent (backend/a2a_agents/narration_agent.py).

    `delegate`, when given, is asked to record a missing line instead of this
    process (the website hands it to the narration agent, which records each line
    once however many requests want it). It returns True once the audio is stored;
    False or an unreadable result means record it here after all.

    `want_audio=False` is for callers that only need the line recorded (the
    narration agent): a stored line is confirmed without downloading it, and the
    returned audio is then empty.

    Raises HTTPException (404/503) when the step has no audio to give.
    """
    doc = doc if doc is not None else await peek_lesson(lesson_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Lesson not found")

    # Lessons written by an MCP client's own model never spend this server's TTS
    # quota: the board reads them with the browser's free voice instead (a 404
    # here is what switches useNarrationFallback to speech).
    if doc.get("author") == "mcp-client":
        raise HTTPException(status_code=404, detail="No recorded narration for this lesson")

    steps = (doc.get("lesson") or {}).get("steps") or []
    if step_index >= len(steps):
        raise HTTPException(status_code=404, detail="Step not found")

    # The STORED lesson is the depersonalized one (see lesson_generator's cache
    # write), so its narration can still carry the {{name}} placeholder. Send that
    # to TTS unchanged and the tutor reads the placeholder aloud.
    text = strip_name_placeholder((steps[step_index] or {}).get("narration") or "")
    if not text.strip():
        raise HTTPException(status_code=404, detail="Step has no narration")

    language = doc.get("language") or "english"
    key = audio_key(text, TTS_VOICE, GEMINI_TTS_MODEL, language)

    if not want_audio and await has_audio(key):
        return b"", True
    audio = await get_audio(key)
    stored = audio is not None
    if audio is None and delegate is not None and await delegate(lesson_id, step_index, rid):
        audio = await get_audio(key)
    if audio is None:
        t0 = time.time()
        audio, usage = await synthesize(text, voice=TTS_VOICE, language=language)
        latency_ms = (time.time() - t0) * 1000
        if audio is None:
            # Signals the client to fall back to the Live narration agent rather
            # than sit in silence — 503 because a retry may well succeed.
            raise HTTPException(status_code=503, detail="Narration synthesis unavailable")
        await put_audio(
            key, audio, mime=WAV_MIME, text=text, voice=TTS_VOICE, model=GEMINI_TTS_MODEL
        )
        # Filed under the session of the learner whose playback triggered the
        # synthesis (not the lesson's original generation request). A line is
        # billed once and then served from storage, so no past row keeps growing.
        await record_agent_run(
            usage_request_id(lesson_id, rid), "narration", doc.get("topic") or "", language, usage, latency_ms,
            model=GEMINI_TTS_MODEL,
        )
        logger.info(
            "[TTS] Synthesized step %d of lesson %s (%d bytes)", step_index, lesson_id[:12], len(audio)
        )
    return audio, stored


@router.get("/api/narration/{lesson_id}/{step_index}")
async def get_narration(lesson_id: str, step_index: int, rid: str | None = None) -> Response:
    """Return WAV audio for one lesson step, synthesizing it on first request.

    ``rid`` is the learner's lesson request id. It only labels the usage event;
    it never selects what gets synthesized.
    """
    if not NARRATION_TTS_ENABLED:
        raise HTTPException(status_code=404, detail="Narration audio is disabled")
    if not _LESSON_ID.match(lesson_id):
        raise HTTPException(status_code=400, detail="Invalid lesson id")
    if step_index < 0:
        raise HTTPException(status_code=400, detail="Invalid step index")

    from backend.a2a_agents.hops import narration_speak

    audio, _ = await render_step(lesson_id, step_index, rid, delegate=narration_speak)
    return Response(content=audio, media_type=WAV_MIME, headers=_CACHE_HEADERS)
