"""The A2A plumbing the three Sir Jee agents share.

Server side:
  * `build_card`      : an agent card (name, skills, streaming, bearer auth).
  * `SkillExecutor`   : runs one JSON skill per A2A task. It publishes the task,
                        relays progress as `working` status updates, attaches the
                        result as an artifact and ends `completed`, `failed`,
                        `rejected` or `canceled`.
  * `MongoTaskStore`  : keeps tasks for tasks/get and tasks/list across restarts.
  * `make_agent_app`  : a Starlette app serving the card and the JSON-RPC endpoint,
                        behind `A2AAuth`.

Client side:
  * `call_agent`      : sends one skill request, streams the progress back to a
                        callback and returns the artifact.

Payloads travel as JSON in text parts (media type application/json), not as
A2A data parts. Data parts are protobuf Structs, which turn every integer into
a float, and the lesson format indexes steps and scenes by integer.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx
from a2a.client import (
    A2ACardResolver,
    A2AClientError,
    A2AClientTimeoutError,
    ClientConfig,
    create_client,
)
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.context import ServerCallContext
from a2a.server.events import EventQueue
from a2a.server.owner_resolver import resolve_user_scope
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskStore, TaskUpdater
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentProvider,
    AgentSkill,
    HTTPAuthSecurityScheme,
    ListTasksRequest,
    ListTasksResponse,
    Message,
    Part,
    Role,
    SecurityRequirement,
    SecurityScheme,
    SendMessageRequest,
    StringList,
    Task,
    TaskState,
    TaskStatus,
)
from google.protobuf.json_format import MessageToDict, MessageToJson, Parse
from starlette.applications import Starlette
from starlette.authentication import AuthCredentials, AuthenticationBackend, SimpleUser
from starlette.middleware import Middleware
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.requests import HTTPConnection, Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from backend import config

logger = logging.getLogger(__name__)

JSON = "application/json"
AGENT_CARD_PATH = "/.well-known/agent-card.json"
PROTOCOL_VERSION = "1.0"
INTERNAL_USER = "sirjee-internal"
LOCAL_USER = "local"
LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}
TERMINAL = {
    TaskState.TASK_STATE_COMPLETED,
    TaskState.TASK_STATE_FAILED,
    TaskState.TASK_STATE_CANCELED,
    TaskState.TASK_STATE_REJECTED,
}


# ── JSON in parts ─────────────────────────────────────────────────────────────

def is_json(media_type: str) -> bool:
    """application/json, with or without parameters such as charset."""
    return media_type.split(";", 1)[0].strip().lower() == JSON


def json_part(obj: Any) -> Part:
    return Part(text=json.dumps(obj, ensure_ascii=False), media_type=JSON)


def read_payload(parts: Any) -> dict[str, Any]:
    """The request a message carries: its first JSON object, else its text.

    A plain-text message (what a generic A2A client sends) becomes
    {"text": ...}, so each agent can treat it as its main input.
    """
    texts: list[str] = []
    for part in parts or []:
        if part.HasField("data"):
            value = MessageToDict(part.data)
            if isinstance(value, dict):
                return value
        if part.text:
            if is_json(part.media_type) or part.text.lstrip().startswith("{"):
                try:
                    value = json.loads(part.text)
                except ValueError:
                    value = None
                if isinstance(value, dict):
                    return value
            texts.append(part.text.strip())
    text = "\n".join(t for t in texts if t)
    return {"text": text} if text else {}


def read_json(parts: Any) -> dict[str, Any] | None:
    """The first JSON object in some parts, or None."""
    for part in parts or []:
        if part.text and is_json(part.media_type):
            try:
                value = json.loads(part.text)
            except ValueError:
                continue
            if isinstance(value, dict):
                return value
    return None


def message_text(message: Message | None) -> str:
    if message is None:
        return ""
    return "\n".join(p.text for p in message.parts if p.text and not is_json(p.media_type)).strip()


# ── Agent card ────────────────────────────────────────────────────────────────

def build_card(
    *, name: str, description: str, url: str, skills: list[AgentSkill], version: str = "1.0.0",
) -> AgentCard:
    return AgentCard(
        name=name,
        description=description,
        version=version,
        supported_interfaces=[
            AgentInterface(url=url.rstrip("/") + "/", protocol_binding="JSONRPC", protocol_version=PROTOCOL_VERSION)
        ],
        provider=AgentProvider(organization="Sir Jee AI", url="https://sirjee.ai"),
        capabilities=AgentCapabilities(streaming=True, push_notifications=False),
        security_schemes={
            "bearer": SecurityScheme(
                http_auth_security_scheme=HTTPAuthSecurityScheme(
                    scheme="Bearer",
                    description="The Sir Jee agent token, or a personal token from the Connect your AI page.",
                )
            )
        },
        security_requirements=[SecurityRequirement(schemes={"bearer": StringList()})],
        default_input_modes=[JSON, "text/plain"],
        default_output_modes=[JSON],
        skills=skills,
    )


def skill(id: str, name: str, description: str, tags: list[str], examples: list[str]) -> AgentSkill:
    return AgentSkill(
        id=id, name=name, description=description, tags=tags, examples=examples,
        input_modes=[JSON, "text/plain"], output_modes=[JSON],
    )


# ── Auth ──────────────────────────────────────────────────────────────────────

# Wrong tokens from one address: after BAD_TOKEN_LIMIT inside BAD_TOKEN_WINDOW
# seconds the address is refused without looking its tokens up, so nobody can
# guess personal tokens against the database at full speed.
BAD_TOKEN_LIMIT = 20
BAD_TOKEN_WINDOW = 60.0
_bad_tokens: dict[str, list[float]] = {}


def _recent_failures(host: str, now: float) -> list[float]:
    hits = [t for t in _bad_tokens.get(host, ()) if now - t < BAD_TOKEN_WINDOW]
    if hits:
        _bad_tokens[host] = hits
    else:
        _bad_tokens.pop(host, None)
    return hits


def locked_out(host: str) -> bool:
    return len(_recent_failures(host, time.monotonic())) >= BAD_TOKEN_LIMIT


def _note_bad_token(host: str) -> None:
    now = time.monotonic()
    hits = _recent_failures(host, now)
    hits.append(now)
    _bad_tokens[host] = hits
    if len(_bad_tokens) > 10_000:  # a spray from many addresses: forget the oldest
        for stale in list(_bad_tokens)[:5_000]:
            _bad_tokens.pop(stale, None)
    if len(hits) in (1, BAD_TOKEN_LIMIT):
        # Never the token itself: just who, and how often.
        logger.warning("[A2A] rejected token from %s (%d in the last minute)", host or "?", len(hits))


class A2AAuth(AuthenticationBackend):
    """Who is calling an agent.

    * The shared A2A_TOKEN: another Sir Jee agent or the website (trusted).
    * A personal token from the Connect your AI page, or an MCP_API_TOKENS entry:
      an outside AI agent acting for that account (rate limited).
    * No token, from this machine, while A2A_TOKEN is unset: local development.
    Anyone else is unauthenticated, and only the agent card answers them.
    """

    async def authenticate(self, conn: HTTPConnection):
        header = conn.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        token = token.strip() if scheme.lower() == "bearer" else ""
        if token and config.A2A_TOKEN and hmac.compare_digest(token.encode(), config.A2A_TOKEN.encode()):
            return AuthCredentials(["a2a", "trusted"]), SimpleUser(INTERNAL_USER)
        host = conn.client.host if conn.client else ""
        if token:
            from backend import mcp_access, mcp_tokens

            if locked_out(host):
                return None
            user = mcp_access.token_user(header) or await mcp_tokens.verify(token)
            if user:
                return AuthCredentials(["a2a"]), SimpleUser(f"user:{user}")
            _note_bad_token(host)
            return None
        if not config.A2A_TOKEN and host in LOOPBACK:
            return AuthCredentials(["a2a", "trusted"]), SimpleUser(LOCAL_USER)
        return None


def is_trusted(context: ServerCallContext | None) -> bool:
    if context is None:
        return False
    name = context.user.user_name
    return name in (INTERNAL_USER, LOCAL_USER)


class _RequireAuth:
    """Pure-ASGI gate: the agent card is public, everything else needs a caller.

    Pure ASGI rather than BaseHTTPMiddleware so SSE streams are not buffered.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope.get("path") != AGENT_CARD_PATH and scope.get("path") != "/health":
            user = scope.get("user")
            if user is None or not getattr(user, "is_authenticated", False):
                client = scope.get("client")
                if client and locked_out(client[0]):
                    response = JSONResponse(
                        {"error": "Too many wrong tokens from this address. Try again in a minute."},
                        status_code=429,
                        headers={"Retry-After": str(int(BAD_TOKEN_WINDOW))},
                    )
                    await response(scope, receive, send)
                    return
                response = JSONResponse(
                    {"error": "Send a Sir Jee agent token as Authorization: Bearer <token>."},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


# ── Task store ────────────────────────────────────────────────────────────────

MONGO_TIMEOUT = 3.0


async def _bounded(coro: Any) -> Any:
    return await asyncio.wait_for(coro, timeout=MONGO_TIMEOUT)


class MongoTaskStore(TaskStore):
    """Tasks in memory for speed, copied to Mongo so tasks/get survives restarts.

    Mongo is best-effort and never in the task's path: a copy is written in the
    background whenever a task changes state (not on every progress line), and
    after a failed write Mongo is left alone for MONGO_RETRY_SECONDS. With Mongo
    down the agent works from memory and only loses tasks across a restart.
    Memory keeps the newest MEMORY_TASKS tasks; older ones are read back from Mongo.
    """

    MEMORY_TASKS = 200
    MONGO_RETRY_SECONDS = 60.0
    HISTORY_KEPT = 20

    def __init__(self, agent: str, collection: Any = None) -> None:
        self.agent = agent
        self.memory = InMemoryTaskStore()
        self._collection = collection
        self._persisted_state: dict[str, int] = {}
        self._order: list[tuple[str, ServerCallContext]] = []
        self._writes: set[asyncio.Task] = set()
        # The newest write per task: each write waits for the one before it, so
        # copies reach Mongo in state order and "working" never lands after "completed".
        self._last_write: dict[str, asyncio.Task] = {}
        self._mongo_down_until = 0.0

    def _col(self) -> Any:
        if self._collection is None:
            from backend.database import a2a_tasks

            self._collection = a2a_tasks
        return self._collection

    def _id(self, task_id: str, context: ServerCallContext) -> str:
        return f"{self.agent}:{resolve_user_scope(context)}:{task_id}"

    def _mongo_ok(self) -> bool:
        return time.monotonic() >= self._mongo_down_until

    def _mongo_failed(self, what: str, e: Exception) -> None:
        self._mongo_down_until = time.monotonic() + self.MONGO_RETRY_SECONDS
        logger.warning("[A2A] %s: %s failed (%s); using memory only for %.0fs",
                       self.agent, what, type(e).__name__, self.MONGO_RETRY_SECONDS)

    async def _remember(self, task: Task, context: ServerCallContext) -> str:
        """Keep a task in memory, counted against MEMORY_TASKS."""
        key = self._id(task.id, context)
        if key not in self._persisted_state:
            self._order.append((task.id, context))
            self._persisted_state[key] = -1
            await self._evict()
        await self.memory.save(task, context)
        return key

    async def save(self, task: Task, context: ServerCallContext) -> None:
        key = await self._remember(task, context)
        if self._persisted_state.get(key) == task.status.state:
            return  # a progress line inside the same state: nothing new to keep
        if not self._mongo_ok():
            return  # not marked as kept, so the next save of this task tries again
        self._persisted_state[key] = task.status.state
        copy = Task()
        copy.CopyFrom(task)  # this state, not whatever the task is when the write runs
        write = asyncio.create_task(self._write(copy, context, self._last_write.get(key)))
        self._last_write[key] = write
        self._writes.add(write)

        def done(t: asyncio.Task) -> None:
            self._writes.discard(t)
            if self._last_write.get(key) is t:
                del self._last_write[key]
        write.add_done_callback(done)

    async def _write(self, copy: Task, context: ServerCallContext, after: asyncio.Task | None = None) -> None:
        if after is not None:
            await asyncio.gather(after, return_exceptions=True)
        task = copy
        if len(copy.history) > self.HISTORY_KEPT:
            # Progress lines pile up in the history; the request and the last
            # few updates are what a later tasks/get needs.
            kept = [copy.history[0], *copy.history[-(self.HISTORY_KEPT - 1):]]
            del copy.history[:]
            copy.history.extend(kept)
        try:
            await _bounded(self._col().replace_one(
                {"_id": self._id(task.id, context)},
                {
                    "_id": self._id(task.id, context),
                    "agent": self.agent,
                    "owner": resolve_user_scope(context),
                    "task_id": task.id,
                    "context_id": task.context_id,
                    "state": TaskState.Name(task.status.state),
                    "task": MessageToJson(copy),
                    "updated_at": datetime.now(timezone.utc),
                },
                upsert=True,
            ))
        except Exception as e:  # noqa: BLE001 - persistence is best-effort
            # Forget what was kept, so the next save of this task writes it again.
            key = self._id(task.id, context)
            if key in self._persisted_state:  # unless evicted meanwhile
                self._persisted_state[key] = -1
            self._mongo_failed(f"saving task {task.id[:8]}", e)

    async def _evict(self) -> None:
        while len(self._order) > self.MEMORY_TASKS:
            task_id, context = self._order.pop(0)
            self._persisted_state.pop(self._id(task_id, context), None)
            await self.memory.delete(task_id, context)

    async def flush(self) -> None:
        """Wait for pending Mongo writes (tests and shutdown)."""
        if self._writes:
            await asyncio.gather(*self._writes, return_exceptions=True)

    async def get(self, task_id: str, context: ServerCallContext) -> Task | None:
        task = await self.memory.get(task_id, context)
        if task is not None or not self._mongo_ok():
            return task
        try:
            doc = await _bounded(self._col().find_one({"_id": self._id(task_id, context)}))
        except Exception as e:  # noqa: BLE001
            self._mongo_failed("task lookup", e)
            return None
        if not doc:
            return None
        try:
            task = Parse(doc["task"], Task())
        except Exception as e:  # noqa: BLE001 - a corrupt copy is a miss, not a crashed request
            logger.warning("[A2A] %s: stored task %s is unreadable (%s)", self.agent, task_id[:8], e)
            return None
        await self._remember(task, context)
        self._persisted_state[self._id(task.id, context)] = task.status.state  # already in Mongo
        return task

    async def list(self, params: ListTasksRequest, context: ServerCallContext) -> ListTasksResponse:
        # Load this owner's recent tasks from Mongo into memory, then let the SDK's
        # in-memory store do the filtering and cursor paging exactly as specified.
        if not self._mongo_ok():
            return await self.memory.list(params, context)
        try:
            docs = await _bounded(self._col().find(
                {"agent": self.agent, "owner": resolve_user_scope(context)}
            ).sort("updated_at", -1).limit(self.MEMORY_TASKS).to_list(self.MEMORY_TASKS))
            # Oldest first, so memory's own eviction drops the oldest if it must.
            for doc in reversed(docs):
                if await self.memory.get(doc["task_id"], context) is None:
                    try:
                        task = Parse(doc["task"], Task())
                    except Exception:  # noqa: BLE001, S112 - skip a corrupt copy, list the rest
                        continue
                    await self._remember(task, context)
                    self._persisted_state[self._id(task.id, context)] = task.status.state
        except Exception as e:  # noqa: BLE001
            self._mongo_failed("task listing", e)
        return await self.memory.list(params, context)

    async def delete(self, task_id: str, context: ServerCallContext) -> None:
        await self.memory.delete(task_id, context)
        key = self._id(task_id, context)
        if self._persisted_state.pop(key, None) is not None:
            self._order = [(t, c) for t, c in self._order if self._id(t, c) != key]
        if not self._mongo_ok():
            return
        try:
            await _bounded(self._col().delete_one({"_id": self._id(task_id, context)}))
        except Exception as e:  # noqa: BLE001
            self._mongo_failed("task delete", e)


async def ensure_task_indexes() -> None:
    from backend.database import a2a_tasks

    await a2a_tasks.create_index([("agent", 1), ("owner", 1), ("updated_at", -1)])
    if config.A2A_TASK_TTL_DAYS > 0:
        await a2a_tasks.create_index("updated_at", expireAfterSeconds=config.A2A_TASK_TTL_DAYS * 86400,
                                     name="updated_at_ttl")


# ── Executor ──────────────────────────────────────────────────────────────────

Emit = Callable[[dict], None]


@dataclass
class SkillCall:
    """One skill request, as a handler sees it."""

    skill: str
    payload: dict[str, Any]
    emit: Emit
    task_id: str
    context_id: str
    caller: str
    trusted: bool


Handler = Callable[[SkillCall], Awaitable[dict[str, Any]]]


class SkillError(Exception):
    """A request the agent will not or cannot do, with an HTTP-like status."""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


class _Relay:
    """Turns sync progress callbacks into ordered A2A `working` updates."""

    def __init__(self, updater: TaskUpdater) -> None:
        self.updater = updater
        self.queue: asyncio.Queue[dict | None] = asyncio.Queue()
        self.pump = asyncio.create_task(self._run())

    def emit(self, event: dict) -> None:
        self.queue.put_nowait(event)

    async def _run(self) -> None:
        while (event := await self.queue.get()) is not None:
            try:
                await self.updater.update_status(
                    TaskState.TASK_STATE_WORKING,
                    message=self.updater.new_agent_message([json_part({"progress": event})]),
                )
            except Exception as e:  # noqa: BLE001
                logger.debug("[A2A] progress relay dropped an event: %s", e)

    async def close(self) -> None:
        self.queue.put_nowait(None)
        await self.pump


class SkillExecutor(AgentExecutor):
    """Runs one skill per A2A task.

    The request is a JSON object; its "skill" key picks the handler (the first
    one is the default, so a plain-text message reaches it as {"text": ...}).
    """

    def __init__(self, agent: str, handlers: Mapping[str, Handler]) -> None:
        self.agent = agent
        self.handlers = dict(handlers)
        self.default = next(iter(self.handlers))
        self._running: dict[str, asyncio.Task] = {}

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task_id, context_id = context.task_id or str(uuid.uuid4()), context.context_id or str(uuid.uuid4())
        if context.current_task is None:
            await event_queue.enqueue_event(Task(
                id=task_id, context_id=context_id,
                status=TaskStatus(state=TaskState.TASK_STATE_SUBMITTED),
                history=[context.message] if context.message else [],
            ))
        updater = TaskUpdater(event_queue, task_id, context_id)
        payload = read_payload(context.message.parts if context.message else [])
        name = str(payload.pop("skill", "") or self.default)
        handler = self.handlers.get(name)
        if handler is None:
            why = f"Unknown skill {name!r}. This agent offers: {', '.join(self.handlers)}."
            await updater.reject(updater.new_agent_message([Part(text=why), json_part({"error": why, "status": 400})]))
            return

        await updater.start_work()
        relay = _Relay(updater)
        call = SkillCall(
            skill=name, payload=payload, emit=relay.emit, task_id=task_id, context_id=context_id,
            caller=context.call_context.user.user_name if context.call_context else "",
            trusted=is_trusted(context.call_context),
        )
        t0 = time.time()
        logger.info("[A2A] %s.%s task %s started for %s", self.agent, name, task_id[:8], call.caller or "?")
        self._running[task_id] = asyncio.current_task()  # type: ignore[assignment]
        try:
            result = await handler(call)
        except asyncio.CancelledError:
            await relay.close()
            logger.info("[A2A] %s.%s task %s canceled", self.agent, name, task_id[:8])
            await updater.cancel()
            return
        except SkillError as e:
            await relay.close()
            logger.info("[A2A] %s.%s task %s refused: %s", self.agent, name, task_id[:8], e)
            await updater.failed(updater.new_agent_message([
                Part(text=str(e)), json_part({"error": str(e), "status": e.status}),
            ]))
            return
        except Exception as e:
            await relay.close()
            logger.exception("[A2A] %s.%s task %s failed", self.agent, name, task_id[:8])
            # Crash details (provider errors, URLs, stack hints) stay in the log for
            # outside callers; Sir Jee's own agents and the website get the message.
            why = (f"{self.agent} failed: {e}" if call.trusted
                   else f"The {self.agent} agent hit an internal error. Reference: task {task_id}.")
            await updater.failed(updater.new_agent_message([
                Part(text=why), json_part({"error": why, "status": 500}),
            ]))
            return
        finally:
            self._running.pop(task_id, None)

        await relay.close()
        await updater.add_artifact([json_part(result)], name=name)
        await updater.complete()
        logger.info("[A2A] %s.%s task %s completed in %.1fs", self.agent, name, task_id[:8], time.time() - t0)

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        running = self._running.get(context.task_id or "")
        if running is not None and not running.done():
            running.cancel()
            return
        # Nothing of ours is running it any more; still move the task to canceled.
        updater = TaskUpdater(event_queue, context.task_id or "", context.context_id or "")
        await updater.cancel()


# ── App ───────────────────────────────────────────────────────────────────────

def make_agent_app(
    *,
    agent: str,
    card: AgentCard,
    executor: AgentExecutor,
    task_store: TaskStore | None = None,
    lifespan: Callable[[Starlette], AbstractAsyncContextManager[None]] | None = None,
) -> Starlette:
    store = task_store or MongoTaskStore(agent)
    handler = DefaultRequestHandler(agent_executor=executor, task_store=store, agent_card=card)

    @asynccontextmanager
    async def run(app: Starlette) -> AsyncGenerator[None]:
        if lifespan is None:
            yield
        else:
            async with lifespan(app):
                yield
        # Shutting down: the last state changes (often "completed") may still be
        # on their way to Mongo; give them a moment so tasks/get finds them later.
        flush = getattr(store, "flush", None)
        if flush is not None:
            try:
                await asyncio.wait_for(flush(), timeout=5)
            except Exception as e:  # noqa: BLE001
                logger.warning("[A2A] %s: task copies not saved at shutdown: %s", agent, e)

    async def health(_request: Request) -> Response:
        return JSONResponse({"agent": agent, "ok": True})

    return Starlette(
        routes=[
            Route("/health", health),
            *create_agent_card_routes(card, card_url=AGENT_CARD_PATH),
            *create_jsonrpc_routes(handler, "/", enable_v0_3_compat=True),
        ],
        middleware=[
            Middleware(AuthenticationMiddleware, backend=A2AAuth()),
            Middleware(_RequireAuth),
        ],
        lifespan=run,
    )


# ── Client ────────────────────────────────────────────────────────────────────

class AgentUnreachable(Exception):
    """The agent did not answer at all (not running, wrong address, timed out)."""


class AgentTaskFailed(Exception):
    """The agent answered and the task ended without a result."""

    def __init__(self, message: str, status: int = 500, state: str = "failed") -> None:
        super().__init__(message)
        self.status = status
        self.state = state


_down_until: dict[str, float] = {}

# URL prefix -> transport, for running several agents in one process (tests
# mount each agent's ASGI app at its URL). Empty in normal running.
http_mounts: dict[str, httpx.AsyncBaseTransport] = {}


def marked_down(url: str) -> bool:
    return _down_until.get(url, 0.0) > time.monotonic()


def mark_down(url: str) -> None:
    _down_until[url] = time.monotonic() + config.A2A_DOWN_SECONDS


# Agent cards seen recently, so a call does not re-read the card every time.
CARD_TTL_SECONDS = 300.0
_cards: dict[str, tuple[float, AgentCard]] = {}


async def _card_for(url: str, http: httpx.AsyncClient) -> AgentCard:
    hit = _cards.get(url)
    if hit is not None and time.monotonic() - hit[0] < CARD_TTL_SECONDS:
        return hit[1]
    card = await A2ACardResolver(http, url).get_agent_card(http_kwargs={"headers": auth_headers()})
    _cards[url] = (time.monotonic(), card)
    return card


def _is_connect_failure(e: BaseException) -> bool:
    """Was this a failure to connect at all (as opposed to a call that broke)?"""
    seen: set[int] = set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
            return True
        e = e.__cause__ or e.__context__
    return False


def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {config.A2A_TOKEN}"} if config.A2A_TOKEN else {}


async def call_agent(
    url: str,
    skill_name: str,
    payload: dict[str, Any],
    *,
    on_progress: Emit | None = None,
    timeout: float = 600.0,
    http: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Run one skill on a remote agent and return its JSON artifact.

    Progress events the agent relays are passed to `on_progress` as they arrive.
    Raises AgentUnreachable when the agent cannot be reached at all (callers fall
    back to in-process work) and AgentTaskFailed when it ran and failed.
    """
    own = http is None
    client_http = http or httpx.AsyncClient(
        headers=auth_headers(),
        timeout=httpx.Timeout(timeout, connect=3.0),
        mounts=dict(http_mounts) or None,
    )
    try:
        try:
            card = await _card_for(url, client_http)
            client = await create_client(card, client_config=ClientConfig(httpx_client=client_http, streaming=True))
        except Exception as e:
            _cards.pop(url, None)
            raise AgentUnreachable(f"{url}: {e}") from e

        message = Message(
            message_id=str(uuid.uuid4()),
            role=Role.ROLE_USER,
            parts=[json_part({"skill": skill_name, **payload})],
        )
        result: dict[str, Any] | None = None
        final_state = None
        final_message: Message | None = None
        try:
            async for item in client.send_message(SendMessageRequest(message=message)):
                kind = item.WhichOneof("payload") if hasattr(item, "WhichOneof") else None
                if kind == "status_update":
                    status = item.status_update.status
                    if status.HasField("message"):
                        data = read_json(status.message.parts)
                        if data and "progress" in data and on_progress is not None:
                            try:
                                on_progress(data["progress"])
                            except Exception:
                                logger.debug("[A2A] progress sink raised", exc_info=True)
                    if status.state in TERMINAL:
                        final_state, final_message = status.state, status.message
                elif kind == "artifact_update":
                    data = read_json(item.artifact_update.artifact.parts)
                    if data is not None:
                        result = data
                elif kind == "task":
                    task = item.task
                    for artifact in task.artifacts:
                        data = read_json(artifact.parts)
                        if data is not None:
                            result = data
                    if task.status.state in TERMINAL:
                        final_state, final_message = task.status.state, task.status.message
        except (A2AClientTimeoutError, httpx.TimeoutException) as e:
            if _is_connect_failure(e):
                _cards.pop(url, None)
                raise AgentUnreachable(f"{url}: {e}") from e
            raise AgentTaskFailed(f"{url} did not finish within {timeout:.0f}s", status=504, state="timeout") from e
        except (A2AClientError, httpx.HTTPError) as e:
            # Not running any more (restarted since its card was read), a dropped
            # stream, or an HTTP error such as a token the agent does not accept.
            # None of these is the caller's fault: 502, so hops fall back in-process.
            _cards.pop(url, None)
            if _is_connect_failure(e):
                raise AgentUnreachable(f"{url}: {e}") from e
            raise AgentTaskFailed(f"{url}: {e}", status=502, state="lost") from e

        if final_state == TaskState.TASK_STATE_COMPLETED and result is not None:
            return result
        info = read_json(final_message.parts) if final_message is not None else None
        status_code = int((info or {}).get("status") or 500)
        text = (info or {}).get("error") or message_text(final_message) or "the agent returned no result"
        state = TaskState.Name(final_state).removeprefix("TASK_STATE_").lower() if final_state is not None else "unknown"
        raise AgentTaskFailed(str(text), status=status_code, state=state)
    finally:
        if own:
            await client_http.aclose()


async def fetch_card(url: str) -> dict[str, Any]:
    """The agent's card as plain JSON (for health checks and the launcher)."""
    async with httpx.AsyncClient(timeout=5.0) as http:
        r = await http.get(url.rstrip("/") + AGENT_CARD_PATH)
        r.raise_for_status()
        return r.json()
