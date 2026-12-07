"""Skill cards: how to lay out the dry runs that no tool computes.

The full drawing prompt (``backend/live_trace.trace_prompt``) teaches the
trace format in general. A small model then has to invent, from nothing, how
a knapsack table or a recursion tree should sit on the board, and that is
where its runs go wrong: boxes on top of each other, a table drawn as one
row, a call tree with no order. A teacher has a standard board layout for
each family of procedure, so the prompt carries the one that fits: a short
card with where things go, what moves at each step, and which marks mean what.

Each card is a markdown file in ``backend/skills/`` with a small header:

    ---
    name: table
    when: one line the choosing call reads to pick this card
    words: regex of topic words, the fallback when no choosing call ran
    ---
    the card itself, appended to the drawing prompt

A new family of procedures is a new file, with no code to change.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

_DIR = Path(__file__).parent / "skills"


@dataclass(frozen=True)
class Skill:
    name: str
    when: str
    words: re.Pattern | None
    card: str


def _read(path: Path) -> Skill | None:
    text = path.read_text(encoding="utf-8")
    found = re.match(r"---\s*\n(.*?)\n---\s*\n(.*)", text, re.S)
    if not found:
        logger.warning("[SKILLS] %s has no header; skipped", path.name)
        return None
    head: dict[str, str] = {}
    for line in found.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            head[key.strip().lower()] = value.strip()
    name = re.sub(r"[^a-z0-9_]", "", head.get("name", path.stem).lower())
    try:
        words = re.compile(head["words"], re.I) if head.get("words") else None
    except re.error as exc:
        logger.warning("[SKILLS] %s: bad words pattern (%s)", path.name, exc)
        words = None
    card = found.group(2).strip()
    if not name or not card or not head.get("when"):
        return None
    return Skill(name, head["when"], words, card)


@lru_cache(maxsize=1)
def skills() -> tuple[Skill, ...]:
    """Every card, in file-name order."""
    if not _DIR.is_dir():
        return ()
    return tuple(s for s in (_read(p) for p in sorted(_DIR.glob("*.md"))) if s is not None)


def find(name: object) -> Skill | None:
    key = re.sub(r"[^a-z0-9_]", "", str(name or "").lower().replace("-", "_").replace(" ", "_"))
    return next((s for s in skills() if s.name == key), None)


def guess(*texts: str | None) -> Skill | None:
    """The card whose topic words appear in the question: used when the
    choosing call did not run or did not answer."""
    joined = " ".join(t for t in texts if t)
    return next((s for s in skills() if s.words is not None and s.words.search(joined)), None)


def menu() -> str:
    """One line per card, for the choosing prompt."""
    return "\n".join(f"      {s.name:<16}{s.when}" for s in skills())
