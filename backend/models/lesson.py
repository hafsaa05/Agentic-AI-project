"""Models and lenient parsing for the v2 semantic lesson DSL.

v2 lessons carry *blocks* (heading / para / bullet / diagram) instead of
absolutely-positioned draw commands. The frontend layout engine computes all
text positions; only diagram items keep coordinates, and those are LOCAL to a
small box the LLM declares. Parsing is deliberately forgiving: repairable
input is coerced, unrepairable blocks are dropped with a warning — we never
burn free-tier quota on a regeneration for something we can fix in code.
"""

import logging
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from backend.models.rigs import clean_live_motion, clean_part_name
from backend.models.glyphs import (
    canonical_glyph,
    canonical_part,
    note_glyph_miss,
    runtime_spec,
)
from backend.models.icons import icon_paths_for, resolve_icon

logger = logging.getLogger(__name__)

VALID_DIAGRAM_ITEM_TYPES = {
    "path", "line", "arrow", "circle", "ellipse", "rect", "text", "annotation", "brace",
}

# Semantic color roles the AI may use instead of hex. The frontend maps each
# role to a cream-board {stroke, fill, onFill} triple (frontend/src/board/roles.ts);
# the backend only validates the names.
VALID_ROLES = frozenset({
    "ink", "muted", "highlight", "energy", "heat", "water",
    "plant", "biology", "process", "abstract", "structure",
})

# Typed diagram kinds — the AI supplies semantic content (stages, curves,
# labels) and the frontend computes all geometry (frontend/src/board/diagrams/).
DIAGRAM_KINDS = frozenset({
    "flow", "cycle", "axes", "figure", "compare",
    "stack", "timeline", "tree", "matrix", "venn", "bars", "equation", "groups",
    "picture",
})
KIND_ALIASES = {
    "flowchart": "flow", "process": "flow", "steps": "flow", "sequence": "flow",
    "graph": "axes", "chart": "axes", "plot": "axes",
    "labeled-figure": "figure", "labeled_figure": "figure",
    "labelled-figure": "figure", "anatomy": "figure",
    "comparison": "compare", "table": "compare", "versus": "compare", "vs": "compare",
    "circular": "cycle", "loop": "cycle",
    "layers": "stack", "pyramid": "stack", "funnel": "stack", "hierarchy": "stack",
    "ladder": "stack", "levels": "stack",
    "history": "timeline", "chronology": "timeline", "era": "timeline", "eras": "timeline",
    "taxonomy": "tree", "classification": "tree", "org-chart": "tree", "orgchart": "tree",
    "branching": "tree", "decision-tree": "tree",
    "quadrant": "matrix", "quadrants": "matrix", "2x2": "matrix", "swot": "matrix", "grid": "matrix",
    "venn-diagram": "venn", "sets": "venn", "overlap": "venn",
    "bar": "bars", "barchart": "bars", "bar-chart": "bars", "proportion": "bars",
    "percentage": "bars", "share": "bars", "histogram": "bars",
    "formula": "equation", "eq": "equation", "math": "equation",
    "group": "groups", "sides": "groups", "parties": "groups", "camps": "groups",
    "factions": "groups", "teams": "groups", "people": "groups",
    "pictures": "picture", "icons": "picture", "pictogram": "picture",
    "infographic": "picture", "illustration": "picture", "image": "picture",
}

# `shape` is kind-scoped: stack picks a silhouette, bars picks a layout.
STACK_SHAPES = frozenset({"layers", "pyramid", "funnel"})
BARS_SHAPES = frozenset({"grouped", "stacked"})

# Qualitative curve vocabulary for the axes kind (mirrors curveShapes.ts).
CURVE_SHAPES = frozenset({
    "linear-up", "linear-down", "flat", "exp-up", "exp-down", "saturating",
    "parabola-up", "parabola-down", "s-curve", "sine", "step", "peak", "u-curve",
})
CURVE_SHAPE_SYNONYMS = {
    "exponential": "exp-up", "growth": "exp-up", "decay": "exp-down",
    "sigmoid": "s-curve", "logistic": "s-curve", "bell": "peak",
    "parabola": "peak", "linear": "linear-up", "wave": "sine", "sin": "sine",
    "log": "saturating", "logarithmic": "saturating", "plateau": "saturating",
    "constant": "flat",
}

TEXT_BLOCK_KINDS = ("heading", "para", "bullet")

# Hard caps on block text length (chars). Longer text is truncated with an
# ellipsis — the board is small and the layout engine wraps, but a wall of
# text is a content problem, not a layout problem.
TEXT_LIMITS = {"heading": 60, "para": 150, "bullet": 130}

# Diagram local-viewport bounds. "right"-placed diagrams share the board with
# the text column, so they get a tighter width cap.
DIAGRAM_MIN_W, DIAGRAM_MAX_W = 120.0, 660.0
DIAGRAM_MIN_H, DIAGRAM_MAX_H = 100.0, 420.0
DIAGRAM_RIGHT_MAX_W = 320.0

# Per-scene content budgets (enforced by truncation).
SCENE_MAX_TEXT_BLOCKS = 9
SCENE_MAX_DIAGRAMS = 2
# Budget for length="max". Diagrams eat the most vertical space on the board,
# which is why the normal cap does not move; max is the tier that deliberately
# spends that space on pictures, so it gets one more per scene.
SCENE_MAX_DIAGRAMS_FIDELITY = 3

# Teaching-only lessons (no quiz) spend the freed budget on explanation, so they
# get a slightly larger text allowance. Only +2: the board's content band is a
# fixed 536px (CONTENT_TOP 84 → CONTENT_BOTTOM 620 in layoutEngine.ts) and the
# layout ladder has just 4 rungs before it gives up and draws past the edge.
# SCENE_MAX_DIAGRAMS deliberately does NOT rise — diagrams are by far the biggest
# vertical consumer. Extra board room comes from an extra SCENE instead (each one
# starts on a fresh blank board), which costs no vertical space at all.
SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY = 11


