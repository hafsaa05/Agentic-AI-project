"""Give glyphs motion: author, check and review a motion spec for each one.

Why this exists
---------------
A still picture of a pendulum teaches less than one that swings. The board can
drive any glyph whose parts are named and given motions from a small fixed
vocabulary (``frontend/src/board/rigs/motionSpec.ts``). This pipeline writes
those motion specs, with the same discipline as the art pipeline next door
(``glyph_synth.py``): a model proposes, the board's OWN code checks, a vision
critic judges what actually rendered, and failures feed back into the next try.

    author  -> a motion spec naming primitives by index, written while looking
               at the glyph with every primitive's index printed on it
    check   -> the board's compiler and motion-containment audit, via node
    render  -> four phases side by side, as a student would see them move
    critic  -> does what moves make physical sense for THIS object? Is anything
               torn apart, detached, or turning about the wrong point?

Two callers:

- existing art (``--all`` / ``--names``): writes overlays to
  ``frontend/src/board/glyphs/motions/<name>.json``, which the registry picks
  up at build time. That is how every shipped glyph gets moving.
- new art (``animate_spec``): ``glyph_synth.synthesize`` calls this after a
  drawing passes, and folds the motion INTO the spec (``part`` on shapes plus a
  ``motion`` block), so a glyph synthesised for a brand-new topic arrives on the
  board already moving, with no code change and no deploy.

A glyph the critic will not pass after every attempt still gets motion: the
last spec the board's checks accepted, or failing that a conservative fallback
(flowing arrows, a gentle fade) that cannot tear anything apart. Every glyph
moves; the report says which ones a person should look at.

Usage
-----
    python -m backend.glyph_animate --all
    python -m backend.glyph_animate --names pendulum gear_train --attempts 3
    python -m backend.glyph_animate --all --redo        # replace existing overlays
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import pathlib
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from backend.glyph_synth import DRAFTS as SPEC_DRAFTS
from backend.glyph_synth import FRONTEND, _client, _json_call, shoot_html

logger = logging.getLogger(__name__)

GLYPHS = FRONTEND / "src" / "board" / "glyphs"
MOTIONS = GLYPHS / "motions"
WORK = MOTIONS / "_work"
CATALOG = WORK / "catalog"
DRAFTS = WORK / "drafts"
RESULTS = WORK / "results.json"

# One worker per API key is the ceiling worth having: more threads only queue
# behind the same per-minute quota.
WORKERS = 3

MOTION_TYPES = ("rotate", "swing", "slide", "travel", "link", "pulse", "flow", "flash", "highlight", "fade")

VOCABULARY = """
rotate    {"part":P,"type":"rotate","pivot":[x,y],"turns":1}   whole turns per cycle; negative = anticlockwise.
          Wheels, gears, rotors, turbines, fans, pulleys; a planet or electron ORBITING (pivot = what it orbits).
swing     {"part":P,"type":"swing","pivot":[x,y],"amp":20,"bias":0}  rocks about pivot, amp degrees either side (2-60).
          "bias" (-90..90) = degrees from the DRAWN position to the CENTRE of the swing: a pendulum drawn hanging
          30 deg to the right of vertical needs bias -30 so it swings about the vertical. Positive = clockwise.
          Pendulums, levers, see-saws, valves flapping, limbs, a needle.
slide     {"part":P,"type":"slide","by":[dx,dy]}               glides out by [dx,dy] and back.
          Pistons, plungers, plates, tides, molecules diffusing, a block on a slope, a magnet approaching a coil.
travel    {"part":P,"type":"travel","path":[[x,y],[x,y],[x,y]]}   carried along a smooth curve through the points (2-24).
          path[0] MUST be the part's own centre as drawn. End where it starts and it loops for ever (an electron
          round its shell, a blood cell round a circuit, a planet on an ellipse); leave it open and it runs
          forward, fades and restarts (a projectile, a raindrop, a molecule crossing a membrane).
link      {"part":P,"type":"link","from":A,"to":B}             P is ONE line/arrow whose first end stays pinned to moving
          part A and whose second end stays pinned to moving part B, stretching and turning to follow. Omit
          "from" or "to" for an end fixed to the frame. A connecting rod between a crank pin and a piston, a
          spring between a wall and a block, a string between a pulley and a load. A and B must not be links.
pulse     {"part":P,"type":"pulse","pivot":[x,y],"amp":0.08}   swells and relaxes about pivot, amp a scale fraction (0.02-0.3).
          Heartbeat, lungs breathing, a cell, a star, a sound source, a balloon.
