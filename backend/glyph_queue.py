"""Draw missing glyphs in the background, one at a time, on a budget.

A lesson that wants a picture the board cannot draw must not wait for one: the
synthesis pipeline is a brief, several drawing attempts and three vision votes
per attempt, which is minutes, not milliseconds. So the request path records the
miss and returns immediately with the model's own primitives, and this worker
does the expensive part afterwards. The lesson that paid the latency gets
nothing; every later lesson on that topic gets real art.

Three things this is careful about, because each is a way to spend real money on
nothing:

- **One at a time.** A single worker, not a task per miss. Synthesis is CPU- and
  quota-heavy (a headless Chromium per attempt), and ten concurrent runs would
  exhaust the same Gemini per-minute quota they are all sharing and fail
  together.
- **A run is charged before it starts.** The daily budget is stamped up front,
  so a run that hangs or crashes still counts. Charging on success only means a
  reliably-failing subject can burn the budget an unlimited number of times.
- **A rejection is final; a crash is not.** A subject the critic would not pass
  is marked rejected and never queued again — retrying would redraw the same
  wrong picture forever at full price. A run that *broke* (no browser, a dead
  key, a bug in here) is counted instead and retried, because it says nothing
  about whether the picture can be drawn.

The pipeline shells out to `npm run glyphs:draft` and drives Playwright, so it
only runs where the frontend source, node and a Chromium are present. On a plain
API container the probe fails once, the worker stays idle, and misses still
accumulate in Mongo for a dev machine to drain with:

    python -m backend.glyph_synth --from-queue
"""

import asyncio
import logging
import shutil
from pathlib import Path

from backend import glyph_store
from backend.config import (
    GLYPH_SYNTH_ATTEMPTS,
    GLYPH_SYNTH_AUTO_PUBLISH,
    GLYPH_SYNTH_DAILY_LIMIT,
    GLYPH_SYNTH_ENABLED,
    GLYPH_SYNTH_MIN_REQUESTS,
)

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"

# Small on purpose. The queue is a buffer for a burst of misses inside one
# lesson, not a backlog: anything dropped is still recorded in Mongo as demand
# and will be picked up by the next sweep or the CLI.
QUEUE_SIZE = 32

_queue: "asyncio.Queue[tuple[str, str]] | None" = None
_worker: asyncio.Task | None = None
# Names already queued or running in THIS process. Mongo's status field is the
# durable guard; this one stops the same lesson queueing `cvt` five times before
# the first run has had a chance to write anything.
_inflight: set[str] = set()
_capable: bool | None = None


def _can_draw() -> bool:
    """Whether this host can actually run the pipeline. Probed once.

    Checked here rather than discovered by a crash inside the worker, because
    the failure mode otherwise is a stack trace per miss, forever, on every
    production container.
    """
    global _capable
    if _capable is not None:
        return _capable

    reasons: list[str] = []
    if not (FRONTEND / "package.json").exists():
        reasons.append("frontend/ sources are not deployed")
    if not shutil.which("npm"):
        reasons.append("npm is not on PATH")
    if not (FRONTEND / "node_modules").exists():
        reasons.append("frontend dependencies are not installed")
    try:
        import playwright  # noqa: F401, PLC0415
    except ImportError:
        reasons.append("playwright is not installed")

    _capable = not reasons
    if not _capable:
        logger.info(
            "[GLYPH] synthesis is enabled but this host cannot draw (%s) — misses "
            "will be recorded for `python -m backend.glyph_synth --from-queue`",
            "; ".join(reasons),
        )
    return _capable


async def submit(wanted: str, *, topic: str = "", lesson_key: str = "") -> None:
    """Record a miss, and queue a synthesis run if it has earned one.

    Always records. The queueing half is what the flags gate, so turning
    synthesis off still leaves you the demand list — which is the input to
    deciding what to hand-author next, and is useful on its own.

    `lesson_key` is the cache key of the lesson that missed, remembered so that
    publishing the art can evict the lesson that had to do without it.
    """
    key = await glyph_store.record_miss(wanted, topic=topic, lesson_key=lesson_key)
    if not key or not GLYPH_SYNTH_ENABLED or _queue is None:
        return
    if key in _inflight:
        return

    # A name that has already had its run — drawn, reviewed or rejected — must
    # not get another one. This is the check that keeps a permanently-failing
    # subject from being redrawn on every lesson that mentions it.
    status = await glyph_store.status_of(key)
    if status not in (None, "requested"):
        return

    if GLYPH_SYNTH_MIN_REQUESTS > 1:
        pending = await glyph_store.pending_demand(min_requests=GLYPH_SYNTH_MIN_REQUESTS, limit=200)
        if key not in {doc["_id"] for doc in pending}:
            return

    _inflight.add(key)
    try:
        _queue.put_nowait((key, wanted))
    except asyncio.QueueFull:
        # Not a loss: the demand row is written, so a later sweep still finds it.
        _inflight.discard(key)
        logger.info("[GLYPH] queue full, %r left as demand", key)