def num(value, default: float = 0.0) -> float:
    """Coerce an LLM-emitted value to float, tolerating strings and junk."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def clampf(value, lo: float, hi: float, default: float | None = None) -> float:
    v = num(value, default if default is not None else lo)
    if hi < lo:
        hi = lo
    return max(lo, min(hi, v))


# The board renders plain SVG <text>, so any markdown the model reaches for is
# drawn literally — "*expected*" shows the asterisks. Strip the emphasis marks
# and keep the words.
_MD_EMPHASIS_RE = re.compile(r"(\*\*|__|\*|_|`|~~)(?=\S)(.+?)(?<=\S)\1", re.S)
_MD_LEADER_RE = re.compile(r"^\s*(?:[-*+•]\s+|#{1,6}\s+|>\s+)")


def _strip_markdown(value: str) -> str:
    """Remove markdown emphasis/list syntax the SVG renderer would draw as-is."""
    text = _MD_LEADER_RE.sub("", value)
    for _ in range(3):  # nested spans, e.g. **bold _and_ italic**
        text, n = _MD_EMPHASIS_RE.subn(r"\2", text)
        if not n:
            break
    # Unpaired marks that survived the span pass would still render literally.
    # Only strip one that TOUCHES a word: a standalone "*" between spaces is
    # arithmetic ("2 * 3 = 6"), and deleting it changes what the board teaches.
    text = re.sub(r"(?<=\S)[*_`~]{1,2}|[*_`~]{1,2}(?=\S)", "", text)
    return " ".join(text.split())


class TextBlock(BaseModel):
    block: Literal["heading", "para", "bullet"]
    text: str
    color: Optional[str] = None
    emphasis: Literal["none", "underline", "strike"] = "none"
    indent: int = Field(default=0, ge=0, le=1)


class DiagramBlock(BaseModel):
    block: Literal["diagram"]
    placement: Literal["right", "full", "center"] = "full"
    width: float = 300.0
    height: float = 220.0
    caption: Optional[str] = None
    items: list[dict] = Field(default_factory=list)
    # Typed-kind payloads (all optional — legacy freeform blocks carry none).
    kind: Optional[str] = None
    stages: Optional[list[dict]] = None  # flow
    nodes: Optional[list[dict]] = None  # cycle
    links: Optional[list[str]] = None  # flow/cycle arrow labels
    x: Optional[str] = None  # axes: x-axis name
    y: Optional[str] = None  # axes: y-axis name
    curves: Optional[list[dict]] = None  # axes
    marks: Optional[list[dict]] = None  # axes
    labels: Optional[list[dict]] = None  # figure
    glyph: Optional[str] = None  # figure: stock art name; code owns its geometry
    # figure: a SYNTHESISED glyph's geometry, travelling with the lesson.
    # Shipped glyphs are compiled into the bundle and need nothing here; art
    # drawn after the build exists only in Mongo, so it rides along instead.
    glyph_spec: Optional[dict] = None
    # figure: the object the model wanted stock art for and the library lacks.
    # backend/live_glyph.py draws it during the request and sets glyph_spec.
    glyph_wanted: Optional[str] = None
    # figure: how a MODEL-DRAWN figure's parts move. The parts are the `part`
    # tags on `items`; the board validates it and falls back to a still figure.
    motion: Optional[dict] = None
    columns: Optional[list[dict]] = None  # compare
    title: Optional[str] = None  # cycle hub title
    shape: Optional[str] = None  # stack | bars
    layers: Optional[list[dict]] = None  # stack
    events: Optional[list[dict]] = None  # timeline
    root: Optional[dict] = None  # tree
    branches: Optional[list[dict]] = None  # tree
    quadrants: Optional[list[dict]] = None  # matrix (reuses x / y for axis names)
    sets: Optional[list[dict]] = None  # venn
    overlap: Optional[list[str]] = None  # venn
    bars: Optional[list[dict]] = None  # bars
    unit: Optional[str] = None  # bars
    expr: Optional[str] = None  # equation
    terms: Optional[list[dict]] = None  # equation
    groups: Optional[list[dict]] = None  # groups
    tiles: Optional[list[dict]] = None  # picture
    linked: Optional[bool] = None  # picture: arrows between tiles
    # Paths for icons outside the board's bundled set (groups / picture):
    # any Material icon can be named in real time, and its art travels here.
    icon_paths: Optional[dict[str, list[str]]] = None


LessonBlock = TextBlock | DiagramBlock


def _clean_color_or_role(value) -> str | None:
    """Accept a #hex (4/7 chars) or a semantic role name; reject everything else."""
    if not isinstance(value, str):
        return None
    v = value.strip()
    if v.startswith("#") and len(v) in (4, 7):
        return v
    low = v.lower()
    if low in VALID_ROLES:
        return low
    return None


def _clean_item_colors(item: dict) -> None:
    """Normalize an item's color fields in place: keep valid hex/role (and
    'none' for fill), delete junk so the renderer's ink default applies."""
    for field in ("stroke", "color"):
        if field in item:
            cleaned = _clean_color_or_role(item.get(field))
            if cleaned is None:
                item.pop(field, None)
            else:
                item[field] = cleaned
    if "fill" in item:
        fill = item.get("fill")
        if isinstance(fill, str) and fill.strip().lower() == "none":
            item["fill"] = "none"
        else:
            cleaned = _clean_color_or_role(fill)
            if cleaned is None:
                item.pop("fill", None)
            else:
                item["fill"] = cleaned


def _parse_text_block(kind: str, raw: dict) -> TextBlock | None:
    text = raw.get("text")
    if not isinstance(text, str):
        text = raw.get("content")
    if not isinstance(text, str) or not text.strip():
        return None
    text = _strip_markdown(text)
    if not text:
        return None
    text = _word_truncate(text, TEXT_LIMITS[kind])

    emphasis = raw.get("emphasis")
    if emphasis not in ("none", "underline", "strike"):
        emphasis = "none"

    indent = 1 if num(raw.get("indent"), 0.0) >= 1 else 0

    return TextBlock(
        block=kind,  # type: ignore[arg-type]
        text=text,
        color=_clean_color_or_role(raw.get("color")),
        emphasis=emphasis,  # type: ignore[arg-type]
        indent=indent,
    )


# Width-per-character heuristic for center-anchored diagram labels — same
# factor the v1 geometry sanitizer uses for board text.
_LABEL_CHAR_W = 0.45

# Smallest legible font on the board after the layout engine's scaling ladder.
_MIN_ITEM_FONT = 11.0

# How far a path's bbox may escape its local box before we give up on it. A
# little slop covers stroke width and rounding; a scribble that leaves the box
# by more than this is noise the model invented, and a dropped scribble is
# strictly better than a drawn one.
_PATH_SLOP = 0.10

_PATH_TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|-?\d*\.?\d+(?:[eE][-+]?\d+)?")

# Numbers consumed per command, and which of those are (x, y) pairs. Arc
# commands carry 7 numbers of which only the last two are a point.
_PATH_CMD_ARITY = {
    "M": 2, "L": 2, "T": 2, "H": 1, "V": 1,
    "C": 6, "S": 4, "Q": 4, "A": 7, "Z": 0,
}


