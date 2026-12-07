"""Resolve MCP callers and enforce local rolling call budgets.

Read environment settings per request so token rotation needs no module reload.
Stdio remains trusted and unlimited. HTTP lesson calls require a valid token.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import math
import os
import threading
import time
from collections import deque
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable, Literal, Mapping

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError


logger = logging.getLogger(__name__)
_LOCK = threading.Lock()
_WINDOWS: dict[tuple[str, str], deque[float]] = {}


@dataclass(frozen=True)
class Caller:
    transport: Literal["stdio", "http"]
    user_id: str
    authenticated: bool
    key: str


def configured_tokens() -> list[tuple[str, str]]:
    """Parse token identities, ignoring weak secrets without printing them."""
    tokens = []
    for entry in os.environ.get("MCP_API_TOKENS", "").split(","):
        if not entry.strip():
            continue
        token, _, user_id = entry.partition("=")
        token, user_id = token.strip(), user_id.strip()
        if len(token) < 16:
            logger.warning("An MCP API token was ignored because it has fewer than 16 characters")
            continue
        user_id = user_id or "mcp:" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:6]
        tokens.append((token, user_id))
    return tokens


def token_user(authorization: str) -> str | None:
    """Compare a bearer credential with every configured token."""
    parts = authorization.split()
    candidate = parts[1] if len(parts) == 2 and parts[0].lower() == "bearer" else ""
    user = None
    for token, user_id in configured_tokens():
        if hmac.compare_digest(candidate.encode("utf-8"), token.encode("utf-8")):
            user = user_id
    return user


# The website origin an HTTP call came in on, for board links when
# PUBLIC_APP_URL is not set (a same-origin deploy serves the board at /lesson/).
SITE_BASE: ContextVar[str] = ContextVar("mcp_site_base", default="")


def _site_base(ctx: Context, headers: Mapping[str, str]) -> str:
    """https://host of this HTTP call, honouring a proxy's X-Forwarded-* headers."""
    lower = {name.lower(): value for name, value in headers.items()}
    host = (lower.get("x-forwarded-host") or lower.get("host") or "").split(",")[0].strip()
    if not host or any(c in host for c in "/\ @"):
        return ""
    proto = (lower.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if proto not in ("http", "https"):
        request = getattr(ctx.request_context, "request", None)
        proto = getattr(getattr(request, "url", None), "scheme", "") or "https"
    return f"{proto}://{host}"


def caller_from(ctx: Context | None) -> Caller:
    """Use HTTP credentials or the trusted stdio account, never a claimed user header."""
    headers: Mapping[str, str] | None = ctx.headers if ctx is not None else None
    if headers is not None and ctx is not None:
        try:
            SITE_BASE.set(_site_base(ctx, headers))
        except Exception:  # noqa: BLE001 - a link is optional
            SITE_BASE.set("")
    if headers is None:
        return Caller("stdio", os.environ.get("MCP_USER_ID") or "anonymous", True, "stdio")
    authorization = next((value for name, value in headers.items() if name.lower() == "authorization"), "")
    user = token_user(authorization)
    if user is not None:
        return Caller("http", user, True, user)
    # A personal token from the "Connect your AI" page, verified by the HTTP
    # middleware (backend/mcp_http.py), which strips any client-sent copy of this header.
    account = next((value for name, value in headers.items() if name.lower() == "x-sirjee-mcp-user"), "")
    if authorization and account:
        return Caller("http", account, True, "user:" + account)
    request = ctx.request_context.request
    client = getattr(request, "client", None)
    ip = client.host if client is not None else "unknown"
    return Caller("http", "anonymous", False, "ip:" + ip)


def check_rate(
    caller: Caller, bucket: Literal["trace", "lesson"], *, clock: Callable[[], float] | None = None,
) -> None:
    """Consume one call in a sliding window, or return a retry delay."""
    if caller.transport == "stdio":
        return
    if bucket == "trace":
        setting, default, seconds, unit = "MCP_TRACE_LIMIT_PER_MINUTE", 60, 60, "minute"
    else:
        setting, default, seconds, unit = "MCP_LESSON_LIMIT_PER_HOUR", 5, 3600, "hour"
    try:
        limit = max(1, int(os.environ.get(setting, str(default))))
    except ValueError:
        limit = default
    now = (clock or time.monotonic)()
    with _LOCK:
        # Drop expired callers too, so inactive clients do not accumulate forever.
        for key, calls in list(_WINDOWS.items()):
            window = 60 if key[0] == "trace" else 3600
            while calls and calls[0] <= now - window:
                calls.popleft()
            if not calls:
                del _WINDOWS[key]
        calls = _WINDOWS.setdefault((bucket, caller.key), deque())
        if len(calls) >= limit:
            retry = max(1, math.ceil(calls[0] + seconds - now))
            raise ToolError(
                f"rate limit reached: {limit} per {unit} for {bucket} calls; try again in {retry} s"
            )
        calls.append(now)


def reset_limits() -> None:
    """Clear process-local call windows."""
    with _LOCK:
        _WINDOWS.clear()


def require_lesson_access(caller: Caller) -> None:
    if caller.transport == "http" and not caller.authenticated:
        raise ToolError(
            "generate_lesson and make_quiz need an API token on this server "
            "(Authorization: Bearer <token>)"
        )
