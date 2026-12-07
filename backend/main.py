"""Sir Jee FastAPI backend — health check, lesson generation, voice WebSocket, admin stats, + static file serving."""

import asyncio
import contextlib
import json
import logging
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route
from starlette.exceptions import HTTPException as StarletteHTTPException
from google.adk.agents.live_request_queue import LiveRequestQueue
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel
from slowapi.errors import RateLimitExceeded

from backend.admin_auth import require_admin
from backend.auth import create_token, decode_token, hash_password, verify_password
from backend.config import (
    ANTHROPIC_API_KEY,
    ANTHROPIC_MODEL,
    ANTHROPIC_WORKSPACE_ID,
    GLYPH_SYNTH_AUTO_PUBLISH,
    GLYPH_SYNTH_DAILY_LIMIT,
    GLYPH_SYNTH_ENABLED,
    LESSON_CACHE_ENABLED,
    LOG_FILE,
    NARRATION_TTS_ENABLED,
    RECAPTCHA_ENABLED,
    REPLAY_RETENTION_DAYS,
)
from backend.fallback_llm import CHAIN as LLM_CHAIN
from backend import config, glyph_queue, glyph_store, google_auth, history_store, mcp_submissions, mcp_tokens
from backend.a2a_agents import hops as a2a_hops
from backend.database import chat_history as chat_history_col
from backend.database import replay_chunks as replay_chunks_col
from backend.database import replay_sessions as replay_sessions_col
from backend.database import usage_events as usage_events_col
from backend.database import users as users_col
from backend.lesson_cache import ensure_indexes as ensure_cache_indexes
from backend.lesson_cache import shared_lesson_ids
from backend.live_figure_api import router as live_figure_router
from backend.narration_api import router as narration_router
from backend.narration_store import ensure_indexes as ensure_narration_indexes
from backend.lesson_generator import (
    is_key_exhausted_error,
    is_model_wide_error,
)
from backend.middleware.cors import setup_cors
from backend.mcp_http import ExactMountPath, build_mcp_http_app
from backend.mcp_server import server as mcp_server_instance
from backend.lesson_api import router as lesson_router
from backend.middleware.rate_limiter import (
    GENERATE_LESSON_LIMIT,
    limiter,
    rate_limit_exceeded_handler,
)
from backend.models.requests import GoogleLoginRequest, LessonRequest, LoginRequest, SaveHistoryRequest, SignupRequest
from backend.observability import create_trace, flush as flush_traces
from backend.observability import trace_agent_call
from backend.mcp_tokens_api import router as mcp_tokens_router
from backend.replay_api import router as replay_router
from backend.security.recaptcha import verify_recaptcha
from backend.security.sanitizer import sanitize_input
from backend.token_costs import CORE_PROVIDERS, provider_for, provider_label
from backend.voice_agent import create_narration_agent
from backend.voice_session import VoiceSession

logger = logging.getLogger(__name__)
mcp_http_app = build_mcp_http_app(mcp_server_instance)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")