flow      {"part":P,"type":"flow","speed":4}                   dashes march along the stroke, in its DRAWING direction (1-8).
          Blood, current, water, air, light rays, heat, signals, and every arrow of a process or cycle.
flash     {"part":P,"type":"flash"}                            blinks; with "states" it flares only in those stages.
          Sparks, light, lightning, nerve impulses, a reaction.
highlight {"part":P,"type":"highlight","states":[...]}        full strength in those stages, dimmed otherwise (needs states).
fade      {"part":P,"type":"fade"}                             breathes gently in and out.
          Fields, glows, gases, vapour, an aura.
Optional on ANY motion: "states":[...] (runs only in those stages), "offset":0-0.99 (stagger copies of one
motion so they do not move in lockstep), "cycles":1-6 (repeats per cycle, or per stage when it has states).
""".strip()

RULES = """
1. ANIMATE WHAT REALLY MOVES, THE WAY IT REALLY MOVES. Physics first. A pendulum swings about the top of its
   string. A gear turns about its OWN centre; meshing gears turn in OPPOSITE directions. Blood, current and
   water flow along their real direction. A flow runs in the drawing direction of its stroke: on an arrow,
   tail to head.
2. A MOVING THING MOVES WHOLE. Put every primitive that belongs to it in its part: a wheel's rim, spokes and
   hub together; a pendulum's string AND bob together. A thing split across parts tears apart on screen.
   Never put one index in two parts.
3. THE FRAME STAYS STILL. Supports, bases, casings, ground and backgrounds are in no part.
4. EVERY DIAGRAM MOVES. Things that do not physically move (a cell, a molecule, rock layers, an organ cut
   open) still get gentle MEANINGFUL motion: flow along every arrow and pathway, pulse on living or active
   bodies, fade on fields and glows, flash on energy release.
5. STAY IN THE BOX. Nothing may leave 0..width x 0..height at any moment. A part 20px from an edge may slide
   at most ~10px toward it. A part rotating about a pivot sweeps a full circle around it: check the far corner.
   Pulse grows a part about its pivot: a body that already fills the canvas gets a tiny amp (0.02-0.04).
6. PIVOTS ARE EXACT. Use the numbers in the table: a wheel's pivot is its circle's centre, a lever's is its
   fulcrum, a hinge's is the hinge point.
7. STAGES ONLY FOR PROCESSES. If the object IS a staged process or cycle (engine strokes, systole/diastole,
   mitosis phases, water cycle, moon phases, a life cycle), give 2-6 snake_case "states" in order and use
   "states" on motions so each stage visibly differs (the part doing the work moves or lights up in its
   stage). A plain machine or object gets NO states; it simply loops.
8. PERIOD in seconds per cycle, 2-8, the pace that reads well while a teacher talks: heart ~2, pendulum ~2.5,
   gears ~4, staged cycles ~8.
9. TEXT NEVER MOVES. Leave type "text" primitives out of every part.
10. 3-16 motions. Name parts after the real component, snake_case.
""".strip()


def _humanize(name: str) -> str:
    return name.replace("_", " ")


def _table(catalog: dict) -> str:
    """One compact line per primitive: index, type, role, bbox, and its key geometry."""
    lines = []
    for it in catalog["items"]:
        extra = ""
        if "center" in it:
            extra = f" center={it['center']} r={it['r']}"
        elif "from" in it:
            extra = f" from={it['from']} to={it['to']}"
        elif "text" in it:
            extra = f' text="{it["text"]}"'
        lines.append(f"{it['i']:>3} {it['type']:<7} {str(it.get('role')):<9} "
                     f"{'filled' if it.get('filled') else 'stroke':<6} bbox={it['bbox']}{extra}")
    return "\n".join(lines)


def author(catalog: dict, image: bytes, feedback: str = "", previous: bytes | None = None) -> dict:
    """Ask for a motion spec for one glyph, looking at its indexed render.

    Always shown the INDEXED render, never the last attempt's frames: the index
    numbers are what let the model name the right primitives, and a retry is
    exactly when it needs them. `previous` is accepted for symmetry with the
    art pipeline and deliberately unused; the critic's words carry the fix.
    """
    del previous
    name = catalog["name"]
    correction = f"""
