"""A/B evaluation: the same questions answered by Claude with and without Sir Jee.

Mode A ("plain"): the model alone. Every built-in tool is switched off
(``--tools ""``) so it cannot run code to check itself; no MCP servers.
Mode B ("sirjee"): the same model, still no built-in tools, with Sir Jee as its
only MCP server (``scripts/sir_jee_mcp.py`` over stdio).
Both modes run with ``--setting-sources ""`` so the user's own settings, hooks
and plugins cannot colour the answers.

Each run's full stream-json transcript is saved under ``--out`` together with a
``results.json`` summary (final answer, Sir Jee tool calls, cost, time, tokens).
Grading against ``questions.jsonl`` "expect" facts is a separate step, so the
transcripts can be re-graded without paying for the runs again.

Usage (from the repository root):
    .venv/Scripts/python scripts/mcp_eval/run_eval.py --out scripts/mcp_eval/runs/2026-11-30
    .venv/Scripts/python scripts/mcp_eval/run_eval.py --ids q01 q16 --modes sirjee
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
QUESTIONS = HERE / "questions.jsonl"
SYSTEM_NOTE = (
    "You are tutoring a student. Answer the question fully, showing the working. "
    "End with a line starting 'FINAL:' that states the final answer(s)."
)


def load_questions(ids: list[str] | None) -> list[dict]:
    rows = [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r for r in rows if not ids or r["id"] in ids]


def mcp_config(out: Path) -> Path:
    python = REPO / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    config = {"mcpServers": {"sir-jee": {"command": str(python), "args": [str(REPO / "scripts" / "sir_jee_mcp.py")]}}}
    path = out / "sirjee_mcp.json"
    path.write_text(json.dumps(config, indent=1), encoding="utf-8")
    return path


def command(question: str, mode: str, model: str, config: Path) -> list[str]:
    cmd = [shutil.which("claude") or "claude", "-p", "--model", model, "--tools", "",
           "--strict-mcp-config", "--output-format", "stream-json", "--verbose",
           "--no-session-persistence", "--setting-sources", "",
           "--append-system-prompt", SYSTEM_NOTE]
    if mode == "sirjee":
        cmd += ["--mcp-config", str(config), "--allowedTools", "mcp__sir-jee__*"]
    # "--" ends the option list: --allowedTools takes several values and would
    # otherwise swallow the question.
    return cmd + ["--", question]


def summarise(transcript: Path) -> dict:
    """Pull the answer, Sir Jee tool calls, cost and usage out of one transcript."""
    calls, texts, result = [], [], {}
    mcp_status = None
    for line in transcript.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            mcp_status = event.get("mcp_servers")
        elif kind == "assistant":
            for block in event["message"]["content"]:
                if block.get("type") == "tool_use":
                    calls.append({"name": block["name"], "input": block.get("input")})
                elif block.get("type") == "text":
                    texts.append(block["text"])
        elif kind == "result":
            result = event
    usage = result.get("usage") or {}
    return {
        "answer": result.get("result") or (texts[-1] if texts else ""),
        "tool_calls": calls,
        "sirjee_calls": [c["name"].split("__")[-1] for c in calls if c["name"].startswith("mcp__sir-jee__")],
        "mcp_servers": mcp_status,
        "ok": result.get("subtype") == "success" and not result.get("is_error"),
        "cost_usd": result.get("total_cost_usd"),
        "duration_s": round((result.get("duration_ms") or 0) / 1000, 1),
        "turns": result.get("num_turns"),
        "output_tokens": usage.get("output_tokens"),
        "input_tokens": (usage.get("input_tokens") or 0) + (usage.get("cache_read_input_tokens") or 0)
        + (usage.get("cache_creation_input_tokens") or 0),
    }


def run_one(q: dict, mode: str, model: str, out: Path, config: Path, timeout: int) -> dict:
    transcript = out / f"{q['id']}-{mode}.jsonl"
    work = out / "cwd"
    work.mkdir(exist_ok=True)
    started = time.time()
    try:
        with transcript.open("w", encoding="utf-8") as fh:
            proc = subprocess.run(command(q["question"], mode, model, config), cwd=work, stdout=fh,
                                  stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, timeout=timeout,
                                  text=True, encoding="utf-8")
        row = summarise(transcript)
        if proc.returncode != 0:
            row["ok"] = False
            row["stderr"] = (proc.stderr or "")[-500:]
    except subprocess.TimeoutExpired:
        row = {"ok": False, "answer": "", "error": f"timed out after {timeout}s"}
    row.update(id=q["id"], mode=mode, wall_s=round(time.time() - started, 1))
    print(f"{q['id']} {mode:6} ok={row.get('ok')} sirjee={row.get('sirjee_calls')} "
          f"cost={row.get('cost_usd')} t={row['wall_s']}s", flush=True)
    return row


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ids", nargs="*")
    parser.add_argument("--modes", nargs="*", default=["plain", "sirjee"], choices=["plain", "sirjee"])
    parser.add_argument("--model", default="claude-opus-5-5")
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args(argv)

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    config = mcp_config(out)
    jobs = [(q, m) for q in load_questions(args.ids) for m in args.modes]
    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        rows = list(pool.map(lambda job: run_one(job[0], job[1], args.model, out, config, args.timeout), jobs))
    (out / "results.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out / 'results.json'} ({len(rows)} runs)")


if __name__ == "__main__":
    main()
