# Using Sir Jee from Claude, ChatGPT, Gemini and other MCP clients

Sir Jee runs as an [MCP](https://modelcontextprotocol.io) server. Any MCP client can then call its exact step-by-step dry runs, read its skill cards and saved lessons, and make full whiteboard lessons and quizzes.

**Who pays for the AI.** By default (`MCP_LESSON_ENGINE=client`) MCP use never spends Sir Jee's own Groq / Gemini / Claude / TTS credits. The client's model does the writing on its own account:

1. `generate_lesson` returns Sir Jee's lesson brief (the same board format, audience and length rules Sir Jee's own generator follows). The server calls no LLM. If that lesson is already stored, it comes back at once with a board link.
2. The client's model (Claude, ChatGPT, Gemini...) writes the lesson JSON using its own tokens.
3. `submit_lesson` checks it with Sir Jee's board validators (again, no LLM), stores it and returns the outline and a link to watch it on the board. A rejected lesson gets an error that says what to fix, and the model resubmits.
4. **Moving figures and dry runs are drawn by the client too.** For each figure the brief asks for, `draw_figure` hands the client Sir Jee's figure-drawing rules; `check_figure` runs the board's checks and sends back a PNG of the client's own drawing so the model can see and fix it (the review Sir Jee's own model gets); the finished drawings go in the lesson's `figures` list. A procedure (sorting, Dijkstra, balancing...) is named as a tracer, and Sir Jee executes it exactly and tells it as its own narrated scene. A stronger model draws better figures, on its own credits.
5. On the board, these lessons play with the browser's built-in voice: no Live voice session, no TTS calls.

`make_quiz` / `submit_quiz` work the same way. Set `MCP_LESSON_ENGINE=server` only if you want Sir Jee's own generator, on your keys, to write MCP lessons.

- **stdio** (local, trusted, nothing to deploy): the client starts `scripts/sir_jee_mcp.py`.
- **Streamable HTTP** (remote): the normal backend serves it at `https://<backend>/mcp`.

Paths below use `<repo>` for the folder holding this repository, e.g. `C:/Users/you/Sir Jee AI`. Use forward slashes in JSON on Windows.

## What the server offers

| Kind | Name | What it does | Cost |
|---|---|---|---|
| tool | `trace_algorithm(name, args, include_board=false)` | Exact dry run from one of 18 tracers (sorting, searching, stack/queue, linked list, trees, BFS/DFS, Dijkstra/Prim/Kruskal, recursion, DP tables, written arithmetic, HCF/LCM/primes/binary, fractions, equations, balancing, moles, molar mass, formulas, concepts) | free |
| tool | `balance_equation(equation)`, `molar_mass(formula)` | Chemistry shortcuts | free |
| tool | `list_trace_tools()` | Every tracer with its arguments and an example | free |
| tool | `get_skill_card(name)` | How Sir Jee lays out a kind of procedure on the board (`index` lists them) | free |
| tool | `explain_like_age(topic, age, level?)` | A teaching brief for that age group and level | free |
| tool | `generate_lesson(topic, age, level, length, language, include_quiz, web_search, detail, fresh=false)` | Sir Jee's lesson brief (`status: write_lesson`), or the stored lesson with its board link (`status: ready`, nothing to write); `fresh=true` returns the brief anyway | free for Sir Jee; the client's model writes the lesson |
| tool | `submit_lesson(topic, lesson, age, level, length, language, include_quiz, detail, replace=false)` | Checks the lesson the client wrote (and its `figures`), stores it, returns outline, lesson id, board link and validator notes. A lesson already stored for the same settings is kept unless `replace=true` | free; storing (board link) needs a token over HTTP |
| tool | `draw_figure(topic, subject?, labels?, kind=auto\|figure\|trace)` | Sir Jee's rules for drawing one moving figure or dry run (`status: draw_figure`); `stock` when Sir Jee already has reviewed moving art for it; `computed` when Sir Jee can run the procedure itself | free for Sir Jee; the client's model draws |
| tool | `check_figure(spec, subject?)` | The board's own checks on a drawn spec, plus a PNG of the drawing (anchors named, travel paths in red) or a step-by-step replay of a dry run | free |
| tool | `make_quiz(topic, age, level, language, count=5)` | Quiz rules (`status: write_quiz`) for the client's model | free for Sir Jee |
| tool | `submit_quiz(topic, questions)` | Checks the questions the client wrote (4 options A-D, one answer, explanation) and returns the clean quiz plus any problems | free |
| resource | `skill://index`, `skill://{name}` | Skill cards (Markdown) | free |
| resource | `tools://catalog` | Tracer catalog (JSON, same as `list_trace_tools`) | free |
| resource | `lesson://{session_id}`, `lesson://{session_id}/full` | A saved lesson from history (JSON). Anonymous sessions, or your own | free (needs MongoDB) |
| prompt | `explain_like_age(topic, age, level?)`, `dry_run(question)` | Ready-made prompts for clients with a prompt menu | free |

