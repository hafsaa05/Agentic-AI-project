"""What every Sir Jee agent server does besides its own skill."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any, TypeVar
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, BeforeValidator, ConfigDict, ValidationError
from starlette.applications import Starlette

from backend.a2a_agents.protocol import SkillCall, SkillError, ensure_task_indexes

logger = logging.getLogger(__name__)

M = TypeVar("M", bound=BaseModel)


def _not_bool(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("must be a number, not true/false")  # noqa: TRY004 - pydantic needs ValueError
    return value


# A step index. "3" and 3.0 are accepted on purpose: A2A data parts carry every
# number as a float, so a strict int would refuse valid calls from generic clients.
StepIndex = Annotated[int, BeforeValidator(_not_bool)]


class SkillInput(BaseModel):
    """Base for skill inputs: an unknown field is an error, not silently dropped,
    so a caller never believes an option was honoured when it was ignored."""

    model_config = ConfigDict(extra="forbid")


def parse_input(model: type[M], call: SkillCall, *, text_field: str | None = None) -> M:
    """Validate a skill request. A plain-text request fills `text_field`."""
    payload = dict(call.payload)
    text = payload.pop("text", None)
    if text_field and text and not payload.get(text_field):
        payload[text_field] = text
    try:
        return model.model_validate(payload)
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ())) or "request"
        raise SkillError(f"Invalid {where}: {first.get('msg', 'bad value')}", status=400) from e


def clean_text(value: str) -> str:
    """The website's input rules (no HTML, profanity or prompt injection)."""
    from backend.security.sanitizer import sanitize_input

    try:
        return sanitize_input(value)
    except HTTPException as e:
        raise SkillError(str(e.detail), status=e.status_code) from e


def guard_outside_caller(call: SkillCall) -> None:
    """Outside agents share the MCP lesson budget: a few expensive runs per hour."""
    if call.trusted:
        return
    from mcp.server.mcpserver.exceptions import ToolError

    from backend.mcp_access import Caller, check_rate

    user = call.caller.removeprefix("user:")
    try:
        check_rate(Caller("http", user, True, call.caller), "lesson")
    except ToolError as e:
        raise SkillError(str(e), status=429) from e


def port_of(url: str) -> int:
    parts = urlsplit(url)
    return parts.port or (443 if parts.scheme == "https" else 80)


def agent_lifespan(
    name: str, extra: Callable[[], Awaitable[Any]] | None = None,
) -> Callable[[Starlette], Any]:
    """Indexes and caches an agent needs before its first task."""

    async def indexes() -> None:
        try:
            from backend.lesson_cache import ensure_indexes as ensure_cache_indexes

            await ensure_task_indexes()
            await ensure_cache_indexes()
        except Exception as e:  # noqa: BLE001 - Mongo down: tasks stay in memory
            logger.warning("[A2A] %s: could not create MongoDB indexes: %s", name, e)

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncGenerator[None]:
        # Indexes in the background: an unreachable database must not hold the
        # agent's port closed (an Atlas DNS timeout alone takes 20 s).
        background = asyncio.create_task(indexes())
        if extra is not None:
            try:
                await asyncio.wait_for(extra(), timeout=15)
            except Exception as e:  # noqa: BLE001
                logger.warning("[A2A] %s: startup step failed: %s", name, e)
        logger.info("[A2A] %s agent ready", name)
        try:
            yield
        finally:
            background.cancel()

    return lifespan
