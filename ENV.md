# Environment Variables

## Local Development

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

### Required

| Variable | Description | Example |
|----------|-------------|---------|
| `GOOGLE_API_KEY` | Google Gemini API key | `AIza...` |

### Accounts and admin

| Variable | Description | Default |
|---|---|---|
| `MONGODB_URI` | MongoDB connection string (users, history, lesson cache, narration, replays) | `mongodb://localhost:27017` |
| `MONGODB_DB_NAME` | Database name | `chalkmind` |
| `JWT_SECRET` | Signs login tokens. **Must be set in production**: the default is public, and the backend logs an error at boot while it is in use | `change-this-in-production` |
| `JWT_EXPIRE_DAYS` | Login lifetime | `30` |
| `ADMIN_EMAILS` | Comma-separated emails whose signed-in account may open `/admin` | owner's email |
| `ADMIN_PASSWORD` | Password typed on `/admin` when nobody is signed in. Checked by the backend only, never built into the frontend. Empty turns the password path off | — |

### LLM fallback chain

Each stage tries providers in order, falling through on quota/error:

- **Research + lesson** — Claude leads: `ANTHROPIC_API_KEY` → `GOOGLE_API_KEY` → `GOOGLE_API_KEY_2` → `GOOGLE_API_KEY_3` → *(downgrade model, all 3 keys again)* → Groq.
- **Quiz** — Gemini leads: the three keys, then the downgrade models, then Claude → Groq.

`.env` is loaded with `override=True`, so it beats a variable already exported in the shell.
That matters for `ANTHROPIC_API_KEY` in particular: the Claude Code CLI and its VS Code extension
export one of their own into the terminals they spawn, and a backend started from such a terminal
would otherwise send that key to Anthropic and get `401 API key is invalid` on every Claude call —
falling through to Gemini with a Claude spend of zero on the admin panel and no visible reason.

DigitalOcean is implemented but **out of the chain** (`DO_FALLBACK_ENABLED=false`) — the account
is out of credit, and a rung that answers `402 Payment Required` replaces the real upstream error
with a billing one. Set `DO_FALLBACK_ENABLED=true` to restore it after Groq.

| Variable | Description | Default |
|----------|-------------|---------|
| `GOOGLE_API_KEY_2` | Second Gemini key | — |
| `GOOGLE_API_KEY_3` | Third Gemini key | — |
| `GEMINI_KEY_ROTATION` | Start each request on a different key so all three share load and their quotas add up. `false` pins every request to key 1 | `true` |
| `GEMINI_KEY_COOLDOWN_SECONDS` | How long a key is deprioritized after reporting quota exhaustion or bad auth. `0` disables tracking. Narration (TTS) keys use the same cooldown after a 429 | `900` |
| `GEMINI_STALL_SECONDS` | Seconds a Gemini stream may stay silent before it counts as stalled. A stalled call skips that model's other keys and the next model in the chain answers | `100` |

**Rotation vs. failover.** The keys are a failover list: on an error the chain moves to the
next one. On its own that means key 1 serves every request and keys 2-3 are cold spares —
free-tier quota is per key, so you get one key's worth of capacity with two idle, and once
key 1 exhausts, every later request burns a doomed call on it first.

Rotation starts each request at a different key. Keys rotate *within* each model group, never
across the flat list, so the primary model's keys are always exhausted before the downgrade
rung is reached. A key that reports 429/401/403 goes on cooldown and sinks to the back of its
group — deprioritized, never dropped, since a possibly-exhausted key still beats leaving
Gemini for the fallback. Cooldowns are scoped to a (model, key) pair: key 1 being out on
`3.5-flash` says nothing about key 1 on the `2.5-flash` downgrade.

Logs name the serving key by its stable position (`key1`/`key2`/`key3`), never its value:

