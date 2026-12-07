"""Checking a finished lesson against the research it was written from.

The lesson writer works from grounded research, but it can still misremember a
number, swap two terms or overstate a claim. Once the lesson exists, the
research agent (which gathered the facts) reads every narration line against
that research and returns a corrected line for each clear factual error. The
lesson agent swaps those lines in before the lesson is cached.

Deliberately narrow: only lines that are WRONG or CONTRADICT the research are
touched. Simplifications made for a young audience, style, tone and anything the
research does not cover are left alone, and a correction that would change a
line's length a lot is refused, so a fix can never rewrite the lesson.

Runs only for lessons built on grounded research: without real findings there
is nothing trustworthy to check against.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

logger = logging.getLogger(__name__)

MAX_CORRECTIONS = 5
# A corrected line must stay roughly the size of the one it replaces.
MIN_RATIO, MAX_RATIO = 0.5, 1.8

CHECK_PROMPT = """You are the fact-checker for an educational whiteboard lesson.

You get RESEARCH (gathered from a web search; treat it as true) and the lesson's
narration as numbered LINES. Find lines that state something factually WRONG or
that CONTRADICT the research: a wrong number, date, name, unit, cause, order of
steps, or a definition that is incorrect.

Do NOT flag:
- simplifications that fit a young or beginner audience and are not false,
- style, tone, wording, missing detail, or anything the research does not cover,
- greetings, transitions or questions to the learner.

For each line you flag, write a corrected line that changes ONLY the wrong fact:
same language, same tone, about the same length, and keep any {{name}} or
learner name exactly as written.

Answer with JSON only:
{"corrections": [{"step": <line number>, "problem": "<what is wrong, one sentence>", "fixed": "<the corrected line>"}]}
Return {"corrections": []} when nothing is wrong. At most MAX_CORRECTIONS corrections.""".replace("MAX_CORRECTIONS", str(MAX_CORRECTIONS))


def narration_lines(lesson: dict) -> list[dict[str, Any]]:
    """The lines to check: [{"step": index, "text": narration}], blanks skipped."""
    lines = []
    for i, step in enumerate(lesson.get("steps") or []):
        text = str((step or {}).get("narration") or "").strip()
        if text:
            lines.append({"step": i, "text": text})
    return lines


def _parse(text: str, valid: dict[int, str]) -> list[dict[str, Any]]:
    from backend.lesson_generator import strip_fences

    try:
        data = json.loads(strip_fences(text))
    except (ValueError, TypeError):
        logger.warning("[CHECK] fact-check answer was not JSON; ignoring it")
        return []
    items = data.get("corrections") if isinstance(data, dict) else None
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or isinstance(item.get("step"), bool):
            continue
        try:
            step = int(item["step"])
        except (KeyError, TypeError, ValueError):
            continue
        if step in seen:
            continue  # one fix per line: a second one would silently overwrite the first
        fixed = str(item.get("fixed") or "").strip()
        original = valid.get(step)
        if original is None or not fixed or fixed == original:
            continue
        ratio = len(fixed) / max(1, len(original))
        if not MIN_RATIO <= ratio <= MAX_RATIO:
            logger.info("[CHECK] refused a correction to step %d that changes its length %.1fx", step, ratio)
            continue
        seen.add(step)
        out.append({"step": step, "problem": str(item.get("problem") or "")[:300], "fixed": fixed})
        if len(out) >= MAX_CORRECTIONS:
            break
    return out


async def check_lesson(
    *,
    topic: str,
    research: str,
    lines: list[dict[str, Any]],
    language: str = "english",
    request_id: str = "",
) -> dict[str, Any]:
    """Corrections for lines that contradict the research.

    Returns {"corrections": [...], "checked": n, "model": ..., "ms": ...}.
    Never raises: a checker that fails just leaves the lesson as written.
    """
    from backend.fallback_llm import _chat
    from backend.lesson_generator import (
        MAX_RESEARCH_CHARS,
        _summarize_usage,
        _trim_research,
    )
    from backend.usage_store import record_agent_run

    valid = {int(line["step"]): str(line["text"]) for line in lines if str(line.get("text") or "").strip()}
    if not valid or not research.strip():
        return {"corrections": [], "checked": 0, "model": None, "ms": 0}
    numbered = "\n".join(f"{step}: {text}" for step, text in sorted(valid.items()))
    messages = [
        {"role": "system", "content": CHECK_PROMPT},
        {"role": "user", "content": (
            f"TOPIC: {topic}\nLANGUAGE OF THE LINES: {language}\n\n"
            f"---RESEARCH---\n{_trim_research(research, MAX_RESEARCH_CHARS)}\n---END RESEARCH---\n\n"
            f"LINES:\n{numbered}"
        )},
    ]
    t0 = time.time()
    try:
        text, usage = await _chat(messages, max_tokens=1500, rungs="all", json_mode=True)
    except Exception as e:  # noqa: BLE001 - every provider down: keep the lesson as written
        logger.warning("[CHECK] fact-check unavailable (%s); lesson kept as written", e)
        return {"corrections": [], "checked": 0, "model": None, "ms": round((time.time() - t0) * 1000), "error": str(e)}
    ms = (time.time() - t0) * 1000
    corrections = _parse(text, valid)
    usage_dict, model, token_log = _summarize_usage(None, usage)
    logger.info("[CHECK] %d of %d lines corrected in %.1fs%s", len(corrections), len(valid), ms / 1000, token_log)
    await record_agent_run(request_id or "fact-check", "fact_checker", topic, language, usage_dict, ms, model=model)
    return {"corrections": corrections, "checked": len(valid), "model": model, "ms": round(ms)}


def apply_corrections(lesson: dict, review: dict) -> int:
    """Swap the corrected lines into the lesson. Returns how many were applied."""
    steps = lesson.get("steps") or []
    # A remote or model-written review can hold anything; only objects are fixes.
    fixes = [f for f in (review.get("corrections") or []) if isinstance(f, dict)]
    applied = 0
    for fix in fixes:
        try:
            step = int(fix["step"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= step < len(steps) and isinstance(steps[step], dict) and fix.get("fixed"):
            steps[step]["narration"] = fix["fixed"]
            applied += 1
    lesson["fact_check"] = {
        "checked": int(review.get("checked") or 0),
        "corrected": applied,
        "problems": [str(f.get("problem") or "") for f in fixes][:MAX_CORRECTIONS],
    }
    if review.get("via") in ("a2a", "in-process"):
        lesson["fact_check"]["via"] = review["via"]
    return applied