Try: *"explain bubble sort on [5, 2, 9]"*. The model calls `trace_algorithm`, gets the exact passes and swaps, and explains them. Or: *"use sir-jee to make a short lesson on photosynthesis for a 12 year old, with a quiz, and give me the board link"*. The model fetches the brief, writes the lesson and submits it (Opus 5.5: about 35 s; Haiku 5.5: about 27 s, both accepted on the first submit).

## 0. Easiest: the "Connect your AI" page

Signed-in users open **`/connect`** on the Sir Jee site (also linked as "Connect your AI" in the top bar):

1. **Create a token** (one per AI client). It is shown once; only its SHA-256 is stored. Up to 10 active per account.
2. **Copy the setup** for Claude Code, Claude Desktop (via `mcp-remote`), Cursor, VS Code, Codex CLI or Gemini CLI, with the server address and token already filled in. A `curl` test is there too.
3. **Check token** confirms it works; **Revoke** stops a client at once.
4. **Lessons your AI made** lists every lesson the account's clients stored, each with a **Watch** link to the board.

Tokens look like `sj_mcp_…`. They sign the client in as that user: lessons it makes go to the user's history and the admin log names them. They work alongside `MCP_API_TOKENS`. Admins see and revoke everyone's tokens on `/admin` ("MCP connection tokens"). Endpoints: `GET/POST /api/mcp/tokens`, `DELETE /api/mcp/tokens/{id}`, `GET /api/mcp/whoami`, `GET /api/mcp/my-lessons`, `GET /api/mcp/info`, `GET /api/admin/mcp-tokens`, `POST /api/admin/mcp-tokens/{id}/revoke`.

For remote use the deploy still needs `MCP_ALLOWED_HOSTS` (your public host) and `PUBLIC_APP_URL` (so lessons come back with a board link).

## 1. Local (stdio)

Requirements: the repo's `.venv` with dependencies installed (`uv sync`, or `uv pip install -r requirements.txt`), and `.env` in the repo root. Trace tools, skill cards and prompts need nothing else. `lesson://` and board links need MongoDB. No LLM keys are needed: the client's model writes lessons and quizzes (unless `MCP_LESSON_ENGINE=server`).

The command every client runs:

```
<repo>/.venv/Scripts/python.exe <repo>/scripts/sir_jee_mcp.py        (Windows)
<repo>/.venv/bin/python <repo>/scripts/sir_jee_mcp.py                (macOS / Linux)
```

Use the launcher script rather than `python -m backend.mcp_server`: clients start servers without a working directory, and the launcher finds the `backend` package by itself.

Optional environment for stdio: `MCP_USER_ID=<your account id>` lets `lesson://` read your own saved lessons (default `anonymous`: only anonymous sessions). `MCP_ALLOW_WEB_SEARCH=true` allows `web_search=true` in `generate_lesson` (about 30x the cost).

### Claude Code

```
claude mcp add sir-jee -- "<repo>/.venv/Scripts/python.exe" "<repo>/scripts/sir_jee_mcp.py"
```
Check: `claude mcp list` shows `sir-jee: ... ✓ Connected`. In a session, `/mcp` lists its tools. Prompts appear as `/mcp__sir-jee__explain_like_age` in interactive mode (headless `claude -p` does not expand MCP prompts; the model can call the `explain_like_age` tool instead).

