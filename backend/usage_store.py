"""Persist per-agent token usage to MongoDB for the admin analytics panel.

One document is written per agent invocation (topic_researcher, lesson_generator,
quiz_generator). Writes are best-effort — a DB failure must never break lesson
generation, so every error is swallowed with a warning.

Each document also carries the cached-input token count, the model that ran, and
an estimated USD cost. Those three exist so an optimization can be proven rather
than asserted: without `cached` there is no way to know whether the implicit
prompt-cache discount is landing, and without `est_cost_usd` the grounded-search
flat fee stays invisible next to the token counts it dwarfs.
"""

import logging
from datetime import datetime, timezone

from backend.database import usage_events
from backend.token_costs import estimate_cost

logger = logging.getLogger(__name__)

# Where a served lesson came from. Recorded on every usage event so hit rate is
# a query, not a guess.
CACHE_STATUS = {"miss", "exact", "semantic", "research_hit"}


async def record_agent_run(
    request_id: str,
    agent: str,
    topic: str,
    language: str,
    usage: dict | None,
    latency_ms: float,
    used_fallback: bool = False,
    *,
    model: str | None = None,
    cache_status: str = "miss",
    grounded_prompts: int = 0,
    lesson_id: str = "",
) -> None:
    """Insert a usage event.

    `usage` is {input, output, total, cached} or None (fallback path reported no
    usage). `input` is the TOTAL prompt tokens including the cached subset —
    see backend/token_costs.py for why that distinction matters to the cost.

    `grounded_prompts` counts Google Search grounded calls (billed per prompt,
    not per token) — pass 1 from the research agent when grounding actually ran.
    """
    usage = usage or {}
    if cache_status not in CACHE_STATUS:
        logger.warning("Unknown cache_status %r for agent %s — recording as 'miss'", cache_status, agent)
        cache_status = "miss"

    input_tokens = int(usage.get("input", 0))
    output_tokens = int(usage.get("output", 0))
    cached_tokens = int(usage.get("cached", 0))

    doc = {
        "request_id": request_id,
        "agent": agent,
        "topic": topic,
        "language": language,
        "input": input_tokens,
        "output": output_tokens,
        "total": int(usage.get("total", 0)),
        "cached": cached_tokens,
        "model": model or "",
        "cache_status": cache_status,
        "grounded_prompts": int(grounded_prompts),
        "est_cost_usd": estimate_cost(
            model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached_tokens,
            grounded_prompts=grounded_prompts,
        ),
        "latency_ms": round(float(latency_ms), 1),
        "used_fallback": bool(used_fallback),
        "created_at": datetime.now(timezone.utc),
    }
    if lesson_id:
        # The cached lesson served, so the admin dashboard can open it.
        doc["lesson_id"] = lesson_id
    try:
        await usage_events.insert_one(doc)
    except Exception as e:  # never break generation on a logging failure
        logger.warning("Failed to record usage event (%s): %s", agent, e)


async def record_cache_hit(
    request_id: str,
    topic: str,
    language: str,
    latency_ms: float,
    cache_status: str,
    *,
    lesson_id: str = "",
) -> None:
    """Record a served-from-cache lesson: zero tokens, zero cost, real latency.

    Written so cache hits appear in the same collection as generations. If hits
    were simply not logged, the dashboard's average cost per lesson would only
    ever average the misses and would never show the saving.
    """
    await record_agent_run(
        request_id,
        "lesson_cache",
        topic,
        language,
        None,
        latency_ms,
        cache_status=cache_status,
        lesson_id=lesson_id,
    )
