"""Personal MCP tokens that signed-in users create from the "Connect your AI" page.

A token is shown to its owner once. Only its SHA-256 is stored (the token is
256 bits of randomness, so a fast hash is the right tool: there is nothing to
brute-force). Tokens look like ``sj_mcp_<43 url-safe chars>`` so a leaked one
is recognisable in logs and secret scanners.

Verification is async (a MongoDB read) and happens in the HTTP middleware
before the MCP app runs (backend/mcp_http.py). The verified account then rides
into the tool call as a header the middleware sets itself, after removing any
copy the client sent, so `caller_from` stays synchronous and can never be fed
a claimed identity. A short in-process cache saves a read per request; revoking
in this process evicts at once, other processes within CACHE_SECONDS.

The caller's user id is the account's own id (the JWT `sub`), so lessons an AI
client makes land in that user's own history, and the admin log names them.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

PREFIX = "sj_mcp_"
MAX_ACTIVE_PER_USER = 10
MAX_EVER_PER_USER = 200
MAX_NAME_CHARS = 60
CACHE_SECONDS = 30.0
LOOKUP_TIMEOUT_SECONDS = 3.0
LAST_USED_EVERY_SECONDS = 300.0
# Set by the middleware on a verified request; any client-sent copy is stripped first.
USER_HEADER = b"x-sirjee-mcp-user"

_CACHE: dict[str, tuple[str | None, float]] = {}
_TOUCHED: dict[str, float] = {}


def _collection():
    from backend.database import mcp_tokens

    return mcp_tokens


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def looks_like_user_token(token: str) -> bool:
    return token.startswith(PREFIX) and 30 <= len(token) <= 100


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()
    return value


def _public(doc: dict) -> dict:
    """What a listing may show: never the hash."""
    return {
        "token_id": doc["token_id"],
        "name": doc.get("name", ""),
        "hint": doc.get("hint", ""),
        "created_at": _iso(doc.get("created_at")),
        "last_used_at": _iso(doc.get("last_used_at")),
        "revoked_at": _iso(doc.get("revoked_at")),
        **({"user_id": doc["user_id"], "user_email": doc.get("user_email", "")} if "user_id" in doc else {}),
    }


async def ensure_indexes() -> None:
    col = _collection()
    await col.create_index("token_hash", unique=True)
    await col.create_index("token_id", unique=True)
    await col.create_index("user_id")


class TooManyTokens(Exception):
    pass


async def create(user_id: str, user_email: str, name: str) -> tuple[str, dict]:
    """A new token for this account: (the token itself, shown once; its public row)."""
    col = _collection()
    active = await col.count_documents({"user_id": user_id, "revoked_at": None})
    if active >= MAX_ACTIVE_PER_USER:
        raise TooManyTokens(f"at most {MAX_ACTIVE_PER_USER} active tokens; revoke one first")
    if await col.count_documents({"user_id": user_id}) >= MAX_EVER_PER_USER:
        raise TooManyTokens("this account has created too many tokens; ask the admin")
    token = PREFIX + secrets.token_urlsafe(32)
    doc = {
        "token_id": uuid.uuid4().hex,
        "token_hash": _hash(token),
        "hint": f"{token[:11]}…{token[-4:]}",
        "name": (name.strip() or "My AI client")[:MAX_NAME_CHARS],
        "user_id": user_id,
        "user_email": user_email,
        "created_at": datetime.now(timezone.utc),
        "last_used_at": None,
        "revoked_at": None,
    }
    await col.insert_one(dict(doc))
    return token, _public(doc)


async def list_for(user_id: str) -> list[dict]:
    cursor = _collection().find({"user_id": user_id}, {"_id": 0, "token_hash": 0}).sort("created_at", -1)
    rows = [_public(d) async for d in cursor]
    for row in rows:  # the owner already knows who they are
        row.pop("user_id", None)
        row.pop("user_email", None)
    return rows


async def list_all(limit: int = 500) -> list[dict]:
    cursor = _collection().find({}, {"_id": 0, "token_hash": 0}).sort("created_at", -1).limit(limit)
    return [_public(d) async for d in cursor]


async def revoke(token_id: str, user_id: str | None = None) -> bool:
    """Revoke one token (only the owner's own when user_id is given)."""
    query: dict[str, Any] = {"token_id": token_id, "revoked_at": None}
    if user_id is not None:
        query["user_id"] = user_id
    col = _collection()
    doc = await col.find_one(query, {"token_hash": 1})
    if not doc:
        return False
    await col.update_one({"token_id": token_id}, {"$set": {"revoked_at": datetime.now(timezone.utc)}})
    _CACHE.pop(doc["token_hash"], None)
    return True


async def verify(token: str) -> str | None:
    """The account a live user token belongs to, or None. Never raises."""
    if not looks_like_user_token(token):
        return None
    key = _hash(token)
    now = time.monotonic()
    cached = _CACHE.get(key)
    if cached and cached[1] > now:
        return cached[0]
    try:
        doc = await asyncio.wait_for(
            _collection().find_one({"token_hash": key, "revoked_at": None}, {"user_id": 1, "token_id": 1}),
            timeout=LOOKUP_TIMEOUT_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001 - an unreachable store means "not verified", not a crash
        logger.warning("MCP token lookup failed: %s", exc)
        return None
    user = doc["user_id"] if doc else None
    if len(_CACHE) > 10_000:
        _CACHE.clear()
    _CACHE[key] = (user, now + CACHE_SECONDS)
    if doc and now - _TOUCHED.get(key, -1e9) > LAST_USED_EVERY_SECONDS:
        _TOUCHED[key] = now
        try:
            await _collection().update_one({"token_id": doc["token_id"]},
                                           {"$set": {"last_used_at": datetime.now(timezone.utc)}})
        except Exception as exc:  # noqa: BLE001 - last-used is a nicety
            logger.warning("MCP token last-used update failed: %s", exc)
    return user


def clear_cache() -> None:
    _CACHE.clear()
    _TOUCHED.clear()