To share the server with everyone working in this repo, put the same entry in a project `.mcp.json`:
```json
{"mcpServers": {"sir-jee": {"command": "<repo>/.venv/Scripts/python.exe", "args": ["<repo>/scripts/sir_jee_mcp.py"]}}}
```

### Claude Desktop

Settings → Developer → Edit Config (`%APPDATA%\Claude\claude_desktop_config.json` on Windows, `~/Library/Application Support/Claude/claude_desktop_config.json` on macOS):
```json
{
  "mcpServers": {
    "sir-jee": {
      "command": "C:/Users/you/Sir Jee AI/.venv/Scripts/python.exe",
      "args": ["C:/Users/you/Sir Jee AI/scripts/sir_jee_mcp.py"],
      "env": {"MCP_USER_ID": "anonymous"}
    }
  }
}
```
Restart Claude Desktop. The tools show under the tools (hammer) menu.

### Gemini CLI

`~/.gemini/settings.json` (all projects) or `<project>/.gemini/settings.json`:
```json
{"mcpServers": {"sir-jee": {"command": "C:/Users/you/Sir Jee AI/.venv/Scripts/python.exe",
                            "args": ["C:/Users/you/Sir Jee AI/scripts/sir_jee_mcp.py"], "timeout": 300000}}}
```
Check: `gemini mcp list`, or `/mcp` inside Gemini CLI. `timeout` matters for `generate_lesson`.

### Cursor / VS Code

Cursor: `~/.cursor/mcp.json` (or `.cursor/mcp.json` in a project) with the same `mcpServers` entry as Claude Desktop. VS Code: `.vscode/mcp.json` uses `{"servers": {"sir-jee": {"type": "stdio", "command": ..., "args": [...]}}}`.

### MCP Inspector (debugging)

```
npx @modelcontextprotocol/inspector "<repo>/.venv/Scripts/python.exe" "<repo>/scripts/sir_jee_mcp.py"
npx @modelcontextprotocol/inspector --cli "<repo>/.venv/Scripts/python.exe" "<repo>/scripts/sir_jee_mcp.py" --method tools/list
```

## 2. Remote (Streamable HTTP at `/mcp`)

The backend serves MCP at `https://<backend>/mcp` (both `/mcp` and `/mcp/` work). It is stateless, so any number of instances can serve it.

### Server settings (`.env` / deploy environment; full list in `ENV.md`)

| Variable | Default | Notes |
|---|---|---|
| `MCP_HTTP_ENABLED` | `true` | `false` answers 404 on `/mcp` |
| `MCP_ALLOWED_HOSTS` | `127.0.0.1:*,localhost:*,[::1]:*` | **Add your public host**, bare and with `:*` (e.g. `sirjee-api.onrender.com,sirjee-api.onrender.com:*`), or every remote call gets **421** |
| `MCP_ALLOWED_ORIGINS` | localhost origins | Only matters for browser-based clients |
| `MCP_API_TOKENS` | empty | `token` or `token=user_id`, comma-separated, each at least 16 characters. Without one, HTTP callers get the free tools only |
| `MCP_TRACE_LIMIT_PER_MINUTE` | `60` | Free tools, per token (or per IP when anonymous) |
| `MCP_LESSON_ENGINE` | `client` | `client`: the calling model writes lessons and quizzes, Sir Jee spends nothing. `server`: Sir Jee's own generator on your keys |
| `MCP_LESSON_LIMIT_PER_HOUR` | `5` | `server` engine only: `generate_lesson` + `make_quiz`, per token |
| `PUBLIC_APP_URL` | empty | Frontend URL; `generate_lesson` then returns `<PUBLIC_APP_URL>/lesson/<id>` |

Make a token: `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Keep it secret; anyone holding it can spend your LLM budget up to the hourly limit.

Access rules over HTTP:
- **No token**: every tool, rate-limited per client IP (`MCP_TRACE_LIMIT_PER_MINUTE`). `submit_lesson` checks the lesson and returns it but does not store it, so there is no board link. `lesson://` reads anonymous sessions only. (With `MCP_LESSON_ENGINE=server`, `generate_lesson` / `make_quiz` are refused.)
- **Valid token**: everything; `submit_lesson` stores the lesson and returns its board link; `lesson://` also reads the token user's own sessions.
- **Wrong token**: HTTP 401.

