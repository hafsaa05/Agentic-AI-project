# Sir Jee as an MCP server: implementation plan

Status: Phases 1-10 done (see the Progress section at the end). Written 2026-11-30 against commit `8830001`.

> **SDK note (Phase 1 finding):** the installed SDK is `mcp==2.3.0`, where `FastMCP` was renamed
> `MCPServer` (`from mcp.server.mcpserver import MCPServer`) and result attributes are snake_case.
> Wherever this plan says FastMCP, read MCPServer. Details: `docs/MCP_SDK_NOTES.md`.
Baseline before any change: `python -m pytest -q backend/tests` gives **1055 passed**.

Goal: any MCP client (Claude Desktop, Claude Code, other Claude sessions, ChatGPT,
Gemini CLI, Cursor, MCP Inspector) can call Sir Jee's exact dry runs and lesson
generator. The client's own model (e.g. Opus 5.5) does the reading and talking;
Sir Jee does the computing it already does well (exact, checked step-by-step runs).

Rule for every phase: a phase is done only when its tests pass AND the full suite
still passes (`1055 + new tests`, zero failures). No phase starts on a red suite.

---

## 0. Facts from the codebase this plan depends on

| Fact | Where | Consequence for the MCP |
|---|---|---|
| `trace_tools.call(name, args) -> dict`, raises `ToolError` with a fix-it message | `backend/trace_tools.py:506` | `trace_algorithm` is a thin wrapper. `ToolError` maps to an MCP error result (`isError: true`) so the client model can retry. |
| 18 tools in `TOOLS` (sort, search, stack_queue, linked_list, tree, graph, weighted_graph, recursion, dp_table, written, number, fraction, equation, balance, moles, molar_mass, formula, concept), each with `args` spec, `does` line and an example | `backend/trace_tools.py:427` | Build the tool description and a `tools://catalog` resource from `TOOLS`, so it never goes stale. |
| A trace is a board document: `name, subject, caption, trusted, items, links, steps`; each step has a `say` line plus `move`/`mark` ops | e.g. bubble sort on `[5,2,9]` is ~1 KB | Return two things: readable text (caption + numbered `say` lines) for the model, and the raw trace as `structuredContent` for clients that render it. |
| `generate_lesson(topic, name, age_group, difficulty, language, length, include_quiz, web_search, ...)` is async, needs MongoDB (cache) and LLM keys, returns `lesson_id` (= cache key) and `quizzes` | `backend/lesson_generator.py:2081`, `:2564`, `:2515` | Real money and 10-60 s per call. Default `web_search=False`, cheap `length`. Tests must stub it. |
| Allowed values: `age_group` in `1-5, 6-10, 10-18, 18-25, 18-40, 40-60, 60+`; `difficulty` in `beginner, intermediate, advanced`; `length` in `micro, short, detailed, max`; `language` in `english, urdu` | `backend/models/requests.py:19` | Reuse these `Literal`s in MCP tool signatures so the client sees enums. "level" in the brief = `difficulty`. |
| History lives in Mongo `chat_history`, keyed `session_id`, with an owner check (`user_id` or `"anonymous"`) | `backend/main.py:401` | `lesson://{session_id}` must apply the same owner rule. Move the lookup into a shared function. |
| Skill cards are `backend/skills/*.md` (array, call_tree, machine, particles, table, weighted_graph, working), loaded by `trace_skills.skills()` / `find()` | `backend/trace_skills.py` | `skill://{name}` is a resource template over `trace_skills.find`; `skill://index` lists them. |
| Frontend route is `/board/:topic`; age/difficulty/length come from router **state**, so a bare deep link always gets defaults. No route opens a lesson by `lesson_id`. `/admin/replay/:id` is admin-only. | `frontend/src/App.tsx`, `BoardPage.tsx:136` | A "replay link" that reproduces the exact lesson needs new work (Phase 6). |
| `main.py` attaches log handlers and runs Mongo index setup in its lifespan; `glyph_animate.py` uses `print()` | `backend/main.py:89` | The stdio server must never write to stdout except protocol frames. Don't import `backend.main` in stdio mode. |
| Venv is Python 3.14.3; `mcp` is not installed | `.venv` | Phase 1 verifies the SDK installs and runs on 3.14 before anything else. |

---

## 1. Decisions (defaults; change before Phase 2 if you disagree)