```
[GEMINI] gemini-3.5-flash served by key2
[GEMINI] gemini-3.5-flash key1 (attempt 1/6) failed: 429 RESOURCE_EXHAUSTED — trying next key
```
| `ANTHROPIC_API_KEY` | Claude (Anthropic) key — tried after Gemini, before Groq. Uses the official `anthropic` SDK, not the OpenAI-compatible path below | — |
| `ANTHROPIC_MODEL` | Everyday Claude model — used for every request that is neither `length=max` nor web-searching | `claude-haiku-4-5-20251001` |
| `ANTHROPIC_MODEL_PREMIUM` | Claude model for `length=max` and any request with web search on. Must be Sonnet 4.6+ / Opus 4.6+ — the `web_search_20260209` tool 400s on older models, which silently drops the research to Gemini | `claude-sonnet-5` |
| `ANTHROPIC_WORKSPACE_ID` | Only for an identity-linked (org SSO personal) API key — required or every call 400s with `anthropic-workspace-id is required`. Console → pick workspace → Settings. Leave blank for a plain workspace-scoped key | — |
| `GROQ_API_KEY` | Groq key (the OpenAI-compatible fallback, after Claude) | — |
| `GROQ_BASE_URL` | Groq inference base URL | `https://api.groq.com/openai/v1` |
| `GROQ_MODEL` | Groq fallback model | `openai/gpt-oss-120b` |
| `GROQ_REASONING_EFFORT` | `low`/`medium`/`high`. gpt-oss bills hidden reasoning tokens against `max_tokens`, so `low` keeps the budget free for the lesson JSON | `low` |
| `GROQ_TPM_BUDGET` | Tokens-per-minute allowance. Groq counts prompt **and** `max_tokens` against it, so requests are trimmed to fit; `0` disables trimming | `8000` |
| `DO_FALLBACK_ENABLED` | Put the DigitalOcean rung back in the chain, after Groq | `false` |
| `DO_API_KEY` | DigitalOcean GenAI key (disabled rung — see above) | — |
| `DO_BASE_URL` | DigitalOcean inference base URL | `https://inference.do-ai.run/v1` |
| `DO_FALLBACK_MODEL` | DigitalOcean fallback model | `llama3.3-70b-instruct` |

> Each provider is skipped automatically if its key is unset. Base URLs and model names have safe non-secret defaults, so only the keys are required in `.env`.

### Gemini model overrides

Every stage's model is set in `.env`, so swapping one needs no code change. Changing a model
name also changes the lesson cache fingerprint, so previously cached lessons invalidate on
their own — no manual purge.

Layout does not depend on the model (see `LESSON_DSL_VERSION`): the frontend computes all
geometry from semantic blocks. A model swap changes lesson wording, latency and cost — never
whether the board renders correctly.

| Variable | Description | Default |
|----------|-------------|---------|
| `GEMINI_RESEARCH_MODEL` | Model for web-grounded research | `gemini-3.5-flash` |
| `GEMINI_LESSON_MODEL` | Model for whiteboard lesson JSON | `gemini-3.5-flash` |
| `GEMINI_QUIZ_MODEL` | Model for quiz generation | `gemini-3.5-flash-lite` |
| `GEMINI_RESEARCH_MODEL_DOWNGRADE` | Tried after all 3 keys of the research model fail | `gemini-2.5-flash` |
| `GEMINI_LESSON_MODEL_DOWNGRADE` | Tried after all 3 keys of the lesson model fail | `gemini-2.5-flash` |
| `GEMINI_QUIZ_MODEL_DOWNGRADE` | Tried after all 3 keys of the quiz model fail | `gemini-2.5-flash-lite` |
| `GEMINI_LESSON_THINKING` | `minimal`/`low`/`medium`/`high`. The DSL prompt already does the planning, so `low` avoids paying for billed thinking tokens | `low` |

> **Why 3.5 and not 3.7?** `gemini-3.7-flash` is the stronger model but is still
> under-provisioned. Probing all three keys: 3.5 answered 3/3 in 2.8-7.6s; 3.7 answered 1/3 and
> returned `504 DEADLINE_EXCEEDED` twice after burning 25s each. Retry 3.7 later by editing one
> `.env` line — `gemini-3.6-flash` is available too. A downgrade rung exists precisely so trying
> a newer model is cheap: if every key of it fails, the request quietly drops to `2.5-flash`
> instead of failing.

