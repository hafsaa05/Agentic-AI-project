"""Session-replay API.

Write endpoints are called fire-and-forget by the board's SessionRecorder while
a live lesson plays (anonymous, same posture as /api/history/save) — the client
ignores every failure, and the store layer never lets a DB error escape into
the lesson. Read endpoints power the admin replay player and are gated by
require_admin (password or ADMIN_EMAILS JWT), like /api/admin/stats.
"""

import logging
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, Response

from backend import replay_store
from backend.admin_auth import require_admin
from backend.database import chat_history
from backend.middleware.rate_limiter import limiter
from backend.models.requests import (
    ReplayEventsRequest,
    ReplayFinalizeRequest,
    ReplayStartRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter()


# ── Write endpoints (recorder → server, fire-and-forget) ──────────

@router.post("/api/replay/start")
@limiter.limit("10/minute")
async def replay_start(request: Request, body: ReplayStartRequest):
    steps = body.lesson.get("steps") if isinstance(body.lesson, dict) else None
    if not isinstance(steps, list) or not steps or len(steps) > replay_store.MAX_LESSON_STEPS:
        raise HTTPException(status_code=413, detail="Invalid lesson snapshot")
    ok = await replay_store.create_recording(
        {
            "recording_id": body.recording_id,
            "session_id": body.session_id,
            "topic": body.topic,
            "language": body.language,
            "mime": body.mime,
            "learner_name": body.learner_name,
            "request_id": body.request_id,
            "lesson": body.lesson,
        }
    )
    if not ok:
        raise HTTPException(status_code=503, detail="Recording unavailable")
    return {"status": "recording"}


@router.post("/api/replay/chunk")
async def replay_chunk(request: Request, recording_id: str, seq: int):
    if seq < 0 or seq >= replay_store.MAX_CHUNKS_PER_RECORDING:
        raise HTTPException(status_code=413, detail="Chunk sequence out of range")
    data = await request.body()
    if not data:
        raise HTTPException(status_code=400, detail="Empty chunk")
    if len(data) > replay_store.MAX_CHUNK_BYTES:
        raise HTTPException(status_code=413, detail="Chunk too large")
    result = await replay_store.save_chunk(recording_id, seq, data)
    if result == "missing":
        raise HTTPException(status_code=404, detail="Unknown recording")
    if result == "over_cap":
        raise HTTPException(status_code=413, detail="Recording audio cap reached")
    if result == "error":
        raise HTTPException(status_code=503, detail="Recording unavailable")
    return {"status": "ok"}


@router.post("/api/replay/events")
async def replay_events(body: ReplayEventsRequest):
    if len(body.events) > replay_store.MAX_EVENTS_PER_BATCH:
        raise HTTPException(status_code=413, detail="Too many events in batch")
    if not body.events:
        return {"status": "ok"}
    matched = await replay_store.append_events(body.recording_id, body.events)
    if not matched:
        raise HTTPException(status_code=404, detail="Unknown recording")
    return {"status": "ok"}


@router.post("/api/replay/finalize")
async def replay_finalize(body: ReplayFinalizeRequest):
    matched = await replay_store.finalize(body.recording_id, body.duration, body.reason)
    if not matched:
        raise HTTPException(status_code=404, detail="Unknown recording")
    return {"status": "ok"}


# ── Admin read endpoints (replay player) ──────────────────────────

@router.get("/api/admin/replays")
async def admin_list_replays(request: Request, days: int = 30):
    require_admin(request)
    days = 0 if days <= 0 else min(days, 365)
    data = await replay_store.list_recordings(days)

    # Attach quiz scores from the saved chat history (same board session_id).
    session_ids = [r.get("session_id") for r in data["recordings"] if r.get("session_id")]
    scores: dict[str, int] = {}
    if session_ids:
        try:
            async for doc in chat_history.find(
                {"session_id": {"$in": session_ids}}, {"session_id": 1, "quiz_results.score": 1}
            ):
                score = (doc.get("quiz_results") or {}).get("score")
                if score is not None:
                    scores[doc["session_id"]] = score
        except Exception as e:
            logger.warning("Replay: quiz-score join failed: %s", e)
    for r in data["recordings"]:
        r["quiz_score"] = scores.get(r.get("session_id", ""))

    return data


@router.get("/api/admin/replay/{recording_id}")
async def admin_get_replay(recording_id: str, request: Request):
    require_admin(request)
    doc = await replay_store.get_recording(recording_id, include_heavy=True)
    if not doc:
        raise HTTPException(status_code=404, detail="Recording not found")
    doc.pop("_id", None)
    for key in ("created_at", "finalized_at"):
        if isinstance(doc.get(key), datetime):
            doc[key] = doc[key].isoformat()
    return doc


@router.get("/api/admin/replay/{recording_id}/audio")
async def admin_get_replay_audio(recording_id: str, request: Request):
    require_admin(request)
    result = await replay_store.get_audio(recording_id)
    if result is None:
        raise HTTPException(status_code=404, detail="No audio for this recording")
    audio, mime = result
    return Response(content=audio, media_type=mime)