async def _run_one(key: str, subject: str) -> None:
    """One synthesis run, entirely off the event loop."""
    if not _can_draw():
        return

    spent = await glyph_store.runs_today()
    if spent >= GLYPH_SYNTH_DAILY_LIMIT:
        logger.info("[GLYPH] daily synthesis budget spent (%d) — %r stays queued as demand",
                    spent, key)
        return

    await glyph_store.mark_attempted(key)
    logger.info("[GLYPH] drawing %r ...", subject)

    from backend.glyph_synth import synthesize  # imported late: it pulls in the genai SDK

    try:
        # Blocking by design — a sync genai client, a subprocess and a headless
        # browser. On the loop it would stall every request for minutes.
        result = await asyncio.to_thread(synthesize, subject, key, GLYPH_SYNTH_ATTEMPTS)
    except Exception as e:  # noqa: BLE001 - a failed drawing must not kill the worker
        logger.warning("[GLYPH] synthesis of %r failed: %s", key, e)
        await glyph_store.mark_failed(key, reason=f"synthesis error: {e}")
        return

    spec = (result or {}).get("spec")
    verdict = (result or {}).get("verdict") or {}
    if not isinstance(spec, dict):
        # Every attempt produced unusable JSON or geometry the board deleted.
        # Usually the model having a bad day, occasionally the API being down —
        # either way not a verdict on the subject, so it is retryable.
        await glyph_store.mark_failed(key, reason="pipeline produced no spec")
        return

    if not verdict.get("passed"):
        # Kept, not discarded: a near-miss draft is the cheapest possible start
        # for a human authoring the real one.
        await glyph_store.mark_rejected(
            key,
            reason="critic: " + (
                f"looks like a {verdict.get('mistaken_for')}"
                if verdict.get("mistaken_for") not in (None, "none")
                else f"missing {verdict.get('missing') or 'defining features'}"
            ),
            draft=spec,
        )
        return

    await glyph_store.publish(
        key,
        spec,
        meta={
            "subject": subject[:120],
            "title": (result.get("brief") or {}).get("title", "")[:120],
            "votes": verdict.get("votes", ""),
            "attempt": result.get("attempt"),
        },
        servable=GLYPH_SYNTH_AUTO_PUBLISH,
    )


async def _loop() -> None:
    assert _queue is not None
    while True:
        key, subject = await _queue.get()
        try:
            await _run_one(key, subject)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - the worker outlives any one run
            logger.exception("[GLYPH] worker error on %r: %s", key, e)
        finally:
            _inflight.discard(key)
            _queue.task_done()


async def start() -> None:
    """Bring the worker up. Safe to call when synthesis is disabled."""
    global _queue, _worker
    if not GLYPH_SYNTH_ENABLED:
        logger.info("[GLYPH] on-demand synthesis is off (GLYPH_SYNTH_ENABLED=false); "
                    "misses are still recorded as demand")
        return
    if _worker is not None:
        return
    _queue = asyncio.Queue(maxsize=QUEUE_SIZE)
    _worker = asyncio.create_task(_loop(), name="glyph-synth-worker")
    logger.info("[GLYPH] synthesis worker started (limit %d/day, %d attempts each)",
                GLYPH_SYNTH_DAILY_LIMIT, GLYPH_SYNTH_ATTEMPTS)


async def stop() -> None:
    """Cancel the worker. A run in flight is abandoned, not awaited — it can be
    minutes long, and shutdown must not block on it. Its demand row survives."""
    global _queue, _worker
    if _worker is None:
        return
    _worker.cancel()
    try:
        await _worker
    except (asyncio.CancelledError, Exception):  # noqa: BLE001
        pass
    _worker = None
    _queue = None
    _inflight.clear()
