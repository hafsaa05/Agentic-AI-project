"""Expose saved lessons to the authenticated MCP caller.

Their account id comes from MCP_USER_ID, defaulting to anonymous. Only anonymous
sessions and that account's own sessions are readable, as in the web app.
HTTP uses the token's account or the anonymous account.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Callable

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ResourceNotFoundError

from backend import history_store
from backend.mcp_access import caller_from

logger = logging.getLogger(__name__)

HISTORY_TIMEOUT_SECONDS = 5.0
_SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


def lesson_summary(doc: dict, *, full: bool) -> dict:
    result = {key: doc.get(key) for key in
              ("session_id", "topic", "language", "created_at", "quiz_results")}
    result["transcript"] = doc.get("transcript", [])
    if full:
        result["canvas_steps"] = doc.get("canvas_steps")
    return result


def register(server: MCPServer, *, user_id_provider: Callable[[], str] | None = None) -> None:
    async def read_lesson(session_id: str, ctx: Context, *, full: bool) -> str:
        if _SESSION_ID.fullmatch(session_id) is None:
            raise ResourceNotFoundError("no saved lesson with that id")
        try:
            doc = await history_store.get_session(
                session_id, user_id_provider() if user_id_provider is not None else caller_from(ctx).user_id,
                timeout_seconds=HISTORY_TIMEOUT_SECONDS,
            )
        except history_store.SessionNotFound:
            raise ResourceNotFoundError("no saved lesson with that id") from None
        except history_store.SessionForbidden:
            raise ResourceError("that lesson belongs to another account") from None
        except Exception:
            logger.warning("Lesson history database lookup failed")
            raise ResourceError("the lesson history database is not reachable right now") from None
        return json.dumps(lesson_summary(doc, full=full), ensure_ascii=False, indent=1, default=str)

    @server.resource("lesson://{session_id}", mime_type="application/json")
    async def lesson(session_id: str, ctx: Context) -> str:
        """Read a saved lesson without its canvas steps."""
        return await read_lesson(session_id, ctx, full=False)

    @server.resource("lesson://{session_id}/full", mime_type="application/json")
    async def full_lesson(session_id: str, ctx: Context) -> str:
        """Read a saved lesson including its canvas steps."""
        return await read_lesson(session_id, ctx, full=True)