def _path_bbox(d: str) -> tuple[float, float, float, float] | None:
    """Bounding box of an SVG path's control points, or None if unparseable.

    Walks the command list keeping a cursor so RELATIVE commands (lowercase)
    are measured too — the LLM mixes both, and only checking absolute coords
    lets a relative scribble through. Control points over-estimate the true
    curve bounds, which is the safe direction for a containment check."""
    if not isinstance(d, str) or not d.strip():
        return None
    tokens = _PATH_TOKEN_RE.findall(d)
    if not tokens:
        return None

    xs: list[float] = []
    ys: list[float] = []
    cx = cy = 0.0
    start_x = start_y = 0.0
    cmd = ""
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd in ("Z", "z"):
                cx, cy = start_x, start_y
                continue
        elif not cmd:
            return None  # numbers before any command — malformed
        elif cmd in ("M", "m"):
            cmd = "L" if cmd == "M" else "l"  # implicit lineto after a moveto

        upper = cmd.upper()
        arity = _PATH_CMD_ARITY.get(upper)
        if arity is None:
            return None
        if i + arity > len(tokens):
            return None
        try:
            nums = [float(t) for t in tokens[i:i + arity]]
        except ValueError:
            return None
        i += arity
        relative = cmd.islower()

        if upper == "H":
            cx = cx + nums[0] if relative else nums[0]
        elif upper == "V":
            cy = cy + nums[0] if relative else nums[0]
        elif upper == "A":
            cx = cx + nums[5] if relative else nums[5]
            cy = cy + nums[6] if relative else nums[6]
        else:
            # Remaining commands are flat (x, y) pairs; every pair counts
            # toward the bbox so control points are bounded too.
            for p in range(0, arity, 2):
                px = cx + nums[p] if relative else nums[p]
                py = cy + nums[p + 1] if relative else nums[p + 1]
                xs.append(px)
                ys.append(py)
            cx, cy = xs[-1], ys[-1]
            if upper == "M":
                start_x, start_y = cx, cy
        xs.append(cx)
        ys.append(cy)

    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def _est_text_width(content: str, font_size: float) -> float:
    return max(len(content), 1) * font_size * _LABEL_CHAR_W


def _word_truncate(text: str, limit: int) -> str:
    """Truncate at the last space before `limit` and mark it with an ellipsis.
    Never cuts mid-token — 'Expected Credit Loss (IFRS 9)' must not become
    'Expected Credit Loss ('."""
    if len(text) <= limit:
        return text
    head = text[: max(1, limit - 1)]
    space = head.rfind(" ")
    if space >= limit // 2:  # only honor a break that keeps most of the text
        head = head[:space]
    return head.rstrip(" -–—,:;(") + "…"


def _fit_text_item(item: dict, max_w: float) -> None:
    """Shrink then truncate a text item in place until it fits `max_w`."""
    content = item["content"]
    font = float(item["fontSize"])
    while font > _MIN_ITEM_FONT and _est_text_width(content, font) > max_w:
        font -= 1.0
    item["fontSize"] = max(font, _MIN_ITEM_FONT)
    font = item["fontSize"]
    if _est_text_width(content, font) > max_w:
        fit_chars = int(max_w / (font * _LABEL_CHAR_W))
        item["content"] = _word_truncate(content, max(2, fit_chars))


def clamp_item_into_box(item: dict, w: float, h: float) -> dict | None:
    """Clamp one diagram primitive into its local 0..w × 0..h box. Returns the
    repaired item, or None when it can't be made drawable."""
    if not isinstance(item, dict):
        return None
    kind = item.get("type")
    if kind not in VALID_DIAGRAM_ITEM_TYPES:
        return None

    _clean_item_colors(item)

    if kind == "path":
        d = item.get("d")
        if not isinstance(d, str) or not d.strip():
            return None
        bbox = _path_bbox(d)
        if bbox is None:
            return None  # unparseable `d` — the renderer would draw garbage
        slop_x, slop_y = w * _PATH_SLOP, h * _PATH_SLOP
        x0, y0, x1, y1 = bbox
        if x0 < -slop_x or y0 < -slop_y or x1 > w + slop_x or y1 > h + slop_y:
            return None  # escapes its box — this is the stray-scribble case
        return item

    if kind == "circle":
        r = clampf(item.get("r"), 2.0, min(w, h) / 2, 12.0)
        item["r"] = r
        item["cx"] = clampf(item.get("cx"), r, w - r, w / 2)
        item["cy"] = clampf(item.get("cy"), r, h - r, h / 2)
    elif kind == "ellipse":
        rx = clampf(item.get("rx"), 3.0, w / 2, 40.0)
        ry = clampf(item.get("ry"), 3.0, h / 2, 20.0)
        item["rx"], item["ry"] = rx, ry
        item["cx"] = clampf(item.get("cx"), rx, w - rx, w / 2)
        item["cy"] = clampf(item.get("cy"), ry, h - ry, h / 2)
    elif kind == "rect":
        rw = clampf(item.get("w"), 4.0, w, 60.0)
        rh = clampf(item.get("h"), 4.0, h, 30.0)
        item["w"], item["h"] = rw, rh
        item["x"] = clampf(item.get("x"), 0.0, w - rw, 0.0)
        item["y"] = clampf(item.get("y"), 0.0, h - rh, 0.0)
    elif kind in ("line", "arrow"):
        item["x1"] = clampf(item.get("x1"), 0.0, w, 0.0)
        item["x2"] = clampf(item.get("x2"), 0.0, w, w)
        item["y1"] = clampf(item.get("y1"), 0.0, h, 0.0)
        item["y2"] = clampf(item.get("y2"), 0.0, h, h / 2)
    elif kind in ("text", "annotation"):
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            return None
        item["content"] = _strip_markdown(content)
        if not item["content"]:
            return None
        item["fontSize"] = clampf(item.get("fontSize"), _MIN_ITEM_FONT, 24.0, 14.0)
        # The renderer centers text on x, so clamping x to [0, w] still lets
        # half the string hang outside the box. Fit the string to the box
        # first, then clamp the CENTER to the half-width-inset range.
        _fit_text_item(item, w - 4)
        half = _est_text_width(item["content"], item["fontSize"]) / 2
        item["x"] = clampf(item.get("x"), half, max(half, w - half), w / 2)
        item["y"] = clampf(item.get("y"), 10.0, h, h / 2)
    elif kind == "brace":
        height = clampf(item.get("height"), 16.0, h, min(80.0, h))
        item["height"] = height
        item["x"] = clampf(item.get("x"), 0.0, w, 0.0)
        item["y"] = clampf(item.get("y"), 0.0, h - height, 0.0)
        if item.get("side") not in ("left", "right"):
            item["side"] = "right"
    return item


