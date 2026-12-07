"""The glyph library that outlives a process: demand in, drawn art out.

The board ships with a fixed set of hand-authored glyphs. Everything else a
lesson wants a picture of falls back to the model drawing its own primitives,
which is the path that produced a bicycle chainring when it was asked for a CVT
(see backend/glyph_synth.py). This module is the memory that turns that miss
into art exactly once:

    lesson asks for `cvt`  ->  no such glyph  ->  the NAME is recorded here
    background synthesis   ->  vision critic passes  ->  the SPEC is stored here
    the next lesson asking for `cvt`  ->  spec is already here, no tokens spent

One Mongo collection, keyed by canonical glyph name, holding both halves — a
row starts life as bare demand and grows a spec if one gets drawn. Two
collections would need a join to answer the only question anyone asks of this
data ("what happened to `cvt`?").

`status` is the whole state machine:

    requested  somebody wanted it; nothing drawn yet (or the host cannot draw)
    review     drawn and it passed the critic, but a human has to approve it
    ready      resolvable right now — the spec is served with the lesson
    rejected   drawn and wrong, or an admin pulled it. NEVER retried, never
               served; the draft is kept so it can be looked at

A run that CRASHES does not move the row — see `mark_failed`. Only a picture
the critic judged is a rejection; everything else is retryable.

Ready specs are also held in memory (in backend/models/glyphs.py) because the
place that needs them is a synchronous normalizer several frames inside pydantic
validation, where there is no event loop to await Mongo on. Mongo is the
durable copy; the in-process dict is the one the hot path reads.

Every call here is best-effort: a store that is down must degrade to the old
behaviour — the model draws its own primitives — and never fail a lesson.
"""

import logging
from datetime import datetime, timezone

from pymongo import ReturnDocument

from backend.database import glyph_library, lesson_cache
from backend.models.glyphs import forget_runtime_glyph, register_runtime_glyph
from backend.models.glyphs import _key as glyph_key  # noqa: PLC2701 - one normalizer, not two

logger = logging.getLogger(__name__)

# A row is only resolvable in `ready`. `review` deliberately renders nothing:
# a picture that is plausible and wrong teaches confidently, and the whole
# reason synthesis has a critic is that "it rendered" is not "it is right".
SERVABLE = "ready"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# How many lesson-cache keys to remember per glyph. Each is a lesson that was
# generated WITHOUT this art and would otherwise serve its fallback drawing for
# the rest of the cache TTL. Bounded because the list is unbounded demand: a
# popular missing glyph is wanted by every lesson on the topic, and an
# ever-growing array eventually hits Mongo's 16MB document limit.
STALE_KEYS_KEPT = 50


async def record_miss(wanted: str, *, topic: str = "", lesson_key: str = "") -> str | None:
    """Note that a lesson wanted `wanted` and the board could not draw it.

    Returns the canonical key, or None if the name was unusable. Counts every
    ask, including repeats, because the count is what decides whether an object
    is worth a synthesis run — one lesson mentioning a CVT in passing is not the
    same demand signal as forty.

    `lesson_key` is the cache key of the lesson that missed. It is remembered so
    that publishing the glyph can evict exactly those lessons: they were cached
    with the model's own primitives, and without eviction they would keep
    serving that drawing for the whole cache TTL, with the real art sitting
    unused in the library.

    Deliberately does NOT touch `status`: a row already `rejected` stays
    rejected however many times it is asked for, or a bad drawing would be
    redrawn forever at full price.
    """
    key = glyph_key(wanted)
    if not key:
        return None
    update: dict = {
        "$inc": {"requests": 1},
        "$set": {"last_wanted_at": _now(), "last_topic": topic[:120]},
        "$setOnInsert": {
            "status": "requested",
            "subject": wanted.strip()[:120],
            "created_at": _now(),
        },
    }
    if lesson_key:
        update["$push"] = {
            "stale_lessons": {"$each": [lesson_key], "$slice": -STALE_KEYS_KEPT},
        }
    try:
        await glyph_library.update_one({"_id": key}, update, upsert=True)
    except Exception as e:  # noqa: BLE001 - demand tracking must never fail a lesson
        logger.warning("[GLYPH] could not record demand for %r: %s", key, e)
        return key
    return key