### Optional (features disabled if unset)

| Variable | Description | Default |
|----------|-------------|---------|
| `RATE_LIMIT` | API rate limit per client | `1/30seconds` |
| `LOG_FILE` | Mirror of the console log — holds the per-provider failure lines (`[CLAUDE-FALLBACK] HTTP 401: ...`) that say why a request fell through to a weaker rung. Set to `""` to disable | `logs/backend.log` |
| `RECAPTCHA_ENABLED` | Enable reCAPTCHA validation | `false` |
| `RECAPTCHA_SECRET_KEY` | reCAPTCHA v2 secret key (backend) | — |
| `VITE_RECAPTCHA_SITE_KEY` | reCAPTCHA v2 site key (frontend) | — |
| `CORS_ORIGINS` | Allowed CORS origins | `http://localhost:5173` |
| `VITE_API_BASE_URL` | Backend API base URL (frontend). Unset = same-origin (Cloud Run). Set when frontend/backend are split across origins, e.g. `https://api.sirjee.com` | — |
| `VITE_GA_MEASUREMENT_ID` | Google Analytics 4 measurement ID | `G-XXXXXXXXXX` |
| `LANGFUSE_SECRET_KEY` | Langfuse secret key (backend tracing) | `sk-lf-...` |
| `LANGFUSE_PUBLIC_KEY` | Langfuse public key (backend tracing) | `pk-lf-...` |
| `LANGFUSE_BASE_URL` | Langfuse host URL | `https://cloud.langfuse.com` |
| `QUIZ_TIMER_SECONDS` | Seconds per quiz question (backend voice agent) | `6` |
| `VITE_QUIZ_TIMER_SECONDS` | Seconds per quiz question (frontend timer) | `6` |
| `VITE_REPLAY_RECORDING` | Session-replay recorder kill switch — set `off` to stop recording lessons for the admin replay player | on |
| `VITE_APP_MODE` | Frontend run mode. `production` (default) = live LLM lessons. `dev` = zero-cost mode: the board replays ONE fixed pre-recorded lesson bundled in `frontend/public/demo-lesson/` (real audio + quiz, no AI cost); the typed topic is ignored | `production` |
| `REPLAY_RETENTION_DAYS` | Auto-delete session recordings after N days (Mongo TTL). `0` = keep forever | `0` |

> `VITE_` prefixed variables are baked into the frontend at build time by Vite. All others are backend runtime variables.

### Live figures

When a lesson names an object the glyph library does not have, one focused model call (Gemini
first, Groq as backup) draws a **moving** figure of it during the same request, so the learner who
asked sees it. The board checks the drawing and its motion with its own code and falls back to the
lesson model's own figure if either fails. See `backend/live_glyph.py`.

| Variable | Description | Default |
|----------|-------------|---------|
| `LIVE_GLYPH_ENABLED` | Draw a moving figure for objects without stock art, during the request | `true` |
| `LIVE_GLYPH_TIMEOUT` | Seconds the stage may take. It runs alongside the quiz stage, so this only adds wait to quiz-less lessons | `40` |
| `LIVE_GLYPH_AUTO` | A lesson with no figure at all gets one chosen from the narration and drawn, so any topic can move | `true` |
| `LIVE_GLYPH_MAX_PER_LESSON` | Figures drawn per lesson. Each is one model call, two if the first is unusable | `2` |
| `LIVE_GLYPH_REVIEW` | After drawing, render the figure (Pillow) and show it back to the model to mark and correct; a second call picks the better picture. Up to two rounds, only while 25 s of the timeout remain | `true` |
| `LIVE_GLYPH_TOOLS` | Before drawing, one short model call maps the topic to a computed dry run (`backend/trace_tools.py`: sorts, searches, lists, trees, graphs, written sums, fractions, equations, balancing, mole calculations) and fills its inputs; the code does the working, so the run is exact. When no tool fits, the same call picks figure or dry run and a layout card from `backend/skills/` | `true` |
| `LIVE_GLYPH_THINKING` | Gemini 3.x thinking level for the drawing call: `LOW`, `MEDIUM`, `HIGH` | `MEDIUM` |
| `LIVE_FIGURE_DIR` | Folder where every drawn figure is saved as JSON. Empty disables saving | `data/live_figures` |
| `LIVE_FIGURE_STUDIO_TIMEOUT` | Seconds one drawing in the figure studio (`/live`) may take, review included | `150` |