YOUR PREVIOUS MOTION WAS REJECTED. Fix exactly this and keep what already worked:
{feedback}
""" if feedback else ""
    spec = _json_call(_client(), f"""You are animating an existing teaching diagram so that it moves like the real thing
on a classroom whiteboard, while a teacher explains it.

OBJECT: {_humanize(name)}
CANVAS: width {catalog['width']}, height {catalog['height']}. Origin top-left, y grows DOWN.
The attached image is the diagram with every primitive's INDEX printed in red at its centre.

PRIMITIVES (index, type, colour role, filled/stroke, bounding box [x0,y0,x1,y1], key geometry):
{_table(catalog)}

NAMED POINTS ON THE PARTS (anchors): {json.dumps(catalog['anchors'])}
{correction}
Return ONLY a JSON object:
{{
  "period": seconds per cycle,
  "states": [{{"name":"snake_case","aliases":["other_names"]}}, ...]   <- ONLY for a staged process (rule 7)
  "parts": {{"part_name": [indices], ...}},
  "motions": [ motion objects ]
}}

MOTION TYPES, the only ones that exist (P is a part name from "parts"):
{VOCABULARY}

RULES, each one a real way an animation goes wrong:
{RULES}

Output JSON only.""", image)
    if isinstance(spec, dict):
        spec.pop("name", None)
    return spec


def critique(name: str, spec: dict, strip: bytes) -> dict:
    """Judge four rendered phases of the motion, not the spec."""
    summary = "; ".join(f"{m.get('part')}: {m.get('type')}" for m in spec.get("motions", []))
    states = [s.get("name") for s in spec.get("states", []) or []]
    verdict = _json_call(_client(), f"""These are four frames (phases 0, 0.25, 0.5, 0.75 of one cycle) of an animated
teaching diagram of: {_humanize(name)}.
Intended motions: {summary}.{f" Stages: {states}." if states else ""}
Moving dashes on lines are intentional: they show flow.

Judge ONLY what changes between the frames.
- Does what moves make physical sense for {_humanize(name)}, moving the way the real thing does?
- Is any object TORN APART: half of one thing moving while the rest of it stays put, or pieces separating
  that should stay joined?
- Does anything turn about the wrong point, fly off, or leave the frame?
- Is there visible change between frames at all?

Return JSON:
{{"verdict":"pass" or "fail","problems":["what is wrong, concretely"],"fixes":["which part to change and how"]}}

Pass a plausible, readable animation even if it is simple. Fail it only for a real problem a student would
notice: torn objects, wrong physics, nothing moving, or parts leaving the frame.""", strip)
    return {
        "passed": str(verdict.get("verdict", "")).lower() == "pass",
        "problems": verdict.get("problems", []) or [],
        "fixes": verdict.get("fixes", []) or [],
    }


# ── Fallback ──────────────────────────────────────────────────────────────

def fallback_motion(catalog: dict) -> dict:
    """A conservative motion that cannot tear anything apart or leave the box.

    Arrows flow; failing that, energy and highlight shapes fade; failing that,
    the single largest filled body fades. Fade and flow never move geometry,
    so this always passes the board's checks.
    """
    items = [it for it in catalog["items"] if it["type"] != "text" and it.get("bbox")]
    arrows = [it["i"] for it in items if it["type"] == "arrow"]
    glow = [it["i"] for it in items if it.get("role") in ("energy", "highlight")]
    parts: dict[str, list[int]] = {}
    motions: list[dict] = []
    for n, i in enumerate(arrows[:8]):
        parts[f"flow_{n}"] = [i]
        motions.append({"part": f"flow_{n}", "type": "flow", "speed": 3})
    if glow:
        parts["glow"] = [i for i in glow if i not in arrows]
        if parts["glow"]:
            motions.append({"part": "glow", "type": "fade"})
        else:
            parts.pop("glow")
    if not motions:
        def area(it: dict) -> float:
            x0, y0, x1, y1 = it["bbox"]
            return (x1 - x0) * (y1 - y0)
        filled = sorted((it for it in items if it.get("filled")), key=area, reverse=True) or sorted(items, key=area, reverse=True)
        parts["body"] = [filled[0]["i"]]
        motions.append({"part": "body", "type": "fade"})
    return {"period": 4, "parts": parts, "motions": motions, "_note": "fallback: no reviewed motion"}


# ── The node bridge ───────────────────────────────────────────────────────

def _npm(script: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["npm", "run", script, "--silent"],
        cwd=FRONTEND, capture_output=True, text=True, shell=(sys.platform == "win32"),
    )


def run_catalog() -> list[dict]:
    proc = _npm("glyphs:catalog")
    index = CATALOG / "_index.json"
    if not index.exists():
        raise SystemExit(f"catalog did not run: {proc.stderr[-400:] or proc.stdout[-400:]}")
    return json.loads(index.read_text(encoding="utf-8"))


def check_drafts() -> dict[str, dict]:
    """Run the board's motion checks on every draft; report by name."""
    report_path = DRAFTS / "_report.json"
    report_path.unlink(missing_ok=True)
    proc = _npm("glyphs:motion")
    if not report_path.exists():
        raise RuntimeError(f"motion checker did not run: {proc.stderr[-400:] or proc.stdout[-400:]}")
    return {r["name"]: r for r in json.loads(report_path.read_text(encoding="utf-8"))}


