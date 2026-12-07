"""Store synthesized narration audio so a line is spoken once, then replayed free.

Entries are CONTENT-ADDRESSED: the key is a hash of the narration text plus the
voice and model that rendered it — not the lesson id and step index. Two
consequences, both wanted:

- Re-generating a lesson, reordering its steps, or teaching the same sentence in
  a different lesson all reuse the existing audio instead of paying again.
- Changing the voice or the TTS model produces different keys, so a settings
  change can never serve audio in the previous voice.

Writes are best-effort, matching usage_store / replay_store: losing stored audio
must degrade to re-synthesizing it, never to a broken lesson.
"""

import hashlib
import logging
from datetime import datetime, timezone

from bson import Binary

from backend.config import NARRATION_TTL_DAYS
from backend.database import narration_audio

logger = logging.getLogger(__name__)

# A single narration step is a few sentences of 24 kHz mono PCM — well under a
# megabyte. The cap is a foot-gun guard, not a working limit, and keeps any one
# document far below MongoDB's 16 MB ceiling.
MAX_AUDIO_BYTES = 4 * 1024 * 1024


def audio_key(text: str, voice: str, model: str, language: str) -> str:
    """Content address for one spoken line.

    Text is whitespace-normalized first so cosmetic reflowing of a narration does
    not orphan its audio, but it is NOT lowercased — case drives pronunciation
    and emphasis, so "lead" and "LEAD" are legitimately different renderings.
    """
    normalized = " ".join((text or "").split())
    payload = "\x1f".join([normalized, voice or "", model or "", (language or "").lower()])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


async def get_audio(key: str) -> bytes | None:
    """Fetch stored audio and count the hit. None on miss or DB error."""
    try:
        doc = await narration_audio.find_one_and_update(
            {"_id": key},
            {"$inc": {"hits": 1}, "$set": {"last_hit_at": datetime.now(timezone.utc)}},
            projection={"audio": 1},
        )
    except Exception as e:
        logger.warning("Narration audio read failed for %s: %s", key[:12], e)
        return None
    if not doc:
        return None
    data = doc.get("audio")
    return bytes(data) if data else None


async def has_audio(key: str) -> bool:
    """Is this line stored? Reads the key only (not the audio) and counts no hit:
    the narration agent checks before recording; only playback is a hit."""
    try:
        return await narration_audio.find_one({"_id": key}, projection={"_id": 1}) is not None
    except Exception as e:  # noqa: BLE001 - best-effort, like the reads and writes here
        logger.warning("Narration audio lookup failed for %s: %s", key[:12], e)
        return False


async def put_audio(key: str, audio: bytes, *, mime: str, text: str, voice: str, model: str) -> None:
    """Store synthesized audio. Oversized payloads are dropped, not truncated —
    half a WAV file is worse than no cache entry."""
    if not audio:
        return
    if len(audio) > MAX_AUDIO_BYTES:
        logger.warning("Narration audio is %d bytes — over cap, not stored", len(audio))
        return
    try:
        await narration_audio.update_one(
            {"_id": key},
            {
                "$set": {
                    "audio": Binary(audio),
                    "mime": mime,
                    "bytes": len(audio),
                    "voice": voice,
                    "model": model,
                    # Enough of the line to identify an entry when debugging,
                    # without duplicating the whole lesson into this collection.
                    "text_preview": " ".join((text or "").split())[:120],
                    "created_at": datetime.now(timezone.utc),
                },
                "$setOnInsert": {"hits": 0},
            },
            upsert=True,
        )
    except Exception as e:
        logger.warning("Narration audio write failed for %s: %s", key[:12], e)


async def stats() -> dict:
    """Totals for the admin panel: how much audio is stored and how often reused."""
    try:
        async for row in narration_audio.aggregate(
            [{
                "$group": {
                    "_id": None,
                    "clips": {"$sum": 1},
                    "bytes": {"$sum": "$bytes"},
                    "hits": {"$sum": "$hits"},
                }
            }]
        ):
            return {
                "clips": int(row.get("clips", 0) or 0),
                "bytes": int(row.get("bytes", 0) or 0),
                "replays": int(row.get("hits", 0) or 0),
            }
    except Exception as e:
        logger.warning("Narration audio stats failed: %s", e)
    return {"clips": 0, "bytes": 0, "replays": 0}


async def ensure_indexes() -> None:
    if NARRATION_TTL_DAYS <= 0:
        return
    try:
        await narration_audio.create_index(
            "created_at", expireAfterSeconds=NARRATION_TTL_DAYS * 86400
        )
    except Exception as e:
        logger.warning("Could not create TTL index on narration_audio: %s", e)