def _fit_texts_to_containers(items: list[dict]) -> None:
    """Keep every text item inside the shape it labels (in place).

    The model routinely sizes a box to its idea of the label and gets it wrong,
    so the text spills out both sides. For each text, find the smallest rect
    that contains its center and make the text fit: step the font down first,
    grow the rect second (it is already clamped inside the local box, so it can
    only take slack that exists), truncate last."""
    rects = [it for it in items if it.get("type") == "rect"]
    if not rects:
        return
    for item in items:
        if item.get("type") not in ("text", "annotation"):
            continue
        x, y = num(item.get("x")), num(item.get("y"))
        inside = [
            r for r in rects
            if num(r["x"]) <= x <= num(r["x"]) + num(r["w"])
            and num(r["y"]) <= y <= num(r["y"]) + num(r["h"])
        ]
        if not inside:
            continue
        box = min(inside, key=lambda r: num(r["w"]) * num(r["h"]))
        avail = num(box["w"]) - 12
        if _est_text_width(item["content"], num(item["fontSize"])) <= avail:
            continue
        _fit_text_item(item, avail)
        # Re-center on the box: a text that just changed width would otherwise
        # keep an x chosen for the old width.
        item["x"] = round(num(box["x"]) + num(box["w"]) / 2, 1)


def _nudge_diagram_labels(items: list[dict], w: float, h: float) -> None:
    """Un-stack overlapping text labels in a freeform diagram (in place).

    The LLM hand-places freeform labels and routinely stamps two on the same
    spot. Estimate each text/annotation box (center-anchored, like the
    renderer), then push later labels down until they clear earlier ones.
    Best-effort: a label that would leave the local box stays clamped at the
    bottom edge even if it still touches something."""
    boxes: list[tuple[float, float, float, float]] = []  # x0, x1, y0, y1
    for item in items:
        if item.get("type") not in ("text", "annotation"):
            continue
        content = item.get("content") or ""
        fs = num(item.get("fontSize"), 14.0)
        half_w = max(len(content), 1) * fs * _LABEL_CHAR_W / 2
        x = num(item.get("x"), w / 2)
        y = num(item.get("y"), h / 2)
        x0, x1 = x - half_w, x + half_w

        for _ in range(8):  # bounded: each pass drops below one blocker
            hit = None
            y0, y1 = y - fs, y + fs * 0.3
            for other in boxes:
                if x0 < other[1] and other[0] < x1 and y0 < other[3] and other[2] < y1:
                    hit = other
                    break
            if hit is None or y >= h:
                break
            y = min(hit[3] + fs, h)

        if y != num(item.get("y"), h / 2):
            item["y"] = round(y, 1)
        boxes.append((x0, x1, y - fs, y + fs * 0.3))


# ── Typed-kind normalizers ─────────────────────────────────────────
# Each returns ("<final kind>", fields) with cleaned canonical payloads, or
# None when the content is unusable. Lenient: strings coerce to dicts, roles
# may arrive in `color`, synonyms are mapped, everything over-cap truncates.