1. **SDK**: official `mcp` Python SDK 2.x, `mcp.server.mcpserver.MCPServer` (FastMCP's 2.x name). Pin a minimum version in `pyproject.toml` / `requirements.txt` once Phase 1 picks one.
2. **One server object, two transports**: `backend/mcp_server.py` builds the `FastMCP` app. `python -m backend.mcp_server` runs stdio; FastAPI mounts the same object's streamable HTTP app at `/mcp`.
3. **Tool set** (the brief's five plus two cheap extras that cost nothing to add):
   - `trace_algorithm(name, args)`: generic, covers all 18 tracers.
   - `balance_equation(equation)`, `molar_mass(formula)`: typed shortcuts (the most common chemistry asks).
   - `generate_lesson(topic, age_group, level, length, language, include_quiz, detail)`.
   - `make_quiz(topic, age_group, level)`.
   - `list_trace_tools()`: same content as the catalog resource, for clients that ignore resources (ChatGPT and Gemini CLI mostly use tools only).
   - `get_skill_card(name)`: tool mirror of `skill://` for the same reason.
4. **Cost guard on HTTP**: stdio = trusted local user, everything on. HTTP = `generate_lesson` and `make_quiz` need a bearer token (`MCP_API_TOKENS`, comma-separated) and go through a per-token limit; the pure trace tools may stay public (no LLM, no DB) but are rate-limited too. If `MCP_API_TOKENS` is empty, HTTP exposes only the trace tools and resources.
5. **Output shape**: every trace tool returns text content (human-readable dry run) **plus** `structuredContent` (raw trace). `generate_lesson` returns an outline by default (`detail="outline"`); `detail="full"` returns the full board JSON.
6. **No secrets in results**: never echo keys, Mongo URIs, internal model names or stack traces. Errors are short sentences.

---

## 2. Task list (phases, tasks, sub-tasks)

Each task lists what to build, then **Test** = what proves it. Tests go in `backend/tests/test_mcp_*.py`.

### Phase 1. Groundwork

- **1.1 Install and pin the SDK**
  - Add `mcp` to `pyproject.toml` dependencies and `requirements.txt`; regenerate `uv.lock` and `requirements.frozen.txt` (`uv lock`, `uv pip compile`).
  - Confirm it imports on Python 3.14 and does not upgrade/downgrade `fastapi`, `pydantic`, `anyio`, `starlette` beyond what the app needs.
  - **Test**: `python -c "from mcp.server.fastmcp import FastMCP"` works; full suite still 1055 passed.
- **1.2 SDK capability check (short spike, throwaway script in scratchpad)**
  - Confirm on the installed version: `structured_output` / `structuredContent` support, `ToolAnnotations`, resource templates (`skill://{name}`), `streamable_http_app()`, `streamable_http_path`, `stateless_http`, `json_response`, transport security (allowed hosts), in-memory client (`mcp.shared.memory.create_connected_server_and_client_session` or the SDK's current equivalent).
  - Write down the exact API names found; adjust Phases 2-5 if any differ.
  - **Test**: spike script lists tools via in-memory client and calls one.
- **1.3 Stdout hygiene for stdio**
  - Find every stdout writer reachable from the tools (`print` in `glyph_animate.py`, any `StreamHandler(sys.stdout)`).
  - In stdio mode: configure logging to stderr only, and route stray `print` to stderr (keep the protocol on the original stdout handle the SDK grabs).
  - **Test**: subprocess test runs a call that triggers a `print` path; stdout contains only valid JSON-RPC lines.

### Phase 2. Server skeleton and trace tools (no DB, no LLM)

- **2.1 `backend/mcp_server.py` skeleton**
  - `mcp = FastMCP("sir-jee", instructions=...)`. Instructions text tells the client model: "call a trace tool for any procedure (sorting, searching, trees, graphs, DP, arithmetic, fractions, equations, chemistry, formulas); never compute the steps yourself; explain the returned steps in your own words for the learner's age".
  - `main()` with `--transport stdio|http`, `--port`.
  - **Test**: in-memory client `initialize` succeeds; server name/version correct; `list_tools` returns the expected names.
- **2.2 `trace_algorithm(name, args)`**
  - `name`: `Literal[...]` built from `trace_tools.TOOLS` names (enum shows in the client). `args`: `dict`.
  - Description generated from `TOOLS`: one line per tool with `args` spec and example. Keep under ~4 KB; if longer, keep names + `does` and point to `list_trace_tools`.
  - Run `trace_tools.call` in a worker thread (`anyio.to_thread.run_sync`) with a timeout (e.g. 10 s), since some tracers do real work.
  - Formatter `render_dry_run(trace) -> str`: caption, then `1. say`, `2. say`... plus final answer/summary if the trace has one. No board coordinates in the text.
  - `ToolError` -> MCP error result with the message unchanged.
  - Annotations: `readOnlyHint=True, idempotentHint=True, openWorldHint=False`.
  - **Tests**:
    - Every entry of `TOOLS` called with its own built-in example returns a non-error result with text and `structuredContent` (one parametrized test, 18 cases, so a new tracer is covered automatically).
    - `sort bubble [5,2,9]`: text contains "compare 5 and 2" and "swap"; structured steps equal `trace_tools.call` output.
    - Lenient args: `"5, 2, 9"` and `[5,2,9]` give the same steps.
    - Unknown tool name -> error result, message names the bad tool. Bad args -> error result with the fix-it text. Too-big input -> error result.
    - Timeout path (monkeypatched slow tracer) -> error result, server stays alive.
- **2.3 `balance_equation(equation)` and `molar_mass(formula)`**
  - Thin wrappers over `trace_tools.call("balance"|"molar_mass", ...)`; same formatter.
  - Text must state the balanced equation / the mass with units on the first line, then the steps.
  - **Tests**: `CH4 + O2 -> CO2 + H2O` -> coefficients 1,2,1,2; word equation `hydrogen + oxygen -> water` works; `Fe3+` ions accepted; garbage -> error result. `C6H12O6` -> 180.16 (match `trace_moles` output exactly, don't hardcode a different rounding); `H2O`, `Ca(OH)2` (brackets); bad formula -> error.
- **2.4 `list_trace_tools()`**
  - Returns the catalog (name, args spec, when to use, example) as text + structured list.
  - **Test**: names equal `TOOLS` names; examples parse.

### Phase 3. Resources and prompts

- **3.1 `skill://{name}` + `skill://index`**
  - Template over `trace_skills.find`; MIME `text/markdown`; index lists name + `when`.
  - `get_skill_card(name)` tool mirror.
  - **Tests**: `skill://array` content equals the card body; every file in `backend/skills/` is reachable; unknown name -> resource-not-found error; `list_resource_templates` shows the template.
- **3.2 `tools://catalog`**
  - Static resource with the same content as `list_trace_tools`.
  - **Test**: content equals the tool's output.
- **3.3 `lesson://{session_id}`**
  - Refactor: move the Mongo read + owner check from `main.py:401` into `backend/history_store.py` (`get_session(session_id, user_id) -> dict`, raises NotFound / Forbidden). Make the FastAPI route use it too (behaviour unchanged).
  - Resource returns JSON (topic, language, transcript, quiz_results; `canvas_steps` only on request via `lesson://{session_id}/full` or trimmed, since it can be large).
  - Who is the user: stdio -> `MCP_USER_ID` env or `"anonymous"`; HTTP -> the user bound to the bearer token. Anonymous sessions readable by all, owned sessions only by the owner (same rule as today).
  - **Tests** (Mongo stubbed with an in-memory fake, like existing tests do): found, not found, forbidden, anonymous allowed; existing `/api/history/{id}` tests still pass after the refactor (add one if none exists).
- **3.4 Prompt `explain_like_age(topic, age)`**
  - `age`: accepts the age-group strings and plain integers (map 7 -> `6-10`, 15 -> `10-18` ...); reject nonsense with a clear message.
  - Returns a user message: who the learner is, reading level and tone per band (reuse the per-age guidance text the lesson prompts already use if it exists in `lesson_generator.py`, don't write a second copy), and the instruction "if the topic involves a procedure, call `trace_algorithm` first and explain its steps".
  - Optional second prompt `dry_run(question)`: "pick the matching trace tool, call it, walk through the steps".
  - **Tests**: `list_prompts` shows both with argument schemas; `get_prompt` for each age band contains the right band; integer ages map correctly; invalid age -> error.

### Phase 4. LLM-backed tools (generate_lesson, make_quiz)

- **4.1 Lesson service seam**
  - Wrap `generate_lesson` in `backend/mcp_lessons.py` so tests can stub one function. Name used for personalization: `"Learner"` (cache bucket stays shared).
  - Defaults: `web_search=False`, `length="short"`, `include_quiz=False`; the caller may raise `length` and turn on quiz. `web_search=True` only on stdio or for tokens flagged premium.
  - Overall timeout (e.g. 180 s); report progress through MCP progress notifications if the client sent a progress token (map `lesson_progress` stage events -> `ctx.report_progress`).
- **4.2 `generate_lesson(topic, age_group, level, length, language, include_quiz, detail)`**
  - Validate with the same `Literal`s and the same sanitizer/blocklist the HTTP endpoint uses (`_prepare_lesson_request` logic, minus reCAPTCHA): extract the shared part into a function both call.
  - Result text: title, scene list, per-scene key points (from narration), quiz count, replay link (Phase 6). `structuredContent`: `lesson_id`, title, scenes, and full `steps` only when `detail="full"`.
  - Annotations: `readOnlyHint=False` (writes cache), `openWorldHint=True`, `idempotentHint=True` (cache).
  - **Tests** (stubbed generator): argument validation per field; blocked topic rejected; outline vs full sizes; `lesson_id` and link present; generator exception -> short error result with no stack trace or key text; progress notifications emitted in order.
- **4.3 `make_quiz(topic, age_group, level)`**
  - Calls the lesson seam with `include_quiz=True`, `length="short"`, returns `quizzes` as text (Q, options A-D, answer, why) + structured.
  - If the lesson came back without quizzes (the generator already allows that), return an error result that says so, not an empty success.
  - **Tests**: stubbed lesson with quizzes -> formatted; without -> error; answers validated through `coerce_correct` shape.
- **4.4 One real smoke run (manual, costs a little)**
  - With real `.env`, Mongo reachable, run `generate_lesson("bubble sort", "10-18", "beginner", length="micro")` through the in-memory client; second call must be a cache hit (fast).
  - Record latency and provider used; don't commit output.

### Phase 5. Transports

- **5.1 stdio entry point**
  - `python -m backend.mcp_server` (and a `[project.scripts] sir-jee-mcp = "backend.mcp_server:main"` entry). Loads `.env` from the repo root by absolute path, so it works when a client starts it from another cwd.
  - **Test**: subprocess test with the SDK `stdio_client`: initialize, list tools, call `trace_algorithm sort bubble [5,2,9]`, clean shutdown, no stray stdout.
- **5.2 Streamable HTTP mounted at `/mcp` in FastAPI**
  - `app.mount("/mcp", mcp.streamable_http_app())` with the SDK path set so the endpoint is exactly `/mcp` (not `/mcp/mcp`).
  - Run the MCP session manager inside the existing `lifespan` in `main.py` (`async with mcp.session_manager.run():` around `yield`). Without this, HTTP calls fail with a "task group not initialized" error.
  - `stateless_http=True` (Render/Cloud Run may run several instances, no sticky sessions).
  - CORS: allow the `Mcp-Session-Id` header and expose it; check the existing `setup_cors` and slowapi limiter don't break streaming responses.
  - Transport security: set allowed hosts/origins (DNS-rebinding protection) from config.
  - **Tests**: FastAPI app under an ASGI test server (`httpx.ASGITransport` won't run lifespan by itself; use `asgi-lifespan` or start uvicorn on a free port in a fixture) + SDK `streamablehttp_client`: initialize, list, call a trace tool; `/api/health` still OK; wrong host header rejected.
- **5.3 HTTP auth and limits**
  - Bearer token middleware for `/mcp` (`MCP_API_TOKENS`); token -> user id map (`MCP_TOKEN_USERS` or derive), premium flag.
  - Per-token rate limit: trace tools e.g. 60/min, lesson/quiz e.g. 5/hour (config values in `config.py` + `.env.example` + `ENV.md`).
  - Log every LLM-backed MCP call into `usage_store` with source `mcp` so the admin panel shows its spend.
  - **Tests**: no token -> lesson tools hidden or 401; good token -> allowed; limit exceeded -> clear error; usage event written (stubbed store).
- **5.4 Deploy configs**
  - `render.yaml`, `cloudbuild.yaml`, `Dockerfile`: nothing new to run (same process), only new env vars. Confirm the proxy does not buffer SSE (Render: fine; Cloud Run: fine with HTTP/1.1 streaming).
  - **Test**: after deploy, Inspector connects to `https://<backend>/mcp` with a token.

### Phase 6. Replay / open-in-board link

- **6.1 Backend**: `GET /api/lesson/{lesson_id}` returning the cached lesson via `peek_lesson` (validate id with the same regex `narration_api` uses; 404 when not cached).
- **6.2 Frontend**: route `/lesson/:lessonId` (or `/board/:topic?lesson=<id>`) that loads the cached lesson and plays it on the board without generating. Vitest test for the loader; existing frontend tests stay green (`npm test`, `npm run build`).
- **6.3 Link building**: `PUBLIC_APP_URL` config; `generate_lesson` returns `${PUBLIC_APP_URL}/lesson/${lesson_id}`. Without `PUBLIC_APP_URL`, return the `lesson_id` and say no link is configured.
- **Tests**: backend route found/404/bad id; generated link format; manual: open the link in a browser and the lesson plays.

### Phase 7. Client setup docs (`docs/MCP.md`)

Each entry: config snippet + how to check it worked.
- **7.1 Claude Code**: `claude mcp add sir-jee -- "<repo>/.venv/Scripts/python.exe" -m backend.mcp_server` (with cwd/env), and the HTTP form `claude mcp add --transport http sir-jee https://<backend>/mcp --header "Authorization: Bearer ..."`. Optional project `.mcp.json` so every Claude session in this repo gets it.
- **7.2 Claude Desktop**: `claude_desktop_config.json` `mcpServers.sir-jee` with absolute python path, `args`, `cwd`, `env`. Windows path quoting.
- **7.3 MCP Inspector**: `npx @modelcontextprotocol/inspector <python> -m backend.mcp_server`, and CLI mode for scripted checks.
- **7.4 ChatGPT**: remote only (HTTPS URL to `/mcp`), added as a connector in developer mode. Needs the deployed backend or a tunnel. Note any tool-shape limits it has at the time of setup (check current OpenAI docs then; they change).
- **7.5 Gemini CLI**: `~/.gemini/settings.json` `mcpServers` with `command/args` (stdio) or `httpUrl` + headers.
- **7.6 Cursor / VS Code**: `mcp.json` stdio entry.
- **Test**: follow each guide on this PC for Claude Code, Claude Desktop, Inspector, Gemini CLI (if installed); ChatGPT after deploy.

### Phase 8. End-to-end testing by Claude itself

- **8.1 Inspector CLI script** (`scripts/mcp_smoke.sh`): list tools/resources/prompts, call each trace tool example, read `skill://array`, get `explain_like_age`. Non-zero exit on any error.
- **8.2 Headless Claude run**: `claude -p --mcp-config <file> --allowedTools "mcp__sir-jee__*" "explain bubble sort on [5,2,9]"`. Pass = transcript shows a `trace_algorithm` call and the answer's passes and swaps match the trace (bubble sort on 5,2,9: pass 1 swaps 5 and 2, then 5 and 9 stay; pass 2 has no swaps).
- **8.3 Full question set** (`scripts/mcp_eval/questions.jsonl`, ~20 items across all 18 tracers + 2 lesson asks): each item has the expected tool and a checkable fact (final sorted list, balanced coefficients, molar mass, BFS order, knapsack value, LCM...).

### Phase 9. With vs. without Sir Jee (the "is it better with Opus 5.5" check)

- **9.1 A/B runner**: the same 20 questions, run headless through `claude -p` twice: (A) no MCP, (B) with Sir Jee. Same model (`claude-opus-5-5`). Save transcripts under `scripts/mcp_eval/runs/` (gitignored).
- **9.2 Scoring** (automatic where possible): fact correct (vs. the tracer's answer), every intermediate step correct (compare listed swaps/visits against the trace), tool used when expected, tokens and latency. Small manual rubric for explanation quality per age band.
- **9.3 Report** `docs/MCP_EVAL.md`: table per question, totals, failures with transcripts. This is the input for the "next step to improve the project" discussion.
- Optional: repeat B with a smaller model (Haiku / Gemini CLI) to show the tools carry weaker models too.

### Phase 10. Final verification

- Full backend suite: `1055 + all new` passed, 0 failed. `ruff check backend`.
- Frontend: `npm test` and `npm run build` pass (Phase 6 touched it).
- stdio smoke (8.1) and headless Claude (8.2) pass on this PC.
- HTTP: local uvicorn + Inspector over `/mcp` with and without a token.
- Fresh clone check: `uv sync` then `python -m backend.mcp_server` starts with only `.env.example` values (trace tools work without Mongo or LLM keys; lesson tools return a clear "not configured" error, not a crash).
- Update `README.md` (short MCP section linking `docs/MCP.md`), `ENV.md`, `.env.example`.

---

## 3. Risks and how the plan handles them

| Risk | Handling |
|---|---|
| `mcp` SDK on Python 3.14 or version clash with FastAPI/Starlette | Phase 1.1/1.2 first; pin versions; stop and report if it clashes. |
| stdout noise breaks stdio | Phase 1.3 + stdio subprocess test (5.1). |
| Public `/mcp` burns LLM credits | Token-gated lesson tools, per-token limits, usage logging (5.3). |
| Private history readable by others | Same owner rule as the REST route, shared code path, tests (3.3). |
| Big lesson JSON floods client context | `detail="outline"` default (4.2). |
| HTTP mount silently broken (lifespan / `/mcp/mcp` path) | Explicit tests against a running ASGI server (5.2). |
| Mongo down when MCP starts | Trace tools, skills, prompts don't touch Mongo; lesson tools fail with a clear message. |
| Generic `args: dict` gives clients a weak schema | Rich description + catalog tool + typed chemistry shortcuts; later, typed tools per family if the eval (Phase 9) shows wrong args. |
| Client-specific quirks (ChatGPT, Gemini) | Tested per client in Phase 7, quirks written into `docs/MCP.md`. |

## 4. Files to add or touch

New: `backend/mcp_server.py`, `backend/mcp_format.py` (dry-run text), `backend/mcp_lessons.py`, `backend/history_store.py`, `backend/tests/test_mcp_tools.py`, `test_mcp_resources.py`, `test_mcp_prompts.py`, `test_mcp_lessons.py`, `test_mcp_stdio.py`, `test_mcp_http.py`, `docs/MCP.md`, `docs/MCP_EVAL.md`, `scripts/mcp_smoke.sh`, `scripts/mcp_eval/`.
Changed: `backend/main.py` (mount + lifespan + history refactor + `/api/lesson/{id}`), `backend/config.py`, `pyproject.toml`, `requirements*.txt`, `uv.lock`, `.env.example`, `ENV.md`, `README.md`, `frontend/src/App.tsx` + a lesson loader page/hook.

## 5. Order and size

| Phase | Depends on | Rough size |
|---|---|---|
| 1 Groundwork | – | small |
| 2 Trace tools | 1 | medium |
| 3 Resources/prompts | 2 | medium |
| 4 Lesson/quiz tools | 2 | medium |
| 5 Transports | 2 (5.3 needs 4) | medium |
| 6 Replay link | 4 | medium (touches frontend) |
| 7 Client docs | 5 | small |
| 8 Self-test | 5 | small |
| 9 A/B eval | 8 | medium |
| 10 Final verification | all | small |

Phases 3, 4 and 6 touch different files and could run in parallel once Phase 2 is merged.
After Phase 2 + 5.1 alone, the demo already works: Claude Desktop/Code asks "explain bubble sort on [5,2,9]" and gets the computed dry run.

---

## Progress

### Phase 1: done (2026-11-30)

- **1.1** `mcp==2.3.0` installed and pinned (`pyproject.toml` `mcp>=2.3.0,<3`; both requirements files; `uv.lock`). No existing package changed version. `pywin32` pinned with a `sys_platform == "win32"` marker so the Linux image still installs.
- **1.2** SDK spike: 19/19 checks pass on Python 3.14 (dev) **and** 3.10 (the Docker image), covering the in-memory client, FastAPI-mounted streamable HTTP, stdio subprocess, error hiding and the host guard. Findings in `docs/MCP_SDK_NOTES.md` (FastMCP renamed MCPServer, snake_case attributes, 421 on foreign Host until `transport_security` is set).
- **1.3** Stdout hygiene: the SDK already moves fd 1 to stderr once stdio starts, so the rule is "never replace `sys.stdout` before `run('stdio')`". `backend/mcp_stdio.py` (`configure_stdio_logging`, `assert_stdout_untouched`) + `backend/tests/test_mcp_stdio_hygiene.py` (raw JSON-RPC wire test with a deliberately noisy server; a mutation that prints before start makes it fail). Measured: all 18 tracer examples + lesson/DB imports write 0 bytes to stdout. `.env` loads from the repo root when started as a module from any cwd.
- Verification: full suite **1062 passed** (1055 + 7); ruff clean on new files; fresh Python 3.10 venv from `pyproject.toml` runs the MCP + trace tests (56 passed); independent Haiku QA 8/8 PASS (hygiene tests 3x, no flake); Codex review found one real issue (test restored closed logging handlers), fixed and proven.
- Not done here (belongs later): pre-existing ruff findings in other backend files are untouched.

### Phase 2: done (2026-11-30)

- **Files**: `backend/mcp_server.py` (MCPServer `sir-jee`, 4 tools), `backend/mcp_format.py` (dry-run text + structured payload), `scripts/sir_jee_mcp.py` (launcher that works from any cwd with no PYTHONPATH, which is how desktop clients start servers), tests `test_mcp_server.py`, `test_mcp_format.py`.
- **Tools**: `trace_algorithm(name, args, include_board=False)` (enum of all 18 tracers, description under 2000 chars, full argument formats in the `args` schema), `balance_equation(equation)`, `molar_mass(formula)`, `list_trace_tools()`. All read-only.
- **Result shape**: text = caption + "These steps are exact: explain them, do not recompute them." + numbered steps. `structuredContent` = `{tool, caption, note, steps, last_step}`; the raw board trace only with `include_board=true`. Claude Code feeds the model the structured part, so dropping the board cut the payload to about 20% of its size.
- **Safety**: tracer runs in a worker thread with a 10 s timeout; at most 4 live tracer threads (a timed-out thread keeps its slot until it really ends; extra calls get a "busy" error). Tracer errors keep their fix-it text; unexpected exceptions are logged and hidden from the client. `args` schema is a plain object (no anyOf/null) for strict clients; JSON-string args still accepted.
- **Fixed on the way**: `backend/trace_dp.py` coin-change step labels said `3+dp[0]` (coin value) where the value shown was `1+dp[0]`; now `coin 3: 1+dp[0]`, with a test that checks every label's arithmetic (also affects the web board).
- **Verification**: full suite **1175 passed** (3.14); MCP test files 3 runs in a row 119/119; MCP + tracer tests on Python 3.10: 188 passed; ruff clean on all new files. Haiku QA: 20/20 answers checked correct by hand, 6/6 abuse cases rejected cleanly with the session still usable. Codex review: 2 real issues (thread pile-up on timeouts, anyOf schema) fixed and tested. End to end: `claude -p --model claude-opus-5-5 --mcp-config ...` answered "explain bubble sort on [5,2,9]" by calling `trace_algorithm` and explaining the exact passes; a chemistry question called `balance_equation` + `molar_mass` (4Al + 3O₂ → 2Al₂O₃, 102 g/mol).

### Phase 3: done (2026-11-30)

- **Resources**: `skill://index`, `skill://{name}` (7 cards), `tools://catalog` (one source shared with `list_trace_tools`), `lesson://{session_id}` and `lesson://{session_id}/full` (saved lessons; `/full` adds canvas steps). Module per feature, each with `register(server)`: `backend/mcp_resources.py`, `backend/mcp_history.py`, `backend/mcp_prompts.py`.
- **Prompts**: `explain_like_age(topic, age, level?)` (age as years or a band; 1-5, 6-9, 10-17, 18-25, 26-40, 41-60, 61-120) and `dry_run(question)`. Bad input reaches the client as a clear message.
- **Extra tools**: `get_skill_card(name)` and `explain_like_age` as a tool. Reason: an end-to-end run showed headless Claude Code does not expand MCP prompts, and ChatGPT / most Gemini setups only call tools, so the brief is also fetchable as a tool. The server now has 6 tools.
- **Refactors**: `AGE_GROUP_GUIDELINES` / `DIFFICULTY_GUIDELINES` moved verbatim to the light `backend/learner_levels.py` (lesson cache fingerprint unchanged: `0b2f9b5943db3f03` before and after; guideline text pinned by a test). History lookup + owner rule moved to `backend/history_store.py`; `GET /api/history/{id}` uses it with identical responses (first tests for that route added).
- **History rule over MCP**: reader = `MCP_USER_ID` env (default `anonymous`): anonymous sessions and that user's own, same as the web app. Session id checked by regex before any DB call; DB errors become "not reachable right now" (5 s timeout) and never show driver text.
- **Verification**: full suite **1305 passed**; MCP tests pass on Python 3.10 (the only 3.10 failures are the known google-adk import issue in tests that import `backend.main`); ruff clean on new files and no new findings in `main.py` / `lesson_generator.py`. `import backend.mcp_server` loads no motor / genai / adk / lesson_generator. Haiku QA A-G all PASS (incl. real stdio launch and DB-down behaviour). Codex review: all 6 invariants hold; its one finding (weak fingerprint test) fixed. End to end with Opus 5.5: it listed the resources, read `skill://index`, picked `skill://weighted_graph` correctly and summarised it.

### Phases 4-10: done (2026-11-30)

- **Phase 4 (lesson + quiz tools)**: `backend/mcp_lessons.py`: `generate_lesson` (outline by default, `detail="full"` for all steps; progress notifications; 240 s timeout; one lesson at a time) and `make_quiz`. Validation reuses the web sanitizer and `learner_levels`; web search is off unless `MCP_ALLOW_WEB_SEARCH=true`; errors never carry exception text. The generator is imported lazily, so `import backend.mcp_server` stays light. MCP lessons address a plain first name (`MCP_LEARNER_NAME`), not "Learner": a generic name lands in a private cache pool, which would make links 404 and stop sharing with web users. The name is stripped from what MCP returns. Real run (Groq): lesson in about 115 s, quiz in about 160 s, progress events delivered.
- **Phase 5 (HTTP)**: `backend/mcp_http.py` + `backend/mcp_access.py`. Stateless streamable HTTP at `/mcp` (bare `/mcp` routed explicitly, because the SPA's root static mount answered it with 405: caught only by testing the real app). Host guard (`MCP_ALLOWED_HOSTS`), bearer tokens (`MCP_API_TOKENS`, constant-time compare, wrong token = 401), anonymous HTTP = free tools only, per-token/IP sliding-window limits. Real app under uvicorn: smoke 32/32 anonymous and with a token; lesson tools refused anonymously. `Dockerfile` now `python:3.14-slim`.
- **Phase 6 (open on the board)**: `GET /api/lesson/{id}` (`backend/lesson_api.py`) serves shared-pool cached lessons only; frontend route `/lesson/:lessonId` (`LessonByIdPage`, `useCachedLesson`) plays it on the normal board. `/board/:topic` is unchanged. `generate_lesson` returns a link only when `PUBLIC_APP_URL` is set and the lesson is confirmed stored. Browser check: the unknown-id page shows "This lesson is not available any more." with Try again / Back to homepage.
- **Phase 7 (client docs)**: `docs/MCP.md` (Claude Code, Claude Desktop, Gemini CLI, Cursor/VS Code, MCP Inspector, ChatGPT, remote settings, troubleshooting). Verified here: Claude Code (headless), MCP Inspector CLI. Not verified here: Claude Desktop (not installed), ChatGPT (needs a public HTTPS deploy), Gemini CLI (blocked by the session's permission policy; run it yourself).
- **Phase 8 (self-test)**: `scripts/mcp_smoke.py` (stdio or `--url`/`--token`); headless Claude runs for bubble sort, chemistry, resources and prompts.
- **Phase 9 (A/B eval)**: `scripts/mcp_eval/` + `docs/MCP_EVAL.md`. All 80 final answers correct (Opus 5.5 and Haiku 5.5, with and without Sir Jee); tool chosen correctly 40/40; Sir Jee costs about +3 s and +30-40 % per answer; the only step slips in Sir Jee mode came from the model's own extra checks.
- **Phase 10 (final verification)**: backend **1384 passed**; frontend **44 files / 2352 tests** passed and `npm run build` OK; ruff clean on all MCP files; stdio and HTTP smoke 32/32; fresh Python 3.14 install from `pyproject.toml` (the Docker image's path, newest versions: FastAPI 0.165, google-adk 2.15, mcp 2.3.0): **1384 passed**.

### Phase 11: the client's AI pays, not Sir Jee's (2026-12-01)

Goal: when ChatGPT, Claude, Gemini... use Sir Jee over MCP, their own model does the writing; this app's Groq / Gemini / Claude / TTS keys are never used.

- **Engine switch** `MCP_LESSON_ENGINE` (default `client`; `server` = the Phase 4 generator, opt-in). `backend/mcp_authoring.py`.
- **`generate_lesson`** (client engine) returns Sir Jee's brief: the generator's own DSL system prompt, length rules, teach-only directive, age/level guidance, language, quiz rules, and a pointer to `trace_algorithm` for exact numbers. A stored lesson (Sir Jee's own first, then client-written) is returned at once; the lookup is capped at 3 s so a dead database cannot hold up the brief.
- **`submit_lesson`** runs the app's own validators (`validate_lesson`, `validate_quizzes`, `lead_with_diagrams`; no LLM, no live-glyph drawing), returns validator notes, and stores the lesson under a separate fingerprint (`mcp-client:<fingerprint>`, `author: mcp-client`), so web learners are never served a client-written lesson. Storing needs a token over HTTP; anonymous callers get the checked lesson without a link.
- **`make_quiz` / `submit_quiz`**: quiz rules out, questions checked in (4 distinct options A-D, one answer, explanation).
- **Viewing costs nothing either**: `/api/narration` returns 404 for `author: mcp-client` lessons (no TTS), and the board plays them with the browser's voice after Play. No Live `/ws` session opens.
- **Tests**: `test_mcp_authoring.py` (25 tests) runs with every LLM / TTS entry point replaced by a failing stub and all non-loopback connections blocked. Forcing the server engine turns them red (checked). Plus narration / lesson_api / frontend route tests.
- **Real runs**:
  - Opus 5.5 via headless Claude Code wrote and submitted a micro bubble-sort lesson with a quiz: 37 s, 4 turns, $0.25 on Claude's side.
  - Haiku 5.5 wrote a short photosynthesis lesson with a figure and a 3-question quiz, accepted on the first submit: 27 s, $0.007.
  - The server process resolved only MongoDB hosts, no LLM or TTS provider.
  - The lesson then played on the real board (`/lesson/<id>`): diagram drawn, browser voice, no `/ws`, and the backend again contacted only MongoDB.
- Smoke 36/36 over stdio and HTTP. Also fixed: the smoke script crashed when printing a "−" sign on a Windows console pipe (cp1252).

### Phase 12: the client's AI draws the figures too (2026-12-01)

Goal: the moving figures and dry runs that Sir Jee's own generator draws with its LLM keys (`backend/live_glyph`) are drawn by the calling model instead, so a stronger client model (Opus 5.5) makes better diagrams on its own credits.

- **`draw_figure`**: returns the same drawing prompt Sir Jee's live-glyph model gets (`live_glyph._prompt`, or `live_trace.trace_prompt` plus the tracer menu for a dry run). Short-cuts with no drawing at all: `stock` (Sir Jee already has reviewed moving art, e.g. heart, lever) and `computed` (the trace library runs the procedure, e.g. bubble sort, Dijkstra).
- **`check_figure`**: `check_live_spec` / `check_trace_spec` plus the Pillow proof renderer (`live_render.render_png`) returned as an MCP image: the client sees its own drawing, exactly like Sir Jee's review round.
- **`submit_lesson`** takes a `figures` list: `{"for": glyph, "spec"}` fills that figure block, `{"step": n, "spec"}` places a new moving figure, `{"tool", "args"}` / `{"library"}` adds an exact dry run as its own narrated scene. Quiz checkpoints follow their scene when a run scene is inserted. With no entries, the free extras Sir Jee's own lessons get still run (stock figure, library dry run). A drawing for a stock-art block is left out with a note. Nothing is written to `data/live_figures`.
- **Tests**: 15 more in `test_mcp_authoring.py` (40); the guard fixture now also forbids `draw_live`, `_choose`, `_ask*`, `_review*`, `_judge` and `_keep`. Turning the figure wiring off turns 14 red (checked). Backend 1425+ pass, frontend 2353, smoke 38/38 stdio and HTTP.
- **Real runs**:
  - Opus 5.5 drew a bicycle pump: 2 `check_figure` rounds. From the picture it fixed a rod passing through the barrel's solid end and an inlet valve with no hole. 1 min 55 s, $0.61 on Claude's side. The board played the 8-label cutaway, animated, with the browser voice. Server and backend resolved only MongoDB.
  - Haiku 5.5 drew a lever: 2 rounds; round 1 was flagged "too bare", fixed to rank 2. $0.065, about 3.5 min. It also showed that a client was asked to draw art Sir Jee already has, so `draw_figure` now answers `stock`.
- **Review fixes** (Codex 6.1 Sol review, then re-verified by the same worker):
  - The shape checker (shared with Sir Jee's own live figures) now type-checks `op` and `role`. It caps points (64), zigzag teeth (60), stroke width (24), tube width (120) and arc sweep (720°). Before this, a 4 kB spec could make the renderer and the board draw millions of points.
  - Dry runs are placed against the lesson as written, from the last scene back, in submitted order.
- **Fixes from the Haiku runs**:
  - A stored lesson is kept unless `replace=true`. A Haiku resubmit had overwritten a good lesson with a degraded one.
  - A cache hit now says "nothing to write"; `fresh=true` returns the brief anyway.
  - `live_` names no longer double, so a figure still matches its block.
  - `draw_figure` answers `stock` for art Sir Jee already has.
  - A separate check confirmed all client lessons are stored (`author: mcp-client`) and served back from cache with the same ids.

### Known limitations (after the Phase 4-6 review)

- Shared cached lessons are depersonalised in narration only (existing cache design). If a model ever wrote a learner's name into board text or a quiz, it would travel with the shared lesson, to web users today and via `/lesson/<id>` now (ids are unguessable 64-hex). Decide whether to scan all text fields before caching.
- (server engine only) A cancelled `generate_lesson` frees its slot while the LLM call already running in a thread finishes; the per-token hourly limit bounds the cost.
- Rate limits are per process (each replica grants the full budget) and anonymous callers behind a proxy share the proxy's IP. Prefer tokens for real users; move limits to shared storage if needed.
- Frontend tests for `useCachedLesson` exercise the loader helper rather than a mounted hook.
- Local only: this PC's Python DNS resolver (stale VPN DNS servers) cannot resolve the Atlas `mongodb+srv` host, so locally every Mongo call waits 20 s and fails (cache, history, usage). Not a code problem; fix the adapter DNS or use a non-SRV URI.

### Phase 13: every MCP submission lands in the admin log (2026-12-01)

- New `backend/mcp_submissions.py` + `mcp_submissions` collection: `submit_lesson` (stored, kept, replaced, rejected, anonymous, store down), `submit_quiz` and `check_figure` each write one row with client name/version, caller, settings, notes/problems/error and the heavy JSON (size-capped). Best-effort, 2 s cap.
- Admin endpoints `/api/admin/mcp`, `/api/admin/mcp/{id}`, `/api/admin/mcp/{id}/review`; admin page panel `frontend/src/components/admin/McpPanel.tsx` (filters in `mcpLog.ts`).
- Tests: `backend/tests/test_mcp_submissions.py` (14), `frontend/src/components/admin/mcpLog.test.ts` (3). The conftest `mcp_log` autouse fixture keeps the log in memory for every test (restored by hand, not via `monkeypatch`, so `test_fallback_chain`'s config reload still sees the real env).
- Live: real stdio calls wrote rows to MongoDB; admin page listed them, opened the rejected lesson's JSON, and saved a "Needs work" review.

### Phase 14: "Connect your AI" page, personal MCP tokens (2026-12-01)

- `backend/mcp_tokens.py` (`mcp_tokens` collection, SHA-256 only, `sj_mcp_` prefix, 10 active / 200 lifetime per user, 30 s verify cache evicted on revoke, last-used stamped at most every 5 min) and `backend/mcp_tokens_api.py` (user + admin endpoints, `whoami`, `info`).
- `BearerAuthMiddleware` verifies a user token (async) and passes the account to the tool as `x-sirjee-mcp-user`, after stripping any client-sent copy; `caller_from` also requires an Authorization header before trusting it (two layers; a mutation test disabling both makes the spoof test fail).
- Frontend: `/connect` (`ConnectPage.tsx`, snippets in `connect/clientConfigs.ts`), "Connect your AI" nav link, `?next=` after sign-in, admin `McpTokensPanel`, dev `/mcp` proxy in `vite.config.ts`.
- Tests: `backend/tests/test_mcp_tokens.py` (14, incl. real HTTP MCP calls), `frontend/src/connect/clientConfigs.test.ts` (4).
- Live: token made on the page, a real MCP client connected through the page's own `/mcp` address (12 tools), lesson stored under the test account, admin log and admin token list name it; revoked on the page, then MCP and whoami both 401.

- Follow-up: "Lessons your AI made" card (`GET /api/mcp/my-lessons`, from the admin log) replaced a false "shows in your history" claim (the app has no history list); an expired sign-in now shows "Sign in again"; the smoke script names itself `sir-jee-smoke` in the admin log.
- Real clients: the page's Claude Code command, run as-is (project scope, headless Haiku), made a quiz through Sir Jee: the admin log shows client `claude-code 2.1.333` under the token's account. Codex CLI 0.163 parses the page's `http_headers` snippet (`auth_status: bearer_token`; checked with a throwaway `CODEX_HOME`).

### Open issues found (not MCP code)

- **Python 3.10 deploy image** (fixed in Phase 5: now `python:3.14-slim`): `Dockerfile` used `python:3.10-slim`, where `google-adk` resolves to 1.x. 15 test files (all lesson-generation ones) fail to import there, with or without the MCP change (checked against the old `pyproject.toml`). Dev runs 3.14 with `google-adk` 2.5. Fix before Phase 5 deploy: move the image to `python:3.14-slim` (or set `requires-python >= 3.11` and pin `google-adk>=2`).
- Pre-existing ruff findings in older files (e.g. `trace_dp.py:108` F541) untouched.
- Minor tracer wording noted by QA: `molar_mass("Qq")` says "Qq in Qq is not an element symbol"; the stack demo adds pushes/pops beyond the given values.
