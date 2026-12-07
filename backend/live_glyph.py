"""Draw a moving figure for THIS lesson, while the learner is still waiting for it.

Why this exists
---------------
Three things can put a figure on the board, and until now only two of them
moved:

- a stock glyph: reviewed art, reviewed motion, instant. Covers what the
  library covers and nothing else.
- the synthesis pipeline (``glyph_synth``): a brief, several drawing attempts,
  a vision critic and a headless browser. Minutes, off the request path, and it
  needs node and Chromium, so it cannot run on a plain API host at all. The
  lesson that asked gets nothing; later lessons get the art.
- the lesson model's own ``items``: instant, but it is writing a whole lesson
  in the same breath, and what it draws for a bicycle pump is a rectangle and
  a line.

This module is the missing fourth: ONE focused model call per unknown object,
made as soon as the lesson names it, that returns a full glyph spec (the same
declarative vocabulary as ``glyph_synth``) with motion already folded in. No
browser and no critic, so it runs anywhere and takes seconds; it overlaps the
quiz stage, so it usually adds nothing to the wait.

What keeps an unreviewed drawing safe to show:

- it is DATA in a closed vocabulary, never code, and is shape-checked here;
- the board validates it again with its own code (``glyphs/runtime.ts``),
  repairs and fits the motion, and deletes geometry that leaves the box;
- the lesson model's own items stay on the block, so a spec the board rejects
  costs nothing: the figure falls back to exactly what it would have been;
- it never replaces stock art: only names the library does not have get here.

It is deliberately not written to the glyph library. That library is the
reviewed tier; a live figure lives and dies with the lesson that asked for it
(and its cache entry), and the synthesis queue still records the miss so a
critic-approved glyph can take over the topic later.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import time

from backend import live_trace, trace_library, trace_skills, trace_tools
from backend.config import (
    GEMINI_API_KEYS,
    LIVE_GLYPH_AUTO,
    LIVE_GLYPH_ENABLED,
    LIVE_GLYPH_MAX_PER_LESSON,
    LIVE_GLYPH_REVIEW,
    LIVE_GLYPH_TIMEOUT,
    LIVE_GLYPH_TOOLS,
)
from backend.models.lesson import SCENE_MAX_DIAGRAMS, DiagramBlock
from backend.models.rigs import clean_live_motion, clean_part_name

logger = logging.getLogger(__name__)

_OPS = frozenset({
    "blob", "curve", "poly", "tube", "lobe", "circle", "dot", "ellipse",
    "rect", "line", "arrow", "arc", "wedge", "zigzag",
})
_ROLES = frozenset({
    "ink", "muted", "highlight", "energy", "heat", "water", "plant",
    "biology", "process", "abstract", "structure",
})
_MIN_SHAPES = 6
_MAX_SHAPES = 40
_MAX_POINTS = 64     # per blob / curve / poly / tube
_MAX_TEETH = 60      # per zigzag
_MAX_STROKE = 24.0   # w, in canvas units
_MAX_TUBE = 120.0
# A drawing usually takes 6-25 s, and now and then the same prompt stalls.
_HEDGE_AFTER = 15.0   # seconds of silence before a second key is asked too
_MAX_HEDGES = 4       # calls one drawing may spend when every one of them stalls
_MAX_OUTPUT_TOKENS = 12000
# Placing twenty shapes so that tubes meet organs is planning work: LOW thinking
# draws a sketch, MEDIUM draws the figure. Override with LIVE_GLYPH_THINKING.
_THINKING_LEVEL = os.getenv("LIVE_GLYPH_THINKING", "MEDIUM").upper()
_THINKING_BUDGET = 4096
# The review (see _review): seconds that must be left to start one, and how
# many rounds a drawing may get when there is time.
_REVIEW_NEEDS = 25.0
_REVIEW_ROUNDS = 2
# The choosing call (see _choose): seconds it may take, and seconds that must
# be left before it is worth making one.
# Long enough to sit out one Groq tokens-per-minute window: the lesson call
# just spent most of it, and the choosing call is the one worth waiting for (a
# tool run needs no drawing call after it; a failed choice falls back to
# drawing a figure, which is wrong for any idea that has no shape).
_CHOOSE_TIMEOUT = 40.0
_CHOOSE_NEEDS = 12.0
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.M)


# ── Prompt ────────────────────────────────────────────────────────────────

# How each family of topic turns into something that moves. This is what lets
# one prompt cover a topic nobody planned for: the model is not asked "which of
# our pictures fits" but "what kind of thing is this, and what on it changes".
DEPICTIONS = """\
- a machine, tool or device: a cutaway side view. Shafts and wheels rotate, pistons and
  plungers slide, levers and arms swing, a rod that joins two moving parts is a link.
- a living thing, organ or cell: its real outline and inner parts. Muscle pulses, and
  blood, air, food or signals flow or travel along their tubes and nerves.
- a cycle or a process (water cycle, photosynthesis, a circuit, digestion, a supply chain):
  the whole scene, with the thing that is passed along travelling the route in order.
- motion in physics (projectile, orbit, pendulum, wave, collision, lens rays): the body
  travels its TRUE path, drawn faintly behind it; a pendulum swings; a wave crest travels.
- maths, data or an abstract idea (a graph, a function, vectors, supply and demand): axes
  or boxes drawn as shapes, with a dot travelling the curve, bars or boxes pulsing, or the
  stages highlighted in turn with "states".
- chemistry and particles: atoms as circles that travel, vibrate (pulse) or swing about a
  bond; energy or charge flashes.
- history, language, society or anything with no physical form: a simple pictorial scene or
  a timeline of drawn markers, with one marker travelling along it or stages highlighted in
  turn."""


def _lesson_outline(steps: list[dict]) -> str:
    lines = []
    for i, step in enumerate(steps[:14]):
        said = " ".join(str(step.get("narration") or "").split())[:170]
        lines.append(f"  step {i}: {said}")
    return "\n".join(lines)


def _choose_outline(steps: list[dict]) -> str:
    """The whole lesson in a few hundred tokens, for the choosing call: every
    step by number, grouped under its scene's title."""
    lines: list[str] = []
    scene: object = object()
    for i, step in enumerate(steps[:36]):
        if step.get("scene") != scene:
            scene = step.get("scene")
            title = " ".join(str(step.get("scene_title") or "").split())
            if title:
                lines.append(f"  [{title}]")
        said = " ".join(str(step.get("narration") or "").split())
        # What the board shows there names the example ("Add 1/3 + 1/4") when
        # the voice only says "step by step".
        shown = [" ".join(str(b.get("caption") or "").split()) for b in step.get("blocks") or []
                 if isinstance(b, dict) and b.get("block") == "diagram" and b.get("caption")]
        board = f" (board shows: {'; '.join(shown)[:70]})" if shown else ""
        lines.append(f"  step {i}: {said[:120]}{board}")
    return "\n".join(lines)


def _for_lesson(tool: str, args: dict | None, steps: list[dict] | None = None) -> dict | None:
    """A tool's arguments trimmed for a run that sits INSIDE a lesson.

    Asked on its own, an idea is explained from nothing: what it is, who works
    with whom, the loop, a comparison, what to remember. Inside a lesson the
    teacher has already defined it and will sum it up, so the run keeps what
    only the board can show (the flows, the loop, the comparison) and says the
    definition in one line."""
    if tool != "concept" or not isinstance(args, dict):
        return args
    if not any(args.get(k) for k in ("flows", "arrows", "cycle", "stages", "steps", "compare", "comparison")):
        return args
    from backend import trace_concept

    out = {k: v for k, v in args.items() if k not in ("points", "key_points", "summary")}
    lines = trace_concept.sentences(out.get("definition") or out.get("what"))
    keep = 1
    while keep < len(lines) and lines[keep - 1].endswith("—"):    # never stop on a half sentence
        keep += 1
    out.pop("what", None)
    out["definition"] = " ".join(lines[:keep])
    # Stages the lesson already draws as its own flow or cycle (which lights
    # stage by stage as the teacher tells it) are not told a second time,
    # as long as the run still has something of its own to show.
    stages = out.get("cycle") or out.get("stages") or out.get("steps")
    other = any(out.get(k) for k in ("flows", "arrows", "compare", "comparison"))
    if other and isinstance(stages, list) and steps:
        drawn: list[set[str]] = []
        for step in steps:
            for block in step.get("blocks") or []:
                if _is_diagram(block):
                    drawn += [m for m in _members(block) if m]
        names = [_stems(str(st.get("name") or st.get("stage") or "") if isinstance(st, dict) else str(st).split(":")[0])
                 for st in stages]
        told = sum(1 for name in names if name and any(len(name & m) * 2 >= len(name) for m in drawn))
        if names and told * 2 >= len(names):
            for key in ("cycle", "stages", "steps", "cycle_intro"):
                out.pop(key, None)
    return out


