"""Centralized environment configuration for Clarimind backend."""

import os

from dotenv import load_dotenv

# override=True: .env WINS over an already-exported shell variable.
#
# Without it python-dotenv skips any name the environment already defines, and a
# developer tool that exports a key of its own then silently replaces ours — the
# Claude Code CLI and its VS Code extension both export ANTHROPIC_API_KEY into the
# terminals they spawn, so a backend started from one of those terminals sent that
# key to Anthropic and got "401 API key is invalid" on every Claude call. The chain
# then fell through to Gemini and the admin panel showed a Claude spend of zero,
# with nothing anywhere saying why.
#
# Safe in production: .env is in .dockerignore and never copied into the image, so
# there is no file to override Cloud Run's injected secrets with.
load_dotenv(override=True)

# Where the backend mirrors its console log. The provider-failure lines are the
# only record of why a request fell through to a weaker LLM rung, and a terminal
# scrollback disappears. Set LOG_FILE="" to disable the file entirely.
LOG_FILE = os.getenv("LOG_FILE", "logs/backend.log")

RATE_LIMIT = os.getenv("RATE_LIMIT", "1/30seconds")
RECAPTCHA_ENABLED = os.getenv("RECAPTCHA_ENABLED", "false").lower() == "true"
RECAPTCHA_SECRET_KEY = os.getenv("RECAPTCHA_SECRET_KEY", "")
RECAPTCHA_SCORE_THRESHOLD = float(os.getenv("RECAPTCHA_SCORE_THRESHOLD", "0.5"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")

# MCP HTTP shares this process. Access checks read these settings per call.
# Host and origin lists are captured when the HTTP app is built.
MCP_HTTP_ENABLED = os.getenv("MCP_HTTP_ENABLED", "true").strip().lower() == "true"
MCP_ALLOWED_HOSTS = [value.strip() for value in os.getenv(
    "MCP_ALLOWED_HOSTS", "127.0.0.1:*,localhost:*,[::1]:*",
).split(",") if value.strip()]
MCP_ALLOWED_ORIGINS = [value.strip() for value in os.getenv(
    "MCP_ALLOWED_ORIGINS", "http://127.0.0.1:*,http://localhost:*",
).split(",") if value.strip()]
# Comma-separated token or token=user_id entries. Tokens need 16 characters.
MCP_API_TOKENS = os.getenv("MCP_API_TOKENS", "")
MCP_TRACE_LIMIT_PER_MINUTE = int(os.getenv("MCP_TRACE_LIMIT_PER_MINUTE", "60"))
MCP_LESSON_LIMIT_PER_HOUR = int(os.getenv("MCP_LESSON_LIMIT_PER_HOUR", "5"))
MCP_USER_ID = os.getenv("MCP_USER_ID") or "anonymous"
MCP_ALLOW_WEB_SEARCH = os.getenv("MCP_ALLOW_WEB_SEARCH", "false").lower() == "true"
PUBLIC_APP_URL = os.getenv("PUBLIC_APP_URL", "").strip().rstrip("/")

MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DB_NAME = os.getenv("MONGODB_DB_NAME", "chalkmind")
JWT_SECRET_DEFAULT = "change-this-in-production"
JWT_SECRET = os.getenv("JWT_SECRET", JWT_SECRET_DEFAULT)
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_DAYS = int(os.getenv("JWT_EXPIRE_DAYS", "30"))

# Admin panel access — comma-separated emails allowed to view /api/admin/*.
# Defaults to the owner's email; override via ADMIN_EMAILS in .env.
ADMIN_EMAILS = {
    e.strip().lower()
    for e in os.getenv("ADMIN_EMAILS", "abdulrahmanazam.ai@gmail.com").split(",")
    if e.strip()
}

# Shared admin password for /admin when nobody is signed in. Sent by the page as
# the bearer token and checked only here, so it never ships in the frontend
# bundle. Empty (the default) turns the password path off; ADMIN_EMAILS still works.
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()

# Gemini API keys — tried in order (key1 → key2 → key3) before falling back to Groq.
# Secrets live only in .env; empty entries are filtered out.
GEMINI_API_KEYS = [
    k for k in (
        os.getenv("GOOGLE_API_KEY", ""),
        os.getenv("GOOGLE_API_KEY_2", ""),
        os.getenv("GOOGLE_API_KEY_3", ""),
    )
    if k
]

# Gemini model names — set these in .env; the values below are only the fallback
# defaults. Layout does not depend on the model at all (see LESSON_DSL_VERSION), so a
# model swap changes lesson wording and cost, never whether the board renders correctly.
#
# 3.5-flash, not 3.7-flash. 3.7 went GA on 2026-08-13 and is the better model on paper,
# but it is still visibly under-provisioned: probing all three keys, 3.5 answered 3/3 in
# 2.8-7.6s while 3.7 answered 1/3 and returned 504 DEADLINE_EXCEEDED twice after burning
# 25s each. A model that is better when it responds is not better when it usually doesn't.
# Revisit once 3.7 has had time to scale — it is one .env line.
GEMINI_RESEARCH_MODEL = os.getenv("GEMINI_RESEARCH_MODEL", "gemini-3.5-flash")
GEMINI_LESSON_MODEL = os.getenv("GEMINI_LESSON_MODEL", "gemini-3.5-flash")
GEMINI_QUIZ_MODEL = os.getenv("GEMINI_QUIZ_MODEL", "gemini-3.5-flash-lite")

# Tried after every key of the primary model fails, before falling out to Groq. Set to ""
# to disable a rung. An older model in the same family is the right choice here: it answers
# in the same DSL, so a downgraded lesson still renders identically.
#
# EVERY agent needs its own rung, not just the lesson one. A "high demand" 503 is model-wide,
# so it takes out all three API keys at once — and research is the FIRST Gemini call, so a
# congested model used to surface as whatever error the paid backstop happened to raise
# (e.g. a bare "HTTP 402 Payment Required") rather than degrading quietly.
GEMINI_RESEARCH_MODEL_DOWNGRADE = os.getenv("GEMINI_RESEARCH_MODEL_DOWNGRADE", "gemini-2.5-flash")
GEMINI_LESSON_MODEL_DOWNGRADE = os.getenv("GEMINI_LESSON_MODEL_DOWNGRADE", "gemini-2.5-flash")
GEMINI_QUIZ_MODEL_DOWNGRADE = os.getenv("GEMINI_QUIZ_MODEL_DOWNGRADE", "gemini-2.5-flash-lite")

# ── Gemini key rotation ───────────────────────────────────────────
# The keys above are a failover LIST, which on its own means key 1 serves every
# request and keys 2-3 are cold spares. Free-tier quota is per key, so that gives
# one key's worth of capacity with two idle, and once key 1 is exhausted every
# request pays a doomed round trip on it before reaching key 2.
#
# Rotation starts each request at a different key, so the three keys share load
# and the quota adds up. Set false to pin every request to key 1 (useful when
# debugging one key, or when only one key is real).
GEMINI_KEY_ROTATION = os.getenv("GEMINI_KEY_ROTATION", "true").lower() == "true"

# How long a key is deprioritized after it reports quota exhaustion or bad auth.
# Rotation alone still walks into an exhausted key once per cycle; this remembers
# the failure so the cost is one probe per cooldown instead of one per request.
# A cooling key is moved to the BACK of its model group, never removed — trying a
# possibly-exhausted key still beats falling out to the fallback provider.
# Free-tier daily quota resets at midnight PT, so this is a re-probe interval,
# not an expiry: 0 disables cooldown tracking entirely.
GEMINI_KEY_COOLDOWN_SECONDS = int(os.getenv("GEMINI_KEY_COOLDOWN_SECONDS", "900"))

# Longest silence allowed between two events of one Gemini call. Seen live: a
# streaming lesson call sent its request and then nothing arrived for minutes,
# so the lesson (and the A2A task holding it) never finished. A stalled call is
# treated like a 503: the model's other keys are skipped and the next rung runs.
# Generous, because without streaming the whole answer is one late event.
GEMINI_STALL_SECONDS = float(os.getenv("GEMINI_STALL_SECONDS", "100"))

# Thinking level for lesson generation: minimal | low | medium | high.
# Applies to whichever GEMINI_LESSON_MODEL is configured.
# The DSL prompt already does the planning, so LOW buys the structure-following we need
# without paying for (billed) thinking tokens. Raise to medium to experiment with richer
# lesson content at higher cost and latency.
GEMINI_LESSON_THINKING = os.getenv("GEMINI_LESSON_THINKING", "low")

# Lesson DSL version. 2 (default) = semantic blocks (heading/bullet/para/diagram);
# the frontend layout engine computes all positions, so weak/fallback models can't
# produce overlapping boards. 1 = legacy absolute-coordinate prompt — rollback switch.
LESSON_DSL_VERSION = int(os.getenv("LESSON_DSL_VERSION", "2"))

# Claude (Anthropic) fallback — tried after every Gemini key/model fails, before
# Groq. Goes through the official `anthropic` SDK rather than the OpenAI-compatible
# urllib path used for Groq/DO below: Claude's native API has a different
# request/response shape (system prompt as its own field, content-block responses),
# and the SDK is the supported way to call it correctly.
#
# TWO models, picked per request by resolve_claude_model() in fallback_llm.py:
#
#   ANTHROPIC_MODEL          the everyday rung — Haiku. Cheap, fast, and enough
#                            for a lesson written from the model's own knowledge.
#   ANTHROPIC_MODEL_PREMIUM  used when the request actually earns it: length=max,
#                            or the learner asked for web search. Only this tier
#                            supports the web_search_20260209 tool (Opus 4.6+ /
#                            Sonnet 4.6+), so a searching request MUST land here
#                            or the tool 400s and the research falls through to
#                            Gemini having spent the latency for nothing.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5-20251001")
ANTHROPIC_MODEL_PREMIUM = os.getenv("ANTHROPIC_MODEL_PREMIUM", "claude-sonnet-5")

# Only needed for an identity-linked API key (org SSO personal key, valid across
# several workspaces) — Anthropic then requires every request to say which
# workspace it acts in, via this header, or it 400s with "anthropic-workspace-id
# is required". A plain workspace-scoped API key (Console → pick workspace →
# Settings → API Keys) needs none of this; leave blank in that case.
ANTHROPIC_WORKSPACE_ID = os.getenv("ANTHROPIC_WORKSPACE_ID", "")

# DigitalOcean GenAI fallback (OpenAI-compatible) — OFF by default.
#
# The account is out of credit, so every call returns "HTTP 402 Payment Required".
# A dead rung is worse than no rung: it burns a request's remaining latency and then
# surfaces a billing error in place of the real upstream failure. The provider code is
# retained in full so re-enabling is a one-line .env change once the account is funded:
#     DO_FALLBACK_ENABLED=true
DO_FALLBACK_ENABLED = os.getenv("DO_FALLBACK_ENABLED", "false").lower() == "true"
DO_API_KEY = os.getenv("DO_API_KEY", "")
DO_BASE_URL = os.getenv("DO_BASE_URL", "https://inference.do-ai.run/v1")
DO_FALLBACK_MODEL = os.getenv("DO_FALLBACK_MODEL", "llama3.3-70b-instruct")

# Groq fallback (OpenAI-compatible) — the only fallback after Gemini. Key from .env;
# URL/model have non-secret defaults.
#
# openai/gpt-oss-120b: 131k context, 65k max completion. Verified against this account's
# /v1/models — the previous default (llama-3.3-70b-versatile) is no longer served there at
# all, so the fallback was answering 404 and handing the request to a dead DO rung.
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# gpt-oss is a reasoning model: it emits hidden reasoning tokens that are billed against
# max_tokens before a single character of the answer appears. The DSL prompt already does
# the planning, so "low" keeps the reasoning budget from eating the lesson JSON.
# One of: low | medium | high. Ignored for non-reasoning models.
GROQ_REASONING_EFFORT = os.getenv("GROQ_REASONING_EFFORT", "low")

# Groq's per-minute token budget counts prompt + max_tokens TOGETHER, so an oversized
# max_tokens 413s a request whose prompt is small. Measured from this account's
# x-ratelimit-limit-tokens header for gpt-oss-120b: 8000 TPM (llama-3.3-70b was 12000).
# Requests are trimmed to fit; 0 disables trimming.
GROQ_TPM_BUDGET = int(os.getenv("GROQ_TPM_BUDGET", "8000"))

# Which provider writes lessons and quizzes FIRST.
#   claude           — Claude → Gemini → Groq, the original chain.
#   groq (default)   — Groq (gpt-oss-120b) → Gemini. Claude is skipped entirely,
#                      so a dead or unfunded Anthropic key costs nothing. Gemini
#                      stays behind Groq as the safety net for Groq's daily/minute
#                      token limits. Research (only when the learner turns web
#                      search on) keeps Gemini first, because it carries Google
#                      Search grounding and Groq does not.
LLM_PRIMARY = os.getenv("LLM_PRIMARY", "groq").strip().lower()

# ── Lesson / research cache ───────────────────────────────────────
# An identical ask (same topic + audience + length) is served from MongoDB
# instead of regenerating: no tokens, no grounded-search fee, ~50ms instead of
# ~80s. Set LESSON_CACHE_ENABLED=false to force every request through the
# agents (useful when comparing prompt changes side by side).
LESSON_CACHE_ENABLED = os.getenv("LESSON_CACHE_ENABLED", "true").lower() == "true"


# ── On-demand glyph synthesis ─────────────────────────────────────
# When a lesson asks for a picture the board has no art for, the name is
# recorded and (if enabled) a glyph is drawn for it in the background, so the
# NEXT lesson on that topic gets a real diagram instead of the model's own
# primitives. See backend/glyph_store.py and backend/glyph_queue.py.
#
# Off by default. The pipeline shells out to `npm run glyphs:draft` and drives
# a headless Chromium for the vision critic, so it only runs where node and
# Playwright are installed — a plain API container has neither, and there it
# records demand and draws nothing.
GLYPH_SYNTH_ENABLED = os.getenv("GLYPH_SYNTH_ENABLED", "false").lower() == "true"
# How many separate lessons must ask for the same object before it is worth a
# synthesis run. 1 = draw it the first time anybody asks.
GLYPH_SYNTH_MIN_REQUESTS = int(os.getenv("GLYPH_SYNTH_MIN_REQUESTS", "1"))
# Hard ceiling on runs per rolling day. One run is a brief, up to N drawing
# attempts and 3 vision votes each — the most expensive thing this app can do
# per unit of output, and the one nobody is waiting on.
GLYPH_SYNTH_DAILY_LIMIT = int(os.getenv("GLYPH_SYNTH_DAILY_LIMIT", "12"))
# Drawing attempts before a subject is given up on and left for a human.
GLYPH_SYNTH_ATTEMPTS = int(os.getenv("GLYPH_SYNTH_ATTEMPTS", "4"))
# Serve a glyph as soon as the vision critic passes it. With this false, a
# passed glyph waits in the library as `review` until an admin approves it —
# nothing reaches a learner unseen, at the cost of the automation being manual.
GLYPH_SYNTH_AUTO_PUBLISH = os.getenv("GLYPH_SYNTH_AUTO_PUBLISH", "true").lower() == "true"

# ── Live figures ──────────────────────────────────────────────────
# When a lesson wants a picture of something the glyph library does not have,
# one focused model call draws a moving figure for it during the same request
# (see backend/live_glyph.py). Unlike synthesis above it needs no node, no
# browser and no critic, so it works on any host and is on by default.
LIVE_GLYPH_ENABLED = os.getenv("LIVE_GLYPH_ENABLED", "true").lower() == "true"
# A lesson that came back with no figure at all gets one chosen and drawn from
# what the teacher says, so motion does not depend on the lesson model.
LIVE_GLYPH_AUTO = os.getenv("LIVE_GLYPH_AUTO", "true").lower() == "true"
# Seconds the whole stage may take. It overlaps the quiz stage, so this is a
# ceiling on added wait only for lessons without a quiz.
LIVE_GLYPH_TIMEOUT = float(os.getenv("LIVE_GLYPH_TIMEOUT", "40"))
# Figures drawn per lesson. Each is one model call (two if the first is unusable).
LIVE_GLYPH_MAX_PER_LESSON = int(os.getenv("LIVE_GLYPH_MAX_PER_LESSON", "2"))
# After drawing, show the model a rendering of its own figure and let it correct
# what it could not see in numbers. Needs Pillow; only runs when 25 s remain.
LIVE_GLYPH_REVIEW = os.getenv("LIVE_GLYPH_REVIEW", "true").lower() == "true"
# Before drawing, one short model call maps the topic to a computed dry run
# (backend/trace_tools) and only says what to call with which inputs; the tool
# does the procedure exactly. When no tool fits, the same call picks the kind
# of drawing and the skill card the drawing prompt carries (backend/skills/).
LIVE_GLYPH_TOOLS = os.getenv("LIVE_GLYPH_TOOLS", "true").lower() == "true"
# Every live figure drawn is kept here as one JSON file, so a good one can be
# reviewed and reused. Empty disables saving. A Vercel function has a read-only
# filesystem, so there the default is off rather than a failed write per figure.
LIVE_FIGURE_DIR = os.getenv("LIVE_FIGURE_DIR", "" if os.getenv("VERCEL") else "data/live_figures")
# The figure studio (/live) draws only the figure, so it can afford to wait longer.
LIVE_FIGURE_STUDIO_TIMEOUT = float(os.getenv("LIVE_FIGURE_STUDIO_TIMEOUT", "150"))
# One drawing is far cheaper than a lesson, so the studio has its own, looser limit.
LIVE_FIGURE_RATE_LIMIT = os.getenv("LIVE_FIGURE_RATE_LIMIT", "6/minute")

# Retention, in days. 0 = keep forever. Lessons stay valid until a prompt edit
# invalidates them (the cache key carries a prompt fingerprint), so they default
# to forever. Research is a snapshot of the web and goes stale, so it expires.
LESSON_CACHE_TTL_DAYS = int(os.getenv("LESSON_CACHE_TTL_DAYS", "0"))
RESEARCH_CACHE_TTL_DAYS = int(os.getenv("RESEARCH_CACHE_TTL_DAYS", "90"))

# ── Narration text-to-speech ──────────────────────────────────────
# Narration is synthesized once and stored, so a replay costs nothing and starts
# instantly. The Live API session (backend/voice_agent.py) stays for answering
# the learner's questions, which is the part that genuinely needs it.
#
# Default is the 2.5 preview TTS model rather than a newer one for the same
# reason the lesson models default to 2.5: the newest preview models rate-limit
# hard on the free tier. On a paid key a newer TTS model is worth trying.
NARRATION_TTS_ENABLED = os.getenv("NARRATION_TTS_ENABLED", "true").lower() == "true"
GEMINI_TTS_MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts")
# One of the prebuilt Gemini voices (Kore, Puck, Charon, Aoede, Leda, ...).
TTS_VOICE = os.getenv("TTS_VOICE", "Kore")
# Stored narration audio retention, in days. 0 = keep forever; audio is only
# regenerated when the lesson that produced it changes.
NARRATION_TTL_DAYS = int(os.getenv("NARRATION_TTL_DAYS", "0"))

# Session-replay recordings retention, in days. 0 (default) = keep forever.
# When > 0 a Mongo TTL index auto-deletes recordings + audio chunks after N days.
# (Changing an existing TTL value requires dropping the old index in Mongo first —
# the startup create_index will log a warning if the options conflict.)
REPLAY_RETENTION_DAYS = int(os.getenv("REPLAY_RETENTION_DAYS", "0"))

# ── Agent-to-agent (A2A) ──────────────────────────────────────────
# The research, lesson and narration agents each run as their own A2A server
# (python -m backend.a2a_agents all) with an agent card at
# /.well-known/agent-card.json. The website asks the lesson agent for a lesson;
# the lesson agent asks the research agent for facts and hands the finished
# lesson to the narration agent. Every hop falls back to running in-process when
# the agent it calls is not reachable, so a stopped agent never breaks the site.
A2A_ENABLED = os.getenv("A2A_ENABLED", "true").strip().lower() == "true"
# Each agent serves on the port in its URL and writes the URL into its agent card,
# so set these to the public addresses when the agents run behind a proxy.
A2A_RESEARCH_URL = os.getenv("A2A_RESEARCH_URL", "http://127.0.0.1:8101").rstrip("/")
A2A_LESSON_URL = os.getenv("A2A_LESSON_URL", "http://127.0.0.1:8102").rstrip("/")
A2A_NARRATION_URL = os.getenv("A2A_NARRATION_URL", "http://127.0.0.1:8103").rstrip("/")
# Shared secret the agents present to each other (Authorization: Bearer ...).
# Unset: agents accept unauthenticated calls from this machine only (local dev).
A2A_TOKEN = os.getenv("A2A_TOKEN", "").strip()
# After a hop finds its agent unreachable, skip it for this many seconds and run
# in-process, instead of paying a failed connect on every request.
A2A_DOWN_SECONDS = float(os.getenv("A2A_DOWN_SECONDS", "30"))
# How many opening steps the narration agent pre-renders as soon as a lesson is
# made, so the first lines play instantly. 0 turns pre-rendering off.
A2A_NARRATION_PREWARM_STEPS = int(os.getenv("A2A_NARRATION_PREWARM_STEPS", "4"))
# Finished A2A tasks kept in Mongo for tasks/get and tasks/list, in days.
A2A_TASK_TTL_DAYS = int(os.getenv("A2A_TASK_TTL_DAYS", "7"))
# The research agent fact-checks each lesson built on grounded research against
# its own findings, while the quiz is being written. One small extra model call
# per new grounded lesson; false turns it off.
A2A_FACT_CHECK = os.getenv("A2A_FACT_CHECK", "true").strip().lower() == "true"
# Once the quiz is written, how much longer a lesson may wait for its fact-check.
# The check runs alongside the quiz and usually finishes first; a slower one is
# dropped and the lesson ships as written rather than keep the learner waiting.
FACT_CHECK_WAIT_SECONDS = float(os.getenv("FACT_CHECK_WAIT_SECONDS", "20"))
