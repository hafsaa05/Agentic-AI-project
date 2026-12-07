"""Animated glyphs ("rigs") and the step-level ``animate`` directive.

Every stock glyph moves on the board (``frontend/src/board/rigs``): a hand
written rig like the four-stroke engine, or a declarative motion overlay. The
motion itself is frontend data and the model never describes it. Some rigs are
staged processes with named STATES ("power", "systole"); for those the model
may name a state on a step so the figure lingers on the stage the narration is
talking about.

The state names are the contract. They are generated from the board's own
registry into ``rig_manifest.json`` next to this file by
``npm run glyphs:manifest`` (which writes an identical copy for the frontend).
``backend/tests/test_rigs.py`` fails if the two copies differ, so a state the
prompt offers is always one the board can show.
"""

import json
from pathlib import Path
from typing import Any

from backend.models.glyphs import canonical_glyph

_MANIFEST: dict[str, dict] = json.loads(
    (Path(__file__).with_name("rig_manifest.json")).read_text(encoding="utf-8")
)

# Glyph name -> its states, in cycle order.
RIG_STATES: dict[str, tuple[str, ...]] = {
    name: tuple(entry["states"]) for name, entry in sorted(_MANIFEST.items())
}

# Glyph name -> {alias: state}. Other words a model writes for a state.
RIG_STATE_ALIASES: dict[str, dict[str, str]] = {
    name: dict(entry.get("aliases") or {}) for name, entry in sorted(_MANIFEST.items())
}

ANIMATE_MODES: tuple[str, ...] = ("cycle", "focus", "hold")

# One line per rig, for the prompt.
RIG_CATALOGUE: str = "\n".join(
    f"  {name}: states {', '.join(states)}" for name, states in RIG_STATES.items()
)


