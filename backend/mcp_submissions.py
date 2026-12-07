"""Admin log of everything MCP clients hand Sir Jee.

Every submit_lesson, submit_quiz and check_figure call lands here, whatever
became of it: stored, kept (a lesson for the same settings already existed),
rejected by the validators, or not stored because the caller was anonymous or
the lesson store was down. The lesson cache only holds the lessons that won;
this log holds the rest too, which is what the admin panel needs to see where
client models go wrong and what to improve.

Writes are best-effort and bounded: a slow or dead database must never fail or
hold up the MCP tool call (same rule as usage_store.py and replay_store.py).
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

WRITE_TIMEOUT_SECONDS = 2.0
# A submitted lesson is capped at 200 kB by mcp_authoring; the validated copy can
# be a little bigger. Anything past this is dropped (and flagged), never stored huge.
MAX_FIELD_BYTES = 400_000
MAX_NOTES = 60
MAX_NOTE_CHARS = 500
VERDICTS = ("good", "needs_work", "resolved")
# Heavy fields left out of the list view.
_LIST_PROJECTION = {"_id": 0, "submitted": 0, "lesson": 0, "spec": 0, "questions": 0}


def _iso(value: Any) -> Any:
    """ISO text with an explicit UTC offset (Mongo hands datetimes back naive)."""
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()
    return value


def _dated(doc: dict) -> dict:
    doc["created_at"] = _iso(doc.get("created_at"))
    if isinstance(doc.get("review"), dict):
        doc["review"]["at"] = _iso(doc["review"].get("at"))
    return doc


def _collection():
    from backend.database import mcp_submissions

    return mcp_submissions


def _capped(value: Any, field: str, entry: dict) -> Any:
    """The value if it serialises under MAX_FIELD_BYTES, else None plus a flag."""
    if value is None:
        return None
    try:
        size = len(json.dumps(value, default=str))
    except (TypeError, ValueError):
        entry.setdefault("dropped", []).append(field)
        return None
    if size > MAX_FIELD_BYTES:
        entry.setdefault("dropped", []).append(field)
        return None
    return value


def client_of(ctx: Any) -> dict:
    """Name/version the MCP client announced at initialize ({} when unknown)."""
    try:
        params = ctx.session.client_params
    except Exception:  # noqa: BLE001 - no session in some test paths
        return {}
    info = getattr(params, "client_info", None) or getattr(params, "clientInfo", None)
    if info is None:
        return {}
    return {"name": str(getattr(info, "name", "") or "")[:80], "version": str(getattr(info, "version", "") or "")[:40]}


def build_entry(tool: str, outcome: str, *, caller: Any = None, ctx: Any = None, **fields: Any) -> dict:
    """One log row. Heavy fields (submitted, lesson, spec, questions) are size-capped."""
    entry: dict[str, Any] = {
        "entry_id": uuid.uuid4().hex,
        "created_at": datetime.now(timezone.utc),
        "tool": tool,
        "outcome": outcome,
        "client": client_of(ctx) if ctx is not None else {},
    }
    if caller is not None:
        # The caller's account, never an IP: anonymous HTTP callers stay "anonymous".
        entry["transport"] = caller.transport
        entry["user"] = caller.user_id
        entry["authenticated"] = caller.authenticated
    notes = fields.pop("notes", None) or []
    entry["notes"] = [str(n)[:MAX_NOTE_CHARS] for n in notes[:MAX_NOTES]]
    for heavy in ("submitted", "lesson", "spec", "questions"):
        if heavy in fields:
            entry[heavy] = _capped(fields.pop(heavy), heavy, entry)
    entry.update({k: v for k, v in fields.items() if v is not None})
    return entry


async def _insert(entry: dict) -> None:
    await _collection().insert_one(entry)


async def record(entry: dict) -> bool:
    """Store one row; False (logged, never raised) when the database is slow or down."""
    try:
        await asyncio.wait_for(_insert(entry), timeout=WRITE_TIMEOUT_SECONDS)
        return True
    except Exception as exc:  # noqa: BLE001 - the tool call must not fail over the admin log
        logger.warning("MCP log: could not store %s entry: %s", entry.get("tool"), exc)
        return False


async def ensure_indexes() -> None:
    col = _collection()
    await col.create_index("entry_id", unique=True)
    await col.create_index("created_at")
    await col.create_index("lesson_id")


async def recent(days: int = 30, limit: int = 300, tool: str | None = None) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 365)))
    query: dict[str, Any] = {"created_at": {"$gte": since}}
    if tool:
        query["tool"] = tool
    cursor = _collection().find(query, _LIST_PROJECTION).sort("created_at", -1).limit(max(1, min(limit, 1000)))
    rows = [_dated(row) async for row in cursor]
    return rows


async def lessons_for(user_id: str, limit: int = 50) -> list[dict]:
    """The lessons one account's AI clients got stored (newest first), for the Connect page."""
    query = {"user": user_id, "tool": "submit_lesson", "lesson_id": {"$ne": None}}
    projection = {"_id": 0, "entry_id": 1, "created_at": 1, "outcome": 1, "topic": 1, "title": 1,
                  "lesson_id": 1, "scenes": 1, "diagrams": 1, "client": 1}
    cursor = _collection().find(query, projection).sort("created_at", -1).limit(max(1, min(limit, 200)))
    return [_dated(row) async for row in cursor]


async def get(entry_id: str) -> dict | None:
    doc = await _collection().find_one({"entry_id": entry_id}, {"_id": 0})
    return _dated(doc) if doc else None


async def review(entry_id: str, verdict: str, note: str = "") -> bool:
    if verdict not in VERDICTS:
        raise ValueError(f"verdict must be one of {', '.join(VERDICTS)}")
    result = await _collection().update_one(
        {"entry_id": entry_id},
        {"$set": {"review": {"verdict": verdict, "note": note[:2000], "at": datetime.now(timezone.utc)}}},
    )
    return result.matched_count > 0


def summarize(rows: list[dict]) -> dict:
    """Counts for the panel header: by tool+outcome, by client, and the commonest notes."""
    outcomes: dict[str, int] = {}
    clients: dict[str, int] = {}
    problems: dict[str, int] = {}
    for row in rows:
        key = f"{row.get('tool')}:{row.get('outcome')}"
        outcomes[key] = outcomes.get(key, 0) + 1
        name = (row.get("client") or {}).get("name") or "unknown"
        clients[name] = clients.get(name, 0) + 1
        for text in [*(row.get("notes") or []), *(row.get("problems") or []), row.get("error") or ""]:
            if text:
                # Group by the start of the message: the tail usually names one glyph or step.
                head = str(text).split(":")[0][:90]
                problems[head] = problems.get(head, 0) + 1
    top = sorted(problems.items(), key=lambda kv: kv[1], reverse=True)[:12]
    return {
        "outcomes": outcomes,
        "clients": sorted(({"client": k, "calls": v} for k, v in clients.items()),
                          key=lambda x: x["calls"], reverse=True),
        "top_problems": [{"text": k, "count": v} for k, v in top],
    }