def _shoot(page: pathlib.Path) -> bytes:
    return shoot_html(page, page.with_suffix(".png"))


# ── The loop, for existing art ────────────────────────────────────────────

def _load_results() -> dict:
    if RESULTS.exists():
        return json.loads(RESULTS.read_text(encoding="utf-8"))
    return {}


def _save_results(results: dict) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(results, indent=2), encoding="utf-8")


def _publish(name: str, spec: dict) -> None:
    MOTIONS.mkdir(parents=True, exist_ok=True)
    (MOTIONS / f"{name}.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")


def animate_glyphs(names: list[str], attempts: int = 3) -> dict:
    """Author, check and review motion for each glyph, in lockstep rounds.

    Rounds rather than one glyph at a time: the node checker and the browser
    each cost seconds to start, so every pending glyph is authored (in
    parallel), then checked in ONE node run, then rendered and judged.
    """
    DRAFTS.mkdir(parents=True, exist_ok=True)
    results = _load_results()
    catalogs = {n: json.loads((CATALOG / f"{n}.json").read_text(encoding="utf-8")) for n in names}
    images = {n: _shoot(CATALOG / f"{n}.html") for n in names}

    feedback: dict[str, str] = {n: "" for n in names}
    last_render: dict[str, bytes | None] = {n: None for n in names}
    best_valid: dict[str, dict] = {}
    pending = list(names)

    for attempt in range(1, attempts + 1):
        if not pending:
            break
        print(f"\n== round {attempt}/{attempts}: {len(pending)} glyphs", flush=True)
        for stale in DRAFTS.glob("*.json"):
            if not stale.name.startswith("_"):
                stale.unlink()

        def _author(n: str) -> tuple[str, dict | None, str]:
            try:
                return n, author(catalogs[n], images[n], feedback[n], last_render[n]), ""
            except Exception as exc:  # noqa: BLE001 - one glyph's failure must not stop the batch
                return n, None, str(exc)[:300]

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            authored = list(pool.map(_author, pending))
        specs: dict[str, dict] = {}
        for n, spec, err in authored:
            if spec is None or not isinstance(spec, dict):
                feedback[n] = f"Your previous output was not usable JSON: {err}"
                print(f"   {n:<28} author failed: {err[:90]}", flush=True)
                continue
            specs[n] = spec
            (DRAFTS / f"{n}.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")

        report = check_drafts() if specs else {}
        valid: list[str] = []
        for n in specs:
            r = report.get(n, {"ok": False, "problems": ["checker produced no entry"]})
            if r["ok"]:
                # The checker repairs and fits in place; the file is the truth now.
                specs[n] = json.loads((DRAFTS / f"{n}.json").read_text(encoding="utf-8"))
                valid.append(n)
                best_valid[n] = specs[n]
            else:
                feedback[n] = ("The board's checks rejected your motion. Fix ONLY these:\n"
                               + "\n".join(f"- {p}" for p in r["problems"][:12]))
                print(f"   {n:<28} check: {r['problems'][0][:100]}", flush=True)

        def _judge(n: str) -> tuple[str, dict]:
            try:
                strip = _shoot(DRAFTS / f"{n}.strip.html")
                last_render[n] = strip
                return n, critique(n, specs[n], strip)
            except Exception as exc:  # noqa: BLE001 - a lost review must not lose the motion
                return n, {"passed": False, "problems": [f"critic unavailable: {str(exc)[:160]}"], "fixes": [],
                           "unavailable": True}

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            verdicts = dict(pool.map(_judge, valid))

        still: list[str] = []
        for n in pending:
            v = verdicts.get(n)
            if v and v["passed"]:
                _publish(n, specs[n])
                results[n] = {"status": "passed", "attempt": attempt, "motions": len(specs[n]["motions"]),
                              "states": [s["name"] for s in specs[n].get("states", []) or []]}
                print(f"   {n:<28} PASS ({len(specs[n]['motions'])} motions)", flush=True)
            else:
                if v:
                    feedback[n] = "\n".join(
                        [f"- PROBLEM a student would see: {p}" for p in v["problems"]]
                        + [f"- {f}" for f in v["fixes"]])
                    print(f"   {n:<28} critic: {(v['problems'] or ['fail'])[0][:100]}", flush=True)
                still.append(n)
        pending = still
        _save_results(results)

    for n in pending:
        if n in best_valid:
            spec = {**best_valid[n], "_note": "critic did not pass this motion; checked by the board only"}
            results[n] = {"status": "unreviewed", "motions": len(spec["motions"])}
        else:
            spec = fallback_motion(catalogs[n])
            results[n] = {"status": "fallback", "motions": len(spec["motions"])}
        _publish(n, spec)
        print(f"   {n:<28} {results[n]['status'].upper()}", flush=True)
    _save_results(results)

    # A fallback is written without a check run; confirm the whole set compiles.
    final = check_all_published(names)
    for n, problem in final.items():
        print(f"   {n:<28} published motion failed the board: {problem[:100]} — using fallback", flush=True)
        _publish(n, fallback_motion(catalogs[n]))
        results[n] = {"status": "fallback", "motions": 1}
    _save_results(results)
    return results