def _prompt(subject: str | None, topic: str, labels: list[str], feedback: str = "",
            steps: list[dict] | None = None, review: dict | None = None) -> str:
    # Imported here: glyph_synth pulls in the genai SDK and reads the frontend
    # paths at import, which the request path should not pay for until a lesson
    # actually needs a drawing.
    from backend.glyph_animate import RULES as MOTION_RULES
    from backend.glyph_animate import VOCABULARY
    from backend.glyph_synth import OPS, ROLES, RULES, WORKED_EXAMPLE

    correction = f"""
YOUR PREVIOUS ATTEMPT WAS REJECTED by the board's checks. Fix exactly these and
keep everything that already worked:
{feedback}
""" if feedback else ""
    if review is not None:
        correction = f"""
THE ATTACHED PICTURE is your previous attempt exactly as it renders. Each black dot is an
anchor with its printed name beside it; each thin red line with an arrowhead is a travel
path. The names and red lines are the reviewer's marks, not part of the drawing: where a
name box sits, or two boxes sitting close together, is never a fault. You could not see the
drawing while writing numbers. Now you can: mark it as a strict examiner
holding the textbook figure for "{topic}" beside it.

Look for, and list in "plan" under an extra key "faults" (short strings, the worst first):
- a part the textbook shows that is missing, or one in the wrong place, at the wrong size or
  the wrong way round;
- parts that should join but do not touch, or that touch or overlap when they should not;
- a tube, vessel, wire or duct entering the wrong part or ending in empty space;
- shapes piled on each other so that no part can be told from its neighbour (give
  neighbouring parts DIFFERENT roles so they differ in colour);
- a name printed on the wrong part or on empty space;
- a red travel path that leaves its tube, crosses empty space, skips a part or ends in the
  wrong place;
- anything a student would recognise as NOT this figure.
Then output the corrected, COMPLETE spec in the same format. Keep everything that is right,
move or redraw what is wrong. If the layout itself is wrong, redraw from scratch. If the
picture is already the correct textbook figure, return it unchanged with "faults": [].

Your previous spec, for the numbers:
{json.dumps(review, separators=(",", ":"))}
{("The board's checks also reported:" + chr(10) + feedback) if feedback else ""}
"""
    wanted = json.dumps(labels) if labels else "(none given: choose the 5-8 parts a teacher would name)"
    if subject is None:
        # Auto mode: nothing in the lesson moves yet, so the choice of WHAT to
        # show is made here, by the model that has the room to draw it.
        heard = f"THE LESSON, as the teacher says it:\n{_lesson_outline(steps)}\n\n" if steps else ""
        brief = f"""{heard}SUBJECT: you choose. Pick the ONE thing in this lesson a learner understands best by
WATCHING it happen: the object, mechanism, process, path or change at the heart of the topic.
Draw that, not a decoration and not the topic's title."""
        extra_keys = """  "subject"  2-5 plain words naming what you drew
  "caption"  at most 8 words, in the same language the teacher speaks
  "step"     the number of the lesson step above where the teacher describes this happening
  "names"    object mapping each anchor name to the short label (1-3 words, no brackets) to
             print for it, in the same language and words the teacher uses
"""
        closing = "Now choose the subject and draw it."
    else:
        brief = f"SUBJECT: {subject}\nTHE TEACHER WILL NAME THESE PARTS: {wanted}"
        extra_keys = ""
        closing = f"Now draw {subject}."
    return f"""Draw a labelled teaching diagram that MOVES like the real thing, as one JSON glyph spec.
It is shown on a classroom whiteboard while a teacher explains: "{topic}".

{brief}
{correction}
A learner is examined on this figure, so it must be the figure their TEXTBOOK prints for
this topic, correct and complete. A missing organ or component, a tube joined to the wrong
neighbour, or a path that skips a part makes it a wrong diagram, however neat it looks.

WHAT THE QUESTION ASKS FOR decides the figure:
- "what is X", "structure of X", "parts of X", "X system": the complete standard figure of X
  in the view textbooks use (front section, side section, cutaway, cross-section), with EVERY
  part a textbook labels on it, each in its true place, at its true relative size and joined
  to its true neighbours. The motion then shows X doing its job.
- "how does X work", "process of X", "X cycle": the same complete figure, and the thing that
  is moved, passed on or changed TRAVELS through every part of the route in the real order.
- "difference between A and B", "A vs B", "compare": BOTH drawn, side by side at the same
  scale or in their real positions relative to each other, each unmistakably separate and
  each with its own labels. Never one of them only, never a merged shape.
- "types of X", "stages of X": each type or stage drawn left to right in order.
- a PROCEDURE carried out on values or symbols (an algorithm, sorting or searching, a data
  structure operation, a dry run, a worked calculation, solving or balancing an equation):
  that needs real values written in boxes and moved step by step, which this format cannot
  draw. Output ONLY {{"switch": "trace"}} and nothing else.

HOW A TOPIC BECOMES A MOVING PICTURE, whichever family it belongs to:
{DEPICTIONS}
Every diagram must have at least one thing that visibly moves across the picture or turns
(rotate, slide, swing, travel); pulse, flash and flow alone look like a still image.

Output ONLY a JSON object with exactly these keys, in this order:
  "plan"     WRITE THIS FIRST, it is your working-out and is never shown:
             {{"asks": which of the four kinds of question above,
               "view": the textbook view you will draw,
               "parts": [6-12 strings, one per real part, each "name: its shape, where it sits
                         and what it joins", e.g. "ureter: thin tube from kidney hilum down
                         into the top of the bladder"],
               "event": what moves, from which part, through which parts in order, to where}}
             Then draw EXACTLY this plan: every part in "parts" appears as shapes.
{extra_keys}  "name"     snake_case identifier for the subject
  "width"    number, "height" number
  "anchors"  object mapping each snake_case part name to its [x,y] point ON that part (6-12
             parts: one for every part in your plan)
  "defaults" array of 5-8 anchor names worth labelling by default
  "labels"   object mapping EACH of the teacher's part names above, exactly as written, to the
             anchor name that shows it (leave out any you did not draw)
  "shapes"   array of shape objects, using ONLY the ops below, drawn back to front. A shape
             that moves also carries "part":"<snake_case moving part>"; shapes that move
             together share one part
  "motion"   {{"period": seconds, "motions": [ ... ]}} using ONLY the motion types below

Emit real numbers everywhere. Never write "..." or a placeholder like [x,y].
Canvas: width 220-560, height 180-400. Origin top-left, y grows DOWN.
Use 14-30 shapes: enough that every part of the plan is really drawn with its own outline
(an organ is a blob or lobe of its true shape, not a bare circle). Suggest fine repeated
detail (gear teeth, bricks, coils, hairs) with a FEW marks, never one shape per tooth.
FILL THE CANVAS: the drawing spans the box edge to edge (12px margin), and the main structure
is large. Never a small drawing in the middle of an empty box.

SHAPE OPS, the only ones that exist:
{OPS}

R = one of these ELEVEN role names, exactly. Never a hex colour:
{ROLES}

CONSTRUCTION RULES, each one a real bug that shipped:
{RULES}

MOTION TYPES, the only ones that exist (P is a "part" name carried by shapes):
{VOCABULARY}
  {{"part":P,"type":"orbit","around":[cx,cy],"r":[rx,ry],"turns":1}}  P goes AROUND the point
      `around` on that ellipse WITHOUT spinning: a planet, a moon, an electron, a satellite,
      anything that circles something else. Draw P ON the ellipse, and draw the orbit line
      itself as an unfilled ellipse with the same centre and r. turns = whole laps per cycle
      (1-6); the faster body gets more laps.

MOTION RULES, each one a real way an animation goes wrong:
{MOTION_RULES}
In this spec parts are named ON the shapes ("part"), not by index: there is no "parts" key.
- rotate is ONLY for a part that turns about a point inside itself or at its own end (wheel,
  gear, crank, fan blade, clock hand). A body that goes around something else is orbit.
- Show the EVENT, not arrows pointing at it. Whatever is absorbed, blocked, reflected,
  pumped, carried or delivered is a small body (dot or circle) that TRAVELS its path and
  stops where the thing really ends up: a ray that is absorbed travels to the absorber and
  ends there, one that gets through travels all the way. Dashed flow arrows may show the
  route, but a figure with only flow, pulse and flash reads as a still picture and is
  rejected.
- Every anchor [x,y] sits ON the drawn shape it names (for a ray or pipe: its midpoint),
  never in the empty space beside it.
- Name parts as a textbook does: Mercury, Earth, Saturn, not "inner planet"; aorta, not
  "big tube". A printed label is 1-3 words with no brackets: "Vagina", not "Vagina (internal
  canal)".
- A travelling body stays INSIDE the tube, vessel, wire or channel drawn for it: every point
  of its path lies on that centreline, and the path visits the parts in the real order.
- Ground, sky, skin, layers and other natural bands are blobs or arcs with a gentle curve,
  not plain rectangles.
For a staged process, "motion" may also carry "states":[{{"name":"snake_case"}}, ...].

The diagram carries NO text of its own: labels are placed outside automatically from your
anchors, so never draw letters or numbers.

WORKED EXAMPLE of the drawing half (a filament lamp; yours also needs "labels", "part" tags
and "motion"):
{WORKED_EXAMPLE}

{closing} Output JSON only."""


# ── Shape check ───────────────────────────────────────────────────────────

def _num(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) < 1e5


def _pt(value: object) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 2 and all(_num(v) for v in value)


def _pts(value: object) -> bool:
    return isinstance(value, list) and len(value) >= 2 and all(_pt(v) for v in value)


def _shape_problem(shape: dict) -> str | None:
    """Why the board's interpreter would refuse this shape, or None."""
    op, role = shape.get("op"), shape.get("role")
    # Model-written (or MCP-client-written) JSON: anything may arrive here, so
    # type first, then size. The caps keep one small spec from costing the
    # renderer and the board millions of points.
    if not isinstance(op, str) or op not in _OPS:
        return f"unknown op {op!r}: use one of {', '.join(sorted(_OPS))}"
    if not isinstance(role, str) or role not in _ROLES:
        return f"unknown role {role!r}: use one of {', '.join(sorted(_ROLES))}"
    if op in ("blob", "curve", "poly", "tube") and not _pts(shape.get("points")):
        return f"{op} needs points:[[x,y],...] with at least 2 points"
    if op in ("blob", "curve", "poly", "tube") and len(shape["points"]) > _MAX_POINTS:
        return f"{op} has {len(shape['points'])} points: use at most {_MAX_POINTS}"
    if "w" in shape and not (_num(shape["w"]) and 0 < shape["w"] <= _MAX_STROKE):
        return f"stroke width w must be a number from 0 to {_MAX_STROKE}"
    if op == "tube" and not (_num(shape.get("width")) and 0 < shape["width"] <= _MAX_TUBE):
        return f"tube needs a width from 0 to {_MAX_TUBE}"
    if op in ("circle", "dot", "arc", "wedge") and not (_pt(shape.get("at")) and _num(shape.get("r"))):
        return f"{op} needs at:[x,y] and a number r"
    if op in ("arc", "wedge") and not _pt(shape.get("deg")):
        return f"{op} needs deg:[a0,a1]"
    if op in ("arc", "wedge") and abs(shape["deg"][1] - shape["deg"][0]) > 720:
        return f"{op} sweeps more than two turns: keep deg within 720 degrees"
    if op == "lobe":
        r = shape.get("r")
        if not (_pt(shape.get("at")) and isinstance(r, list) and len(r) == 4 and all(_num(v) for v in r)):
            return "lobe needs at:[x,y] and r:[top,right,bottom,left]"
    if op == "ellipse" and not (_pt(shape.get("at")) and _pt(shape.get("r"))):
        return "ellipse needs at:[x,y] and r:[rx,ry]"
    if op == "rect" and not (_pt(shape.get("at")) and _pt(shape.get("size"))):
        return "rect needs at:[x,y] and size:[w,h]"
    if op in ("line", "arrow") and not (_pt(shape.get("from")) and _pt(shape.get("to"))):
        return f"{op} needs from:[x,y] and to:[x,y]"
    if op == "zigzag" and not all(_num(shape.get(k)) for k in ("from", "to", "y", "amp", "teeth")):
        return "zigzag needs numbers from,to,y,amp,teeth"
    if op == "zigzag" and not 1 <= shape["teeth"] <= _MAX_TEETH:
        return f"zigzag teeth must be 1-{_MAX_TEETH}: suggest fine detail with a few marks"
    return None


