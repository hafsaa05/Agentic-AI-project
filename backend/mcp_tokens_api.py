"""HTTP endpoints behind the "Connect your AI" page and its admin view.

Users manage their own MCP tokens with their normal sign-in (the app JWT);
admins see and revoke everyone's. See backend/mcp_tokens.py for the store.
"""

from __future__ import annotations

import logging
import os

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend import mcp_submissions, mcp_tokens
from backend.admin_auth import require_admin
from backend.auth import decode_token

logger = logging.getLogger(__name__)
router = APIRouter()


class NewToken(BaseModel):
    name: str = Field(default="", max_length=200)


def _signed_in(request: Request) -> tuple[str, str]:
    """(user id, email) of the signed-in account, or 401."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in to manage your AI connections")
    try:
        payload = decode_token(auth[7:])
    except Exception:  # noqa: BLE001 - any bad/expired JWT is a 401
        raise HTTPException(status_code=401, detail="Your sign-in has expired; sign in again") from None
    user_id = str(payload.get("sub") or "")
    if not user_id:
        raise HTTPException(status_code=401, detail="Sign in to manage your AI connections")
    return user_id, str(payload.get("email") or "")


def _unavailable(exc: Exception) -> HTTPException:
    logger.warning("MCP token store unavailable: %s", exc)
    return HTTPException(status_code=503, detail="The token store is unreachable right now; try again shortly")


@router.get("/api/mcp/info")
async def mcp_info():
    """Whether this server takes remote MCP clients, and its limits (no secrets)."""
    return {
        "http_enabled": os.environ.get("MCP_HTTP_ENABLED", "true").strip().lower() == "true",
        "path": "/mcp",
        "max_tokens": mcp_tokens.MAX_ACTIVE_PER_USER,
        "lesson_limit_per_hour": int(os.environ.get("MCP_LESSON_LIMIT_PER_HOUR", "5") or 5),
        "trace_limit_per_minute": int(os.environ.get("MCP_TRACE_LIMIT_PER_MINUTE", "60") or 60),
    }


@router.get("/api/mcp/tokens")
async def my_tokens(request: Request):
    user_id, _ = _signed_in(request)
    try:
        return {"tokens": await mcp_tokens.list_for(user_id)}
    except Exception as exc:  # noqa: BLE001
        raise _unavailable(exc) from None


@router.post("/api/mcp/tokens")
async def create_token(request: Request, body: NewToken):
    """Create a token. The token itself is in this response only; it is never shown again."""
    user_id, email = _signed_in(request)
    try:
        token, row = await mcp_tokens.create(user_id, email, body.name)
    except mcp_tokens.TooManyTokens as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except Exception as exc:  # noqa: BLE001
        raise _unavailable(exc) from None
    row.pop("user_id", None)
    row.pop("user_email", None)
    return {"token": token, **row}


@router.delete("/api/mcp/tokens/{token_id}")
async def revoke_my_token(request: Request, token_id: str):
    user_id, _ = _signed_in(request)
    try:
        found = await mcp_tokens.revoke(token_id, user_id=user_id)
    except Exception as exc:  # noqa: BLE001
        raise _unavailable(exc) from None
    if not found:
        raise HTTPException(status_code=404, detail="No active token with that id on your account")
    return {"token_id": token_id, "revoked": True}


@router.get("/api/admin/mcp-tokens")
async def admin_tokens(request: Request):
    require_admin(request)
    try:
        return {"tokens": await mcp_tokens.list_all()}
    except Exception as exc:  # noqa: BLE001
        raise _unavailable(exc) from None


@router.post("/api/admin/mcp-tokens/{token_id}/revoke")
async def admin_revoke(request: Request, token_id: str):
    require_admin(request)
    try:
        found = await mcp_tokens.revoke(token_id)
    except Exception as exc:  # noqa: BLE001
        raise _unavailable(exc) from None
    if not found:
        raise HTTPException(status_code=404, detail="No active token with that id")
    return {"token_id": token_id, "revoked": True}


@router.get("/api/mcp/whoami")
async def whoami(request: Request):
    """Check an MCP token (sent as the bearer) without running an MCP call."""
    auth = request.headers.get("Authorization", "")
    token = auth[7:].strip() if auth.startswith("Bearer ") else ""
    user = await mcp_tokens.verify(token)
    if user is None:
        raise HTTPException(status_code=401, detail="That token is not valid (revoked, mistyped or never issued)")
    return {"valid": True}


@router.get("/api/mcp/my-lessons")
async def my_lessons(request: Request):
    """Lessons the signed-in user's AI clients made, with ids for board links."""
    user_id, _ = _signed_in(request)
    try:
        return {"lessons": await mcp_submissions.lessons_for(user_id)}
    except Exception as exc:  # noqa: BLE001
        raise _unavailable(exc) from None