async def _evict_stale_lessons(key: str) -> int:
    """Drop the cached lessons that were built before this glyph existed.

    They are still perfectly valid lessons — they just carry the fallback
    drawing. Evicting costs one regeneration each, once, and is the only way the
    art reaches a topic that has already been asked about.
    """
    try:
        doc = await glyph_library.find_one({"_id": key}, {"stale_lessons": 1})
        stale = sorted(set((doc or {}).get("stale_lessons") or []))
        if not stale:
            return 0
        result = await lesson_cache.delete_many({"_id": {"$in": stale}})
        await glyph_library.update_one({"_id": key}, {"$unset": {"stale_lessons": ""}})
    except Exception as e:  # noqa: BLE001 - a stale lesson is worse than an error here, but not fatal
        logger.warning("[GLYPH] could not evict stale lessons for %r: %s", key, e)
        return 0
    if result.deleted_count:
        logger.info("[GLYPH] evicted %d cached lesson(s) that predate %r",
                    result.deleted_count, key)
    return result.deleted_count


async def load_ready() -> int:
    """Load every servable spec into memory. Called once at startup.

    Returns how many were registered. A failure here is survivable: the app
    falls back to shipped art only, which is what it did before this existed.
    """
    loaded = 0
    try:
        cursor = glyph_library.find({"status": SERVABLE}, {"spec": 1})
        async for doc in cursor:
            spec = doc.get("spec")
            if isinstance(spec, dict) and register_runtime_glyph(doc["_id"], spec):
                loaded += 1
    except Exception as e:  # noqa: BLE001
        logger.warning("[GLYPH] could not load the runtime library: %s", e)
        return loaded
    if loaded:
        logger.info("[GLYPH] %d synthesised glyph(s) loaded", loaded)
    return loaded