def _state_key(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    key = value.strip().lower()
    for sep in (" ", "-", "/"):
        key = key.replace(sep, "_")
    while "__" in key:
        key = key.replace("__", "_")
    if key.endswith("stroke"):
        key = key[: -len("stroke")].rstrip("_")
    return key or None


def canonical_state(glyph: str, value: object) -> str | None:
    """The rig's own name for a state a model wrote, or None if unknown."""
    key = _state_key(value)
    states = RIG_STATES.get(glyph)
    if key is None or not states:
        return None
    if key in states:
        return key
    alias = RIG_STATE_ALIASES.get(glyph, {}).get(key)
    return alias if alias in states else None


# ── Live motion: a figure the model drew itself, moving in the same lesson ──
#
# The model may tag its own figure items with ``part`` and send a ``motion``
# block beside them (the vocabulary of ``frontend/src/board/rigs/motionSpec.ts``).
# The board is the judge of whether that motion works: it repairs, fits and
# validates with its own code and falls back to the still figure. All this side
# does is make sure what travels is plain bounded data of the right shape.

LIVE_MOTION_TYPES: tuple[str, ...] = (
    "rotate", "swing", "slide", "travel", "link", "pulse", "flow", "flash", "highlight", "fade",
)
_LIVE_MAX_MOTIONS = 16
_LIVE_MAX_STATES = 6
_LIVE_NUMBERS = ("turns", "amp", "bias", "speed", "offset", "cycles")
_LIVE_POINTS = ("pivot", "by", "a", "b")


def clean_part_name(value: object) -> str | None:
    """A part tag as the board expects it: snake_case, starting with a letter."""
    if not isinstance(value, str):
        return None
    key = "".join(ch if ch.isalnum() else "_" for ch in value.strip().lower()).strip("_")
    while "__" in key:
        key = key.replace("__", "_")
    if not key or not key.isascii() or not key[0].isalpha() or len(key) > 40:
        return None
    return key


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if number == number and abs(number) < 1e6 else None


def _point(value: object) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    x, y = _finite(value[0]), _finite(value[1])
    return None if x is None or y is None else [x, y]


def clean_live_motion(raw: Any, parts: set[str]) -> dict | None:
    """Shape-check a model-written ``motion`` block, or None to drop it.

    ``parts`` are the part names actually tagged on the figure's items; a
    motion aimed at anything else is dropped here rather than shipped. Ranges
    and geometry are deliberately NOT judged: the board clamps, shrinks and
    validates them against the drawing, which this side cannot see.
    """
    if not isinstance(raw, dict) or not parts:
        return None

    states: list[dict] = []
    seen: set[str] = set()
    raw_states = raw.get("states")
    if isinstance(raw_states, list):
        for entry in raw_states[:_LIVE_MAX_STATES]:
            name = clean_part_name(entry.get("name") if isinstance(entry, dict) else entry)
            if not name or name in seen:
                continue
            seen.add(name)
            state: dict = {"name": name}
            aliases = entry.get("aliases") if isinstance(entry, dict) else None
            if isinstance(aliases, list):
                clean = [a for a in (clean_part_name(x) for x in aliases[:6]) if a and a not in seen]
                seen.update(clean)
                if clean:
                    state["aliases"] = clean
            states.append(state)
    if len(states) < 2:
        states = []
    state_names = {s["name"] for s in states}

    motions: list[dict] = []
    raw_motions = raw.get("motions")
    for entry in raw_motions if isinstance(raw_motions, list) else []:
        if len(motions) >= _LIVE_MAX_MOTIONS or not isinstance(entry, dict):
            continue
        kind = entry.get("type")
        part = clean_part_name(entry.get("part"))
        if kind not in LIVE_MOTION_TYPES or part not in parts:
            continue
        motion: dict = {"part": part, "type": kind}
        for key in _LIVE_NUMBERS:
            number = _finite(entry.get(key))
            if number is not None:
                motion[key] = number
        for key in _LIVE_POINTS:
            point = _point(entry.get(key))
            if point is not None:
                motion[key] = point
        if isinstance(entry.get("path"), list):
            path = [p for p in (_point(x) for x in entry["path"][:24]) if p is not None]
            if len(path) >= 2:
                motion["path"] = path
        for key in ("from", "to"):
            end = clean_part_name(entry.get(key))
            if end in parts and end != part:
                motion[key] = end
        if isinstance(entry.get("states"), list):
            active = [s for s in (clean_part_name(x) for x in entry["states"]) if s in state_names]
            if active:
                motion["states"] = active
        motions.append(motion)
    if not motions:
        return None

    out: dict = {"motions": motions}
    period = _finite(raw.get("period"))
    if period is not None:
        out["period"] = min(12.0, max(1.5, period))
    if states:
        out["states"] = states
    return out


def live_states(raw_blocks: Any) -> dict[str, str]:
    """State names (and aliases) offered by the model-drawn figures among these
    raw blocks, as ``{written: canonical}``. Lets a step's ``animate`` point at
    a stage of a figure that exists only in this lesson."""
    out: dict[str, str] = {}
    for block in raw_blocks if isinstance(raw_blocks, list) else []:
        motion = block.get("motion") if isinstance(block, dict) else None
        states = motion.get("states") if isinstance(motion, dict) else None
        if not isinstance(states, list) and isinstance(block, dict):
            # The stages of a drawing an MCP author sent separately in "figures",
            # put here before validation (mcp_authoring._stand_in_figures).
            states = block.get("drawn_states")
        for entry in states if isinstance(states, list) else []:
            name = clean_part_name(entry.get("name") if isinstance(entry, dict) else entry)
            if not name:
                continue
            out.setdefault(name, name)
            aliases = entry.get("aliases") if isinstance(entry, dict) else None
            for alias in aliases if isinstance(aliases, list) else []:
                key = clean_part_name(alias)
                if key:
                    out.setdefault(key, name)
    return out


def clean_animate(raw: Any, glyph_hint: object = None, extra_states: dict[str, str] | None = None) -> dict | None:
    """Normalize a model-written ``animate`` directive, or None to drop it.

    Accepts the object form ``{"state": "power", "mode": "hold", "glyph": ...}``
    and the bare-string shorthand ``"power"`` some models write. ``{}`` is kept:
    it means "run the whole cycle", which is a real instruction.

    ``glyph_hint`` is the figure's own glyph when the directive was written on
    the figure block instead of the step. ``extra_states`` are the stages of
    figures the model drew itself in this scene (see ``live_states``).
    """
    if isinstance(raw, str):
        raw = {"state": raw}
    if not isinstance(raw, dict):
        return None

    glyph = canonical_glyph(raw.get("glyph") or glyph_hint)
    if glyph is not None and glyph not in RIG_STATES:
        # Aimed at a figure that does not move: nothing on the board to drive.
        return None

    out: dict = {}
    if glyph is not None:
        out["glyph"] = glyph

    raw_state = raw.get("state") or raw.get("stage") or raw.get("stroke")
    if raw_state is not None:
        candidates = [glyph] if glyph else list(RIG_STATES)
        # A figure drawn in this very scene is what an untargeted directive
        # most plausibly means, so its stages win over a stock rig that
        # happens to share a stage name ("power").
        state = extra_states.get(_state_key(raw_state) or "") if extra_states and glyph is None else None
        if state is None:
            state = next((s for g in candidates if (s := canonical_state(g, raw_state))), None)
        if state is None:
            # A stage we cannot show. Dropping the whole directive keeps
            # whatever the previous step asked for, which is the best guess.
            return None
        out["state"] = state

    mode = raw.get("mode")
    if isinstance(mode, str) and mode.strip().lower() in ANIMATE_MODES:
        out["mode"] = mode.strip().lower()
    return out