def check_all_published(names: list[str]) -> dict[str, str]:
    """Re-check published overlays through the drafts checker; name -> first problem."""
    for stale in DRAFTS.glob("*"):
        if stale.is_file() and not stale.name.startswith("_"):
            stale.unlink()
    for n in names:
        src = MOTIONS / f"{n}.json"
        if src.exists():
            (DRAFTS / f"{n}.json").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    report = check_drafts()
    return {n: (r["problems"] or ["unknown"])[0] for n, r in report.items() if not r["ok"]}


# ── New art: motion folded into a synthesised spec ────────────────────────

def _shape_bbox(shape: dict) -> list[float] | None:
    """Rough bbox of one spec shape, enough for the author's table."""
    op = shape.get("op")
    pts: list[list[float]] = []
    if op in ("blob", "curve", "poly", "tube"):
        pts = list(shape.get("points") or [])
        pad = (shape.get("width") or 0) / 2
        if not pts:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return [min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad]
    if op in ("circle", "dot", "arc", "wedge"):
        (x, y), r = shape.get("at", [0, 0]), shape.get("r", 0)
        return [x - r, y - r, x + r, y + r]
    if op == "lobe":
        (x, y), (t, rr, b, ll) = shape.get("at", [0, 0]), shape.get("r", [0, 0, 0, 0])
        return [x - ll, y - t, x + rr, y + b]
    if op == "ellipse":
        (x, y), (rx, ry) = shape.get("at", [0, 0]), shape.get("r", [0, 0])
        return [x - rx, y - ry, x + rx, y + ry]
    if op == "rect":
        (x, y), (w, h) = shape.get("at", [0, 0]), shape.get("size", [0, 0])
        return [x, y, x + w, y + h]
    if op in ("line", "arrow"):
        (x0, y0), (x1, y1) = shape.get("from", [0, 0]), shape.get("to", [0, 0])
        return [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]
    if op == "zigzag":
        return [shape.get("from", 0), shape.get("y", 0) - shape.get("amp", 0),
                shape.get("to", 0), shape.get("y", 0) + shape.get("amp", 0)]
    return None


def spec_catalog(spec: dict) -> dict:
    """The author's catalog for a synthesised spec: shapes ARE the primitives."""
    items = []
    for i, s in enumerate(spec["shapes"]):
        b = _shape_bbox(s)
        it = {"i": i, "type": "arrow" if s.get("op") == "arrow" else s.get("op"), "role": s.get("role"),
              "filled": bool(s.get("fill")), "bbox": [round(v, 1) for v in b] if b else None}
        if s.get("op") in ("circle", "dot"):
            it.update(center=s.get("at"), r=s.get("r"))
        if s.get("op") in ("line", "arrow"):
            it.update({"from": s.get("from"), "to": s.get("to")})
        items.append(it)
    return {"name": spec["name"], "width": spec["width"], "height": spec["height"],
            "anchors": spec.get("anchors", {}), "items": items}


