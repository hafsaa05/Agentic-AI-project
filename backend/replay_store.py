"""Persist session-replay recordings (audio chunks + event timeline) to MongoDB.

A recording = one replay_sessions doc (meta + lesson snapshot + events array)
plus N replay_chunks docs — the ~5-second MediaRecorder audio blobs the board
uploads while a lesson plays, ordered by seq. Concatenating the blobs in seq
order is byte-identical to the single file MediaRecorder would have produced,
so the longest contiguous prefix from seq 0 is always a valid playable file
even if a tail/middle chunk never arrived.

Writes are best-effort — a DB failure must never break the live lesson, so
every helper swallows errors with a warning (same pattern as usage_store.py).
"""

import logging
from datetime import datetime, timezone

from bson import Binary

from backend.database import replay_chunks, replay_sessions

logger = logging.getLogger(__name__)

# Abuse / foot-gun caps. A normal session stays far below these
# (32 kbps opus ≈ 0.24 MB per minute → a 10-minute lesson ≈ 2.4 MB).
MAX_CHUNK_BYTES = 2 * 1024 * 1024
MAX_CHUNKS_PER_RECORDING = 1000
MAX_AUDIO_BYTES_PER_RECORDING = 50 * 1024 * 1024
MAX_EVENTS_PER_BATCH = 500
MAX_EVENTS_PER_RECORDING = 20_000
MAX_LESSON_STEPS = 300

# Projection for list views — excludes the heavy fields.
_LIST_PROJECTION = {"lesson": 0, "events": 0}


async def create_recording(meta: dict) -> bool:
    """Create (or reset) a recording doc. Returns False on any failure."""
    doc = {
        **meta,
        "status": "recording",
        "duration": 0.0,
        "ended_reason": "",
        "audio_bytes": 0,
        "chunk_count": 0,
        "events": [],
        "created_at": datetime.now(timezone.utc),
    }
    try:
        await replay_sessions.replace_one(
            {"recording_id": meta["recording_id"]}, doc, upsert=True
        )
        return True
    except Exception as e:  # never break the lesson on a recording failure
        logger.warning("Replay: failed to create recording %s: %s", meta.get("recording_id"), e)
        return False


async def get_recording(recording_id: str, include_heavy: bool = False) -> dict | None:
    try:
        projection = None if include_heavy else _LIST_PROJECTION
        return await replay_sessions.find_one({"recording_id": recording_id}, projection)
    except Exception as e:
        logger.warning("Replay: failed to fetch recording %s: %s", recording_id, e)
        return None


async def append_events(recording_id: str, events: list) -> bool:
    try:
        result = await replay_sessions.update_one(
            {"recording_id": recording_id},
            {"$push": {"events": {"$each": events, "$slice": MAX_EVENTS_PER_RECORDING}}},
        )
        return result.matched_count > 0
    except Exception as e:
        logger.warning("Replay: failed to append events to %s: %s", recording_id, e)
        return False


async def save_chunk(recording_id: str, seq: int, data: bytes) -> str:
    """Store one audio chunk. Returns 'ok' | 'missing' | 'over_cap' | 'error'."""
    try:
        rec = await replay_sessions.find_one(
            {"recording_id": recording_id},
            {"status": 1, "audio_bytes": 1, "chunk_count": 1},
        )
        if not rec:
            return "missing"
        if (
            rec.get("chunk_count", 0) >= MAX_CHUNKS_PER_RECORDING
            or rec.get("audio_bytes", 0) + len(data) > MAX_AUDIO_BYTES_PER_RECORDING
        ):
            return "over_cap"
        result = await replay_chunks.replace_one(
            {"recording_id": recording_id, "seq": seq},
            {
                "recording_id": recording_id,
                "seq": seq,
                "size": len(data),
                "data": Binary(data),
                "created_at": datetime.now(timezone.utc),
            },
            upsert=True,
        )
        if result.upserted_id is not None:  # don't double-count a retried seq
            await replay_sessions.update_one(
                {"recording_id": recording_id},
                {"$inc": {"audio_bytes": len(data), "chunk_count": 1}},
            )
        return "ok"
    except Exception as e:
        logger.warning("Replay: failed to save chunk %s#%d: %s", recording_id, seq, e)
        return "error"


async def finalize(recording_id: str, duration: float, reason: str) -> bool:
    status = "ready" if reason == "completed" else "partial"
    try:
        result = await replay_sessions.update_one(
            {"recording_id": recording_id},
            {
                "$set": {
                    "status": status,
                    "duration": float(duration),
                    "ended_reason": reason,
                    "finalized_at": datetime.now(timezone.utc),
                }
            },
        )
        return result.matched_count > 0
    except Exception as e:
        logger.warning("Replay: failed to finalize %s: %s", recording_id, e)
        return False


def longest_contiguous_prefix(chunks: list[tuple[int, bytes]]) -> bytes:
    """Concatenate chunk payloads for seq 0,1,2,… stopping at the first gap.

    A gap (lost upload) after position k means bytes past k may not decode, so
    only the contiguous prefix is served — always a valid playable file.
    """
    parts: list[bytes] = []
    expected = 0
    for seq, data in sorted(chunks, key=lambda c: c[0]):
        if seq != expected:
            break
        parts.append(data)
        expected += 1
    return b"".join(parts)


async def get_audio(recording_id: str) -> tuple[bytes, str] | None:
    """Return (audio_bytes, mime) for a recording, or None if unavailable."""
    try:
        rec = await replay_sessions.find_one({"recording_id": recording_id}, {"mime": 1})
        if not rec:
            return None
        chunks = [
            (c["seq"], bytes(c["data"]))
            async for c in replay_chunks.find(
                {"recording_id": recording_id}, {"seq": 1, "data": 1}
            ).sort("seq", 1)
        ]
        audio = longest_contiguous_prefix(chunks)
        if not audio:
            return None
        return audio, rec.get("mime") or "application/octet-stream"
    except Exception as e:
        logger.warning("Replay: failed to assemble audio for %s: %s", recording_id, e)
        return None


async def list_recordings(days: int) -> dict:
    """List recordings (newest first, no heavy fields) + all-time storage total.

    Degrades to an empty list if the DB is unreachable — the admin panel just
    shows no recordings instead of erroring.
    """
    try:
        query: dict = {}
        if days > 0:
            from datetime import timedelta

            query["created_at"] = {"$gte": datetime.now(timezone.utc) - timedelta(days=days)}
        recordings = []
        async for doc in replay_sessions.find(query, _LIST_PROJECTION).sort("created_at", -1).limit(200):
            doc.pop("_id", None)
            created = doc.get("created_at")
            if isinstance(created, datetime):
                doc["created_at"] = created.isoformat()
            finalized = doc.get("finalized_at")
            if isinstance(finalized, datetime):
                doc["finalized_at"] = finalized.isoformat()
            recordings.append(doc)

        storage_total = 0
        async for row in replay_sessions.aggregate(
            [{"$group": {"_id": None, "bytes": {"$sum": "$audio_bytes"}}}]
        ):
            storage_total = int(row.get("bytes", 0) or 0)

        return {"recordings": recordings, "storage_total_bytes": storage_total}
    except Exception as e:
        logger.warning("Replay: failed to list recordings: %s", e)
        return {"recordings": [], "storage_total_bytes": 0}
