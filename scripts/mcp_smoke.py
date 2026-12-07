"""Smoke-test a running Sir Jee MCP server the way a client sees it.

Free: on the default client engine generate_lesson and make_quiz only return briefs, and
nothing is written to the lesson cache. A lesson:// read only has to answer with a clear error.

    # stdio, exactly as a desktop client launches it
    .venv/Scripts/python scripts/mcp_smoke.py
    # streamable HTTP (local uvicorn or a deploy), optionally with a token
    .venv/Scripts/python scripts/mcp_smoke.py --url http://127.0.0.1:8000/mcp --token <token>

Exit code 0 when every check passes, 1 otherwise. Each check prints one line.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from mcp import StdioServerParameters, types  # noqa: E402
from mcp.client import Client  # noqa: E402

EXPECTED_TOOLS = {"trace_algorithm", "balance_equation", "molar_mass", "list_trace_tools",
                  "get_skill_card", "explain_like_age", "generate_lesson", "make_quiz",
                  "submit_lesson", "submit_quiz", "draw_figure", "check_figure"}
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}{'  - ' + detail if detail else ''}", flush=True)


def target(args) -> object:
    if not args.url:
        python = REPO / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        return StdioServerParameters(command=str(python), args=[str(REPO / "scripts" / "sir_jee_mcp.py")])
    if not args.token:
        return args.url
    import httpx2
    from mcp.client.streamable_http import streamable_http_client

    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {args.token}"}, timeout=60)
    return streamable_http_client(args.url, http_client=client)


async def run(args) -> None:
    from backend import trace_tools

    # Named so the admin log (backend/mcp_submissions.py) can tell smoke runs from real clients.
    info = types.Implementation(name="sir-jee-smoke", version="1")
    async with Client(target(args), read_timeout_seconds=60, client_info=info) as c:
        tools = {t.name for t in (await c.list_tools()).tools}
        check("tools listed", EXPECTED_TOOLS <= tools, f"{len(tools)} tools")

        for tool in trace_tools.TOOLS:
            r = await c.call_tool("trace_algorithm", {"name": tool.name, "args": tool.example[1]})
            text = r.content[0].text if r.content else ""
            check(f"trace {tool.name}", not r.is_error and "1. " in text, text.splitlines()[0][:60] if text else "")

        r = await c.call_tool("trace_algorithm", {"name": "sort", "args": {"algorithm": "bubble", "values": [5, 2, 9]}})
        check("bubble sort [5,2,9] exact", "5 > 2, so they swap." in r.content[0].text)
        r = await c.call_tool("balance_equation", {"equation": "Fe + O2 -> Fe2O3"})
        check("balance Fe + O2", "4Fe + 3O₂ → 2Fe₂O₃" in r.content[0].text)
        r = await c.call_tool("molar_mass", {"formula": "C6H12O6"})
        check("molar mass glucose", "180 g/mol" in r.content[0].text)
        r = await c.call_tool("trace_algorithm", {"name": "sort", "args": {"algorithm": "bogus", "values": [1]}})
        check("bad args -> helpful error", r.is_error and "must be one of" in r.content[0].text)
        listed = (await c.call_tool("list_trace_tools", {})).structured_content["tools"]
        check("list_trace_tools", len(listed) == len(trace_tools.TOOLS), f"{len(listed)} tracers")
        r = await c.call_tool("explain_like_age", {"topic": "photosynthesis", "age": "8"})
        check("explain_like_age tool", not r.is_error and "6-10" in r.content[0].text)

        # Lesson engine. Free on the default client engine: the brief and the
        # checks below never call an LLM, and nothing here writes the cache.
        r = await c.call_tool("generate_lesson", {"topic": "smoke test topic zq", "length": "micro"})
        status = (r.structured_content or {}).get("status")
        check("generate_lesson brief (client engine)", not r.is_error and status in ("write_lesson", "ready"),
              str(status))
        r = await c.call_tool("submit_lesson", {"topic": "smoke test topic zq", "lesson": {"title": "x"}})
        check("submit_lesson rejects a broken lesson", r.is_error and "Fix it" in r.content[0].text)
        r = await c.call_tool("make_quiz", {"topic": "fractions", "count": 3})
        check("make_quiz brief", not r.is_error and r.structured_content.get("status") == "write_quiz")
        r = await c.call_tool("submit_quiz", {"topic": "fractions", "questions": [
            {"question": "1/2 + 1/4?", "options": {"A": "3/4", "B": "2/6", "C": "1/8", "D": "2/4"},
             "answer": "A", "explanation": "2/4 + 1/4 = 3/4."}]})
        check("submit_quiz", not r.is_error and r.structured_content["questions"][0]["answer"] == "A")

        r = await c.call_tool("draw_figure", {"topic": "how a bicycle pump works", "subject": "bicycle pump"})
        check("draw_figure brief", not r.is_error and r.structured_content.get("status") == "draw_figure"
              and "SHAPE OPS" in r.structured_content.get("instructions", ""))
        r = await c.call_tool("check_figure", {"spec": {"width": 300, "height": 200, "shapes": []}})
        check("check_figure rejects an empty drawing", not r.is_error and r.structured_content["usable"] is False)

        uris = {str(x.uri) for x in (await c.list_resources()).resources}
        check("static resources", {"skill://index", "tools://catalog"} <= uris)
        templates = {t.uri_template for t in (await c.list_resource_templates()).resource_templates}
        check("resource templates", {"skill://{name}", "lesson://{session_id}"} <= templates)
        card = (await c.read_resource("skill://array")).contents[0].text
        check("skill://array", card.startswith("# Skill card: array"))
        catalog = json.loads((await c.read_resource("tools://catalog")).contents[0].text)["tools"]
        check("tools://catalog == list_trace_tools", catalog == listed)
        try:
            await c.read_resource("lesson://smoke-test-no-such-lesson")
            check("lesson:// unknown id -> error", False, "returned content")
        except Exception as exc:  # noqa: BLE001 - any clear error is a pass
            message = str(exc)
            check("lesson:// unknown id -> error", "mongodb" not in message.lower(), message[:70])

        prompts = {p.name for p in (await c.list_prompts()).prompts}
        check("prompts listed", {"explain_like_age", "dry_run"} <= prompts)
        got = await c.get_prompt("explain_like_age", {"topic": "fractions", "age": "15"})
        check("explain_like_age prompt", "10-18" in got.messages[0].content.text)


def main() -> None:
    # Tracer output has signs like U+2212; a Windows console pipe (cp1252) cannot print them.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", help="streamable HTTP endpoint, e.g. http://127.0.0.1:8000/mcp (default: stdio)")
    parser.add_argument("--token", help="bearer token for HTTP")
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except Exception as exc:  # noqa: BLE001
        check("connection", False, f"{type(exc).__name__}: {exc}"[:200])
    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed" + (f"; failed: {failed}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