def fold_motion(spec: dict, motion: dict) -> dict:
    """Inline an index-based motion spec into a glyph spec: `part` on shapes."""
    out = json.loads(json.dumps(spec))
    for shape in out["shapes"]:
        shape.pop("part", None)
    for part, indices in (motion.get("parts") or {}).items():
        for i in indices:
            if isinstance(i, int) and 0 <= i < len(out["shapes"]):
                out["shapes"][i]["part"] = part
    block = {k: v for k, v in motion.items() if k in ("period", "states", "motions", "anchor_parts")}
    out["motion"] = block
    return out


def animate_spec(spec: dict, audit_fn, attempts: int = 3) -> dict:
    """Return `spec` with motion folded in, checked by the board and reviewed.

    `audit_fn(name, spec) -> report` is glyph_synth.audit: it writes the draft,
    runs the board's compiler (which now compiles the motion and audits it at
    every phase) and returns the report. Falls back to a conservative motion,
    and finally to the still spec, so a good drawing is never lost to its
    animation.
    """
    name = spec["name"]
    catalog = spec_catalog(spec)
    image = shoot_html(SPEC_DRAFTS / f"{name}.indexed.html", SPEC_DRAFTS / f"{name}.indexed.png")
    feedback = ""
    previous: bytes | None = None
    best: dict | None = None
    for attempt in range(1, attempts + 1):
        try:
            motion = author(catalog, image, feedback, previous)
        except Exception as exc:  # noqa: BLE001
            feedback = f"Your previous output was not usable JSON: {str(exc)[:200]}"
            continue
        candidate = fold_motion(spec, motion)
        report = audit_fn(name, candidate)
        gates = report.get("problems", []) + report.get("violations", [])
        if gates:
            feedback = "The board's checks rejected your motion. Fix ONLY these:\n" + "\n".join(f"- {g}" for g in gates[:12])
            print(f"     motion {attempt}: {gates[0][:100]}")
            continue
        best = candidate
        strip = shoot_html(SPEC_DRAFTS / f"{name}.strip.html", SPEC_DRAFTS / f"{name}.strip.png")
        previous = strip
        try:
            verdict = critique(name, motion, strip)
        except Exception as exc:  # noqa: BLE001 - keep the checked motion
            print(f"     motion critic unavailable ({str(exc)[:60]}) — keeping checked motion")
            return candidate
        if verdict["passed"]:
            print(f"     motion  = pass ({len(motion.get('motions', []))} motions)")
            return candidate
        feedback = "\n".join([f"- PROBLEM: {p}" for p in verdict["problems"]] + [f"- {f}" for f in verdict["fixes"]])
        print(f"     motion {attempt}: critic — {(verdict['problems'] or ['fail'])[0][:90]}")
    if best:
        return best
    fallback = fold_motion(spec, fallback_motion(catalog))
    report = audit_fn(name, fallback)
    if not (report.get("problems") or report.get("violations")):
        return fallback
    # Last resort: the still drawing, re-audited so the draft on disk is it.
    audit_fn(name, spec)
    return spec


# ── CLI ───────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true", help="every offered glyph without motion")
    parser.add_argument("--names", nargs="*", default=[], help="specific glyphs")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--redo", action="store_true", help="replace overlays that already exist")
    parser.add_argument("--batch", type=int, default=12, help="glyphs per lockstep batch")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    index = run_catalog()
    hand = {e["name"] for e in index if e["hand"]}
    if args.names:
        names = [n for n in args.names if n not in hand]
    elif args.all:
        names = [e["name"] for e in index if e["name"] not in hand
                 and (args.redo or not (MOTIONS / f"{e['name']}.json").exists())]
    else:
        parser.error("give --all or --names")

    print(f"animating {len(names)} glyphs", flush=True)
    started = time.time()
    results: dict = {}
    for start in range(0, len(names), args.batch):
        chunk = names[start:start + args.batch]
        print(f"\n### batch {start // args.batch + 1}/{math.ceil(len(names) / args.batch)}", flush=True)
        results.update(animate_glyphs(chunk, attempts=args.attempts))

    counts: dict[str, int] = {}
    for n in names:
        status = results.get(n, {}).get("status", "missing")
        counts[status] = counts.get(status, 0) + 1
    print(f"\ndone in {time.time() - started:.0f}s: {counts}")
    print(f"results: {RESULTS}")


if __name__ == "__main__":
    main()