# Mirror the console log to a file. The per-provider failure lines ("[CLAUDE-FALLBACK]
# HTTP 429: ...") are the only record of WHY a request fell through to a weaker rung,
# and a terminal scrollback is not something an admin panel or a later debug session
# can read. Set LOG_FILE="" to turn the file off; a failure to open it is never fatal.
if LOG_FILE:
    try:
        Path(LOG_FILE).parent.mkdir(parents=True, exist_ok=True)
        _file_handler = RotatingFileHandler(LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        _file_handler.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(levelname)s: %(message)s"))
        logging.getLogger().addHandler(_file_handler)
    except OSError as e:  # read-only filesystem, bad path, ...
        logger.warning("File logging disabled — could not open %s: %s", LOG_FILE, e)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Which LLM rungs this process actually has, printed once at boot. A key that
    # is present but wrong is otherwise invisible: the chain just falls through to
    # the next provider and the admin panel reports that provider's spend as if it
    # had been chosen. The last 4 characters are enough to tell "the key from .env"
    # apart from "a key some tool exported into this shell".
    logger.info(
        "LLM chain: %s | Claude model=%s key=%s%s",
        LLM_CHAIN,
        ANTHROPIC_MODEL,
        f"...{ANTHROPIC_API_KEY[-4:]}" if ANTHROPIC_API_KEY else "MISSING",
        f" workspace={ANTHROPIC_WORKSPACE_ID}" if ANTHROPIC_WORKSPACE_ID else "",
    )
    # A deploy that forgot JWT_SECRET signs every login with a string that is in
    # this repository, so anyone can mint a token for any account.
    if config.JWT_SECRET == config.JWT_SECRET_DEFAULT:
        logger.error("JWT_SECRET is not set: logins are signed with the public default. Set it before serving real users.")
    if not config.ADMIN_PASSWORD:
        logger.info("ADMIN_PASSWORD is not set: /admin accepts only signed-in ADMIN_EMAILS accounts.")
    try:
        await users_col.create_index("email", unique=True)
        await chat_history_col.create_index("user_id")
        await chat_history_col.create_index("session_id", unique=True)
        await chat_history_col.create_index("created_at")
        await replay_sessions_col.create_index("recording_id", unique=True)
        await replay_chunks_col.create_index([("recording_id", 1), ("seq", 1)], unique=True)
        if REPLAY_RETENTION_DAYS > 0:
            ttl = REPLAY_RETENTION_DAYS * 86400
            await replay_sessions_col.create_index("created_at", expireAfterSeconds=ttl)
            await replay_chunks_col.create_index("created_at", expireAfterSeconds=ttl)
        else:
            await replay_sessions_col.create_index("created_at")
            await replay_chunks_col.create_index("created_at")
        await ensure_cache_indexes()
        await ensure_narration_indexes()
        await glyph_store.ensure_indexes()
        await mcp_submissions.ensure_indexes()
        await mcp_tokens.ensure_indexes()
        logger.info("MongoDB indexes ready")
    except Exception as e:
        logger.warning("Could not create MongoDB indexes (check connection): %s", e)

    # /api/narration reads the line to speak out of the LESSON CACHE. With the
    # cache off, peek_lesson always returns None, so every step 404s and there is
    # no narration audio at all — silently, with nothing in the logs to say why.
    if NARRATION_TTS_ENABLED and not LESSON_CACHE_ENABLED:
        logger.warning(
            "NARRATION_TTS_ENABLED=true but LESSON_CACHE_ENABLED=false — narration "
            "audio is served from the lesson cache, so every /api/narration request "
            "will 404. Enable the lesson cache or set NARRATION_TTS_ENABLED=false.",
        )

    # Synthesised glyphs live in Mongo, not in the frontend bundle, so they have
    # to be pulled into memory before the first lesson can resolve one.
    await glyph_store.load_ready()
    await glyph_queue.start()
    try:
        async with mcp_server_instance.session_manager.run():
            yield
    finally:
        await glyph_queue.stop()


app = FastAPI(title="Sir Jee API", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
setup_cors(app)
app.mount("/mcp", mcp_http_app)
# Bare "/mcp" (how clients are usually configured) would otherwise fall through
# to the SPA's root StaticFiles mount at the bottom of this file and get 405.
app.router.routes.insert(0, Route("/mcp", ExactMountPath(mcp_http_app, "/mcp")))
app.include_router(replay_router)
app.include_router(mcp_tokens_router)
app.include_router(narration_router)
app.include_router(live_figure_router)
app.include_router(lesson_router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception on %s: %s", request.url.path, exc)
    return JSONResponse(status_code=500, content={"detail": str(exc)})


@app.get("/api/health")
async def health():
    return {"status": "healthy"}


@app.post("/api/auth/signup")
async def signup(body: SignupRequest):
    email = body.email.lower()
    existing = await users_col.find_one({"email": email})
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered")
    hashed = hash_password(body.password)
    result = await users_col.insert_one({"name": body.name.strip(), "email": email, "password": hashed})
    token = create_token(str(result.inserted_id), body.name.strip(), email)
    return {"token": token, "name": body.name.strip(), "email": email}


@app.post("/api/auth/login")
async def login(body: LoginRequest):
    email = body.email.lower()
    user = await users_col.find_one({"email": email})
    if user and not user.get("password"):
        # Made with "Continue with Google": there is no password to check.
        raise HTTPException(status_code=401, detail="This account signs in with Google. Use the Continue with Google button.")
    if not user or not verify_password(body.password, user["password"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_token(str(user["_id"]), user["name"], user["email"])
    return {"token": token, "name": user["name"], "email": user["email"]}


@app.get("/api/auth/config")
async def auth_config():
    """What the sign-in page offers. An empty client id hides the Google button."""
    return {"google_client_id": google_auth.public_client_id()}


@app.post("/api/auth/google")
@limiter.limit("20/minute")
async def login_with_google(request: Request, body: GoogleLoginRequest):
    who = await google_auth.verify_credential(body.credential)
    user = await google_auth.find_or_create_user(users_col, who)
    token = create_token(str(user["_id"]), user["name"], user["email"])
    return {"token": token, "name": user["name"], "email": user["email"]}


async def _prepare_lesson_request(body: LessonRequest) -> tuple[str, str, object]:
    """reCAPTCHA + sanitizing + tracing — everything that runs before any agent.

    Raises HTTPException, so both lesson endpoints reject a bad request with a
    real status code before the streaming one has committed to a 200.
    """
    logger.info(
        ">>> generate-lesson called: topic=%s name=%s age=%s diff=%s lang=%s length=%s quiz=%s search=%s recaptcha=%s",
        body.topic, body.name, body.age_group, body.difficulty, body.language, body.length,
        body.include_quiz, body.web_search, bool(body.recaptcha_token),
    )
    logger.info("  [1] Verifying reCAPTCHA (enabled=%s)...", RECAPTCHA_ENABLED)
    await verify_recaptcha(body.recaptcha_token)
    logger.info("  [1] reCAPTCHA OK")

    logger.info("  [2] Sanitizing inputs...")
    sanitized_topic = sanitize_input(body.topic)
    sanitized_name = sanitize_input(body.name)
    logger.info("  [2] Sanitized: topic=%s name=%s", sanitized_topic, sanitized_name)

    trace = create_trace("generate-lesson", metadata={
        "topic": sanitized_topic,
        "name": sanitized_name,
        "age_group": body.age_group,
        "difficulty": body.difficulty,
        "language": body.language,
        "length": body.length,
        "include_quiz": body.include_quiz,
        "web_search": body.web_search,
    })
    return sanitized_topic, sanitized_name, trace


async def _run_lesson_generation(
    body: LessonRequest, topic: str, name: str, trace, progress=None,
) -> dict:
    """Generate the lesson and queue any art it wanted but could not draw.

    The lesson agent (A2A) makes it when it is running; it calls the research
    and narration agents itself. Otherwise the same pipeline runs in this
    process, still asking the research agent for facts if that one is up.
    """
    logger.info("  [3] Starting lesson generation (language=%s)...", body.language)
    lesson, glyph_misses, made_by = await a2a_hops.make_lesson(
        topic=topic, name=name, age_group=body.age_group, difficulty=body.difficulty,
        language=body.language, length=body.length, include_quiz=body.include_quiz,
        web_search=body.web_search, progress=progress, trace=trace,
    )
    logger.info("  [3] Lesson ready (%s), %d steps", made_by, len(lesson.get("steps", [])))
    # Anything the lesson wanted a picture of and the board could not draw is
    # queued here: the request path never waits on it, and the queue turns it
    # into art for the NEXT lesson on the topic.
    for wanted in glyph_misses:
        # lesson_id is the cache key: publishing the art later evicts this
        # exact lesson, so the topic stops serving its fallback drawing.
        await glyph_queue.submit(
            wanted, topic=topic, lesson_key=lesson.get("lesson_id", ""),
        )
    flush_traces()
    return lesson


@app.post("/api/generate-lesson")
@limiter.limit(GENERATE_LESSON_LIMIT)
async def generate_lesson_endpoint(request: Request, body: LessonRequest):
    try:
        topic, name, trace = await _prepare_lesson_request(body)
        return await _run_lesson_generation(body, topic, name, trace)
    except HTTPException as e:
        logger.warning("  HTTPException: %s %s", e.status_code, e.detail)
        raise
    except ValueError as e:
        logger.error("  ValueError: %s", e)
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.exception("  Unexpected error: %s", e)
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")


# Keep-alive cadence for the lesson stream. Proxies in front of the free-tier
# hosts (Render, Cloudflare tunnels) cut a response that goes quiet for too long,
# and a slow research stage can stay silent for most of a minute.
_STREAM_PING_SECONDS = 5.0

# Generations whose client went away. Held so they are not garbage-collected
# mid-run: finishing still puts the lesson in the cache, which turns the
# learner's retry into an instant hit instead of a second full generation.
_detached_generations: set[asyncio.Task] = set()


@app.post("/api/generate-lesson/stream")
@limiter.limit(GENERATE_LESSON_LIMIT)
async def generate_lesson_stream_endpoint(request: Request, body: LessonRequest):
    """Same lesson as /api/generate-lesson, delivered as NDJSON progress events.

    One JSON object per line: `stage`, `facts`, `title`, `scene`, `point` and
    `visual` events while the lesson is being made (see backend/lesson_progress.py),
    `ping` keep-alives, then exactly one `lesson` or `error` event to finish.
    """
    try:
        topic, name, trace = await _prepare_lesson_request(body)
    except HTTPException as e:
        logger.warning("  HTTPException: %s %s", e.status_code, e.detail)
        raise

    queue: asyncio.Queue[dict | None] = asyncio.Queue()

    async def run() -> None:
        try:
            lesson = await _run_lesson_generation(body, topic, name, trace, progress=queue.put_nowait)
            queue.put_nowait({"type": "lesson", "lesson": lesson})
        except HTTPException as e:
            queue.put_nowait({"type": "error", "status": e.status_code, "message": str(e.detail)})
        except ValueError as e:
            logger.error("  ValueError: %s", e)
            queue.put_nowait({"type": "error", "status": 422, "message": str(e)})
        except Exception as e:
            logger.exception("  Unexpected error: %s", e)
            queue.put_nowait({"type": "error", "status": 500, "message": f"Generation failed: {e}"})
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run())
    _detached_generations.add(task)
    task.add_done_callback(_detached_generations.discard)

    async def events():
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=_STREAM_PING_SECONDS)
            except asyncio.TimeoutError:
                yield b'{"type":"ping"}\n'
                continue
            if event is None:
                return
            yield (json.dumps(event) + "\n").encode()

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Chat History Endpoints ────────────────────────────────────────

@app.post("/api/history/save")
async def save_history(request: Request, body: SaveHistoryRequest):
    """Save a completed lesson session's chat history + canvas steps to MongoDB."""
    # Try to get user from Authorization header (optional — anonymous sessions allowed)
    user_id = "anonymous"
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        try:
            payload = decode_token(auth_header[7:])
            user_id = payload.get("sub", "anonymous")
        except Exception:
            pass

    doc = {
        "session_id": body.session_id,
        "user_id": user_id,
        "topic": body.topic,
        "language": body.language,
        "transcript": body.transcript,
        "quiz_results": body.quiz_results,
        "canvas_steps": body.canvas_steps,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        await chat_history_col.replace_one(
            {"session_id": body.session_id}, doc, upsert=True
        )
        return {"status": "saved"}
    except Exception as e:
        logger.error("Failed to save history: %s", e)
        raise HTTPException(status_code=500, detail="Failed to save history")


@app.get("/api/history")
async def get_history(request: Request, limit: int = 20, skip: int = 0):
    """Get lesson history for the authenticated user."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        payload = decode_token(auth_header[7:])
        user_id = payload.get("sub", "")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")

    cursor = (
        chat_history_col.find(
            {"user_id": user_id},
            {"transcript": 0, "canvas_steps": 0},  # exclude large fields from list
        )
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
    )
    results = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        results.append(doc)
    return {"history": results}


@app.get("/api/history/{session_id}")
async def get_history_session(session_id: str, request: Request):
    """Get full history for a specific session."""
    auth_header = request.headers.get("Authorization", "")
    user_id = "anonymous"
    if auth_header.startswith("Bearer "):
        try:
            payload = decode_token(auth_header[7:])
            user_id = payload.get("sub", "anonymous")
        except Exception:
            pass

    try:
        doc = await history_store.get_session(session_id, user_id)
    except history_store.SessionNotFound:
        raise HTTPException(status_code=404, detail="Session not found")
    except history_store.SessionForbidden:
        raise HTTPException(status_code=403, detail="Access denied")
    return doc


# ── Admin Analytics ──────────────────────────────────────────────

AGENT_LABELS = {
    "topic_researcher": "Research agent",
    "lesson_generator": "Lesson agent",
    "quiz_generator": "Quiz agent",
    "narration": "Narration (TTS)",
}

# How long after a lesson request its narration can still be attributed to it.
NARRATION_ATTACH_WINDOW = timedelta(hours=3)


def _event_rid(e: dict) -> str:
    return e.get("request_id", "") or str(e.get("_id", ""))


def _norm(s: str | None) -> str:
    return (s or "").strip().casefold()


def _narration_session_ids(events: list[dict]) -> dict[int, str]:
    """Map each orphaned narration event (by ``id()``) to the session it belongs to.

    Narration used to be logged with a fresh request_id per synthesized step, so
    one lesson's audio showed up as dozens of one-line "sessions". Events whose
    request_id already matches a lesson request are left alone. The rest are
    attached to the latest lesson request for the same topic + language that
    started before them (within NARRATION_ATTACH_WINDOW); failing that, all such
    narration for a topic + language + day collapses into one row.
    """
    starts: dict[str, datetime] = {}
    keys: dict[str, tuple[str, str]] = {}
    for e in events:
        if e.get("agent") == "narration":
            continue
        rid = _event_rid(e)
        created = e.get("created_at")
        if isinstance(created, datetime) and (rid not in starts or created < starts[rid]):
            starts[rid] = created
        if e.get("topic"):
            keys[rid] = (_norm(e.get("topic")), _norm(e.get("language")))

    anchors: dict[tuple[str, str], list[tuple[datetime, str]]] = {}
    for rid, start in starts.items():
        if rid in keys:
            anchors.setdefault(keys[rid], []).append((start, rid))
    for lst in anchors.values():
        lst.sort(key=lambda x: x[0], reverse=True)

    out: dict[int, str] = {}
    for e in events:
        if e.get("agent") != "narration" or _event_rid(e) in starts:
            continue
        key = (_norm(e.get("topic")), _norm(e.get("language")))
        created = e.get("created_at")
        target = ""
        if isinstance(created, datetime):
            for start, rid in anchors.get(key, []):
                if start <= created:
                    if created - start <= NARRATION_ATTACH_WINDOW:
                        target = rid
                    break
        if not target:
            if _event_rid(e).startswith("narration:"):
                continue  # already one stable id per lesson
            day = created.strftime("%Y-%m-%d") if isinstance(created, datetime) else ""
            target = f"narration:{key[0]}|{key[1]}|{day}"
        out[id(e)] = target
    return out


# Linking admin rows to their lessons is a nicety: past this the rows just show
# no Watch link, and the dashboard still loads.
ADMIN_LESSON_LINK_SECONDS = 5.0


@app.get("/api/admin/stats")
async def admin_stats(request: Request, days: int = 30):
    """Aggregated token-usage + activity metrics for the admin panel.

    Each lesson request fans out to up to three agents (research, lesson, quiz);
    one usage_event row is stored per agent run. Metrics are rolled up here.
    """
    require_admin(request)
    days = max(1, min(days, 365))
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    cursor = (
        usage_events_col.find({"created_at": {"$gte": since}})
        .sort("created_at", -1)
        .limit(50000)
    )
    events = [e async for e in cursor]

    agents: dict[str, dict] = {}
    # Seeded with the three providers we actually pay attention to, so a provider
    # that spent nothing this window shows as an explicit 0 rather than vanishing
    # from the panel — "unused" and "not tracked" must not look the same.
    providers: dict[str, dict] = {
        key: {"provider": key, "label": provider_label(key), "input": 0,
              "output": 0, "total": 0, "runs": 0, "models": set()}
        for key in CORE_PROVIDERS
    }
    requests_map: dict[str, dict] = {}
    per_day: dict[str, dict] = {}
    total_input = total_output = total_tokens = fallback_runs = 0
    session_of = _narration_session_ids(events)

    for e in events:
        agent = e.get("agent", "unknown")
        tok_in = e.get("input", 0) or 0
        tok_out = e.get("output", 0) or 0
        tok_tot = e.get("total", 0) or 0

        a = agents.setdefault(agent, {
            "agent": agent, "label": AGENT_LABELS.get(agent, agent),
            "input": 0, "output": 0, "total": 0, "runs": 0,
            "latency_sum": 0.0, "fallbacks": 0,
        })
        a["input"] += tok_in
        a["output"] += tok_out
        a["total"] += tok_tot
        a["runs"] += 1
        a["latency_sum"] += e.get("latency_ms", 0) or 0
        if e.get("used_fallback"):
            a["fallbacks"] += 1
            fallback_runs += 1

        # Provider rollup. Keyed off the model name recorded on the event, which
        # is the model that ANSWERED — so a Gemini call that fell through to
        # Claude counts against Claude here, not against Gemini.
        model = e.get("model") or ""
        prov = provider_for(model)
        if prov != "none":  # cache hits called nobody; they carry no tokens
            p = providers.setdefault(prov, {
                "provider": prov, "label": provider_label(prov), "input": 0,
                "output": 0, "total": 0, "runs": 0, "models": set(),
            })
            p["input"] += tok_in
            p["output"] += tok_out
            p["total"] += tok_tot
            p["runs"] += 1
            if model:
                p["models"].add(model)

        total_input += tok_in
        total_output += tok_out
        total_tokens += tok_tot

        rid = session_of.get(id(e)) or _event_rid(e)
        created = e.get("created_at")
        r = requests_map.setdefault(rid, {
            "topic": "", "language": "", "total": 0, "created_at": created, "agents": {},
            "is_lesson": False,
        })
        r["total"] += tok_tot
        if agent != "narration":
            r["is_lesson"] = True
        ag = r["agents"].setdefault(agent, {"tokens": 0, "latency_ms": 0.0})
        ag["tokens"] += tok_tot
        ag["latency_ms"] += e.get("latency_ms", 0) or 0
        if e.get("topic"):
            r["topic"] = e["topic"]
        if e.get("language"):
            r["language"] = e["language"]
        if e.get("lesson_id"):
            r["lesson_id"] = e["lesson_id"]
        if isinstance(created, datetime) and (
            not isinstance(r["created_at"], datetime) or created > r["created_at"]
        ):
            r["created_at"] = created

        if isinstance(created, datetime):
            day = created.strftime("%Y-%m-%d")
            d = per_day.setdefault(day, {"tokens": 0, "requests": set()})
            d["tokens"] += tok_tot
            if agent != "narration":
                d["requests"].add(rid)

    # A row holding only narration is audio for a lesson asked outside this
    # window (or before narration carried a session id) — not a question asked.
    lesson_count = sum(1 for r in requests_map.values() if r["is_lesson"])

    topics: dict[str, dict] = {}
    languages: dict[str, set] = {}
    for rid, r in requests_map.items():
        key = r["topic"] or "(unknown)"
        t = topics.setdefault(key, {"topic": key, "lessons": 0, "tokens": 0})
        t["tokens"] += r["total"]
        if r["is_lesson"]:
            t["lessons"] += 1
            languages.setdefault(r["language"] or "unknown", set()).add(rid)

    agent_list = []
    for a in agents.values():
        runs = a["runs"] or 1
        agent_list.append({
            "agent": a["agent"], "label": a["label"],
            "input": a["input"], "output": a["output"], "total": a["total"],
            "runs": a["runs"], "fallbacks": a["fallbacks"],
            "avg_latency_ms": round(a["latency_sum"] / runs),
        })
    agent_list.sort(key=lambda x: x["total"], reverse=True)

    provider_list = sorted(
        (
            {
                "provider": p["provider"],
                "label": p["label"],
                "input": p["input"],
                "output": p["output"],
                "total": p["total"],
                "runs": p["runs"],
                "models": sorted(p["models"]),
            }
            for p in providers.values()
        ),
        key=lambda x: (x["total"], x["runs"]),
        reverse=True,
    )

    series = []
    for i in range(days):
        d = (now - timedelta(days=days - 1 - i)).strftime("%Y-%m-%d")
        rec = per_day.get(d)
        series.append({
            "date": d,
            "tokens": rec["tokens"] if rec else 0,
            "lessons": len(rec["requests"]) if rec else 0,
        })

    top_topics = sorted(topics.values(), key=lambda x: x["tokens"], reverse=True)[:10]
    lang_list = sorted(
        ({"language": k, "lessons": len(v)} for k, v in languages.items()),
        key=lambda x: x["lessons"], reverse=True,
    )
    recent = sorted(
        (
            {
                "request_id": rid,
                "topic": r["topic"] or "(unknown)",
                "language": r["language"] or "unknown",
                "total": r["total"],
                "total_latency_ms": round(sum(v["latency_ms"] for v in r["agents"].values())),
                "agents": {
                    agent: {
                        "tokens": v["tokens"],
                        "latency_ms": round(v["latency_ms"]),
                    }
                    for agent, v in r["agents"].items()
                },
                "created_at": r["created_at"].isoformat() if isinstance(r["created_at"], datetime) else "",
            }
            for rid, r in requests_map.items()
        ),
        key=lambda x: x["created_at"], reverse=True,
    )[:50]

    # A lesson made over MCP or A2A has no screen recording to replay, so the
    # dashboard's Watch link opens the lesson itself on the board instead.
    lesson_rows = [
        {
            "request_id": row["request_id"],
            "topic": requests_map[row["request_id"]]["topic"],
            "language": requests_map[row["request_id"]]["language"],
            "created_at": requests_map[row["request_id"]]["created_at"],
            "lesson_id": requests_map[row["request_id"]].get("lesson_id", ""),
            "made_lesson": bool({"lesson_generator", "lesson_cache"} & row["agents"].keys()),
        }
        for row in recent
    ]
    try:
        lesson_ids = await asyncio.wait_for(shared_lesson_ids(lesson_rows), timeout=ADMIN_LESSON_LINK_SECONDS)
    except TimeoutError:
        lesson_ids = {}
    for row in recent:
        row["lesson_id"] = lesson_ids.get(row["request_id"], "")

    return {
        "range_days": days,
        "totals": {
            "lessons": lesson_count,
            "events": len(events),
            "total_tokens": total_tokens,
            "input_tokens": total_input,
            "output_tokens": total_output,
            "avg_tokens_per_lesson": round(total_tokens / lesson_count) if lesson_count else 0,
            "fallback_runs": fallback_runs,
        },
        "agents": agent_list,
        "providers": provider_list,
        "series": series,
        "top_topics": top_topics,
        "languages": lang_list,
        "recent": recent,
    }


# ── Glyph library ────────────────────────────────────────────────

@app.get("/api/admin/glyphs")
async def admin_glyphs(request: Request):
    """The on-demand glyph library: what was asked for, what got drawn.

    Both halves in one listing because they are one lifecycle — `requested` rows
    are the queue for what to draw next, and the rest are the outcomes. Specs
    and drafts are omitted; a listing that carried the geometry would be
    megabytes.
    """
    require_admin(request)
    rows = await glyph_store.library()
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.get("status", "unknown")] = counts.get(row.get("status", "unknown"), 0) + 1
    return {
        "glyphs": rows,
        "counts": counts,
        "synthesis_enabled": GLYPH_SYNTH_ENABLED,
        "auto_publish": GLYPH_SYNTH_AUTO_PUBLISH,
        "runs_today": await glyph_store.runs_today(),
        "daily_limit": GLYPH_SYNTH_DAILY_LIMIT,
    }


@app.post("/api/admin/glyphs/{name}/approve")
async def admin_glyph_approve(request: Request, name: str):
    """Publish a drawn glyph that was held for review."""
    require_admin(request)
    if not await glyph_store.approve(name):
        raise HTTPException(status_code=404, detail=f"No drawn spec stored for {name!r}")
    return {"name": name, "status": "ready"}


@app.post("/api/admin/glyphs/{name}/reject")
async def admin_glyph_reject(request: Request, name: str, reason: str = "rejected by admin"):
    """Pull a glyph and stop it being drawn again.

    Works on a published glyph too: it stops being served immediately, which is
    the point — this is the undo for a picture that turned out to be wrong.
    """
    require_admin(request)
    await glyph_store.mark_rejected(name, reason=reason)
    return {"name": name, "status": "rejected"}


# ── MCP submissions ──────────────────────────────────────────────

class MCPReview(BaseModel):
    verdict: str
    note: str = ""


@app.get("/api/admin/mcp")
async def admin_mcp(request: Request, days: int = 30, tool: str | None = None):
    """What MCP clients submitted (lessons, quizzes, figure checks), whatever became of it.

    Heavy fields (the lesson JSON, figure specs) are left out; fetch one entry for those.
    """
    require_admin(request)
    try:
        rows = await mcp_submissions.recent(days=days, tool=tool)
    except Exception as e:  # noqa: BLE001 - an unreachable DB shows as an empty panel, not a broken page
        logger.warning("Admin MCP listing failed: %s", e)
        rows = []
    return {"range_days": max(1, min(days, 365)), "entries": rows, **mcp_submissions.summarize(rows)}


@app.get("/api/admin/mcp/{entry_id}")
async def admin_mcp_entry(request: Request, entry_id: str):
    """One MCP submission in full: the lesson as sent, as validated, notes, figure spec."""
    require_admin(request)
    doc = await mcp_submissions.get(entry_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="No MCP submission with that id")
    return doc


@app.post("/api/admin/mcp/{entry_id}/review")
async def admin_mcp_review(request: Request, entry_id: str, body: MCPReview):
    """Mark a submission good / needs_work / resolved, with a note for the next fix."""
    require_admin(request)
    try:
        found = await mcp_submissions.review(entry_id, body.verdict, body.note)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if not found:
        raise HTTPException(status_code=404, detail="No MCP submission with that id")
    return {"entry_id": entry_id, "verdict": body.verdict}


# ── Voice WebSocket ──────────────────────────────────────────────
_voice_session_service = InMemorySessionService()
VOICE_APP_NAME = "clarimind-voice"

# Gemini Live streams s16le mono at this rate, and the browser's playback
# AudioContext is created to match. Transcript stamps are expressed in it.
PCM_SAMPLE_RATE_HZ = 24_000
PCM_BYTES_PER_SAMPLE = 2


def transcript_frames(event, audio_sec: float) -> list[dict]:
    """Caption frames a Gemini Live event contributes, in send order.

    ADK 2.x delivers transcription on a dedicated event whose `content` is None,
    so it has to be read before any `event.content` guard. Only `partial` frames
    are deltas: ADK also emits a `finished` frame carrying the whole turn again,
    which would duplicate every caption if it were forwarded.

    `audio_sec` is how much narration audio has already been streamed. Stamping
    it onto each delta is what lets the client light up captions on the word
    being spoken rather than on the (much faster) generation stream.
    """
    if not getattr(event, "partial", False):
        return []

    frames: list[dict] = []
    out = getattr(event, "output_transcription", None)
    if out is not None and getattr(out, "text", None):
        frames.append({
            "type": "transcript",
            "role": "model",
            "text": out.text,
            "at": audio_sec,
        })
    inp = getattr(event, "input_transcription", None)
    if inp is not None and getattr(inp, "text", None):
        frames.append({"type": "transcript", "role": "user", "text": inp.text})
    return frames


def classify_voice_error(err: Exception) -> str:
    """Name the reason a live narration session died, for the client.

    The client cannot recover sensibly from a bare socket close: a quota death
    and a transient provider blip want different responses, and neither is
    distinguishable from a network drop once the socket is gone. Reuses the
    lesson pipeline's marker sets so the two never disagree about what a 429 is.
    """
    if is_key_exhausted_error(err):
        return "quota_exhausted"
    if is_model_wide_error(err):
        return "provider_unavailable"
    return "internal"


@app.websocket("/ws/voice/{session_id}")
async def voice_websocket(websocket: WebSocket, session_id: str):
    import time as _time

    await websocket.accept()
    logger.info("Voice WS connected: session=%s", session_id)
    session_start_ts = _time.time()

    trace = create_trace("voice-session", metadata={"session_id": session_id})

    # Wait for start_lesson message
    try:
        first_msg = await asyncio.wait_for(websocket.receive_text(), timeout=10.0)
        data = json.loads(first_msg)
        if data.get("type") != "start_lesson" or not data.get("lesson"):
            await websocket.send_text(json.dumps({"type": "error", "message": "Expected start_lesson message"}))
            await websocket.close()
            return
    except (asyncio.TimeoutError, json.JSONDecodeError) as e:
        logger.error("Voice WS init error: %s", e)
        trace_agent_call(trace, "voice-init", "start_lesson", "", 0, error=str(e))
        flush_traces()
        await websocket.close()
        return

    lesson_data = data["lesson"]
    language = data.get("language", "english")
    enable_mic = data.get("enable_mic", False)
    # Where to pick the lesson up. A client reconnecting after a dropped session
    # sends the step the learner was on; a fresh start omits it and gets 0.
    start_step = data.get("start_step") or 0
    total_steps = len(lesson_data.get("steps", []))
    voice_session = VoiceSession(lesson_data, start_step=start_step)

    session_lock = asyncio.Lock()

    # Pause is a SERVER-side gate, not just a muted speaker.
    #
    # The client suspending its own AudioContext stops the learner hearing the
    # tutor, but this loop kept prompting Gemini for the next step regardless.
    # Gemini generates faster than it speaks, so a couple of minutes paused was
    # enough to run the whole lesson out and send narration_complete — the board
    # jumped to the score slide having taught nothing, and the audio for the
    # steps it skipped had already overflowed the client's 180-second ring
    # buffer, so resuming could not recover it either.
    #
    # Set means running. While it is clear the downstream loop holds at the next
    # turn boundary: no new prompt to Gemini, no new frames to the client. The
    # in-flight turn still finishes, which bounds the overrun to one step of
    # narration — comfortably inside the client's buffer.
    running = asyncio.Event()
    running.set()

    # Create agent + runner for this session
    agent_create_ts = _time.time()
    agent = create_narration_agent(lesson_data, language=language)
    runner = Runner(
        app_name=VOICE_APP_NAME, agent=agent, session_service=_voice_session_service
    )

    user_id = f"voice-{session_id}"
    await _voice_session_service.create_session(
        app_name=VOICE_APP_NAME, user_id=user_id, session_id=session_id
    )
    agent_create_ms = (_time.time() - agent_create_ts) * 1000
    logger.info("Voice agent created in %.0fms (steps=%d, lang=%s, mic=%s)",
                agent_create_ms, total_steps, language, enable_mic)

    trace_agent_call(
        trace, "voice-agent-init", f"lesson: {lesson_data.get('title', '')}", f"{total_steps} steps",
        agent_create_ms, metadata={"total_steps": total_steps, "language": language},
    )

    # Choose VAD config based on whether mic is enabled
    if enable_mic:
        run_config = RunConfig(
            streaming_mode=StreamingMode.BIDI,
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name="Kore",
                    )
                ),
            ),
            # VAD ON — Gemini listens to user mic
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    disabled=False,
                ),
            ),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            session_resumption=types.SessionResumptionConfig(),
        )
    else:
        run_config = RunConfig(
            streaming_mode=StreamingMode.BIDI,
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name="Kore",
                    )
                ),
            ),
            # VAD OFF — narration-only, no mic
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    disabled=True,
                ),
            ),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            session_resumption=types.SessionResumptionConfig(),
        )

    live_request_queue = LiveRequestQueue()

    # Send initial prompt to kick off narration
    initial_prompt = voice_session.get_initial_prompt()
    live_request_queue.send_content(
        types.Content(parts=[types.Part(text=initial_prompt)])
    )
    # get_initial_prompt() sets current_step; send THAT, not a hard-coded 0, or a
    # resumed session narrates step N while the board draws step 0.
    await websocket.send_text(
        json.dumps({"type": "advance_step", "step": voice_session.current_step})
    )
    if voice_session.current_step:
        logger.info("Voice session resuming at step %d/%d", voice_session.current_step, total_steps)

    step_start_ts = _time.time()
    # Position in the narration audio stream, in 24 kHz samples. Every transcript
    # delta is stamped with it so the client can light up captions on the word
    # actually being spoken — see PCM_SAMPLE_RATE_HZ below.
    audio_samples_sent = 0

    async def upstream_task():
        """Client -> Server: handle text/audio input and quiz answers."""
        try:
            while True:
                message = await websocket.receive()
                # Raw receive() returns a disconnect message (it does NOT raise
                # WebSocketDisconnect); calling receive() again would raise RuntimeError.
                if message["type"] == "websocket.disconnect":
                    logger.info("Voice client disconnected (upstream)")
                    return
                if "bytes" in message and enable_mic:
                    # Raw PCM audio bytes from mic — forward to Gemini
                    audio_data = message["bytes"]
                    live_request_queue.send_realtime(
                        types.Blob(data=audio_data, mime_type="audio/pcm;rate=16000")
                    )
                elif "text" in message:
                    msg_data = json.loads(message["text"])
                    msg_type = msg_data.get("type")

                    if msg_type == "pause":
                        running.clear()
                        logger.info("Voice: PAUSED by client at step %d", voice_session.current_step)

                    elif msg_type == "resume":
                        running.set()
                        logger.info("Voice: RESUMED by client at step %d", voice_session.current_step)

                    elif msg_type == "text_input":
                        content = types.Content(
                            parts=[types.Part(text=msg_data["text"])],
                        )
                        live_request_queue.send_content(content)

                    elif msg_type == "quiz_answer":
                        selected = msg_data.get("selected")
                        async with session_lock:
                            result = voice_session.on_quiz_answer(selected)

                        action = result.get("action")
                        if action == "next_question":
                            await websocket.send_text(json.dumps({
                                "type": "quiz_question",
                                "scene": result["scene"],
                                "question_index": result["question_index"],
                            }))
                            live_request_queue.send_content(
                                types.Content(parts=[types.Part(text=result["prompt"])])
                            )
                            trace_agent_call(
                                trace, f"quiz-answer-{msg_data.get('question_index', '?')}",
                                f"selected={selected}", "next_question",
                                0, metadata={"scene": result.get("scene")},
                            )

                        elif action == "batch_reveal":
                            await websocket.send_text(json.dumps({
                                "type": "quiz_results",
                                "scene": voice_session.current_quiz_scene,
                                "answers": result["answers"],
                            }))
                            live_request_queue.send_content(
                                types.Content(parts=[types.Part(text=result["prompt"])])
                            )
                            trace_agent_call(
                                trace, "quiz-reveal",
                                f"scene={voice_session.current_quiz_scene}",
                                json.dumps(result["answers"]),
                                0, metadata={"scene": voice_session.current_quiz_scene},
                            )

        except WebSocketDisconnect:
            logger.info("Voice client disconnected (upstream)")
        finally:
            # The only sender of `resume` has gone. Release the gate or the
            # downstream loop waits on it forever and the handler never returns.
            running.set()

    async def downstream_task():
        """Gemini -> Client: iterate events, send audio/text, advance steps on turn_complete."""
        nonlocal step_start_ts, audio_samples_sent
        try:
            async for event in runner.run_live(
                user_id=user_id,
                session_id=session_id,
                live_request_queue=live_request_queue,
                run_config=run_config,
            ):
                if event.interrupted:
                    logger.info("Voice: INTERRUPTED")
                    await websocket.send_text(json.dumps({"type": "interrupted"}))

                if event.turn_complete:
                    # Hold here while the learner has it paused. A turn boundary
                    # is the one place stopping is free: the step just narrated
                    # is fully streamed, and the next one has not been asked for
                    # yet. Everything below — the client frame, the state machine
                    # and the next prompt — waits for Resume.
                    if not running.is_set():
                        logger.info("Voice: holding at step %d until resume", voice_session.current_step)
                        await running.wait()
                        step_start_ts = _time.time()
                    step_ms = (_time.time() - step_start_ts) * 1000
                    logger.info("Voice: TURN COMPLETE (step %d, state=%s, %.0fms)",
                                voice_session.current_step, voice_session.state, step_ms)
                    await websocket.send_text(json.dumps({"type": "turn_complete"}))

                    trace_agent_call(
                        trace, f"narrate-step-{voice_session.current_step}",
                        f"step {voice_session.current_step}/{total_steps} state={voice_session.state}",
                        "turn_complete", step_ms,
                        metadata={"step": voice_session.current_step, "state": voice_session.state},
                    )

                    async with session_lock:
                        result = voice_session.on_turn_complete()

                    if result is None:
                        continue

                    action = result.get("action")
                    step_start_ts = _time.time()

                    if action == "advance_step":
                        await websocket.send_text(
                            json.dumps({"type": "advance_step", "step": result["step"]})
                        )
                        live_request_queue.send_content(
                            types.Content(parts=[types.Part(text=result["prompt"])])
                        )

                    elif action == "start_quiz":
                        await websocket.send_text(json.dumps({
                            "type": "start_quiz",
                            "scene": result["scene"],
                            "questions": result["questions"],
                        }))
                        live_request_queue.send_content(
                            types.Content(parts=[types.Part(text=result["prompt"])])
                        )
                        trace_agent_call(
                            trace, f"quiz-start-scene-{result['scene']}",
                            f"scene {result['scene']}", "start_quiz",
                            0, metadata={"scene": result["scene"]},
                        )

                    elif action == "quiz_question":
                        await websocket.send_text(json.dumps({
                            "type": "quiz_question",
                            "scene": result["scene"],
                            "question_index": result["question_index"],
                        }))
                        live_request_queue.send_content(
                            types.Content(parts=[types.Part(text=result["prompt"])])
                        )

                    elif action == "quiz_question_ready":
                        await websocket.send_text(json.dumps({
                            "type": "quiz_question_ready",
                            "scene": result["scene"],
                            "question_index": result["question_index"],
                        }))

                    elif action == "quiz_reveal_done":
                        next_action = result.get("next_action")
                        if next_action and next_action.get("action") == "complete":
                            total_ms = (_time.time() - session_start_ts) * 1000
                            quiz_results = voice_session.get_quiz_results()
                            logger.info("Voice: NARRATION+QUIZ COMPLETE (total %.0fms)", total_ms)
                            trace_agent_call(
                                trace, "voice-session-complete",
                                f"{total_steps} steps", "narration_complete", total_ms,
                                metadata={
                                    "total_steps": total_steps,
                                    "quiz_score": quiz_results.get("score") if quiz_results else None,
                                },
                            )
                            flush_traces()
                            await websocket.send_text(json.dumps({
                                "type": "narration_complete",
                                "quiz_results": quiz_results,
                            }))
                        elif next_action and next_action.get("action") == "advance_step":
                            await websocket.send_text(
                                json.dumps({"type": "advance_step", "step": next_action["step"]})
                            )
                            live_request_queue.send_content(
                                types.Content(parts=[types.Part(text=next_action["prompt"])])
                            )

                    elif action == "complete":
                        total_ms = (_time.time() - session_start_ts) * 1000
                        quiz_results = voice_session.get_quiz_results()
                        logger.info("Voice: NARRATION COMPLETE (total %.0fms)", total_ms)
                        trace_agent_call(
                            trace, "voice-session-complete",
                            f"{total_steps} steps", "narration_complete", total_ms,
                            metadata={
                                "total_steps": total_steps,
                                "quiz_score": quiz_results.get("score") if quiz_results else None,
                            },
                        )
                        flush_traces()
                        await websocket.send_text(json.dumps({
                            "type": "narration_complete",
                            "quiz_results": quiz_results,
                        }))

                # Transcription rides its own event with no content, so this
                # has to run before the content guard below. That guard is why
                # live captions went silent on ADK 2.x.
                for frame in transcript_frames(event, audio_samples_sent / PCM_SAMPLE_RATE_HZ):
                    await websocket.send_text(json.dumps(frame))

                if not event.content or not event.content.parts:
                    continue

                for part in event.content.parts:
                    if part.inline_data and part.inline_data.mime_type.startswith("audio/pcm"):
                        await websocket.send_bytes(part.inline_data.data)
                        audio_samples_sent += len(part.inline_data.data) // PCM_BYTES_PER_SAMPLE
                    elif part.text and not getattr(part, "thought", False):
                        # ADK 1.x path: transcription arrived as a content part.
                        # Harmless on 2.x (AUDIO turns carry no model text) and
                        # kept so an older ADK still produces captions.
                        # Thought parts are the model reasoning about HOW to narrate
                        # ("I'll need to rephrase the mnemonic...") — internal notes,
                        # not speech. Without this guard they render on the board as
                        # if the tutor said them. Same filter _drive_gemini applies.
                        role = event.content.role if event.content.role else "model"
                        await websocket.send_text(json.dumps({
                            "type": "transcript",
                            "role": role,
                            "text": part.text,
                            "at": audio_samples_sent / PCM_SAMPLE_RATE_HZ,
                        }))
        except WebSocketDisconnect:
            logger.info("Voice client disconnected (downstream)")
        except RuntimeError as e:
            # Client closed the socket while we were mid-send — benign race, not a crash.
            if "close" in str(e).lower() or "disconnect" in str(e).lower():
                logger.info("Voice client disconnected (downstream): %s", e)
            else:
                raise

    try:
        await asyncio.gather(upstream_task(), downstream_task())
    except Exception as exc:
        logger.exception("Voice session error")
        # Say what happened before the socket goes. Without this the client sees
        # only a close event, cannot tell a quota death from a network drop, and
        # has no idea which step to resume from — so it starts the lesson over.
        code = classify_voice_error(exc)
        with contextlib.suppress(Exception):
            await websocket.send_text(json.dumps({
                "type": "error",
                "code": code,
                "step": voice_session.current_step,
                "message": "Narration stopped unexpectedly.",
            }))
        trace_agent_call(
            trace, "voice-session-error", session_id, "", 0, error=f"session_exception:{code}",
        )
        flush_traces()
    finally:
        live_request_queue.close()
        logger.info("Voice session closed: %s", session_id)


# Serve frontend static files (must be last — catches all paths for SPA routing)
frontend_dist = Path(__file__).parent.parent / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="static")


@app.exception_handler(StarletteHTTPException)
async def spa_fallback(request: Request, exc: StarletteHTTPException):
    """Serve the SPA for deep links (/admin, /admin/replay/…, /board/…) that would
    otherwise 404 on refresh — StaticFiles(html=True) only serves real files.
    API/WS paths keep their normal JSON error responses."""
    path = request.url.path
    if (
        exc.status_code == 404
        and not path.startswith(("/api", "/ws"))
        and (frontend_dist / "index.html").exists()
    ):
        return FileResponse(frontend_dist / "index.html")
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=getattr(exc, "headers", None),
    )