### On-demand glyph synthesis

A lesson that wants a diagram the board cannot draw records the miss; with synthesis on, a
background worker draws it, a vision critic judges it, and it is stored in `glyph_library` so every
later lesson on that topic gets real art for no tokens. See the README for the full loop.

| Variable | Description | Default |
|----------|-------------|---------|
| `GLYPH_SYNTH_ENABLED` | Draw missing glyphs in the background. Off still records demand — that list is the input to deciding what to hand-author next | `false` |
| `GLYPH_SYNTH_MIN_REQUESTS` | How many lessons must ask before a subject is worth drawing. `1` = draw on the first ask | `1` |
| `GLYPH_SYNTH_DAILY_LIMIT` | Ceiling on synthesis runs per rolling day. A run is a brief, up to N drawing attempts and 3 vision votes each — the most expensive thing this app does | `12` |
| `GLYPH_SYNTH_ATTEMPTS` | Drawing attempts before a subject is given up on. Mechanical repairs (bad JSON, geometry outside the box) do not consume one | `4` |
| `GLYPH_SYNTH_AUTO_PUBLISH` | `true` = serve a drawing as soon as the critic passes it. `false` = hold it at `review` until an admin approves it on `/admin`, so nothing reaches a learner unseen | `true` |

> Synthesis needs **node, the frontend sources and Playwright's Chromium** — it runs the board's own
> auditor via `npm run glyphs:draft` and screenshots the result for the critic. A plain API container
> has none of those: it probes once, logs why, records demand and draws nothing. Drain that backlog
> from a machine that can draw with `python -m backend.glyph_synth --from-queue`.

---

### MCP server

The same FastAPI process serves stateless MCP HTTP at `/mcp` (also `/mcp/`).
Anonymous callers can discover tools and run CPU tracers. Lesson and quiz tools
require `Authorization: Bearer <token>`. A supplied invalid credential returns
401 with `WWW-Authenticate: Bearer`; credentials are never logged.

| Variable | Default | Behavior |
|----------|---------|----------|
| `MCP_LESSON_ENGINE` | `client` | `client`: `generate_lesson` / `make_quiz` return Sir Jee's brief and the calling model writes the lesson or quiz, then `submit_lesson` / `submit_quiz` check it (and store a lesson for its board link). The server spends no LLM or TTS credits for MCP use, and the board plays these lessons with the browser's free voice. `server`: Sir Jee's own generator runs on this app's keys (token required over HTTP, `MCP_LESSON_LIMIT_PER_HOUR` applies). Any other value means `client`. |
| `MCP_HTTP_ENABLED` | `true` | Any value other than `true` disables HTTP calls with 404. The mount and session-manager lifespan remain installed. Stdio is unaffected. |
| `MCP_ALLOWED_HOSTS` | `127.0.0.1:*,localhost:*,[::1]:*` | Comma-separated Host values. A missing deployment host returns 421. Add both `sirjee-api.onrender.com` and `sirjee-api.onrender.com:*`: the SDK's port wildcard does not match a bare host. |
| `MCP_ALLOWED_ORIGINS` | `http://127.0.0.1:*,http://localhost:*` | Comma-separated Origin values. An unlisted supplied Origin returns 403; clients without Origin are allowed. Add the actual HTTPS client origins, including bare origins where needed. |
| `MCP_API_TOKENS` | empty | Comma-separated `token` or `token=user_id` entries, with whitespace trimmed. Tokens shorter than 16 characters are ignored with a warning that contains no secret. Unmapped tokens use `mcp:` plus the first six SHA-256 hex characters as their user id. Empty means no authenticated HTTP lesson calls. |
| `MCP_TRACE_LIMIT_PER_MINUTE` | `60` | Rolling HTTP budget shared by all six CPU tools, per authenticated user or anonymous client IP. Use a positive integer. Exceeded calls return a tool error with a retry delay. |
| `MCP_LESSON_LIMIT_PER_HOUR` | `5` | `server` engine only: rolling HTTP budget shared by lesson and quiz tools per authenticated user. Use a positive integer; rejected attempts do not reach the generator. On the `client` engine the lesson tools count against `MCP_TRACE_LIMIT_PER_MINUTE`. |
| `MCP_USER_ID` | `anonymous` | Trusted stdio history reader; stdio has no rate limit. HTTP history uses the token's account or `anonymous`, never this setting. Only that account's sessions and anonymous sessions are readable. |
| `MCP_ALLOW_WEB_SEARCH` | `false` | Only `true` enables the existing expensive lesson web-search option. Otherwise requests for web search return a clear tool error. |
| `PUBLIC_APP_URL` | empty | Frontend base URL for lesson replay links. Empty omits links while retaining the lesson id; an incorrect URL produces broken replay links. |

