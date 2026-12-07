"""Turn a board trace into text an MCP client's model reads.
Keep the computed explanations in order without including board coordinates.
Preserve the final answer when shortening a long run for display.
Provide full steps in a structured payload, with board data only on request.
"""

from __future__ import annotations


MAX_STEPS = 80


def _caption(trace: dict) -> str:
    caption = trace.get("caption") if isinstance(trace, dict) else None
    return (" ".join(caption.split()) if isinstance(caption, str) else "") or "Dry run"


def step_lines(trace: dict) -> list[str]:
    """Return nonblank step explanations with whitespace collapsed."""
    steps = trace.get("steps") if isinstance(trace, dict) else None
    if not isinstance(steps, list):
        return []
    lines = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        say = step.get("say")
        if isinstance(say, str):
            line = " ".join(say.split())
            if line:
                lines.append(line)
    return lines


def _note(tool: str | None) -> str:
    source = "Computed step by step by Sir Jee"
    if tool is not None:
        source += f" (tool: {tool})"
    return source + ". These steps are exact: explain them, do not recompute them."


def render_dry_run(trace: dict, tool: str | None = None) -> str:
    """Render exact explanations, retaining the last step of long runs."""
    lines = [_caption(trace), _note(tool), ""]
    steps = step_lines(trace)
    if not steps:
        lines.append("(no steps)")
    elif len(steps) > MAX_STEPS:
        lines.extend(f"{i}. {say}" for i, say in enumerate(steps[:MAX_STEPS - 1], 1))
        lines.append(f"... {len(steps) - MAX_STEPS} more steps ...")
        lines.append(f"{len(steps)}. {steps[-1]}")
    else:
        lines.extend(f"{i}. {say}" for i, say in enumerate(steps, 1))
    return "\n".join(lines)


def dry_run_payload(trace: dict, tool: str, include_board: bool = False) -> dict:
    """Return explanations and instructions, optionally with the original board."""
    steps = step_lines(trace)
    payload = {
        "tool": tool,
        "caption": _caption(trace),
        "note": _note(tool),
        "steps": steps,
        "last_step": steps[-1] if steps else None,
    }
    if include_board:
        payload["board"] = trace
    return payload