# Motions that carry a part across the picture. A figure without one of these
# (only dashes crawling and shapes breathing) looks like a still image.
_STRONG = frozenset({"rotate", "swing", "slide", "travel", "link"})
_ORBIT_POINTS = 16


def _part_boxes(shapes: list[dict]) -> dict[str, list[float]]:
    """Bounding box of each moving part, from the shapes that carry its name."""
    from backend.glyph_animate import _shape_bbox

    boxes: dict[str, list[float]] = {}
    for shape in shapes:
        part = shape.get("part")
        box = _shape_bbox(shape) if part else None
        if not box:
            continue
        old = boxes.get(part)
        boxes[part] = box if old is None else [min(old[0], box[0]), min(old[1], box[1]),
                                               max(old[2], box[2]), max(old[3], box[3])]
    return boxes


def _drawn_orbit(shapes: list[dict], centre: list[float], body: tuple[float, float]) -> tuple[float, float] | None:
    """The (rx, ry) of an orbit line already drawn about `centre` that passes
    through `body`, if there is one: the body should ride the line it sits on."""
    best: tuple[float, tuple[float, float]] | None = None
    for shape in shapes:
        if shape.get("part") or shape.get("op") not in ("ellipse", "circle"):
            continue
        at = shape.get("at") or [0, 0]
        if math.hypot(at[0] - centre[0], at[1] - centre[1]) > 8:
            continue
        r = shape.get("r")
        rx, ry = (r, r) if _num(r) else (r[0], r[1])
        if rx < 4 or ry < 4:
            continue
        off = abs(math.hypot((body[0] - centre[0]) / rx, (body[1] - centre[1]) / ry) - 1)
        if off < 0.25 and (best is None or off < best[0]):
            best = (off, (float(rx), float(ry)))
    return best[1] if best else None


def _orbit_as_travel(entry: dict, box: list[float], shapes: list[dict], width: float, height: float) -> dict | None:
    """An orbit, written as the closed travel path the board already knows.

    The path starts exactly where the body is drawn and follows the ellipse it
    sits on, so the body stays on its orbit line. Returns None when the entry
    cannot be read as an orbit.
    """
    centre = entry.get("around") if _pt(entry.get("around")) else entry.get("pivot")
    if not _pt(centre):
        return None
    cx, cy = float(centre[0]), float(centre[1])
    bx, by = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    if math.hypot(bx - cx, by - cy) < 6:
        return None
    r = entry.get("r")
    radii = (float(r[0]), float(r[1])) if _pt(r) and r[0] > 3 and r[1] > 3 else _drawn_orbit(shapes, [cx, cy], (bx, by))
    if radii is None:
        d = math.hypot(bx - cx, by - cy)
        # No orbit line to follow: a circle, flattened only as far as the box needs.
        half_w, half_h = (box[2] - box[0]) / 2 + 3, (box[3] - box[1]) / 2 + 3
        radii = (min(d, cx - half_w, width - cx - half_w), min(d, cy - half_h, height - cy - half_h))
        if min(radii) < 6:
            return None
    rx, ry = radii
    # Stretch so the path passes through the body rather than merely near it.
    k = math.hypot((bx - cx) / rx, (by - cy) / ry)
    if 0.75 < k < 1.25:
        rx, ry = rx * k, ry * k
    start = math.atan2((by - cy) / ry, (bx - cx) / rx)
    turns = entry.get("turns") if _num(entry.get("turns")) else 1
    sign = -1.0 if turns < 0 else 1.0
    points = [[round(cx + rx * math.cos(start + sign * 2 * math.pi * i / _ORBIT_POINTS), 1),
               round(cy + ry * math.sin(start + sign * 2 * math.pi * i / _ORBIT_POINTS), 1)]
              for i in range(_ORBIT_POINTS)]
    points.append(list(points[0]))
    out = {"part": entry.get("part"), "type": "travel", "path": points,
           "cycles": max(1, min(6, round(abs(turns))))}
    if isinstance(entry.get("states"), list):
        out["states"] = entry["states"]
    return out


def _fix_orbits(raw_motion: object, shapes: list[dict], width: float, height: float) -> object:
    """Rewrite every orbit as a travel, including a `rotate` that is really one.

    A model asked for planets reaches for rotate about the sun. That spins the
    planet about a far-off pivot: a circle, whatever shape the orbit line is,
    and the board drops it outright when the circle leaves the box. A rotate
    whose pivot lies well outside its own part is therefore read as an orbit.
    """
    if not isinstance(raw_motion, dict) or not isinstance(raw_motion.get("motions"), list):
        return raw_motion
    boxes = _part_boxes(shapes)
    motions = []
    for entry in raw_motion["motions"]:
        if isinstance(entry, dict):
            box = boxes.get(clean_part_name(entry.get("part")) or "")
            kind = entry.get("type")
            if box and kind == "rotate" and _pt(entry.get("pivot")):
                px, py = entry["pivot"]
                reach = max(box[2] - box[0], box[3] - box[1]) * 0.6 + 4
                outside = px < box[0] - reach or px > box[2] + reach or py < box[1] - reach or py > box[3] + reach
                kind = "orbit" if outside else kind
            if box and kind == "orbit":
                travel = _orbit_as_travel(entry, box, shapes, width, height)
                if travel is None:
                    continue
                entry = travel
        motions.append(entry)
    return {**raw_motion, "motions": motions}


def _nearest_on(shape: dict, x: float, y: float) -> tuple[float, float]:
    """The point of `shape` closest to (x, y): on the stroke for lines and open
    curves, inside the box for everything with an area."""
    from backend.glyph_animate import _shape_bbox

    op = shape.get("op")
    if op in ("line", "arrow"):
        chain = [shape["from"], shape["to"]]
    elif op in ("curve", "tube") or (op == "poly" and not shape.get("fill")):
        chain = shape["points"]
    elif op in ("ellipse", "circle") and not shape.get("fill"):
        # An outline (an orbit line, a ring): its edge, not the empty middle.
        (cx, cy), r = shape["at"], shape["r"]
        rx, ry = (r, r) if _num(r) else r
        angle = math.atan2((y - cy) / max(ry, 1e-6), (x - cx) / max(rx, 1e-6))
        return cx + rx * math.cos(angle), cy + ry * math.sin(angle)
    else:
        box = _shape_bbox(shape) or [x, y, x, y]
        return min(max(x, box[0]), box[2]), min(max(y, box[1]), box[3])
    best, best_d = (x, y), float("inf")
    for (x0, y0), (x1, y1) in zip(chain, chain[1:]):
        dx, dy = x1 - x0, y1 - y0
        t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
        px, py = x0 + t * dx, y0 + t * dy
        d = math.hypot(px - x, py - y)
        if d < best_d:
            best, best_d = (px, py), d
    return best


def _snap_anchors(anchors: dict[str, list[float]], shapes: list[dict]) -> int:
    """Move every anchor that floats in empty space onto the nearest shape, so
    its leader line ends on something. Returns how many moved."""
    moved = 0
    for name, (x, y) in anchors.items():
        best, best_d = (x, y), float("inf")
        for shape in shapes:
            px, py = _nearest_on(shape, x, y)
            d = math.hypot(px - x, py - y)
            if d < best_d:
                best, best_d = (px, py), d
        if 5 < best_d < float("inf"):
            anchors[name] = [round(best[0], 1), round(best[1], 1)]
            moved += 1
    return moved


_PAD = 14.0
_MIN_W, _MIN_H = 220.0, 180.0
# Fewer shapes or named parts than this is a sketch, not a textbook figure.
_FULL_SHAPES = 11
_FULL_ANCHORS = 5


def _shift_shape(shape: dict, dx: float, dy: float) -> None:
    op = shape.get("op")
    if op in ("blob", "curve", "poly", "tube"):
        shape["points"] = [[p[0] + dx, p[1] + dy] for p in shape["points"]]
    elif op in ("line", "arrow"):
        shape["from"] = [shape["from"][0] + dx, shape["from"][1] + dy]
        shape["to"] = [shape["to"][0] + dx, shape["to"][1] + dy]
    elif op == "zigzag":
        shape["from"], shape["to"], shape["y"] = shape["from"] + dx, shape["to"] + dx, shape["y"] + dy
    else:
        shape["at"] = [shape["at"][0] + dx, shape["at"][1] + dy]