async def publish(key: str, spec: dict, *, meta: dict, servable: bool) -> bool:
    """Store a drawn glyph, and make it resolvable when `servable`.

    The in-memory registration happens only after the write succeeds. The other
    order would serve a glyph this process can draw and the next one cannot —
    the kind of split-brain that looks like a flaky renderer for weeks.
    """
    canonical = glyph_key(key)
    if not canonical or not isinstance(spec, dict):
        return False
    status = SERVABLE if servable else "review"
    try:
        await glyph_library.update_one(
            {"_id": canonical},
            {"$set": {"spec": spec, "status": status, "drawn_at": _now(), **meta}},
            upsert=True,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("[GLYPH] could not store %r: %s", canonical, e)
        return False
    if servable:
        register_runtime_glyph(canonical, spec)
        await _evict_stale_lessons(canonical)
        logger.info("[GLYPH] %r is now servable", canonical)
    else:
        logger.info("[GLYPH] %r drawn and waiting for review", canonical)
    return True


async def mark_rejected(key: str, *, reason: str, draft: dict | None = None) -> None:
    """Retire a name: never drawn again, never served.

    Used both for a synthesis the critic would not pass and for an admin pulling
    a published glyph. The draft is kept either way — the failures are the only
    record of what the pipeline is bad at.
    """
    canonical = glyph_key(key)
    if not canonical:
        return
    forget_runtime_glyph(canonical)
    update: dict = {"status": "rejected", "rejected_at": _now(), "reason": reason[:400]}
    if draft is not None:
        update["draft"] = draft
    try:
        await glyph_library.update_one({"_id": canonical}, {"$set": update}, upsert=True)
    except Exception as e:  # noqa: BLE001
        logger.warning("[GLYPH] could not reject %r: %s", canonical, e)


# Crashes tolerated per name before it is retired. A run that dies before the
# critic ever sees a picture says nothing about whether the picture can be
# drawn — the last one died because Playwright will not start on an asyncio
# loop, which was a bug in the caller and was fixed. But a name that breaks the
# pipeline every single time still has to stop costing money eventually.
SYNTH_ERROR_LIMIT = 3


async def mark_failed(key: str, *, reason: str) -> None:
    """A run that broke, as opposed to a drawing that was wrong.

    The distinction is the whole point. `mark_rejected` is final: the name is
    never drawn again. That is right for a picture the critic threw out, and
    badly wrong for a crash — an expired API key, a missing browser, a bug in
    this file — because it silently retires a subject the pipeline could draw
    perfectly well tomorrow, and nothing in the app ever asks again.

    So a crash leaves the row in `requested` and counts. Only a name that keeps
    breaking the pipeline is retired, and then explicitly as a repeat failure.
    """
    canonical = glyph_key(key)
    if not canonical:
        return
    try:
        doc = await glyph_library.find_one_and_update(
            {"_id": canonical},
            {"$inc": {"errors": 1}, "$set": {"last_error": reason[:400], "errored_at": _now()}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        if (doc or {}).get("errors", 0) >= SYNTH_ERROR_LIMIT:
            await glyph_library.update_one(
                {"_id": canonical},
                {"$set": {"status": "rejected", "rejected_at": _now(),
                          "reason": f"failed {SYNTH_ERROR_LIMIT}x: {reason[:300]}"}},
            )
            logger.warning("[GLYPH] %r retired after %d failed runs", canonical, SYNTH_ERROR_LIMIT)
        else:
            logger.info("[GLYPH] run for %r failed, will retry: %s", canonical, reason[:160])
    except Exception as e:  # noqa: BLE001
        logger.warning("[GLYPH] could not record a failure for %r: %s", canonical, e)


async def approve(key: str) -> bool:
    """Promote a reviewed draft to servable."""
    canonical = glyph_key(key)
    if not canonical:
        return False
    try:
        doc = await glyph_library.find_one({"_id": canonical}, {"spec": 1})
    except Exception as e:  # noqa: BLE001
        logger.warning("[GLYPH] could not read %r: %s", canonical, e)
        return False
    spec = (doc or {}).get("spec")
    if not isinstance(spec, dict):
        return False
    return await publish(canonical, spec, meta={"approved_at": _now()}, servable=True)


async def status_of(key: str) -> str | None:
    """The stored status for a name, or None if it has never been asked for."""
    canonical = glyph_key(key)
    if not canonical:
        return None
    try:
        doc = await glyph_library.find_one({"_id": canonical}, {"status": 1})
    except Exception as e:  # noqa: BLE001
        logger.warning("[GLYPH] could not read status for %r: %s", canonical, e)
        return None
    return (doc or {}).get("status")


async def pending_demand(*, min_requests: int, limit: int = 20) -> list[dict]:
    """Names worth drawing, most-wanted first.

    Only `requested` rows: `review` and `rejected` have both had their run, and
    `ready` is already answered.
    """
    try:
        cursor = (
            glyph_library.find(
                {"status": "requested", "requests": {"$gte": max(1, min_requests)}},
                {"subject": 1, "requests": 1, "last_topic": 1},
            )
            .sort("requests", -1)
            .limit(limit)
        )
        return [doc async for doc in cursor]
    except Exception as e:  # noqa: BLE001
        logger.warning("[GLYPH] could not read the demand list: %s", e)
        return []


async def library(*, limit: int = 200) -> list[dict]:
    """Everything in the library, for the admin panel. Specs are omitted — a
    listing of 200 glyphs would otherwise be megabytes of geometry."""
    try:
        cursor = glyph_library.find(
            {},
            # The three big fields. `stale_lessons` is internal eviction
            # bookkeeping — up to 50 cache keys per row, of no use to an admin.
            {"spec": 0, "draft": 0, "stale_lessons": 0},
        ).sort("last_wanted_at", -1).limit(limit)
        # pop BEFORE the spread — inside the literal, `**doc` expands first and
        # the row goes out carrying both `_id` and `name`.
        return [{"name": doc.pop("_id"), **doc} async for doc in cursor]
    except Exception as e:  # noqa: BLE001
        logger.warning("[GLYPH] could not list the library: %s", e)
        return []


async def runs_today() -> int:
    """Synthesis runs started in the last 24h, for the daily budget check."""
    since = _now().timestamp() - 86400
    try:
        return await glyph_library.count_documents(
            {"attempted_at": {"$gte": datetime.fromtimestamp(since, tz=timezone.utc)}},
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("[GLYPH] could not count today's runs: %s", e)
        # Fail CLOSED: an unknown spend is not a licence to spend more.
        return 10**6


async def mark_attempted(key: str) -> None:
    """Stamp a run against the daily budget before it starts.

    Written up front, not on completion, so a crashed or hung run still counts.
    A budget that only charges for successes is not a budget.
    """
    canonical = glyph_key(key)
    if not canonical:
        return
    try:
        await glyph_library.update_one(
            {"_id": canonical},
            {"$set": {"attempted_at": _now()}, "$inc": {"attempts": 1}},
            upsert=True,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("[GLYPH] could not stamp an attempt for %r: %s", canonical, e)


async def ensure_indexes() -> None:
    try:
        await glyph_library.create_index("status")
        await glyph_library.create_index([("status", 1), ("requests", -1)])
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not create indexes on glyph_library: %s", e)