def _clean_short_text(value, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = _strip_markdown(value)
    if not text:
        return None
    return _word_truncate(text, limit)


def _clean_role(value) -> str | None:
    if isinstance(value, str) and value.strip().lower() in VALID_ROLES:
        return value.strip().lower()
    return None


def _clean_entry_list(raw_list, text_limit: int) -> list[dict]:
    """flow stages / cycle nodes: dicts or bare strings → {text, note?, role?}."""
    if not isinstance(raw_list, list):
        return []
    out: list[dict] = []
    for entry in raw_list:
        if isinstance(entry, str):
            entry = {"text": entry}
        if not isinstance(entry, dict):
            continue
        text = _clean_short_text(entry.get("text") or entry.get("label") or entry.get("name"), text_limit)
        if not text:
            continue
        cleaned: dict = {"text": text}
        note = _clean_short_text(entry.get("note"), 26)
        if note:
            cleaned["note"] = note
        role = _clean_role(entry.get("role") or entry.get("color"))
        if role:
            cleaned["role"] = role
        out.append(cleaned)
    return out


def _clean_links(raw_list, count: int) -> list[str]:
    if not isinstance(raw_list, list):
        return []
    return [_clean_short_text(entry, 18) or "" for entry in raw_list[:count]]


def _norm_flow(raw: dict, _w: float, _h: float):
    stages = _clean_entry_list(raw.get("stages") or raw.get("nodes"), 28)[:6]
    if len(stages) < 2:
        return None
    return "flow", {"stages": stages, "links": _clean_links(raw.get("links"), len(stages) - 1)}


def _norm_cycle(raw: dict, _w: float, _h: float):
    nodes = _clean_entry_list(raw.get("nodes") or raw.get("stages"), 26)
    if len(nodes) < 2:
        return None
    if len(nodes) == 2:
        # A 2-stop "cycle" is really a flow.
        return "flow", {"stages": nodes, "links": _clean_links(raw.get("links"), 1)}
    nodes = nodes[:6]
    # Five or six pills share one circle, and long names there push the circle
    # past the board's band — which squeezes out the arrows between them. Same
    # limit the board applies (NODE_CHARS in compileCycle.ts); trimming here too
    # keeps what the lesson stores equal to what gets drawn.
    if len(nodes) >= 5:
        for node in nodes:
            node["text"] = _word_truncate(node["text"], 16)
    fields: dict = {"nodes": nodes, "links": _clean_links(raw.get("links"), len(nodes))}
    title = _clean_short_text(raw.get("title"), 24)
    if title:
        fields["title"] = title
    return "cycle", fields


def _norm_axes(raw: dict, _w: float, _h: float):
    raw_curves = raw.get("curves")
    if isinstance(raw_curves, dict):
        raw_curves = [raw_curves]
    if not isinstance(raw_curves, list):
        return None
    curves: list[dict] = []
    for entry in raw_curves:
        if isinstance(entry, str):
            entry = {"shape": entry}
        if not isinstance(entry, dict):
            continue
        curve: dict = {}
        label = _clean_short_text(entry.get("label"), 20)
        if label:
            curve["label"] = label
        role = _clean_role(entry.get("role") or entry.get("color"))
        if role:
            curve["role"] = role
        points = entry.get("points")
        if isinstance(points, list):
            pts = []
            for p in points[:12]:
                if isinstance(p, (list, tuple)) and len(p) >= 2:
                    pts.append([clampf(p[0], 0.0, 1.0, 0.0), clampf(p[1], 0.0, 1.0, 0.0)])
            if len(pts) >= 2:
                curve["points"] = pts
        if "points" not in curve:
            shape = entry.get("shape")
            if isinstance(shape, str):
                s = shape.strip().lower()
                s = s if s in CURVE_SHAPES else CURVE_SHAPE_SYNONYMS.get(s)
                if s:
                    curve["shape"] = s
        if "points" not in curve and "shape" not in curve:
            continue
        curves.append(curve)
        if len(curves) == 3:
            break
    if not curves:
        return None
    fields: dict = {"curves": curves}
    x = _clean_short_text(raw.get("x") or raw.get("x_label") or raw.get("xlabel"), 24)
    y = _clean_short_text(raw.get("y") or raw.get("y_label") or raw.get("ylabel"), 24)
    if x:
        fields["x"] = x
    if y:
        fields["y"] = y
    raw_marks = raw.get("marks")
    if isinstance(raw_marks, list):
        marks = []
        for m in raw_marks[:2]:
            if not isinstance(m, dict):
                continue
            mark: dict = {"x": clampf(m.get("x"), 0.0, 1.0, 0.5)}
            label = _clean_short_text(m.get("label"), 14)
            if label:
                mark["label"] = label
            marks.append(mark)
        if marks:
            fields["marks"] = marks
    return "axes", fields


def _norm_figure(raw: dict, width: float, height: float):
    """A figure is either stock art (`glyph`) or model-drawn primitives (`items`).

    The glyph branch carries no geometry at all, so none of the clamping below
    applies to it — there is nothing a model wrote that could escape the box.
    """
    glyph = canonical_glyph(raw.get("glyph"))
    if raw.get("glyph") and glyph is None:
        # Log the miss AND record it: it is the demand signal for which glyph to
        # author next, and (with GLYPH_SYNTH_ENABLED) what gets drawn in the
        # background so the next lesson on this topic has real art.
        logger.warning("[V2] Unknown glyph %r — no stock art for it", raw.get("glyph"))
        note_glyph_miss(raw.get("glyph"))

    items: list[dict] = []
    if glyph is None:
        raw_items = raw.get("items")
        if not isinstance(raw_items, list):
            return None
        for raw_item in raw_items:
            item = clamp_item_into_box(raw_item, width, height)
            if item is None:
                continue
            # A moving part. Text never moves, and a tag the board cannot read
            # is removed so it cannot shadow a real part name.
            part = clean_part_name(item.get("part")) if item.get("type") not in ("text", "annotation", "brace") else None
            if part:
                item["part"] = part
            else:
                item.pop("part", None)
            items.append(item)
        if not items:
            return None
        # The figure path used to skip both of these — that is why figure labels
        # stacked on arrows and text spilled out of its own box while freeform
        # diagrams came out clean.
        _fit_texts_to_containers(items)
        _nudge_diagram_labels(items, width, height)

    labels: list[dict] = []
    raw_labels = raw.get("labels")
    if isinstance(raw_labels, list):
        for entry in raw_labels[:10]:
            if not isinstance(entry, dict):
                continue
            text = _clean_short_text(entry.get("text") or entry.get("content"), 22)
            if not text:
                continue
            label: dict = {"text": text}
            if glyph:
                # The board resolves this against the glyph's anchor table and
                # drops what it cannot place — a leader line pointing at the
                # wrong organ teaches the wrong thing.
                part = canonical_part(entry.get("part") or entry.get("name"))
                if not part:
                    continue
                label["part"] = part
            else:
                label["x"] = clampf(entry.get("x"), 0.0, width, width / 2)
                label["y"] = clampf(entry.get("y"), 0.0, height, height / 2)
            if entry.get("side") in ("left", "right"):
                label["side"] = entry["side"]
            role = _clean_role(entry.get("role") or entry.get("color"))
            if role:
                label["role"] = role
            labels.append(label)

    if glyph:
        fields: dict = {"items": [], "labels": labels, "glyph": glyph}
        # A synthesised glyph is not in the frontend bundle, so its geometry has
        # to travel with the lesson. Shipped glyphs send nothing — the board
        # already has them, and inlining would bloat every cached lesson.
        spec = runtime_spec(glyph)
        if spec is not None:
            fields["glyph_spec"] = spec
        return "figure", fields
    fields = {"items": items, "labels": labels}
    # glyph_wanted: an MCP author's own drawing (mcp_authoring._stand_in_figures),
    # named without asking the stock library for it.
    wanted = clean_part_name(raw.get("glyph") or raw.get("glyph_wanted"))
    if wanted:
        fields["glyph_wanted"] = wanted
    motion = clean_live_motion(raw.get("motion"), {it["part"] for it in items if it.get("part")})
    if motion is not None:
        fields["motion"] = motion
    else:
        for it in items:
            it.pop("part", None)
    return "figure", fields


# How wide a compare row may be, by column count. The board gives the table a
# 640-unit band split n ways, so a two-column table has nearly twice the room per
# row that a three-column one does. One flat cap could only be the narrow number,
# and the common case — two columns — would then be ellipsised for nothing.
#
# The frontend re-fits every row to actual PIXELS (fitText in compileCompare), so
# these are the char budget the model is asked to write to, not the last defence:
# overshooting costs an ellipsis, never an overflow.
# 640 units, split n ways with a 24-unit gutter and 22 units of dash+padding per
# column, drawn at 12.5px: ~44 chars fit in a 2-column table and ~27 in a
# 3-column one. Both numbers sit under that with room for a font wider than the
# estimate, so what the model is told to write is what the board actually draws.
_COMPARE_ROW_CHARS = {2: 40, 3: 24}
# Headers are drawn centred in the same column at 14px, so they get the same
# split treatment. "Pulmonary Circuit" is 17 characters and used to come back as
# "Pulmonary…" in a table with room for twice that.
_COMPARE_HEADER_CHARS = {2: 26, 3: 18}


def _table_to_columns(raw_cols: list, raw_rows) -> list:
    """Accept a table-shaped compare: headers as plain strings plus row-major rows.

    Some models (gpt-oss on Groq) answer compare as a spreadsheet —
    columns=["Ionic", "Covalent"], rows=[["e- transferred", "e- shared"], ...] —
    rather than one {header, rows} object per column. Transposed here into the
    column shape, so the table draws instead of degrading to salvage bullets.
    Anything already in column shape passes through untouched.
    """
    if not raw_cols or not all(isinstance(c, str) for c in raw_cols):
        return raw_cols
    if not isinstance(raw_rows, list):
        return raw_cols
    columns = [{"header": h, "rows": []} for h in raw_cols]
    for row in raw_rows:
        if isinstance(row, dict):
            cells = [row.get(h) for h in raw_cols]
        elif isinstance(row, list):
            cells = row
        else:
            continue
        # A leading row-label cell ("Bond type") makes the row one wider than the
        # header list; drop it so each value lands under its own header.
        if len(cells) == len(raw_cols) + 1:
            cells = cells[1:]
        for column, cell in zip(columns, cells):
            if isinstance(cell, (str, int, float)) and str(cell).strip():
                column["rows"].append(str(cell))
    return columns


def _norm_compare(raw: dict, _w: float, _h: float):
    raw_cols = raw.get("columns") or raw.get("cols")
    if not isinstance(raw_cols, list):
        return None
    raw_cols = _table_to_columns(raw_cols, raw.get("rows"))
    columns: list[dict] = []
    for entry in raw_cols:
        if not isinstance(entry, dict):
            continue
        header = _clean_short_text(
            entry.get("header") or entry.get("title") or entry.get("name"),
            max(_COMPARE_HEADER_CHARS.values()),
        )
        if not header:
            continue
        raw_rows = entry.get("rows")
        if not isinstance(raw_rows, list):
            raw_rows = entry.get("items") if isinstance(entry.get("items"), list) else []
        rows: list[str] = []
        for row in raw_rows:
            # Trimmed to the WIDEST allowance here; the real per-table cap needs
            # the column count, which is only known once the loop has finished.
            text = _clean_short_text(row, max(_COMPARE_ROW_CHARS.values()))
            if text:
                rows.append(text)
            if len(rows) == 4:
                break
        if not rows:
            continue
        column: dict = {"header": header, "rows": rows}
        role = _clean_role(entry.get("role") or entry.get("color"))
        if role:
            column["role"] = role
        columns.append(column)
        if len(columns) == 3:
            break
    if len(columns) < 2:
        return None
    row_limit = _COMPARE_ROW_CHARS[len(columns)]
    header_limit = _COMPARE_HEADER_CHARS[len(columns)]
    for column in columns:
        column["header"] = _word_truncate(column["header"], header_limit)
        column["rows"] = [_word_truncate(row, row_limit) for row in column["rows"]]
    return "compare", {"columns": columns}


def _clean_str_list(raw_list, limit: int, cap: int) -> list[str]:
    if not isinstance(raw_list, list):
        return []
    out: list[str] = []
    for entry in raw_list:
        text = _clean_short_text(entry, limit)
        if text:
            out.append(text)
        if len(out) == cap:
            break
    return out


def _norm_stack(raw: dict, _w: float, _h: float):
    layers = _clean_entry_list(raw.get("layers") or raw.get("stages") or raw.get("nodes"), 26)[:6]
    if len(layers) < 2:
        return None
    for layer in layers:  # `note` is capped shorter here than the flow default
        if "note" in layer:
            layer["note"] = _clean_short_text(layer["note"], 20)
            if not layer["note"]:
                layer.pop("note")
    fields: dict = {"layers": layers}
    shape = raw.get("shape")
    if isinstance(shape, str) and shape.strip().lower() in STACK_SHAPES:
        fields["shape"] = shape.strip().lower()
    return "stack", fields


def _norm_timeline(raw: dict, _w: float, _h: float):
    raw_events = raw.get("events") or raw.get("stages") or raw.get("nodes")
    if not isinstance(raw_events, list):
        return None
    events: list[dict] = []
    for entry in raw_events:
        if isinstance(entry, str):
            entry = {"text": entry}
        if not isinstance(entry, dict):
            continue
        text = _clean_short_text(entry.get("text") or entry.get("label") or entry.get("event"), 30)
        if not text:
            continue
        event: dict = {"text": text}
        at = _clean_short_text(entry.get("at") or entry.get("date") or entry.get("year") or entry.get("when"), 10)
        if at:
            event["at"] = at
        role = _clean_role(entry.get("role") or entry.get("color"))
        if role:
            event["role"] = role
        events.append(event)
        if len(events) == 6:
            break
    if len(events) < 2:
        return None
    return "timeline", {"events": events}


def _norm_tree(raw: dict, _w: float, _h: float):
    root_raw = raw.get("root")
    if isinstance(root_raw, str):
        root_raw = {"text": root_raw}
    if not isinstance(root_raw, dict):
        return None
    root_text = _clean_short_text(root_raw.get("text") or root_raw.get("label") or root_raw.get("name"), 22)
    if not root_text:
        return None
    root: dict = {"text": root_text}
    root_role = _clean_role(root_raw.get("role") or root_raw.get("color"))
    if root_role:
        root["role"] = root_role

    raw_branches = raw.get("branches") or raw.get("children") or raw.get("nodes")
    if not isinstance(raw_branches, list):
        return None
    branches: list[dict] = []
    for entry in raw_branches:
        if isinstance(entry, str):
            entry = {"text": entry}
        if not isinstance(entry, dict):
            continue
        text = _clean_short_text(entry.get("text") or entry.get("label") or entry.get("name"), 20)
        if not text:
            continue
        branch: dict = {"text": text}
        children = _clean_str_list(entry.get("children") or entry.get("leaves"), 18, 3)
        if children:
            branch["children"] = children
        role = _clean_role(entry.get("role") or entry.get("color"))
        if role:
            branch["role"] = role
        branches.append(branch)
        if len(branches) == 4:
            break
    if not branches:
        return None
    return "tree", {"root": root, "branches": branches}


def _norm_matrix(raw: dict, _w: float, _h: float):
    raw_quads = raw.get("quadrants") or raw.get("cells") or raw.get("columns")
    if not isinstance(raw_quads, list):
        return None
    quads: list[dict] = []
    for entry in raw_quads:
        if isinstance(entry, str):
            entry = {"text": entry}
        if not isinstance(entry, dict):
            continue
        text = _clean_short_text(entry.get("text") or entry.get("header") or entry.get("label"), 20)
        if not text:
            continue
        quad: dict = {"text": text}
        note = _clean_short_text(entry.get("note") or entry.get("detail"), 26)
        if note:
            quad["note"] = note
        role = _clean_role(entry.get("role") or entry.get("color"))
        if role:
            quad["role"] = role
        quads.append(quad)
        if len(quads) == 4:
            break
    # A 2×2 grid with a hole in it is not a matrix — send it down the ladder.
    if len(quads) != 4:
        return None
    fields: dict = {"quadrants": quads}
    x = _clean_short_text(raw.get("x") or raw.get("x_label") or raw.get("xlabel"), 18)
    y = _clean_short_text(raw.get("y") or raw.get("y_label") or raw.get("ylabel"), 18)
    if x:
        fields["x"] = x
    if y:
        fields["y"] = y
    return "matrix", fields


def _norm_venn(raw: dict, _w: float, _h: float):
    raw_sets = raw.get("sets") or raw.get("columns") or raw.get("nodes")
    if not isinstance(raw_sets, list):
        return None
    sets: list[dict] = []
    # Three circles leave much less room per lobe than two.
    item_cap = 2 if len(raw_sets) >= 3 else 3
    for entry in raw_sets:
        if isinstance(entry, str):
            entry = {"text": entry}
        if not isinstance(entry, dict):
            continue
        text = _clean_short_text(entry.get("text") or entry.get("header") or entry.get("label"), 18)
        if not text:
            continue
        vset: dict = {"text": text}
        items = _clean_str_list(entry.get("items") or entry.get("rows") or entry.get("only"), 20, item_cap)
        if items:
            vset["items"] = items
        role = _clean_role(entry.get("role") or entry.get("color"))
        if role:
            vset["role"] = role
        sets.append(vset)
        if len(sets) == 3:
            break
    if len(sets) < 2:
        return None
    fields: dict = {"sets": sets}
    overlap = _clean_str_list(
        raw.get("overlap") or raw.get("shared") or raw.get("both"), 20, 3 if len(sets) == 2 else 2,
    )
    if overlap:
        fields["overlap"] = overlap
    return "venn", fields


def _norm_bars(raw: dict, _w: float, _h: float):
    raw_bars = raw.get("bars") or raw.get("values") or raw.get("items")
    if not isinstance(raw_bars, list):
        return None
    bars: list[dict] = []
    for entry in raw_bars:
        if not isinstance(entry, dict):
            continue
        text = _clean_short_text(entry.get("text") or entry.get("label") or entry.get("name"), 18)
        if not text:
            continue
        value = entry.get("value")
        if value is None:
            value = entry.get("amount", entry.get("percent"))
        # A bar with no number is not a bar; dropping it beats inventing a height.
        if not isinstance(value, (int, float, str)):
            continue
        value = num(value, -1.0)
        if value < 0:
            continue
        bar: dict = {"text": text, "value": value}
        role = _clean_role(entry.get("role") or entry.get("color"))
        if role:
            bar["role"] = role
        bars.append(bar)
        if len(bars) == 6:
            break
    if len(bars) < 2 or sum(b["value"] for b in bars) <= 0:
        return None
    fields: dict = {"bars": bars}
    shape = raw.get("shape")
    if isinstance(shape, str) and shape.strip().lower() in BARS_SHAPES:
        fields["shape"] = shape.strip().lower()
    unit = _clean_short_text(raw.get("unit"), 6)
    if unit:
        fields["unit"] = unit
    return "bars", fields


def _norm_equation(raw: dict, _w: float, _h: float):
    expr = _clean_short_text(raw.get("expr") or raw.get("formula") or raw.get("equation"), 40)
    if not expr:
        return None
    terms: list[dict] = []
    raw_terms = raw.get("terms") or raw.get("labels")
    if isinstance(raw_terms, list):
        for entry in raw_terms:
            if not isinstance(entry, dict):
                continue
            sym = _clean_short_text(entry.get("sym") or entry.get("symbol"), 6)
            text = _clean_short_text(entry.get("text") or entry.get("meaning") or entry.get("label"), 24)
            # The compiler locates `sym` inside `expr` to anchor its leader line;
            # a symbol that is not there would point at the wrong glyph.
            if not sym or not text or sym not in expr:
                continue
            term: dict = {"sym": sym, "text": text}
            role = _clean_role(entry.get("role") or entry.get("color"))
            if role:
                term["role"] = role
            terms.append(term)
            if len(terms) == 5:
                break
    return "equation", {"expr": expr, "terms": terms}


# Symbols whose colour is a fact, not a style choice: a green donkey teaches
# the wrong thing about US politics. These win over whatever role was written.
_ICON_ROLES = {"donkey": "water", "elephant": "heat"}


def _norm_groups(raw: dict, _w: float, _h: float):
    """2-3 groups of people, each with a symbol icon and up to 3 short points."""
    raw_groups = raw.get("groups") or raw.get("sides") or raw.get("parties")
    if not isinstance(raw_groups, list):
        return None
    groups: list[dict] = []
    for entry in raw_groups:
        if isinstance(entry, str):
            entry = {"text": entry}
        if not isinstance(entry, dict):
            continue
        text = _clean_short_text(entry.get("text") or entry.get("name") or entry.get("label"), 18)
        if not text:
            continue
        group: dict = {"text": text}
        icon = resolve_icon(entry.get("icon") or entry.get("symbol"))
        if icon is None:
            # The group's own name often IS the symbol ("Democrats" -> donkey).
            icon = resolve_icon(text, strict=True)
        if icon:
            group["icon"] = icon
        elif entry.get("icon"):
            logger.info("[V2] Unknown icon %r for group %r", entry.get("icon"), text)
        points = _clean_str_list(entry.get("points") or entry.get("items") or entry.get("rows"), 26, 3)
        if points:
            group["points"] = points
        role = _ICON_ROLES.get(icon or "") or _clean_role(entry.get("role") or entry.get("color"))
        if role:
            group["role"] = role
        groups.append(group)
        if len(groups) == 3:
            break
    if len(groups) < 2:
        return None
    fields: dict = {"groups": groups}
    paths = icon_paths_for(g.get("icon") for g in groups)
    if paths:
        fields["icon_paths"] = paths
    return "groups", fields


def _norm_picture(raw: dict, _w: float, _h: float):
    """2-5 big icon tiles with labels: the topic's things drawn as pictures.

    Icons resolve against the whole Material set, so a model writing "volcano"
    or "vaccine" gets real art; a tile whose icon cannot be found shows its
    label's initial. At least two tiles must carry a real icon, or this is just
    a list of words in circles and the block is rejected."""
    raw_tiles = raw.get("tiles") or raw.get("pictures") or raw.get("icons")
    if not isinstance(raw_tiles, list):
        return None
    tiles: list[dict] = []
    for entry in raw_tiles:
        if isinstance(entry, str):
            entry = {"text": entry}
        if not isinstance(entry, dict):
            continue
        text = _clean_short_text(entry.get("text") or entry.get("label") or entry.get("name"), 24)
        if not text:
            continue
        tile: dict = {"text": text}
        icon = resolve_icon(entry.get("icon") or entry.get("symbol")) or resolve_icon(text, strict=True)
        if icon:
            tile["icon"] = icon
        elif entry.get("icon"):
            logger.info("[V2] Unknown icon %r for tile %r", entry.get("icon"), text)
        note = _clean_short_text(entry.get("note") or entry.get("at"), 24)
        if note:
            tile["note"] = note
        role = _ICON_ROLES.get(icon or "") or _clean_role(entry.get("role") or entry.get("color"))
        if role:
            tile["role"] = role
        tiles.append(tile)
        if len(tiles) == 5:
            break
    if len(tiles) < 2 or sum(1 for t in tiles if t.get("icon")) < 2:
        return None
    fields: dict = {"tiles": tiles, "linked": bool(raw.get("linked") or raw.get("arrows"))}
    paths = icon_paths_for(t.get("icon") for t in tiles)
    if paths:
        fields["icon_paths"] = paths
    return "picture", fields


_NORMALIZERS = {
    "flow": _norm_flow,
    "cycle": _norm_cycle,
    "axes": _norm_axes,
    "figure": _norm_figure,
    "compare": _norm_compare,
    "stack": _norm_stack,
    "timeline": _norm_timeline,
    "tree": _norm_tree,
    "matrix": _norm_matrix,
    "venn": _norm_venn,
    "bars": _norm_bars,
    "equation": _norm_equation,
    "groups": _norm_groups,
    "picture": _norm_picture,
}


def _normalize_kind(value) -> str | None:
    if not isinstance(value, str):
        return None
    k = value.strip().lower()
    if k in DIAGRAM_KINDS:
        return k
    return KIND_ALIASES.get(k)


def _infer_kind(raw: dict) -> str | None:
    """Infer the kind when the model forgot `kind` but the payload is unambiguous.

    Ordered most- to least-specific: a field that belongs to exactly one kind
    settles it, and the shared field names (`nodes`, `stages`, `columns`) are
    only consulted once the unambiguous ones have been ruled out."""
    if isinstance(raw.get("expr"), str) and raw["expr"].strip():
        return "equation"
    for field, kind in (
        ("groups", "groups"), ("tiles", "picture"), ("quadrants", "matrix"), ("layers", "stack"), ("events", "timeline"),
        ("branches", "tree"), ("sets", "venn"), ("bars", "bars"), ("curves", "axes"),
        ("columns", "compare"), ("nodes", "cycle"), ("stages", "flow"),
    ):
        if isinstance(raw.get(field), list) and raw[field]:
            return kind
    if (
        isinstance(raw.get("labels"), list) and raw["labels"]
        and isinstance(raw.get("items"), list) and raw["items"]
    ):
        return "figure"
    return None


def _extract_diagram_texts(raw: dict) -> list[TextBlock]:
    """Salvage up to 3 short strings from a broken diagram payload as bullets."""
    found: list[str] = []

    def _add(value) -> None:
        if len(found) >= 3:
            return
        text = _clean_short_text(value, TEXT_LIMITS["bullet"])
        if text and text not in found:
            found.append(text)

    for key, field in (("stages", "text"), ("nodes", "text"), ("columns", "header"),
                       ("curves", "label"), ("labels", "text"), ("layers", "text"),
                       ("events", "text"), ("branches", "text"), ("quadrants", "text"),
                       ("sets", "text"), ("bars", "text"), ("terms", "text"),
                       ("tiles", "text"), ("groups", "text")):
        entries = raw.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, str):
                _add(entry)
            elif isinstance(entry, dict):
                _add(entry.get(field))
    return [TextBlock(block="bullet", text=t) for t in found]


