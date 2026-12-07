"""The figure studio: one topic in, one moving figure out, and nothing else.

``POST /api/live-figure`` runs ONLY the drawing stage (``backend/live_glyph``):
no research, no lesson, no quiz, no narration. It is the cheapest way to see
what the board can draw for a topic, and it costs exactly one drawing call
(two if the first drawing is rejected).

Every figure drawn anywhere is saved (``backend/live_figure_store``); the GET
routes list them and hand one back, which costs no tokens at all.
"""

import logging
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend import live_glyph
from backend.config import LIVE_FIGURE_RATE_LIMIT, LIVE_FIGURE_STUDIO_TIMEOUT
from backend.live_figure_store import list_figures, load_figure
from backend.middleware.rate_limiter import limiter
from backend.security.sanitizer import sanitize_input

logger = logging.getLogger(__name__)

router = APIRouter()


class FigureRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=160)


def _as_lesson(block: dict, topic: str, figure_id: str | None, seconds: float | None = None) -> dict:
    """A one-step lesson holding just the figure, so the real board renders it."""
    return {
        "title": topic,
        "scene_count": 1,
        "dsl_version": 2,
        "quizzes": [],
        "include_quiz": False,
        "steps": [{
            "narration": block.get("caption") or topic,
            "draws": [],
            "scene": 0,
            "scene_title": topic,
            "blocks": [{"block": "heading", "text": topic}, block],
        }],
        "figure_id": figure_id,
        "seconds": seconds,
    }


@router.post("/api/live-figure")
@limiter.limit(LIVE_FIGURE_RATE_LIMIT)
async def draw_figure(request: Request, body: FigureRequest):
    topic = sanitize_input(body.topic)
    if len(topic) < 2:
        raise HTTPException(status_code=400, detail="Give a topic to draw.")
    started = time.monotonic()
    block, figure_id = await live_glyph.draw_figure_for_topic(topic, timeout=LIVE_FIGURE_STUDIO_TIMEOUT)
    took = time.monotonic() - started
    if block is None:
        raise HTTPException(status_code=502, detail="The drawing model did not return a usable figure. Try again.")
    logger.info("[LIVE-FIGURE] %r drawn in %.1fs, saved as %s", topic, took, figure_id)
    return _as_lesson(block, topic, figure_id, round(took, 1))


@router.get("/api/live-figure")
async def saved_figures():
    return {"figures": list_figures()}


@router.get("/api/live-figure/{figure_id}")
async def saved_figure(figure_id: str):
    record = load_figure(figure_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No such figure.")
    return _as_lesson(record["block"], record.get("topic") or figure_id, record["id"])
