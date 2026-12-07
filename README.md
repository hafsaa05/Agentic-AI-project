# Agentic-AI-project

# Clarimind — AI Whiteboard Tutor

An AI-powered educational platform that turns any topic into a real-time animated whiteboard lesson, narrated by a voice AI. Built for the **Gemini Agent Hackathon 2026**.

---

## What It Does

1. User enters a topic, name, age group, and difficulty level
2. A 3-agent AI pipeline researches the topic, generates a structured visual lesson + quizzes
3. The lesson renders on an animated chalkboard canvas (custom drawing DSL)
4. A voice AI narrates each step aloud in real-time, then runs a quiz

---

## Architecture Overview

```
Browser (React SPA)
    │
    ├── POST /api/generate-lesson  ──→  3-Agent Gemini Pipeline
    │                                       ├─ Research Agent (Gemini 3.1 Flash Lite + Google Search)
    │                                       ├─ Lesson Agent  (Gemini 3 Flash → Drawing DSL JSON)
    │                                       └─ Quiz Agent    (Gemini 3 Flash → MCQ JSON)
    │
    └── WS  /ws/voice/{id}         ──→  Voice Narration Agent
                                            └─ Gemini 2.5 Flash Native Audio (real-time PCM stream)
```

If Gemini returns a 429 (quota exhausted) or any error, every stage retries the other Gemini keys, then a same-family downgrade model, then falls back to **Groq** (`openai/gpt-oss-120b` via OpenAI-compatible API).

---

## Tech Stack

### Backend

| Package | Version | Purpose |
|---|---|---|
| `fastapi` | 0.136.1 | HTTP API + WebSocket server |
| `uvicorn` | 0.46.0 | ASGI server |
| `google-adk` | 2.2.0 | Google Agent Development Kit — multi-agent orchestration, Runner, live audio sessions |
| `google-genai` | 2.8.0 | Google Generative AI Python SDK — types, content, speech config |
| `pydantic` | 2.12.4 | Request validation |
| `slowapi` | 0.1.9 | Rate limiting |
| `httpx` | 0.28.1 | Async HTTP (reCAPTCHA verification) |
| `langfuse` | 4.7.1 | LLM observability + tracing (optional) |
| `better-profanity` | — | Profanity filtering |
| `python-dotenv` | 1.1.0 | Environment variable loading |

### Frontend

| Package | Version | Purpose |
|---|---|---|
| React | 19.2 | UI framework |
| TypeScript | 5.9 | Type safety |
| Vite | 7.x | Build tool + dev server |
| MUI (Material UI) | 7.x | Component library |
| React Router | 7.x | Client-side routing |
| Framer Motion | 12.x | Animations |

---

## AI Models

### Lesson Generation Pipeline (Google ADK — `Runner` + `run_async`)

| Agent | Model | Role | Tools |
|---|---|---|---|
| `topic_researcher` | `gemini-3.5-flash` | Web research for accurate, up-to-date content | `google_search` |
| `lesson_generator` | `gemini-3.5-flash` | Converts research into Drawing DSL JSON | none |
| `quiz_generator` | `gemini-3.5-flash-lite` | Generates MCQ quizzes per scene | none |