def _parse_diagram(raw: dict) -> DiagramBlock | None:
    placement = raw.get("placement")
    if placement not in ("right", "full", "center"):
        placement = "full"

    width = clampf(raw.get("width"), DIAGRAM_MIN_W, DIAGRAM_MAX_W, 300.0)
    height = clampf(raw.get("height"), DIAGRAM_MIN_H, DIAGRAM_MAX_H, 220.0)
    if placement == "right" and width > DIAGRAM_RIGHT_MAX_W:
        # Too wide to share the board with text — promote to a full-width band.
        placement = "full"

    caption = raw.get("caption")
    if isinstance(caption, str) and caption.strip():
        caption = " ".join(caption.split())[:70]
    else:
        caption = None

    common = {
        "block": "diagram", "placement": placement,
        "width": width, "height": height, "caption": caption,
    }

    # ① Typed kind — explicit, aliased, or inferred from the payload shape.
    kind = _normalize_kind(raw.get("kind")) or _infer_kind(raw)
    if kind:
        norm = _NORMALIZERS[kind](raw, width, height)
        if norm is not None:
            final_kind, fields = norm
            items = fields.pop("items", [])
            return DiagramBlock(kind=final_kind, items=items, **common, **fields)
        # Log the SHAPE of what arrived, not just the failure. "figure failed"
        # is unactionable; "figure arrived with labels and no items and no
        # glyph" names the prompt problem behind it.
        logger.warning(
            "[V2] Typed diagram kind=%r failed normalization (keys=%s, glyph=%r) — trying freeform items",
            kind, sorted(k for k in raw if k not in ("block", "placement")), raw.get("glyph"),
        )

    # ② Freeform items — the legacy path, unchanged behavior.
    raw_items = raw.get("items")
    if not isinstance(raw_items, list):
        return None
    items = []
    for raw_item in raw_items:
        item = clamp_item_into_box(raw_item, width, height)
        if item is not None:
            items.append(item)
    if not items:
        return None
    _fit_texts_to_containers(items)
    _nudge_diagram_labels(items, width, height)
    return DiagramBlock(items=items, **common)