Behind a proxy (Render, Cloud Run, Cloudflare), anonymous callers can share the proxy's IP. Give real users tokens rather than relying on the per-IP limit.

### Claude Code (remote)

```
claude mcp add --transport http sir-jee https://<backend>/mcp --header "Authorization: Bearer <token>"
```

### ChatGPT

ChatGPT connects to remote MCP servers only (no stdio). In ChatGPT: Settings → Apps & Connectors → Advanced → Developer mode, then create a connector with URL `https://<backend>/mcp`. Check OpenAI's current connector docs for how to supply the bearer token; without one, ChatGPT gets the free tools. Tool argument schemas are plain objects (no `anyOf`/`null` unions), so strict schema validators accept them.

### Gemini CLI (remote)

```json
{"mcpServers": {"sir-jee": {"httpUrl": "https://<backend>/mcp", "headers": {"Authorization": "Bearer <token>"}, "timeout": 300000}}}
```

### Smoke test a running server

```
.venv/Scripts/python scripts/mcp_smoke.py                                         # stdio
.venv/Scripts/python scripts/mcp_smoke.py --url https://<backend>/mcp [--token ...]  # HTTP
```
38 checks, free (it never makes the server call an LLM); exit code 0 when all pass.

## Admin log: every MCP submission, for review

Every `submit_lesson`, `submit_quiz` and `check_figure` call is written to the
`mcp_submissions` MongoDB collection, whatever became of it:

| Outcome | Meaning |
|---|---|
| `stored` / `replaced` | Validated and stored in the lesson cache (board link works). |
| `kept` | A lesson for the same settings was already stored and kept; the losing version is still logged. |
| `rejected` | The validators refused it; the row has the error and the lesson exactly as sent. |
| `anonymous` / `not_stored` | Valid, but not stored (anonymous HTTP caller, or the lesson store was down). |
| `usable` / `unusable` | `check_figure` verdict, with the problems and the spec. |

Each row records the client name/version the MCP client announced, transport, caller
account (never an IP), settings, validator notes, and the lesson as sent and as stored
(fields over 400 kB are dropped and flagged). Writes are best-effort with a 2 s cap, so a
slow or dead database never fails or holds up a tool call.

The **admin page** (`/admin`) has an "MCP lessons & figures" panel: outcome counts,
clients, the commonest validator notes, a "Needs attention" filter, and per row the full
JSON, a board link and Good / Needs work / Resolved buttons with a note. Endpoints
(admin password or `ADMIN_EMAILS` login): `GET /api/admin/mcp?days=30[&tool=...]`,
`GET /api/admin/mcp/{entry_id}`, `POST /api/admin/mcp/{entry_id}/review`
`{"verdict": "good|needs_work|resolved", "note": "..."}`.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Client says the server failed to start | Run the launcher command yourself in a terminal: it should print nothing and wait. A traceback names the missing package or file. |
| Remote calls return 421 | Host not in `MCP_ALLOWED_HOSTS`. |
| Remote calls return 401 | Wrong or short token; check `MCP_API_TOKENS` (entries under 16 characters are ignored). |
| `submit_lesson` returns no link ("anonymous HTTP callers are not stored") | Add the bearer header. |
| `submit_lesson` returns no link ("store is unreachable") | MongoDB unreachable (see the next row). The checked lesson is still returned. |
| `generate_lesson` says it needs an API token | Only with `MCP_LESSON_ENGINE=server`: add the bearer header. |
| `lesson://...` says "not reachable right now", or lessons take 60 s+ and never cache | MongoDB unreachable. With a `mongodb+srv://` URI, check that Python's DNS can resolve it: a stale VPN DNS server in Windows' adapter settings makes every lookup time out after 20 s. |
| "rate limit reached" | Per-token / per-IP limits; raise `MCP_*_LIMIT_*` if needed. |