def _crop_to_content(raw: dict) -> dict:
    """Trim the empty margins of a drawing by shifting it, never scaling it.

    A model asked for a 480 x 320 box often draws in the middle 250 x 180 of
    it, and the board then shows a small figure in a field of nothing. The box
    is cut down to what was drawn (plus a margin), so the board's own fit makes
    the figure as large as its slot allows. Only translation: radii, stroke
    widths and slide distances stay true. Returns `raw` untouched when anything
    about it is unreadable; the shape check reports that.
    """
    from backend.glyph_animate import _shape_bbox

    width, height, shapes = raw.get("width"), raw.get("height"), raw.get("shapes")
    if not (_num(width) and _num(height) and isinstance(shapes, list)):
        return raw
    good = [s for s in shapes if isinstance(s, dict) and _shape_problem(s) is None]
    boxes = []
    for shape in good:
        try:
            box = _shape_bbox(shape)
        except (TypeError, ValueError, IndexError):
            box = None
        # A shape that already leaves the box is the shape check's business.
        if box and box[0] >= -2 and box[1] >= -2 and box[2] <= width + 2 and box[3] <= height + 2:
            boxes.append(box)
    if len(boxes) < len(good) or not boxes:
        return raw
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    new_w, new_h = max(_MIN_W, x1 - x0 + 2 * _PAD), max(_MIN_H, y1 - y0 + 2 * _PAD)
    if new_w > width - 16 and new_h > height - 16:
        return raw
    new_w, new_h = min(new_w, width), min(new_h, height)
    dx = round((new_w - (x1 - x0)) / 2 - x0, 1)
    dy = round((new_h - (y1 - y0)) / 2 - y0, 1)

    out = json.loads(json.dumps(raw))
    out["width"], out["height"] = round(new_w), round(new_h)
    for shape in out["shapes"]:
        if isinstance(shape, dict) and _shape_problem(shape) is None:
            _shift_shape(shape, dx, dy)
    if isinstance(out.get("anchors"), dict):
        out["anchors"] = {k: ([v[0] + dx, v[1] + dy] if _pt(v) else v) for k, v in out["anchors"].items()}
    motion = out.get("motion")
    for entry in (motion.get("motions") if isinstance(motion, dict) and isinstance(motion.get("motions"), list) else []):
        if not isinstance(entry, dict):
            continue
        for key in ("pivot", "around"):
            if _pt(entry.get(key)):
                entry[key] = [entry[key][0] + dx, entry[key][1] + dy]
        if isinstance(entry.get("path"), list) and all(_pt(p) for p in entry["path"]):
            entry["path"] = [[p[0] + dx, p[1] + dy] for p in entry["path"]]
    return out


def check_live_spec(raw: object, subject: str | None) -> tuple[dict | None, list[str]]:
    """Clean a model-written spec into what the board will accept.

    Returns ``(spec, problems)``. ``spec`` is None when the drawing itself is
    unusable; ``problems`` are sentences fit to hand straight back to the model.
    A spec can come back usable AND with problems (lost its motion, say): the
    caller decides whether it has time to ask again.
    """
    from backend.glyph_animate import _shape_bbox

    if not isinstance(raw, dict):
        return None, ["output must be one JSON object"]
    raw = _crop_to_content(raw)
    problems: list[str] = []

    width, height = raw.get("width"), raw.get("height")
    if not (_num(width) and _num(height) and 120 <= width <= 700 and 100 <= height <= 460):
        return None, ["width must be 220-560 and height 180-400"]

    shapes: list[dict] = []
    dropped = 0
    for i, shape in enumerate(raw.get("shapes") if isinstance(raw.get("shapes"), list) else []):
        if not isinstance(shape, dict):
            continue
        why = _shape_problem(shape)
        if why:
            problems.append(f"shapes[{i}]: {why}")
            continue
        try:
            box = _shape_bbox(shape)
        except (TypeError, ValueError, IndexError):
            box = None
        if box is None or box[0] < -2 or box[1] < -2 or box[2] > width + 2 or box[3] > height + 2:
            dropped += 1
            problems.append(
                f"shapes[{i}] ({shape['op']}) leaves the 0..{width} x 0..{height} box"
                + (f", reaching {[round(v) for v in box]}" if box else "") + ": keep 12px inside")
            continue
        clean = {k: v for k, v in shape.items() if k != "part"}
        part = clean_part_name(shape.get("part"))
        if part:
            clean["part"] = part
        shapes.append(clean)
    shapes = shapes[:_MAX_SHAPES]
    if len(shapes) < _MIN_SHAPES:
        return None, problems + [f"only {len(shapes)} usable shapes: a diagram needs at least {_MIN_SHAPES}"]
    if dropped > len(shapes) // 3:
        # Too much of the picture is gone for what is left to be the object.
        return None, problems

    anchors: dict[str, list[float]] = {}
    for name, at in (raw.get("anchors") if isinstance(raw.get("anchors"), dict) else {}).items():
        key = clean_part_name(name)
        if key and _pt(at) and 0 <= at[0] <= width and 0 <= at[1] <= height:
            anchors[key] = [float(at[0]), float(at[1])]
    if len(anchors) < 3:
        return None, problems + ["needs at least 3 anchors, each [x,y] ON the part it names and inside the box"]
    _snap_anchors(anchors, shapes)

    raw_defaults = raw.get("defaults") if isinstance(raw.get("defaults"), list) else []
    defaults = [d for d in (clean_part_name(x) for x in raw_defaults) if d in anchors]
    defaults = list(dict.fromkeys(defaults))[:7] or list(anchors)[:5]

    said = raw.get("subject") if isinstance(raw.get("subject"), str) else None
    name = clean_part_name(raw.get("name")) or clean_part_name(subject or said) or "figure"
    # Prefixed, so a live figure can never share a rig name with stock art.
    spec: dict = {
        "name": f"live_{name.removeprefix('live_')}"[:48], "width": width, "height": height,
        "anchors": anchors, "defaults": defaults, "shapes": shapes,
    }

    parts = {s["part"] for s in shapes if s.get("part")}
    motion = clean_live_motion(_fix_orbits(raw.get("motion"), shapes, width, height), parts)
    if motion is None:
        problems.append('nothing moves: tag moving shapes with "part" and give "motion" a motion for each part')
        for shape in shapes:
            shape.pop("part", None)
    else:
        spec["motion"] = motion
        if not any(m["type"] in _STRONG for m in motion["motions"]):
            # Usable, but the caller should ask again if it has the time.
            spec["_weak"] = True
            problems.append(
                "nothing visibly MOVES: the figure only has flow, pulse, flash or fade. Make the thing "
                "the topic is about a small body with travel along its path (or orbit, slide, rotate, swing)")

    if len(shapes) < _FULL_SHAPES or len(anchors) < _FULL_ANCHORS:
        spec["_thin"] = True
        problems.append(
            f"too bare to be the textbook figure: {len(shapes)} shapes and {len(anchors)} named parts. "
            "Draw EVERY part a textbook labels on this figure (6-12 parts, 14-30 shapes), each with "
            "its own outline, in its true place")

    labels: dict[str, str] = {}
    for text, anchor in (raw.get("labels") if isinstance(raw.get("labels"), dict) else {}).items():
        key = clean_part_name(anchor)
        if isinstance(text, str) and key in anchors:
            labels[" ".join(text.split()).lower()] = key
    spec["_labels"] = labels

    # Auto mode only: what the model says it drew, where it belongs and what to
    # print beside each part. All optional, all plain short text.
    def short(value: object, limit: int) -> str | None:
        text = " ".join(value.split()) if isinstance(value, str) else ""
        return text[:limit] or None

    spec["_subject"] = short(said, 60)
    spec["_caption"] = short(raw.get("caption"), 80)
    step = raw.get("step")
    spec["_step"] = step if isinstance(step, int) and not isinstance(step, bool) else None
    names: dict[str, str] = {}
    for anchor, text in (raw.get("names") if isinstance(raw.get("names"), dict) else {}).items():
        key, label = clean_part_name(anchor), short(text, 32)
        if key in anchors and label:
            names[key] = label
    spec["_names"] = names
    return spec, problems


# ── Model calls ───────────────────────────────────────────────────────────

def _parse(text: str) -> dict:
    text = _FENCE.sub("", (text or "").strip()).strip()
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in the reply")
    return json.JSONDecoder().raw_decode(text[start:])[0]