def parse_blocks(raw) -> list[LessonBlock]:
    """Parse one raw block dict into 0..n blocks, coercing near-misses.

    Usually one block out; a typed diagram whose payload cannot be repaired
    degrades to up to 3 salvage bullets instead of vanishing."""
    if not isinstance(raw, dict):
        return []
    kind = raw.get("block") or raw.get("type")
    if kind not in (*TEXT_BLOCK_KINDS, "diagram"):
        # Near-miss coercion: shape tells us what the model meant.
        if isinstance(raw.get("items"), list) or _normalize_kind(raw.get("kind")) or _infer_kind(raw):
            kind = "diagram"
        elif isinstance(raw.get("text"), str) or isinstance(raw.get("content"), str):
            kind = "para"
        else:
            logger.warning("[V2] Dropping unrecognized block kind=%r", kind)
            return []
    if kind == "diagram":
        block = _parse_diagram(raw)
        if block is not None:
            return [block]
        bullets = _extract_diagram_texts(raw)
        if bullets:
            logger.warning("[V2] Diagram degraded to %d salvage bullet(s)", len(bullets))
            return list(bullets)
        logger.warning("[V2] Dropping diagram block with no drawable items")
        return []
    text_block = _parse_text_block(kind, raw)
    return [text_block] if text_block is not None else []


def parse_block(raw) -> LessonBlock | None:
    """Parse one raw block dict, coercing near-misses and dropping garbage."""
    blocks = parse_blocks(raw)
    return blocks[0] if blocks else None
