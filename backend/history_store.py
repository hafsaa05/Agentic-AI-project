"""Read saved lessons using the web app's account access rules."""

from __future__ import annotations

import asyncio
from typing import Any


class SessionNotFound(LookupError):
    """The requested saved lesson does not exist."""


class SessionForbidden(PermissionError):
    """The saved lesson belongs to another account."""


def can_read(doc: dict, user_id: str) -> bool:
    return doc.get("user_id") == "anonymous" or doc.get("user_id") == user_id


async def get_session(
    session_id: str,
    user_id: str,
    *,
    collection: Any = None,
    timeout_seconds: float | None = None,
) -> dict:
    if collection is None:
        from backend.database import chat_history

        collection = chat_history

    lookup = collection.find_one({"session_id": session_id})
    if timeout_seconds is None:
        doc = await lookup
    else:
        doc = await asyncio.wait_for(lookup, timeout=timeout_seconds)
    if not doc:
        raise SessionNotFound()
    if not can_read(doc, user_id):
        raise SessionForbidden()
    result = dict(doc)
    result["_id"] = str(result["_id"])
    return result