async def _ask_gemini(prompt: str, deadline: float, images: list[bytes] | None = None,
                      *, quick: bool = False) -> dict:
    """The first usable answer from the configured models and keys.

    Hedged, not sequential. The same prompt answers in 8 s on one call and
    stalls past a minute on the next, so waiting a call out and THEN trying the
    next key loses the learner. Instead: start one call; if it has not answered
    in ``_HEDGE_AFTER`` seconds (or it fails), start the next key alongside it,
    and take whichever finishes first. A healthy call costs one request.
    """
    from google.genai import types

    from backend.glyph_synth import _clients, _models

    def _thinking(model: str):
        try:
            if model.startswith("gemini-2"):
                return types.ThinkingConfig(thinking_budget=_THINKING_BUDGET)
            return types.ThinkingConfig(thinking_level=getattr(types.ThinkingLevel, _THINKING_LEVEL, types.ThinkingLevel.LOW))
        except (AttributeError, TypeError):
            return None

    pictures = [types.Part.from_bytes(data=png, mime_type="image/png") for png in images or []]

    def _quick_thinking(model: str):
        try:
            if model.startswith("gemini-2"):
                return types.ThinkingConfig(thinking_budget=512)
            return types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
        except (AttributeError, TypeError):
            return None

    async def call(model: str, client) -> dict:
        resp = await client.aio.models.generate_content(
            model=model,
            contents=[*pictures, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1 if quick else 0.4,
                max_output_tokens=2000 if quick else _MAX_OUTPUT_TOKENS,
                thinking_config=_quick_thinking(model) if quick else _thinking(model),
            ),
        )
        return _parse(resp.text or "")

    waiting = [(model, client) for model in _models() for client in _clients()][:_MAX_HEDGES]
    running: dict[asyncio.Task, str] = {}
    last: Exception | None = None
    try:
        while waiting or running:
            if waiting:
                model, client = waiting.pop(0)
                running[asyncio.create_task(call(model, client))] = model
            left = deadline - time.monotonic()
            if left <= 0:
                break
            done, _ = await asyncio.wait(
                running, timeout=min(left, _HEDGE_AFTER) if waiting else left,
                return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                model = running.pop(task)
                try:
                    return task.result()
                except Exception as exc:  # noqa: BLE001 - the next key gets its turn
                    last = exc
                    logger.info("[LIVE-GLYPH] gemini %s failed: %s", model,
                                " ".join(str(exc).split())[:140] or type(exc).__name__)
            if not done and not waiting and deadline - time.monotonic() <= 0:
                break
    finally:
        for task in running:
            task.cancel()
    raise RuntimeError(f"no Gemini answer in time: {last!r}")


async def _ask_groq(prompt: str, deadline: float | None = None, *, quick: bool = False) -> dict:
    from backend.fallback_llm import _chat

    # Groq's free tier is a tokens-per-minute budget, and a drawing is most of
    # a minute's worth: the second call of a figure usually has to wait for the
    # window to roll over. Waiting is worth it when the caller has the time
    # (the studio does); inside a lesson the old short cap still applies.
    left = (deadline - time.monotonic()) if deadline is not None else 0.0
    text, _usage = await _chat(
        [{"role": "user", "content": prompt}],
        max_tokens=3000 if quick else 4500, rungs="openai", json_mode=True,
        max_rate_wait=max(6.0, min(32.0, left - 8.0) if quick else min(50.0, left - 20.0)),
    )
    return _parse(text)


# Until when Gemini is skipped: a spent daily quota answers 429 to every key
# and model, and asking again on each attempt only burns the learner's time.
# An overloaded model (503 UNAVAILABLE on every key) gets a shorter rest.
_gemini_out_until = 0.0
_QUOTA_COOLDOWN = 600.0
_OVERLOAD_COOLDOWN = 90.0
# A quick answer (the choosing call) waits this long for Gemini before Groq is
# asked: Gemini's key hedging alone could otherwise spend the whole budget.
_QUICK_GEMINI = 5.0


def _gemini_usable() -> bool:
    return bool(GEMINI_API_KEYS) and time.monotonic() >= _gemini_out_until


async def _ask(prompt: str, deadline: float, *, quick: bool = False) -> dict:
    """`quick` is for short answers (the choosing call): little thinking, a
    small output budget."""
    global _gemini_out_until
    if _gemini_usable():
        try:
            until = min(deadline, time.monotonic() + _QUICK_GEMINI) if quick else deadline
            return await _ask_gemini(prompt, until, quick=quick)
        except Exception as exc:  # noqa: BLE001 - fall through to Groq
            said = " ".join(str(exc).split())
            if "RESOURCE_EXHAUSTED" in said:
                _gemini_out_until = time.monotonic() + _QUOTA_COOLDOWN
                logger.warning("[LIVE-GLYPH] Gemini quota is spent: using Groq alone for %d min", _QUOTA_COOLDOWN // 60)
            elif "UNAVAILABLE" in said or "503" in said:
                _gemini_out_until = time.monotonic() + _OVERLOAD_COOLDOWN
                logger.warning("[LIVE-GLYPH] Gemini is overloaded: using Groq alone for %d s", _OVERLOAD_COOLDOWN)
            logger.info("[LIVE-GLYPH] Gemini unavailable (%s), trying Groq", said[:120])
    return await _ask_groq(prompt, deadline, quick=quick)


def _rank(spec: dict) -> float:
    """0 = still, 1 = only crawls and breathes, 2 = something really moves;
    half a point off for a figure too bare to be the textbook one. A dry run
    (backend/live_trace) carries its own rank on the same scale."""
    if spec.get("kind") == "trace":
        return float(spec.get("_rank", 2.0))
    moves = 0 if "motion" not in spec else 1 if spec.get("_weak") else 2
    return moves - (0.5 if spec.get("_thin") else 0)


def _public(spec: dict) -> dict:
    """A checked spec as the model wrote it: no private keys."""
    return {k: v for k, v in spec.items() if not k.startswith("_")}


def _proof(spec: dict) -> bytes | None:
    from backend.live_render import render_png

    return render_png(spec, spec.get("_names") or {})


async def _judge(topic: str, first: bytes, second: bytes, deadline: float) -> str | None:
    """Which of two renderings is the better textbook figure: "A", "B" or None
    when nobody could say in time."""
    prompt = f"""Two attempts at the labelled textbook diagram for "{topic}" are attached: picture A
first, then picture B. Black dots with names are labels; thin red lines are the paths that
moving bodies follow.
Mark both as a strict examiner: are the right parts there, in the right places, joined to the
right neighbours, correctly named, and does the red path follow the real route?
Output JSON only: {{"a_faults": [short strings], "b_faults": [short strings], "better": "A" or "B"}}"""
    try:
        verdict = await asyncio.wait_for(
            _ask_gemini(prompt, deadline, [first, second], quick=True),
            timeout=max(1.0, deadline - time.monotonic()))
    except Exception as exc:  # noqa: BLE001
        logger.info("[LIVE-GLYPH] judge unavailable: %s", " ".join(str(exc).split())[:100] or type(exc).__name__)
        return None
    better = str(verdict.get("better", "")).strip().upper()[:1] if isinstance(verdict, dict) else ""
    return better if better in ("A", "B") else None


async def _review(best: dict, subject: str | None, topic: str, labels: list[str], steps: list[dict] | None,
                  deadline: float) -> dict:
    """Show the model its own drawing and take the correction if it is better.

    Numbers alone hide every fault that matters (a duct that misses its organ,
    a path through empty space). One round: render, ask for a marked and
    corrected spec, then let a judge that sees both pictures choose. Returns
    `best` itself whenever anything is missing, late or worse.
    """
    if not _gemini_usable() or deadline - time.monotonic() < _REVIEW_NEEDS:
        return best
    before = _proof(best)
    if before is None:
        return best
    try:
        prompt = _prompt(subject, topic, labels, "", steps, review=_public(best))
        raw = await asyncio.wait_for(_ask_gemini(prompt, deadline, [before]), timeout=deadline - time.monotonic())
    except Exception as exc:  # noqa: BLE001
        logger.info("[LIVE-GLYPH] review failed: %s", " ".join(str(exc).split())[:120] or type(exc).__name__)
        return best
    faults = (raw.get("plan") or {}).get("faults") if isinstance(raw, dict) and isinstance(raw.get("plan"), dict) else None
    if faults == []:
        logger.info("[LIVE-GLYPH] review: no faults found")
        return best
    spec, _problems = check_live_spec(raw, subject)
    if spec is None or _rank(spec) < _rank(best):
        return best
    logger.info("[LIVE-GLYPH] review found %d faults: %s", len(faults or []),
                "; ".join(str(f) for f in (faults or [])[:4])[:300])
    after = _proof(spec)
    if after is None:
        return best
    if deadline - time.monotonic() < 6:
        return spec     # no time for a second opinion: trust the correction
    better = await _judge(topic, before, after, deadline)
    logger.info("[LIVE-GLYPH] judge prefers %s", {"A": "the first drawing", "B": "the correction"}.get(better, "neither (kept correction)"))
    return best if better == "A" else spec


async def _choose(subject: str | None, topic: str, deadline: float,
                  steps: list[dict] | None = None) -> tuple[dict | None, trace_tools.Choice]:
    """One short call that reads the question for the board.

    A small model is reliable at reading "what happens when sodium meets
    water, balanced" and naming a tool and its inputs; it is not reliable at
    writing the thirty-step run itself. So it is asked only the first thing
    (``backend/trace_tools``), and a tool that answers ends the drawing with
    a run that is correct by construction. A tool that refuses the inputs
    says why, and the model gets one more try with that reason. When no tool
    fits, the answer still says whether the topic is a procedure or a thing to
    draw, and which skill card the drawing prompt should carry.
    Returns ``(spec, choice)``; spec is None unless a tool ran. Never raises.

    With `steps` (auto mode: the lesson is written and nothing in it moves)
    the call reads the lesson too, so the run shows the teacher's own example,
    and it may name several runs for different steps. The first is returned;
    the others ride on it as ``spec["_more"]``, each with the ``_step`` it
    follows.
    """
    choice = trace_tools.Choice()
    retry = ""
    outline = _choose_outline(steps) if steps and subject is None else ""
    for _attempt in range(2):
        left = deadline - time.monotonic()
        if left < _CHOOSE_NEEDS:
            break
        try:
            raw = await asyncio.wait_for(
                _ask(trace_tools.choose_prompt(subject, topic, retry, outline), deadline, quick=True),
                timeout=min(left - 6.0, _CHOOSE_TIMEOUT))
        except Exception as exc:  # noqa: BLE001 - the drawing prompt still runs
            logger.info("[LIVE-GLYPH] choosing call failed: %s", " ".join(str(exc).split())[:140] or type(exc).__name__)
            break
        # Asked for one, a model that lists several anyway is held to its first.
        choices = trace_tools.read_choices(raw)[:None if outline else 1]
        choice = choices[0] if choices else trace_tools.Choice()
        if choice.tool is None:
            logger.info("[LIVE-GLYPH] %r: no tool fits; drawing a %s%s", subject or topic, choice.draw or "(unsaid)",
                        f" with the {choice.skill} card" if choice.skill else "")
            break
        ran: list[dict] = []
        refused = ""
        broken = False
        for picked in choices:
            args = _for_lesson(picked.tool, picked.args, steps) if outline else picked.args
            try:
                run = trace_tools.call(picked.tool, args)
            except trace_tools.ToolError as exc:
                logger.info("[LIVE-GLYPH] tool %s refused %s: %s", picked.tool, picked.args, exc)
                refused = refused or (f"{json.dumps({'tool': picked.tool, 'args': picked.args}, ensure_ascii=False)}"
                                      f" -> {exc}")
                continue
            spec, problems = live_trace.check_trace_spec(run)
            if spec is None or any("on top of each other" in p for p in problems):
                logger.warning("[LIVE-GLYPH] tool %s run failed its own check: %s", picked.tool, problems[:3])
                broken = True
                continue
            spec["_rank"] = 2.0
            if picked.step is not None:
                spec["_step"] = picked.step
            logger.info("[LIVE-GLYPH] %r: tool %s %s, %d steps, no drawing call", subject or topic, picked.tool,
                        json.dumps(picked.args, ensure_ascii=False)[:160], len(spec["steps"]))
            ran.append(spec)
        if ran:
            if len(ran) > 1:
                ran[0]["_more"] = ran[1:]
            return ran[0], choice
        if refused:
            retry = refused
            choice = trace_tools.Choice()
            continue
        if broken:
            choice = trace_tools.Choice(draw="trace")
        break
    return None, choice


async def _review_trace(best: dict, subject: str | None, topic: str, outline: str, deadline: float,
                        skill: str = "") -> dict:
    """Replay a dry run as text and let the model mark it as an examiner.

    A run can be perfectly well-formed and still wrong: a comparison that is
    false for the values shown, a merge that takes from the wrong half. Only
    someone who follows the run step by step sees that, so the run is replayed
    (``live_trace.as_text``) and marked. Returns `best` itself when the run is
    passed, or when the correction is missing, late or worse.
    """
    if deadline - time.monotonic() < _REVIEW_NEEDS:
        return best
    try:
        prompt = live_trace.trace_prompt(subject, topic, "", outline, review=live_trace.review_text(best), skill=skill)
        raw = await asyncio.wait_for(_ask(prompt, deadline), timeout=deadline - time.monotonic())
    except Exception as exc:  # noqa: BLE001
        logger.info("[LIVE-GLYPH] dry-run review failed: %s", " ".join(str(exc).split())[:120] or type(exc).__name__)
        return best
    if not isinstance(raw, dict) or raw.get("ok") is True:
        logger.info("[LIVE-GLYPH] dry-run review: passed")
        return best
    faults = (raw.get("plan") or {}).get("faults") if isinstance(raw.get("plan"), dict) else None
    if faults == []:
        return best
    spec, _problems = live_trace.check_trace_spec(raw)
    if spec is None or _rank(spec) < _rank(best):
        return best
    for key in ("_subject", "_caption", "_step"):
        if key in best and key not in spec:
            spec[key] = best[key]
    if "caption" not in spec and "caption" in best:
        spec["caption"] = best["caption"]
    if live_trace.public(spec) == live_trace.public(best):
        return best
    logger.info("[LIVE-GLYPH] dry-run review found %d faults: %s", len(faults or []),
                "; ".join(str(f) for f in (faults or [])[:4])[:300])
    return spec


async def draw_live(subject: str | None, topic: str, labels: list[str], *, deadline: float,
                    steps: list[dict] | None = None) -> dict | None:
    """A checked moving glyph spec for `subject`, or None. Never raises.

    One drawing, plus one correction if the first is unusable or still and
    there is time left before `deadline` (a ``time.monotonic()`` value).
    ``subject=None`` is auto mode: the model reads `steps` and picks the subject.
    """
    feedback = ""
    best: dict | None = None
    # An object is drawn; a procedure is dry-run (backend/live_trace). The
    # topic's wording picks the first format, and the model may hand the topic
    # to the other one once if the guess was wrong.
    # Procedures the board can run itself are run, not asked for: a program
    # that executes merge sort cannot get the dry run wrong, and it costs no
    # model call at all (backend/trace_library).
    for asked in (subject, topic):
        known = trace_library.match(asked)
        if known is not None:
            spec, problems = live_trace.check_trace_spec(known)
            # A computed run is correct by construction; "too thin" only means
            # the procedure really is that short (x + 5 = 9). Overlapping boxes
            # would be a bug in the tracer, and then the model gets the topic.
            if spec is not None and not any("on top of each other" in p for p in problems):
                spec["_rank"] = 2.0
                logger.info("[LIVE-GLYPH] %r: dry run from the library, %d steps, no model call",
                            asked, len(spec["steps"]))
                return spec
            logger.warning("[LIVE-GLYPH] library run for %r failed its own check: %s", asked, problems[:3])
    # Next, one short call reads the question: a tool that runs the procedure
    # ends here; otherwise it says which format and which skill card fit.
    picked: str | None = None
    skill = None
    fallback: dict | None = None
    if LIVE_GLYPH_TOOLS:
        ran, choice = await _choose(subject, topic, deadline, steps)
        if ran is not None:
            return ran
        picked, skill = choice.draw, trace_skills.find(choice.skill)
        fallback = choice.fallback if subject is None else None
    skill = skill or trace_skills.guess(subject, topic)
    card = skill.card if skill else ""
    outline = _lesson_outline(steps) if steps and subject is None else ""
    mode = picked or ("trace" if live_trace.wants_trace(subject, topic) else "figure")
    switched = False
    attempt = 0
    # With Gemini out, a drawing has to squeeze through Groq's per-minute limit
    # right behind the lesson itself and rarely arrives before the deadline.
    # When the choosing call left a run to fall back on, tell that at once
    # rather than make the learner wait half a minute for nothing.
    skip_drawing = bool(fallback) and mode == "figure" and not _gemini_usable()
    while attempt < 2 and not skip_drawing:
        attempt += 1
        left = deadline - time.monotonic()
        if left < 4:
            break
        prompt = (live_trace.trace_prompt(subject, topic, feedback, outline, skill=card) if mode == "trace"
                  else _prompt(subject, topic, labels, feedback, steps))
        try:
            raw = await asyncio.wait_for(_ask(prompt, deadline), timeout=left)
        except Exception as exc:  # noqa: BLE001 - a missing figure must not fail a lesson
            logger.info("[LIVE-GLYPH] %r attempt %d failed: %s", subject, attempt,
                        " ".join(str(exc).split())[:160] or type(exc).__name__)
            break
        other = raw.get("switch") if isinstance(raw, dict) else None
        if other in ("trace", "figure") and other != mode and not switched and best is None:
            logger.info("[LIVE-GLYPH] %r is a %s, not a %s: switching format", subject or topic, other, mode)
            mode, switched, feedback, attempt = other, True, "", attempt - 1
            continue
        if subject is None and isinstance(raw, dict) and raw.get("skip") is True:
            return None
        spec, problems = live_trace.check_trace_spec(raw) if mode == "trace" else check_live_spec(raw, subject)
        if spec is not None and (best is None or _rank(spec) > _rank(best)):
            best = spec
        if spec is not None and _rank(spec) == 2:
            break
        feedback = "\n".join(f"- {p}" for p in problems[:10])
    if (best is None or ("motion" not in best and best.get("kind") != "trace")) and fallback:
        # No moving drawing came of it (out of time, or the provider's limit):
        # the choosing call left a run of the same idea for exactly this.
        try:
            tool = str(fallback.get("tool")).strip().lower()
            args = fallback.get("args") if isinstance(fallback.get("args"), dict) else {}
            spec, problems = live_trace.check_trace_spec(trace_tools.call(tool, _for_lesson(tool, args, steps)))
            if spec is not None and not any("on top of each other" in p for p in problems):
                spec["_rank"] = 2.0
                logger.info("[LIVE-GLYPH] %r: no drawing in time; told with the %s tool instead, %d steps",
                            topic, tool, len(spec["steps"]))
                return spec
        except Exception as exc:  # noqa: BLE001
            logger.info("[LIVE-GLYPH] fallback run failed: %s", " ".join(str(exc).split())[:120] or type(exc).__name__)
    if best is not None and LIVE_GLYPH_REVIEW:
        for _round in range(_REVIEW_ROUNDS):
            if best.get("kind") == "trace":
                revised = await _review_trace(best, subject, topic, outline, deadline, skill=card)
            else:
                revised = await _review(best, subject, topic, labels, steps, deadline)
            if revised is best:
                break
            best = revised
    return best


# ── Lesson integration ────────────────────────────────────────────────────

def _wanting(lesson: dict) -> list[dict]:
    """Figure blocks that asked for art the library does not have."""
    out: list[dict] = []
    for step in lesson.get("steps") or []:
        for block in step.get("blocks") or []:
            if (
                isinstance(block, dict) and block.get("block") == "diagram" and block.get("kind") == "figure"
                and (block.get("glyph_wanted") or block.get("caption"))
                and not block.get("glyph") and not block.get("glyph_spec")
            ):
                out.append(block)
    return out


def _apply(block: dict, spec: dict) -> None:
    """Put a drawn spec on its block and point the block's labels at it."""
    if spec.get("kind") == "trace":
        # A dry run names its own items; gutter labels have nothing to point at.
        for key in [k for k in spec if k.startswith("_")]:
            del spec[key]
        block["labels"] = []
        block["items"] = []
        block.pop("motion", None)
        block["glyph_spec"] = spec
        return
    mapping: dict[str, str] = spec.pop("_labels", {})
    for key in [k for k in spec if k.startswith("_")]:
        del spec[key]
    anchors = spec["anchors"]
    for label in block.get("labels") or []:
        text = " ".join(str(label.get("text", "")).split()).lower()
        anchor = mapping.get(text) or (clean_part_name(text) if clean_part_name(text) in anchors else None)
        if anchor:
            # `part` is read when the spec draws; x,y stay for the fallback items.
            label["part"] = anchor
    block["glyph_spec"] = spec


def _is_diagram(block: object) -> bool:
    return isinstance(block, dict) and block.get("block") == "diagram"


def _has_figure(lesson: dict) -> bool:
    return any(
        _is_diagram(b) and b.get("kind") == "figure"
        for step in lesson.get("steps") or [] for b in step.get("blocks") or []
    )


def _slot(lesson: dict, want: int | None) -> tuple[int, int | None] | None:
    """Where an auto figure goes: ``(step index, block index to replace or None
    to append)``. Prefers the step the model named, never exceeds a scene's
    diagram budget, and as a last resort takes the place of an emoji `picture`,
    the one diagram kind a real drawing always beats."""
    steps = lesson.get("steps") or []
    per_scene: dict[object, int] = {}
    for step in steps:
        per_scene[step.get("scene")] = per_scene.get(step.get("scene"), 0) + sum(
            1 for b in step.get("blocks") or [] if _is_diagram(b))

    def pictures(i: int) -> list[int]:
        return [j for j, b in enumerate(steps[i].get("blocks") or []) if _is_diagram(b) and b.get("kind") == "picture"]

    def free(i: int) -> bool:
        blocks = steps[i].get("blocks") or []
        return not any(_is_diagram(b) for b in blocks) and per_scene[steps[i].get("scene")] < SCENE_MAX_DIAGRAMS

    order = list(range(1, len(steps))) + ([0] if steps else [])
    if isinstance(want, int) and 0 <= want < len(steps):
        if pictures(want):
            return want, pictures(want)[0]
        order = [want] + [i for i in order if i != want]
    for i in order:
        if free(i):
            return i, None
    for i in order:
        if pictures(i):
            return i, pictures(i)[0]
    return None


def _auto_block(spec: dict) -> dict:
    """A figure block for a spec the model chose the subject of itself."""
    if spec.get("kind") == "trace":
        caption = spec.get("_caption") or (spec.get("_subject") or "").capitalize() or None
        wanted = clean_part_name(spec.get("_subject") or "") or spec["name"].removeprefix("live_")
        # The board sizes a dry run itself; these are only the block's nominal box.
        block = DiagramBlock(block="diagram", kind="figure", placement="full",
                             width=float(max(340, min(620, spec["cols"] * 58 + 20))),
                             height=float(spec["rows"] * 58 + 60), caption=caption, items=[], labels=[]).model_dump()
        block["glyph_wanted"] = wanted
        _apply(block, spec)
        return block
    anchors, names = spec["anchors"], spec.get("_names") or {}
    width, height = float(spec["width"]), float(spec["height"])
    labels = [
        {"text": names.get(a) or a.replace("_", " ").capitalize(), "x": width / 2, "y": height / 2, "part": a}
        for a in spec["defaults"] if a in anchors
    ]
    caption = spec.get("_caption") or (spec.get("_subject") or "").capitalize() or None
    block = DiagramBlock(block="diagram", kind="figure", placement="full", width=width, height=height,
                         caption=caption, items=[], labels=labels).model_dump()
    block["glyph_wanted"] = clean_part_name(spec.get("_subject") or "") or spec["name"].removeprefix("live_")
    _apply(block, spec)
    return block


# ── A dry run the teacher tells ───────────────────────────────────────────
#
# A dry run (or an idea explained in scenes) is a story of many steps, each
# with its own sentence. Dropped into an ordinary lesson step it loops on its
# own clock while the teacher talks about something else, and the scene often
# changes before the run is half done. So it gets a scene of its own: one
# lesson step per step of the run, the teacher's narration IS that step's
# sentence, and a ``play`` directive walks the board into that step while the
# voice says it. Voice and picture can no longer drift apart.

# Lesson steps one run may add. A longer run is told two steps per line.
NARRATED_MOST_STEPS = 20
_WORD = re.compile(r"[a-z][a-z0-9]{3,}")
_COMMON = frozenset("""this that with from have they their there them then than what when which while into
also will would about your more most some such each very just like make made over only other
these those were been being does done here step steps first next last same""".split())


def _words_of(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _COMMON}


def _scene_text(step: dict) -> str:
    parts = [str(step.get("narration") or ""), str(step.get("scene_title") or "")]
    for b in step.get("blocks") or []:
        if isinstance(b, dict):
            parts += [str(b.get("text") or ""), str(b.get("caption") or "")]
    return " ".join(parts)


def _home_scene(lesson: dict, spec: dict, want: object = None) -> int:
    """The scene a narrated run follows: the one at the step the model named,
    else the scene whose words it shares most, else the opening scene."""
    steps = lesson.get("steps") or []
    if isinstance(want, int) and 0 <= want < len(steps):
        return int(steps[want].get("scene") or 0)
    run = _words_of(" ".join([str(s.get("say") or "") for s in spec.get("steps") or []]
                             + [str(it.get("text") or "") for it in spec.get("items") or []]))
    shared: dict[int, int] = {}
    for step in steps:
        scene = int(step.get("scene") or 0)
        shared[scene] = shared.get(scene, 0) + len(run & _words_of(_scene_text(step)))
    best = max(shared, key=lambda k: (shared[k], -k), default=0)
    return best if shared.get(best) else (min(shared) if shared else 0)


def _narrated_steps(block: dict, scene: int, title: str) -> list[dict]:
    """Lesson steps that tell `block`'s dry run, one line per step of the run."""
    run = block["glyph_spec"]["steps"]
    group = max(1, math.ceil(len(run) / NARRATED_MOST_STEPS))
    out: list[dict] = []
    for start in range(0, len(run), group):
        chunk = run[start:start + group]
        said = " ".join(str(s.get("say") or "").strip() for s in chunk).strip()
        out.append({
            "narration": said or "Watch the board.", "blocks": [], "draws": [],
            "scene": scene, "scene_title": title,
            # Frame k of the run is the board after its k-th step.
            "animate": {"mode": "play", "state": f"step_{start + len(chunk)}"},
        })
    out[0]["blocks"] = [block]
    # The voice says each step, so the board does not write it out as well.
    block["glyph_spec"]["narrated"] = True
    return out


def _tell(lesson: dict, block: dict, after: int) -> int:
    """Give a dry-run block its own narrated scene right after scene `after`.
    Returns the new scene's number. Later scenes move up by one."""
    steps = lesson.setdefault("steps", [])
    spec = block["glyph_spec"]
    title = clip_title(block.get("caption") or spec.get("caption") or "Watch it work")
    scene = after + 1
    at = len(steps)
    for i, step in enumerate(steps):
        if int(step.get("scene") or 0) > after:
            at = min(at, i)
            step["scene"] = int(step.get("scene") or 0) + 1
    steps[at:at] = _narrated_steps(block, scene, title)
    lesson["scene_count"] = 1 + max(int(s.get("scene") or 0) for s in steps)
    return scene


def clip_title(text: str, most: int = 40) -> str:
    text = " ".join(str(text).split())
    if len(text) <= most:
        return text
    cut = text[:most].rsplit(" ", 1)[0]
    return cut or text[:most]


def _detach(lesson: dict, block: dict) -> int | None:
    """Take `block` off the step that holds it; returns that step's scene."""
    for step in lesson.get("steps") or []:
        blocks = step.get("blocks") or []
        for j, b in enumerate(blocks):
            if b is block:
                del blocks[j]
                return int(step.get("scene") or 0)
    return None


def _keep(block: dict, topic: str, source: str) -> str | None:
    """Save a finished figure for later reuse. Never raises."""
    from backend import config

    if not config.LIVE_FIGURE_DIR:
        return None
    from backend.live_figure_store import save_figure

    return save_figure(block, topic, source)


async def draw_figure_for_topic(topic: str, *, timeout: float) -> tuple[dict | None, str | None]:
    """Only the drawing: a moving figure block for `topic` and the id it was
    saved under, or ``(None, None)``. No lesson is generated. Never raises."""
    try:
        spec = await draw_live(None, topic, [], deadline=time.monotonic() + timeout)
        if spec is None:
            return None, None
        spec.pop("_more", None)
        block = _auto_block(spec)
        return block, _keep(block, topic, "studio")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[LIVE-GLYPH] studio drawing failed: %s", exc)
        return None, None


# A step that WRITES an example: a list of numbers, a reaction (an arrow after
# a formula), a fraction, or an equation in x. Numbers scattered through prose
# ("the first mid would be 27 (index 3)") are not one.
_STATES_EXAMPLE = re.compile(r"\d\s*,\s*\d+\s*,\s*\d|[A-Za-z)]\d*\s*->|\d\s*/\s*\d|\dx\b|\bx\s*[+\-=^]")
_ASKED_FOR = re.compile(r"\b(?:search(?:ing)?\s+for|for|find|target(?:\s+is|\s*=)?|key(?:\s+is|\s*=)?)\s+(?:the\s+)?(?:(?:number|value|element|item|key|target)\s+)?-?\d{1,4}\b", re.I)
_PLAIN = str.maketrans("₀₁₂₃₄₅₆₇₈₉⁄×−", "0123456789/x-")


def _library_run(lesson: dict, topic: str) -> dict | None:
    """The run the board can compute itself for this lesson's topic, on the
    LESSON'S OWN example when a step states one.

    ``trace_library.match(topic)`` alone runs a stock example: the teacher
    balances H2 + O2 while the board balances methane. So each step that
    writes numbers or a reaction is offered to the library together with the
    topic; the first that gives a full, clean run of its own wins, and the run
    is told after that step's scene. Otherwise the stock example. Never raises.
    """
    def checked(raw: dict | None, strict: bool) -> dict | None:
        if raw is None:
            return None
        spec, problems = live_trace.check_trace_spec(raw)
        if spec is None or any("on top of each other" in p for p in problems):
            return None
        # The lesson's example must make a run worth a scene: a search that
        # hits on its first probe, or anything else the checker faults, loses
        # to the stock example.
        if strict and (len(spec["steps"]) < 5 or any("too thin" not in p for p in problems)):
            return None
        spec["_rank"] = 2.0
        return spec

    try:
        stock = trace_library.match(topic)
        if stock is None:
            return None
        for i, step in enumerate(lesson.get("steps") or []):
            said = " ".join(str(step.get("narration") or "").split()).translate(_PLAIN).replace("→", "->")
            if not _STATES_EXAMPLE.search(said):
                continue
            own = trace_library.match(f"{topic}: {said[:300]}")
            if own is None or live_trace.public(own) == live_trace.public(stock):
                continue
            spec = checked(own, strict=True)
            if spec is None and _ASKED_FOR.search(said):
                # The teacher's own target made a run too short to watch (a
                # search that hits on its first probe): keep the teacher's
                # list and let the library pick a target worth searching for.
                again = trace_library.match(f"{topic}: {_ASKED_FOR.sub(' ', said)[:300]}")
                if again is not None and live_trace.public(again) != live_trace.public(stock):
                    spec = checked(again, strict=True)
            if spec is not None:
                spec["_step"] = i
                logger.info("[LIVE-GLYPH] %r: library run on the lesson's own example (step %d)", topic, i)
                return spec
        return checked(stock, strict=False)
    except Exception as exc:  # noqa: BLE001
        logger.info("[LIVE-GLYPH] library run skipped: %s", type(exc).__name__)
        return None


def _tell_runs(lesson: dict, spec: dict, topic: str) -> int:
    """Give a dry run, and any others chosen with it (``_more``), a narrated
    scene each. Returns how many were told."""
    runs = [spec] + [s for s in spec.pop("_more", []) if isinstance(s, dict) and s.get("kind") == "trace"]
    homes = [_home_scene(lesson, s, s.get("_step")) for s in runs]
    # Later scenes first, so telling one run does not move another's home;
    # two runs after the same scene keep the order they were chosen in.
    for i in sorted(range(len(runs)), key=lambda i: (-homes[i], -i)):
        block = _auto_block(runs[i])
        _keep(block, topic, "lesson_auto")
        scene = _tell(lesson, block, homes[i])
        logger.info("[LIVE-GLYPH] auto drew %r: dry run of %d steps, told as scene %d",
                    block["glyph_wanted"], len(block["glyph_spec"]["steps"]), scene)
    return len(runs)


async def _attach_runs(lesson: dict, topic: str, deadline: float) -> int:
    """Dry runs for a lesson that already has its picture.

    A lesson on the pendulum shows the pendulum and still works a period out
    by hand; one on acids draws the flask and still balances an equation. The
    picture moves already, so nothing is DRAWN here: only a procedure the
    board can run itself (the library, or a tool the choosing call names) is
    added, each as a narrated scene. Never raises."""
    steps = lesson.get("steps") or []
    if not steps or not LIVE_GLYPH_TOOLS:
        return 0
    try:
        spec = _library_run(lesson, topic)
        if spec is None:
            spec, _choice = await _choose(None, topic, deadline, steps)
        if spec is None or spec.get("kind") != "trace":
            return 0
        # The lesson's figure already is the explanation of the idea; a second
        # one in boxes would only say it again. Procedures are what is missing.
        runs = [r for r in [spec, *spec.pop("_more", [])] if not str(r.get("name") or "").endswith("concept")]
        if not runs:
            return 0
        if len(runs) > 1:
            runs[0]["_more"] = runs[1:]
        return _tell_runs(lesson, runs[0], topic)
    except Exception as exc:  # noqa: BLE001
        logger.info("[LIVE-GLYPH] no dry runs added: %s", " ".join(str(exc).split())[:140] or type(exc).__name__)
        return 0


def _stock_figure(lesson: dict, topic: str) -> bool:
    """Put the library's own moving figure on a lesson whose TOPIC names one
    and which shows none ("simple pendulum and its time period" drawn as a
    flow chart of words). No model call. Returns True when a figure was added."""
    try:
        from backend.lesson_generator import _scene_glyph, parse_blocks

        glyph = _scene_glyph([topic])
        if not glyph:
            return False
        steps = lesson.get("steps") or []
        word = glyph.replace("_", " ")
        want = next((i for i, s in enumerate(steps) if word in str(s.get("narration") or "").lower()), None)
        slot = _slot(lesson, want)
        if slot is None:
            return False
        index, replace = slot
        parsed = [b for b in parse_blocks({"block": "diagram", "kind": "figure", "glyph": glyph, "placement": "full",
                                           "caption": word.capitalize(), "labels": []}) if b.block == "diagram"]
        if not parsed:
            return False
        block = parsed[0].model_dump()
        blocks = steps[index].setdefault("blocks", [])
        if replace is None:
            blocks.append(block)
        else:
            blocks[replace] = block
        logger.info("[LIVE-GLYPH] the topic names a figure the library has: %r put on step %d", glyph, index)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.info("[LIVE-GLYPH] no stock figure: %s", type(exc).__name__)
        return False


async def _attach_auto(lesson: dict, topic: str, deadline: float) -> int:
    """The lesson came back with nothing that moves: choose and draw one."""
    steps = lesson.get("steps") or []
    if not steps:
        return 0
    spec = _library_run(lesson, topic) or await draw_live(None, topic, [], deadline=deadline, steps=steps)
    if spec is None or ("motion" not in spec and spec.get("kind") != "trace"):
        # A still drawing nobody asked for is not worth a diagram slot.
        return 0
    if spec.get("kind") == "trace":
        return _tell_runs(lesson, spec, topic)
    slot = _slot(lesson, spec.get("_step"))
    if slot is None:
        return 0
    index, replace = slot
    block = _auto_block(spec)
    _keep(block, topic, "lesson_auto")
    blocks = steps[index].setdefault("blocks", [])
    if replace is None:
        blocks.append(block)
    else:
        blocks[replace] = block
    drawn = block["glyph_spec"]
    logger.info("[LIVE-GLYPH] auto drew %r for step %d (%s): %s",
                block["glyph_wanted"], index, "replacing a picture" if replace is not None else "added",
                f"dry run, {len(drawn['steps'])} steps" if drawn.get("kind") == "trace"
                else f"{len(drawn['shapes'])} shapes, {len(drawn['motion']['motions'])} motions")
    return 1


# ── A diagram the teacher talks through comes before the talk ─────────────
#
# On the board a typed diagram lights the member being talked about
# (frontend board/rigs/walk.ts reads each step's narration). Models often
# explain the stages first and show the flow chart last ("the diagram below
# sums these up"): by then there is nothing left to light. Such a diagram is
# moved to the front of its scene, so it stands there while its stages are
# told and each lights in turn.

_MEMBER_FIELDS = {"flow": ("stages", "text"), "cycle": ("nodes", "text"), "timeline": ("events", "text"),
                  "stack": ("layers", "text"), "picture": ("tiles", "text"), "compare": ("columns", "header"),
                  "groups": ("groups", "text"), "bars": ("bars", "text")}
_SHORT_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _stems(text: str) -> set[str]:
    """Meaningful words, stemmed the way the board stems them (walkWords)."""
    out = set()
    for raw in _SHORT_WORD.findall(str(text).lower()):
        if len(raw) < 3 or raw in _COMMON or raw in ("and", "the", "for", "are", "but", "not", "you", "all", "can"):
            continue
        out.add(raw[:5] if len(raw) > 5 else raw.rstrip("s") if raw.endswith("s") else raw)
    return out


def _members(block: dict) -> list[set[str]]:
    """Each member's own stems (words no other member shares)."""
    field = _MEMBER_FIELDS.get(str(block.get("kind")))
    if not field:
        return []
    names = []
    for entry in block.get(field[0]) or []:
        names.append(_stems(entry.get(field[1], "") if isinstance(entry, dict) else entry))
    shared: dict[str, int] = {}
    for name in names:
        for w in name:
            shared[w] = shared.get(w, 0) + 1
    return [{w for w in name if shared[w] == 1} for name in names]


def _named(members: list[set[str]], said: str) -> set[int]:
    """Members a sentence names: at least half of a member's own words."""
    heard = _stems(said)
    return {i for i, own in enumerate(members) if own and len(own & heard) * 2 >= len(own)}


def lead_with_diagrams(lesson: dict) -> int:
    """Move each typed diagram that is shown AFTER its members were told to
    the first step of its scene. Returns how many moved. Never raises."""
    moved = 0
    try:
        steps = lesson.get("steps") or []
        first_of: dict[object, int] = {}
        for i, step in enumerate(steps):
            first_of.setdefault(step.get("scene"), i)
        for j, step in enumerate(steps):
            start = first_of[step.get("scene")]
            if j == start or step.get("animate"):
                continue
            for block in list(step.get("blocks") or []):
                if not _is_diagram(block):
                    continue
                members = _members(block)
                if len(members) < 2:
                    continue
                before: set[int] = set()
                for k in range(start, j):
                    before |= _named(members, steps[k].get("narration") or "")
                after: set[int] = set()
                for k in range(j + 1, len(steps)):
                    if steps[k].get("scene") != step.get("scene"):
                        break
                    after |= _named(members, steps[k].get("narration") or "")
                if len(before) >= 2 and len(before) > len(after):
                    step["blocks"].remove(block)
                    steps[start].setdefault("blocks", []).append(block)
                    moved += 1
                    logger.info("[LIVE-GLYPH] %s %r moved to the front of its scene: %d of its %d members are told "
                                "before it was shown", block.get("kind"), block.get("caption") or "",
                                len(before), len(members))
    except Exception as exc:  # noqa: BLE001
        logger.info("[LIVE-GLYPH] diagrams left where they were: %s", type(exc).__name__)
    return moved


async def attach_live_glyphs(lesson: dict, topic: str) -> int:
    """Give this lesson figures that move, in place. Returns how many were
    attached. Never raises.

    A figure the lesson asked for and the library lacks is drawn for it. A
    lesson with no figure at all gets one chosen from what the teacher says
    (auto mode), so motion does not depend on the lesson model thinking of it.
    """
    lead_with_diagrams(lesson)
    if not LIVE_GLYPH_ENABLED:
        return 0
    try:
        started = time.monotonic()
        deadline = started + LIVE_GLYPH_TIMEOUT
        blocks = _wanting(lesson)[:LIVE_GLYPH_MAX_PER_LESSON]
        if not blocks:
            if not LIVE_GLYPH_AUTO:
                return 0
            stocked = 0 if _has_figure(lesson) else int(_stock_figure(lesson, topic))
            if _has_figure(lesson):
                count = stocked + await _attach_runs(lesson, topic, deadline)
                logger.info("[LIVE-GLYPH] runs beside the lesson's figure: %d in %.1fs",
                            count, time.monotonic() - started)
                return count
            count = await _attach_auto(lesson, topic, deadline)
            logger.info("[LIVE-GLYPH] auto: %d figure in %.1fs", count, time.monotonic() - started)
            return count

        async def one(block: dict) -> bool:
            subject = str(block.get("glyph_wanted") or block["caption"]).replace("_", " ")
            labels = [str(l.get("text")) for l in block.get("labels") or [] if l.get("text")]
            spec = await draw_live(subject, topic, labels, deadline=deadline)
            if spec is None:
                return False
            _apply(block, spec)
            _keep(block, topic, "lesson")
            if spec.get("kind") == "trace":
                runs.append(block)
                logger.info("[LIVE-GLYPH] drew %r: dry run, %d steps", subject, len(spec["steps"]))
            else:
                logger.info("[LIVE-GLYPH] drew %r: %d shapes, %s", subject, len(spec["shapes"]),
                            f"{len(spec['motion']['motions'])} motions" if "motion" in spec else "still")
            return True

        runs: list[dict] = []
        done = await asyncio.gather(*(one(b) for b in blocks), return_exceptions=True)
        count = sum(1 for d in done if d is True)
        for block in runs:
            # Off its old step and into a scene the teacher narrates step by step.
            home = _detach(lesson, block)
            if home is not None:
                _tell(lesson, block, home)
        logger.info("[LIVE-GLYPH] %d of %d figures drawn in %.1fs", count, len(blocks), time.monotonic() - started)
        if LIVE_GLYPH_AUTO and not runs and deadline - time.monotonic() > _CHOOSE_NEEDS:
            # The figures are objects; a procedure the lesson works through
            # still deserves its dry run if there is time left to choose one.
            count += await _attach_runs(lesson, topic, deadline)
        return count
    except Exception as exc:  # noqa: BLE001 - never fail a lesson over a figure
        logger.warning("[LIVE-GLYPH] skipped: %s", exc)
        return 0