> Every model name here is an `.env` variable — see [ENV.md](ENV.md#gemini-model-overrides). `gemini-3.7-flash` is the stronger model but is currently under-provisioned (1/3 keys answered in testing; two `504 DEADLINE_EXCEEDED` after 25s each), so 3.5 is the default. Swapping is one line, and a failed swap degrades to the downgrade rung rather than failing the request.

### Voice Narration (Google ADK — `Runner` + `run_live`)

| Agent | Model | Role |
|---|---|---|
| `narration_agent` | `gemini-2.5-flash-native-audio-preview-12-2025` | Real-time step-by-step narration via native audio output |

- Voice: **Kore** (Google prebuilt voice)
- Output: raw PCM audio streamed over WebSocket, played in browser via Web Audio API
- No microphone input — narration only, one-way audio
- Sessions stored in-memory (`InMemorySessionService`) — not persisted across server restarts

### Fallback (Groq)

| Stage | Primary | Downgrade | Fallback |
|---|---|---|---|
| Research | `gemini-3.5-flash` ×3 keys | `gemini-2.5-flash` ×3 keys | `openai/gpt-oss-120b` |
| Lesson | `gemini-3.5-flash` ×3 keys | `gemini-2.5-flash` ×3 keys | `openai/gpt-oss-120b` |
| Quiz | `gemini-3.5-flash-lite` ×3 keys | `gemini-2.5-flash-lite` ×3 keys | `openai/gpt-oss-120b` |

Each request starts on a different key (round-robin), so the three keys share load and their
per-key free-tier quotas add up instead of key 1 absorbing everything. A 429/401 rotates to the
next key *and* puts that key on cooldown so later requests skip it; a 503/404 is model-wide, so
it skips that model's remaining keys entirely and drops straight to the downgrade rung.
See [ENV.md](ENV.md#llm-fallback-chain) for `GEMINI_KEY_ROTATION`.

Groq's OpenAI-compatible endpoint (`https://api.groq.com/openai/v1`) is the last rung. Two things
shape requests to it: `gpt-oss-120b` is a reasoning model whose hidden reasoning tokens are billed
against `max_tokens` (hence `GROQ_REASONING_EFFORT=low`), and prompt + `max_tokens` share a single
per-minute allowance (hence `GROQ_TPM_BUDGET`, which trims oversized requests before they 413).

A DigitalOcean rung is implemented but disabled — see `DO_FALLBACK_ENABLED` in [ENV.md](ENV.md).

Fallback lesson/quiz generation has no live web search, so results may be less current than the
Gemini pipeline. If research itself cannot be produced at all, the lesson continues ungrounded from
the topic rather than failing the request.

---

## Drawing DSL

The lesson generator outputs a custom JSON Drawing DSL — not natural language. The frontend renders it on a `<canvas>` element step by step.

**Supported draw types:**

| Type | Description |
|---|---|
| `path` | Freeform SVG-style path |
| `line` | Straight line segment |
| `arrow` | Line with arrowhead |
| `circle` | Full circle |
| `ellipse` | Ellipse |
| `rect` | Rectangle |
| `text` | Text label |
| `annotation` | Callout annotation |
| `brace` | Curly brace |

Each lesson step contains a list of draw commands + a narration string. Steps are grouped into scenes. Quizzes are inserted after each scene.

### Stock glyphs

The model does **not** hand-place coordinates for real objects. An anatomical heart is ~17
primitives — past what a model places correctly and past the token budget besides. Instead it
names a picture the board already knows how to draw:

```json
{"block":"diagram","kind":"figure","glyph":"heart",
 "labels":[{"text":"Left ventricle","part":"left_ventricle"},
           {"text":"Aorta","part":"aorta"}]}
```

~55 output tokens against ~2000 for hand-drawn geometry, and the picture is identical every time.
Art lives in `frontend/src/board/glyphs/`; each glyph exposes named anchor points, and
`compileFigure` places the labels in left/right gutters with leader lines.

**120 glyphs ship today**, grouped in `backend/models/glyphs.py`:

| | |
|---|---|
| human body | `alveolus` `artery_vein` `blood_cells` `brain` `digestive_system` `ear` `eye` `heart` `kidney` `long_bone` `lungs` `nephron` `neuron` `reflex_arc` `skeleton` `skin` `synovial_joint` `tooth` |
| life & cells | `amoeba` `animal_cell` `bacterium` `butterfly_life_cycle` `chloroplast` `chromosome` `dna` `energy_pyramid` `enzyme` `flower` `food_chain` `golgi_apparatus` `leaf` `mitochondrion` `mitosis` `mushroom` `nucleus` `osmosis` `photosynthesis` `plant_cell` `root_system` `seed` `virus` |
| chemistry | `ammonia` `benzene` `carbon_dioxide` `chromatography` `covalent_bond` `crystal_lattice` `distillation` `electrolysis` `filtration` `ionic_bond` `methane` `periodic_table` `ph_scale` `states_of_matter` `water_molecule` |
| physics | `atom` `battery` `circuit` `concave_mirror` `electromagnet` `em_spectrum` `generator` `heat_transfer` `hydraulic_press` `inclined_plane` `lens` `lever` `logic_gate` `magnet` `motor` `parallel_circuit` `pendulum` `periscope` `prism` `pulley` `spring` `thermometer` `total_internal_reflection` `transformer` `wave` `wheel_and_axle` |
| earth & space | `atmosphere_layers` `carbon_cycle` `comet` `earth` `earth_layers` `galaxy` `greenhouse_effect` `moon_phases` `plate_tectonics` `rock_cycle` `soil_profile` `solar_eclipse` `solar_system` `star_life_cycle` `tides` `volcano` `water_cycle` |
| machines | `airfoil` `camera` `four_stroke_engine` `gear_train` `jet_engine` `microscope` `rocket` `steam_turbine` `truss_bridge` `wind_turbine` |
| maths | `angle_types` `circle_parts` `cone` `coordinate_plane` `cube` `cylinder` `number_line` `right_triangle` `sphere` `triangle_types` `venn_diagram` |

The prompt is shown the grouped catalogue, not the flat list: a hundred-plus names in one
alphabetical run is something the model has to read to the end before it knows whether the art
exists. `GLYPH_NAMES` stays the flat, sorted contract with the board and `GLYPH_GROUPS` is a presentation of it, with a
test that fails if they disagree.

**Adding one:** either author `<name>.ts` exporting a `Glyph` and register it in `registry.ts`, or
drop a `<name>.json` spec into `glyphs/specs/` — that folder is globbed at build time, so a spec
registers itself by filename and needs no code edit. Either way, add the same name to `GLYPH_NAMES`
*and a group* in `backend/models/glyphs.py`.
`backend/tests/test_glyph_sync.py` fails if the lists drift — a name the prompt offers but the board
lacks would make the diagram silently vanish from the lesson with no error anywhere, and a name
missing from a group is art the model is never told exists.

**Every glyph holds six invariants** (`glyphs.test.ts`): the board contract pre-repair, the contract
again *with its labels compiled on*, every anchor sitting on real art rather than blank board, at
least six anchors so the prompt's "name 6-10 parts" is followable, no two default labels on one
point, and a primitive count between 4 and 110. Registry-wide, no two glyphs may claim the same
alias and no alias may shadow another glyph's name. Two long-standing bugs in the original twelve
fell out of these when they were written: `water_cycle` had a `collection` anchor pointing at empty
board, and `earth_layers`' `"earth"` alias silently fought the `earth` glyph for the name.

**Before authoring or debugging a glyph, read `frontend/src/board/glyphs/GOTCHAS.md`** — the
failure modes that cost an iteration each, including the ones that fail *silently*.

**Authoring loop:** `npm run glyphs` writes `frontend/glyph-sheet.html` — every glyph on a 20px
coordinate grid with its anchor points marked, click to toggle the grid off. It also fails the run
if a glyph breaks the board contract *before* the repair pass, which is stricter than the check
model-authored figures get: repair silently DROPS an out-of-box primitive, so a glyph with a vessel
running past its box would render with the vessel missing and still audit clean afterwards.

### Synthesising a glyph the library lacks

`python -m backend.glyph_synth "cvt transmission"` drafts a new glyph for review.

The gate that matters is **semantic**, not geometric. Asked to hand-draw a CVT with no glyph, the
model produced two plain circles and a belt — geometrically flawless, and a picture of a bicycle
chainring. It passed every check the board had, because the Board Contract tests containment and
overlap and has no idea what the drawing is *meant to be*.

So the pipeline adds the missing gate:

| Stage | What it does |
|---|---|
| **brief** | names the object's defining features, and what a bad drawing of it would be mistaken for |
| **draw** | emits a declarative spec (`spec.ts` vocabulary) — data, never code, so it cannot reach outside the shape kit |
| **audit** | the board's *own* auditor via `npm run glyphs:draft`, pre-repair |
| **render** | rasterises, so the critic sees what a student would see |
| **critic** | three independent vision passes over the render — and explicitly: *could this be mistaken for one of the confusables?* |

For a CVT the brief independently produced "fixed-ratio belt drive / bicycle chainring and cog" as
the trap to avoid — precisely the picture the unaided model drew.

Three details do the real work:

- **The critic votes.** A single pass is noisy in both directions: one run called a correct
  split-cone drawing a "fixed-ratio belt drive", which would have discarded a good glyph, and a
  lone false pass would ship a bad one. A feature must fail a majority to count as missing.
- **The artist sees its own work.** Failed attempts feed the *rendered image* back into the next
  draw call, not just text. The critic can see the picture and the artist cannot, so "it still
  looks like a belt drive" is unactionable on its own.
- **Two budgets.** Bad JSON, an invented role, or geometry outside the box is a cheap mechanical
  miss and is repaired in place; only a drawing the critic rejects costs an attempt. Before this
  split, a run spent four of five attempts on typos and never acted on what the critic said.

Run by hand, output is a **draft plus a PNG** and nothing ships on its own — a plausible-but-wrong
picture teaches confidently, so a human accepts it. To ship one permanently: move
`drafts/<name>.json` into `glyphs/specs/` and add the name to `GLYPH_NAMES`. Specs register by
filename — no code edit — and `test_glyph_sync.py` covers both halves of the registry.

Part names are matched loosely — `"aortic arch"` finds `aorta` — but never ambiguously: `"vena
cava"` scores equally against `superior_` and `inferior_vena_cava` and is dropped rather than
guessed.

### On-demand glyphs: a miss becomes art, once

A lesson that wants a picture the library lacks logs `[V2] Unknown glyph 'cvt'` — and that miss is
now recorded rather than just printed. With `GLYPH_SYNTH_ENABLED=true` it also queues the pipeline
above, so the *next* lesson on that topic gets real art instead of the model's own primitives.

```
lesson wants `cvt`  →  no such glyph  →  the NAME is recorded  →  fallback drawing served NOW
                                          ↓ background, minutes
                    the SPEC is stored  ←  vision critic passes
next lesson wanting `cvt`  →  spec already in the library, zero tokens
```

The request path never waits: synthesis is a brief, up to four drawing attempts and three vision
votes each. The lesson that paid the latency of the miss gets nothing; every later one gets the art.

Specs live in MongoDB (`glyph_library`), not in the frontend bundle — art drawn after a deploy
cannot be globbed into it. Ready specs are loaded into memory at startup and travel to the board
inside the lesson as `glyph_spec` on the figure block; `board/glyphs/runtime.ts` builds them, and
is the only place a spec from off the wire is trusted. Shipped art always wins a name collision:
a lesson payload can never override a reviewed `heart` with an unreviewed one.

| Status | Meaning |
|---|---|
| `requested` | somebody wanted it; nothing drawn yet, or this host cannot draw |
| `review` | drawn and it passed the critic, waiting for an admin (`GLYPH_SYNTH_AUTO_PUBLISH=false`) |
| `ready` | resolvable right now — the spec is served with the lesson |
| `rejected` | drawn and wrong, or an admin pulled it. Never retried, never served; the draft is kept |

A run that *crashes* — no browser, a dead key, a bug in the pipeline — is **not** a rejection. It is
counted and left `requested`, and only retired after three failed runs. The distinction matters:
`rejected` is permanent, and a Playwright bug once retired a subject the pipeline could draw
perfectly well the moment the bug was fixed.

A stored spec answers to its **aliases** as well as its name. The brief already produces "the
alternative names a student might type", and without them a lesson asking for `cvt` and one asking
for `continuously_variable_transmission` would each pay for their own drawing of the same object —
the exact cost this subsystem exists to remove. An alias can never take a name that already draws,
shipped or synthesised: it is a guess by the briefing model, and a guess must not repoint an
established name.

Publishing a glyph **evicts the cached lessons that predate it** — their cache keys are recorded
against the miss — so a topic already in the cache stops serving its fallback drawing instead of
keeping it for the rest of the TTL.

Four things keep the cost bounded: one worker (not a task per miss), a run charged to the daily
budget *before* it starts so a hang still counts, a permanent `rejected` so a subject the critic
threw out is never redrawn, and `GLYPH_SYNTH_MIN_REQUESTS` to hold out for repeat demand.

Synthesised glyphs are deliberately **not** added to the prompt catalogue. `LESSON_FINGERPRINT`
hashes the prompt into every cache key at import time, so a catalogue that grew after startup would
put two different prompts behind one key. They do not need advertising: the prompt already tells the
model to name an object that is *not* in the list and send a fallback drawing, which is how the
demand gets recorded in the first place — and that same name is what resolves once the art exists.

The pipeline shells out to `npm run glyphs:draft` and drives a headless Chromium, so it only runs
where node, the frontend sources and Playwright are present. A plain API container has none of
them: it probes once, logs why, records demand and draws nothing. Drain the backlog from a dev
machine instead:

```bash
python -m backend.glyph_synth --from-queue --limit 5
```

`GET /api/admin/glyphs` lists the library and the demand behind it;
`POST /api/admin/glyphs/{name}/approve` publishes a reviewed draft and
`POST /api/admin/glyphs/{name}/reject` pulls one out of service for good. The **Glyph library**
panel on `/admin` is the same data: what was asked for, what got drawn, the critic's vote, and
Publish / Pull on the rows where there is a decision to make.

> **The honest caveat:** auto-publish serves a picture no person has looked at. The vision critic is
> a real gate — it is what caught the chainring — but it is not a teacher. Set
> `GLYPH_SYNTH_AUTO_PUBLISH=false` to hold every drawing at `review` until someone approves it.

---

## API

### `GET /api/health`
Returns `{"status": "healthy"}`.

### `POST /api/generate-lesson`
Rate-limited: **1 request per 30 seconds per IP**.

Request body:
```json
{
  "topic": "How does photosynthesis work?",
  "name": "Abdul",
  "age_group": "18-40",
  "difficulty": "beginner",
  "recaptcha_token": ""
}
```

Response: full lesson JSON (title, steps with DSL draw commands + narrations, quizzes).

Generation takes **30–90 seconds** depending on Gemini quota and topic complexity.

### `WS /ws/voice/{session_id}`
WebSocket for real-time voice narration.

**Protocol:**

1. Client → server: `{"type": "start_lesson", "lesson": {...}}` — full lesson JSON
2. Server → client (binary): raw PCM audio chunks per narration step — headerless
   s16le, mono, 24 kHz. The browser's playback `AudioContext` is created at the
   same rate, and the worklet reports how many samples it has actually played.
3. Server → client (text frames):

| Message | Meaning |
|---|---|
| `{"type": "advance_step", "step": N}` | Canvas should show step N |
| `{"type": "start_quiz", "scene": N, "questions": [...]}` | Show quiz overlay |
| `{"type": "quiz_question", "scene": N, "question_index": N}` | Start answer timer |
| `{"type": "quiz_question_ready", ...}` | Timer running |
| `{"type": "quiz_results", "scene": N, "answers": [...]}` | Scene scored |
| `{"type": "turn_complete"}` | Agent finished speaking this turn |
| `{"type": "interrupted"}` | Learner spoke over the tutor; drop queued audio |
| `{"type": "transcript", "role": "model", "text": "...", "at": 12.5}` | Narration transcript delta |
| `{"type": "transcript", "role": "user", "text": "..."}` | Learner's speech, transcribed |
| `{"type": "narration_complete", "quiz_results": {...}}` | Lesson + quiz fully done |
| `{"type": "error", "code": "...", "step": N, "message": "..."}` | Session died; `step` is the resume point |

`transcript` deltas carry `at`: seconds of narration audio already streamed when
that text was produced. Gemini generates well ahead of playback, so delta arrival
is not speech time — the client compares `at` against how much audio the worklet
has actually played, which is what makes the caption highlight land on the word
being spoken. `error.code` is one of `quota_exhausted`, `provider_unavailable`,
`internal`.

4. Client → server (text):

| Message | Meaning |
|---|---|
| `{"type": "quiz_answer", "selected": "A"}` | User selected option A (or `null` for timeout) |
| `{"type": "text_input", "text": "..."}` | Free-text question to the agent |

---

## MCP Server (use Sir Jee from Claude, ChatGPT, Gemini, Cursor)

Sir Jee is also an [MCP](https://modelcontextprotocol.io) server. An MCP client's model reads the question; Sir Jee computes the exact dry run (18 tracers: sorting, searching, trees, graphs, shortest paths, recursion, DP tables, written arithmetic, fractions, equations, balancing, moles, molar mass, formulas, concepts) and helps make full whiteboard lessons and quizzes.

**MCP use spends no Sir Jee AI credits** (default `MCP_LESSON_ENGINE=client`): for a lesson or quiz, Sir Jee hands the client its brief, the client's own model (Claude, ChatGPT, Gemini...) writes it, and Sir Jee checks it, stores it and returns a board link. The board plays those lessons with the browser's free voice.

- **Local (stdio)**: `claude mcp add sir-jee -- "<repo>/.venv/Scripts/python.exe" "<repo>/scripts/sir_jee_mcp.py"`
- **Remote (HTTP)**: the backend serves it at `/mcp`; a bearer token (`MCP_API_TOKENS`) is needed to store lessons for board links.
- **Smoke test**: `.venv/Scripts/python scripts/mcp_smoke.py` (38 free checks).

Setup for every client, settings and access rules: [docs/MCP.md](docs/MCP.md). Build plan and progress: [docs/MCP_PLAN.md](docs/MCP_PLAN.md). With-vs-without evaluation: [docs/MCP_EVAL.md](docs/MCP_EVAL.md).

## Security Layers

| Layer | Mechanism |
|---|---|
| Rate limiting | slowapi — 1 lesson per 30s per IP |
| reCAPTCHA v3 | Optional — disabled by default, enable with `RECAPTCHA_ENABLED=true` |
| Input sanitization | HTML tag rejection, control character stripping, length limits |
| Profanity filter | `better-profanity` library |
| Prompt injection detection | Regex patterns for jailbreak phrases (`ignore previous instructions`, `DAN`, `act as`, etc.) |
| Sensitive topic blocklist | Regex-based blocklist rejecting dangerous/harmful topics |
| CORS | Configurable via `CORS_ORIGINS` env var |

---

## Observability

Token usage is logged for every AI call:
```
[RESEARCH] Done in 4.2s — 23 events, 3841 chars | tokens in=512 out=1204 total=1716
[LESSON]   Done in 8.1s — 41 events, 6203 chars | tokens in=4831 out=2109 total=6940
[QUIZ]     Done in 3.3s — 15 events, 1822 chars | tokens in=3201 out=498  total=3699
[DO-FALLBACK] Tokens — input: 4200, output: 1800, total: 6000
```

If Langfuse is configured, all agent calls (research, lesson, quiz, voice turns, quiz answers) are traced with input/output/latency/token counts visible in the Langfuse dashboard.

---

## Frontend Pages

| Route | Component | Description |
|---|---|---|
| `/` | `LandingPage` | Topic input, personalization, topic suggestion pills |
| `/board/:topic` | `BoardPage` | Animated chalkboard canvas + voice narration + quiz overlay + score |
| `/terms` | `TermsPage` | Terms of use + privacy policy |

**Personalization options:**
- Age groups: 1–5, 6–10, 10–18, 18–40, 40–60, 60+
- Difficulty: Beginner, Intermediate, Advanced

User preferences (name, age group, difficulty, terms agreement) persist to `localStorage`.

---

## Local Development

### Prerequisites
- Python 3.11+
- Node.js 18+
- Google AI Studio API key — [get one free at aistudio.google.com](https://aistudio.google.com)

### Setup

```bash
# Clone
git clone <repo>
cd clarimind

# Backend dependencies
pip install fastapi uvicorn google-adk google-genai python-dotenv slowapi httpx langfuse better-profanity scalar_fastapi pydantic

# Frontend dependencies
cd frontend && npm install
```

### Environment

Copy `.env.example` to `.env` in the project root:

```env
GOOGLE_API_KEY=your-google-ai-studio-key

# Gemini models — swap any of these without touching code
GEMINI_RESEARCH_MODEL=gemini-3.5-flash
GEMINI_LESSON_MODEL=gemini-3.5-flash
GEMINI_QUIZ_MODEL=gemini-3.5-flash-lite

# Groq fallback (optional but strongly recommended)
GROQ_API_KEY=gsk_...
GROQ_MODEL=openai/gpt-oss-120b
GROQ_REASONING_EFFORT=low
GROQ_TPM_BUDGET=8000

# Rate limiting
RATE_LIMIT=1/30seconds

# reCAPTCHA — leave disabled for local dev
RECAPTCHA_ENABLED=false
RECAPTCHA_SECRET_KEY=
VITE_RECAPTCHA_SITE_KEY=

# CORS
CORS_ORIGINS=http://localhost:5173

# Google Analytics (optional)
VITE_GA_MEASUREMENT_ID=

# Quiz timer (seconds per question)
QUIZ_TIMER_SECONDS=6
VITE_QUIZ_TIMER_SECONDS=6

# Langfuse tracing (optional)
LANGFUSE_SECRET_KEY=
LANGFUSE_PUBLIC_KEY=
LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

> **Important:** Keep `VITE_RECAPTCHA_SITE_KEY` empty locally. Setting it to a placeholder like `your-site-key-here` loads the reCAPTCHA script with an invalid key, which silently hangs the Start Learning button and prevents navigation.

### Run

```bash
# Terminal 1 — backend (from project root)
uvicorn backend.main:app --reload --port 8000

# Terminal 2 — frontend
cd frontend && npm run dev
# → http://localhost:5173
# API calls auto-proxy to http://localhost:8000
```

### Production Build

```bash
cd frontend && npm run build
# Outputs to frontend/dist/
# FastAPI serves it automatically from /

uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

---

## Known Limitations (honest)

- **Gemini free tier quota** (429) hits quickly under any real load. The Groq fallback kicks in automatically but produces ungrounded lessons — no live search, knowledge is from training data only.
- **Groq's free tier is 8,000 TPM**, shared by the research, lesson and quiz calls of a single request. When all three fall back in the same minute the later ones are rate-limited and wait out the window, adding ~20-30s. The request still completes; it is slower.
- **Voice sessions are in-memory.** `InMemorySessionService` means if the server restarts mid-lesson, the voice session is lost and the user sees a disconnected state.
- **No microphone input.** The voice agent narrates only. Users can type questions (sent as `text_input` WebSocket messages) but cannot speak to the agent.
- **Lesson generation is slow.** 30–90 seconds is normal due to the sequential 3-agent pipeline. This is inherent to the approach, not a bug.
- **Newest Gemini models are unevenly provisioned.** `gemini-3.7-flash` is GA but returned `504 DEADLINE_EXCEEDED` on 2 of 3 keys in testing, so the default is `gemini-3.5-flash`. Every model name is an `.env` variable and each agent has a downgrade rung, so trying a newer model is cheap and a bad one degrades instead of failing.
- **Canvas DSL validation** strips invalid draw commands (out-of-bounds coordinates, unknown types) silently, which can occasionally leave visual gaps in a lesson.
- **Single-server deployment.** No horizontal scaling — WebSocket voice sessions are pinned to one server process.

---

## Project Structure

```
clarimind/
├── .env                        # Environment variables (not committed)
├── .env.example                # Template
│
├── backend/
│   ├── main.py                 # FastAPI app, API routes, WebSocket voice handler
│   ├── config.py               # Env var loading
│   ├── lesson_generator.py     # 3-agent lesson + quiz pipeline (Gemini ADK)
│   ├── voice_agent.py          # Narration agent factory (gemini native audio)
│   ├── voice_session.py        # State machine: NARRATING → QUIZ_INTRO → QUIZ_READING → QUIZ_WAITING → QUIZ_REVEAL → COMPLETE
│   ├── fallback_llm.py         # Groq fallback for research / lesson / quiz
│   ├── observability.py        # Langfuse tracing + token usage logging
│   ├── middleware/
│   │   ├── cors.py
│   │   └── rate_limiter.py
│   ├── models/
│   │   └── requests.py         # Pydantic request schemas
│   └── security/
│       ├── recaptcha.py        # Google reCAPTCHA v3 verification
│       ├── sanitizer.py        # Input sanitization pipeline
│       └── blocklist.py        # Prompt injection + sensitive topic detection
│
└── frontend/
    ├── vite.config.ts          # Proxies /api and /ws to :8000 in dev
    └── src/
        ├── App.tsx             # Route definitions
        ├── pages/
        │   ├── LandingPage.tsx
        │   ├── BoardPage.tsx
        │   └── TermsPage.tsx
        ├── components/
        │   ├── board/          # ChalkboardCanvas, DrawCommand renderer
        │   ├── landing/        # NameField, AgeGroupChips, DifficultyChips, TopicInput
        │   ├── quiz/           # QuizOverlay
        │   └── score/          # ScoreSlide, Certificate
        ├── hooks/
        │   ├── useLesson.ts        # POST /api/generate-lesson, returns lesson state
        │   ├── usePlayback.ts      # Step advancement, speed control, jump-to
        │   ├── useVoiceSession.ts  # WebSocket voice session, audio playback
        │   ├── useQuiz.ts          # Quiz state, countdown timer, answer tracking
        │   └── useRecaptcha.ts     # reCAPTCHA v3 token execution (safe — no hang on bad key)
        ├── utils/
        │   ├── analytics.ts    # Google Analytics 4 event tracking
        │   └── validation.ts   # Name/topic form validation
        └── types/
            └── lesson.ts       # TypeScript types for lesson JSON schema
```