Host and origin settings are captured at startup; restart after changing them.
Tokens, HTTP enablement, limits, stdio identity, search opt-in and replay URL are
read at call time. Invalid integer limit settings prevent app startup; the access
helper alone falls back to defaults. Nonpositive limits are treated as one call.
Budgets are in memory per process, reset on restart, and are not shared across
replicas. Anonymous keys use the ASGI client IP, so configure trusted proxy IP
handling in the server when deploying behind a proxy. Stateless mode needs no
`Mcp-Session-Id` CORS exposure. Each server instance has one session-manager
lifespan; tests needing another lifespan should use `build_server()`.

### A2A agents

`python -m backend.a2a_agents all` starts three A2A (v1.0, JSON-RPC + SSE)
services, each with its own agent card at `/.well-known/agent-card.json`:
research (`research`, `check`), lesson (`teach`) and narration (`prerender`,
`speak`). The website asks the lesson agent first and the narration agent for
missing audio; whenever an agent cannot be reached, the same work runs
in-process, so stopping the agents never breaks a lesson.

| Variable | Default | Behavior |
|----------|---------|----------|
| `A2A_ENABLED` | `true` | `false` keeps every hop in-process (the agents can still run). The deploy configs (Dockerfile targets: Render, Cloud Run, GitHub Actions) set `false`, because that container does not start the agent servers. |
| `A2A_RESEARCH_URL` / `A2A_LESSON_URL` / `A2A_NARRATION_URL` | `http://127.0.0.1:8101` / `:8102` / `:8103` | Where each agent listens (its port) and the URL its card advertises. |
| `A2A_TOKEN` | empty | Shared bearer secret for the website and the agents (trusted callers). Empty trusts loopback callers only; set it whenever an agent is reachable from another host. Outside agents may instead use a personal "Connect your AI" token or an `MCP_API_TOKENS` entry: they share the MCP lesson budget, never get web search unless `MCP_ALLOW_WEB_SEARCH=true`, and see crash references, not error details. 20 wrong tokens from one address in a minute lock it out for a minute (429). |
| `A2A_DOWN_SECONDS` | `30` | After an agent fails to answer, how long hops skip it and work in-process. |
| `A2A_NARRATION_PREWARM_STEPS` | `4` | Opening lines the narration agent records as soon as a lesson is made. `0` turns pre-recording off. |
| `A2A_TASK_TTL_DAYS` | `7` | Days task copies stay in the `a2a_tasks` collection (for `tasks/get` after a restart). `0` keeps them. |
| `A2A_FACT_CHECK` | `true` | The research agent reads each new lesson's narration against its grounded research, alongside the quiz, and corrects wrong lines before caching. |
| `FACT_CHECK_WAIT_SECONDS` | `20` | Once the quiz is written, how much longer a lesson waits for its fact-check before shipping as written. |

## Production (Vercel — the live deploy)

Two Vercel projects: `sir-jee` builds `frontend/` (https://sir-jee.vercel.app) and
`sir-jee-api` runs the backend as one Python function (https://sir-jee-api.vercel.app).

- Backend variables live in the `sir-jee-api` project settings. Everything in
  **Required**, **Accounts and admin** and the Groq rows of the fallback chain must be
  there; `CORS_ORIGINS` must list the frontend origin; `LOG_FILE` is empty.
- The frontend project needs only `VITE_API_BASE_URL=https://sir-jee-api.vercel.app`
  (plus the optional `VITE_*` keys), set for the Production environment.
- Deploy the backend with `bash deploy/vercel/deploy.sh`, the frontend with
  `vercel deploy --prod` from the repo root.
- A function has no writable disk and cannot hold a WebSocket: live figures are not
  saved to `data/live_figures` there, and the board speaks from stored narration
  instead of the live voice session.

## Production (GCP Cloud Run)

### GCP Secret Manager

Sensitive values stored as secrets and mounted at runtime by Cloud Run:

| Secret Name | Description |
|-------------|-------------|
| `GOOGLE_API_KEY` | Google Gemini API key |
| `RECAPTCHA_SECRET_KEY` | reCAPTCHA v2 secret key |
| `LANGFUSE_SECRET_KEY` | Langfuse secret key |
| `LANGFUSE_PUBLIC_KEY` | Langfuse public key |

Create them:

```bash
echo -n "your-value" | gcloud secrets create SECRET_NAME --data-file=-
```

Grant Cloud Run access:

```bash
gcloud secrets add-iam-policy-binding SECRET_NAME \
  --member="serviceAccount:YOUR_SA@PROJECT.iam.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"
```

### Cloud Run Environment Variables

Non-secret config passed from GitHub Actions Variables to Cloud Run at deploy time:

| Variable | Value |
|----------|-------|
| `RECAPTCHA_ENABLED` | `true` |
| `LANGFUSE_BASE_URL` | `https://cloud.langfuse.com` |
| `RATE_LIMIT` | `1/30seconds` |

> These are set as GitHub Variables (see below) and referenced in `deploy.yml`.

---

## GitHub Actions

### Secrets (repo Settings > Secrets and variables > Actions > Secrets)

Used for GCP authentication during deployment:

| Secret | Description |
|--------|-------------|
| `WIF_PROVIDER` | Workload Identity Federation provider |
| `WIF_SERVICE_ACCOUNT` | GCP service account email |
| `GCP_PROJECT_ID` | GCP project ID |

### Variables (repo Settings > Secrets and variables > Actions > Variables)

Public values passed as Docker build args for the frontend build:

| Variable | Description | Example |
|----------|-------------|---------|
| `VITE_GA_MEASUREMENT_ID` | GA4 measurement ID (frontend build arg) | `G-XXXXXXXXXX` |
| `VITE_RECAPTCHA_SITE_KEY` | reCAPTCHA site key (frontend build arg) | `6Lc...` |
| `RECAPTCHA_ENABLED` | Enable reCAPTCHA on Cloud Run | `true` |
| `LANGFUSE_BASE_URL` | Langfuse host URL for Cloud Run | `https://cloud.langfuse.com` |
| `RATE_LIMIT` | API rate limit for Cloud Run | `1/30seconds` |
| `VITE_QUIZ_TIMER_SECONDS` | Quiz timer (frontend build arg) | `6` |
| `QUIZ_TIMER_SECONDS` | Quiz timer (Cloud Run env var) | `6` |

> `VITE_*` variables are baked into the frontend at Docker build time. The rest are passed as Cloud Run env vars at deploy time. None are secrets — use GitHub Variables (not Secrets) so they appear in build logs for debugging.
