"""Synthesise a stock glyph for an object the board cannot draw yet.

Why this exists
---------------
The glyph library is finite, and a lesson about something outside it falls back
to the model hand-placing primitives. Asked for a CVT that way, it produced two
plain circles and a belt: geometrically flawless, and a picture of a bicycle
chainring. It passed every gate the board has, because the Board Contract checks
CONTAINMENT and OVERLAP — it has no idea what the drawing is meant to be.

So this pipeline adds the gate that was missing. A glyph is a static asset, and
generating one belongs off the request path where it can be checked properly and
cached forever:

    brief  -> what makes this object THIS object, and what a bad drawing of it
              would be mistaken for
    draw   -> a declarative spec, restricted to the shape vocabulary in
              board/glyphs/spec.ts. Never code.
    audit  -> the board's OWN auditor, via the node bridge, pre-repair
    render -> rasterise so the critic sees what a student would see
    critic -> vision check against the brief, and explicitly: could this be
              mistaken for one of the confusables?

Failing any gate feeds the reason back into the next drawing attempt. Output is
a DRAFT plus a PNG for a human to accept — nothing auto-registers, because a
plausible-but-wrong picture teaches confidently and is worse than none.

Usage
-----
    python -m backend.glyph_synth "cvt transmission"
    python -m backend.glyph_synth "jet engine" --name jet_engine --attempts 5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import pathlib
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from google import genai
from google.genai import types

from backend.config import GEMINI_API_KEYS, GEMINI_LESSON_MODEL, GEMINI_LESSON_MODEL_DOWNGRADE

logger = logging.getLogger(__name__)

ROOT = pathlib.Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
DRAFTS = FRONTEND / "src" / "board" / "glyphs" / "drafts"

# Mechanical repairs per attempt, for specs that never reach the critic.
REPAIRS = 3
# Independent critic votes per attempt. Odd, so a majority always exists.
VOTES = 3
# Passes over the key list before a call is given up on, and the pause
# between them. Three vision votes per attempt exhausts a free-tier
# per-minute quota quickly, and waiting is what fixes that.
ROUNDS = 3
BACKOFF_SECONDS = 20

# The drawing vocabulary. Kept in lockstep with SpecShape in spec.ts by
# test_glyph_synth.py — an op offered here that the interpreter cannot build
# would make every attempt fail validation for a reason the model cannot see.
OPS = """
blob    {"op":"blob","points":[[60,20],[110,70],[60,120],[10,70]],"role":R,"fill":true,"w":2}      smooth CLOSED outline through every point — organic bodies
curve   {"op":"curve","points":[[20,80],[70,40],[120,80]],"role":R,"w":2}                                 smooth OPEN line through every point — spines, wires, arcs
poly    {"op":"poly","points":[[20,120],[70,30],[120,120]],"role":R,"fill":true}            straight-edged closed polygon — anything with corners or a peak
tube    {"op":"tube","points":[[30,40],[90,60],[150,50]],"width":22,"role":R,"fill":true} constant-width tube along a centreline — vessels, pipes, shafts, ducts
lobe    {"op":"lobe","at":[80,80],"r":[30,40,34,28],"role":R,"fill":true}  r is [top,right,bottom,left]  asymmetric blob — chambers, organelles, beans
circle  {"op":"circle","at":[80,80],"r":30,"role":R,"fill":true}
dot     {"op":"dot","at":[80,80],"r":6,"role":R}                             solid disc, no fill option — electrons, ribosomes, terminals
ellipse {"op":"ellipse","at":[80,80],"r":[40,24],"role":R,"fill":true}
rect    {"op":"rect","at":[20,20],"size":[90,50],"rx":8,"role":R,"fill":true}
line    {"op":"line","from":[10,10],"to":[90,60],"role":R,"w":2,"dash":false}
arrow   {"op":"arrow","from":[10,10],"to":[90,60],"role":R,"w":2}
arc     {"op":"arc","at":[80,80],"r":60,"deg":[30,200],"role":R,"w":2}        open circular arc, 0 deg = 12 o'clock, clockwise
wedge   {"op":"wedge","at":[80,80],"r":60,"deg":[0,90],"role":R,"fill":true} pie slice
zigzag  {"op":"zigzag","from":40,"to":140,"y":90,"amp":10,"teeth":4,"role":R,"w":2}  sawtooth — resistors, cristae, saw edges
""".strip()

ROLES = (
    "ink (default outlines) | muted (secondary) | highlight (THE key part) | energy (power, light, heat source) | "
    "heat (hot, oxygenated, warning) | water (water, cool, deoxygenated) | plant (plants, positive) | "
    "biology (tissue, organs, cells) | process (mechanism, technology, ducts) | abstract (fields, maths, forces) | "
    "structure (earth, containers, bone, rigid frame)"
)

# Every one of these is a bug that actually shipped while hand-authoring the
# first twelve glyphs. Stating them costs a few hundred tokens and removes a
# whole round trip each.
RULES = """
1. DEPTH IS DRAW ORDER. Shapes paint back to front. Put a part BEHIND another by
   listing it earlier. This is the only way to express occlusion.
2. CONNECTED PARTS MUST OVERLAP. A pipe that stops exactly at a wall renders as
   a detached floating stub. End it 6-15px INSIDE the body it joins.
3. AIM AT WHERE THE WALL ACTUALLY IS. On a round body the wall curves inward as
   you move away from its widest point. A connector aimed at the "corner" of an
   ellipse lands in empty space.
4. DO NOT SPLINE STRAIGHT EDGES. `blob` rounds every corner: a 3-point blob is a
   hill, not a peak, and a blob with square sides bulges outside the box. Use
   `poly` for anything with corners, straight sides or a point.
5. STAY 12px INSIDE THE BOX. Stroke width and the rounded end-caps of `tube`
   extend past the points you give. Anything crossing 0..width x 0..height is
   DELETED, and the picture renders with that part silently missing.
6. ANCHORS SIT ON THE PART THEY NAME, on the drawn feature itself, never in
   empty space and never on a different part.
7. A CONNECTOR DRAWN LAST PAINTS OVER WHAT IT ENTERS. If a tube should feed a
   body, either stop at its wall or draw it BEFORE the body so the body covers
   the join.
8. Use `fill:true` for solid bodies, and omit it for spines, arcs and rules.
9. 12-30 shapes. Fewer than 10 is almost always a diagram missing its point.
10. A CROSS-SECTION IS NOT A SILHOUETTE. Cutting through a cone gives a
   TRAPEZOID or triangle, not a circle; through a tube, two parallel walls, not
   an outline. If the defining feature is an internal shape, draw the cut with
   `poly` — drawing the object's outside view instead is the single most common
   way a diagram ends up depicting a different object entirely.
""".strip()

WORKED_EXAMPLE = json.dumps(
    {
        "name": "filament_lamp",
        "width": 200,
        "height": 260,
        "aliases": ["light bulb", "incandescent bulb"],
        "defaults": ["glass_envelope", "filament", "screw_base", "contact"],
        "anchors": {
            "glass_envelope": [100, 60],
            "filament": [100, 118],
            "support_wire": [80, 150],
            "screw_base": [100, 206],
            "contact": [100, 244],
        },
        "shapes": [
            {"op": "blob", "points": [[100, 20], [152, 52], [156, 112], [128, 156],
                                      [72, 156], [44, 112], [48, 52]],
             "role": "energy", "fill": True, "w": 2.2},
            {"op": "rect", "at": [74, 150], "size": [52, 62], "rx": 6,
             "role": "structure", "fill": True, "w": 2},
            {"op": "line", "from": [74, 166], "to": [126, 162], "role": "structure", "w": 1.4},
            {"op": "line", "from": [74, 180], "to": [126, 176], "role": "structure", "w": 1.4},
            {"op": "line", "from": [74, 194], "to": [126, 190], "role": "structure", "w": 1.4},
            {"op": "line", "from": [84, 156], "to": [88, 124], "role": "muted", "w": 1.6},
            {"op": "line", "from": [116, 156], "to": [112, 124], "role": "muted", "w": 1.6},
            {"op": "zigzag", "from": 86, "to": 114, "y": 118, "amp": 9, "teeth": 4,
             "role": "highlight", "w": 2.4},
            {"op": "blob", "points": [[86, 212], [114, 212], [112, 240], [88, 240]],
             "role": "ink", "fill": True, "w": 1.8},
        ],
    },
    separators=(",", ":"),
)


def _models() -> list[str]:
    """Models to try, in order. The lesson model first; its downgrade when the
    lesson model is overloaded (503) or out of quota (429), which on a free
    tier is most of a long batch run. GLYPH_SYNTH_MODELS overrides both."""
    raw = os.getenv("GLYPH_SYNTH_MODELS", "")
    names = [m.strip() for m in raw.split(",") if m.strip()] or [GEMINI_LESSON_MODEL, GEMINI_LESSON_MODEL_DOWNGRADE]
    return list(dict.fromkeys(names))


def _thinking(model: str = "") -> "types.ThinkingConfig | None":
    """LOW thinking where the model and SDK support it.

    Gemini 2.x takes a token budget, not a level, and rejects the level field
    outright, so a downgrade with the 3.x config would fail every call.
    """
    try:
        if model.startswith("gemini-2"):
            return types.ThinkingConfig(thinking_budget=1024)
        return types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
    except (AttributeError, TypeError):
        return None


_CLIENTS: list[genai.Client] = []


def _clients() -> list[genai.Client]:
    """One long-lived client per key.

    Built once and held: constructing a Client inline per call let it be
    finalised while its own request was still in flight, which surfaced as
    "Cannot send a request, as the client has been closed" on every key.
    """
    if not _CLIENTS:
        if not GEMINI_API_KEYS:
            raise SystemExit("No GEMINI_API_KEYS configured — set one in .env")
        _CLIENTS.extend(genai.Client(api_key=key) for key in GEMINI_API_KEYS)
    return _CLIENTS


def _client() -> genai.Client:
    return _clients()[0]


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.M)


def _json_call(_client_unused: genai.Client, prompt: str, image: bytes | None = None) -> dict:
    """One Gemini call that must return a JSON object.

    Walks the configured keys on a transient failure, the same way the lesson
    path does — a synthesis run makes a dozen calls and losing the whole run to
    one 503 wastes every attempt before it.

    On a parse failure the raw text is kept. A JSON error reported only as
    "Expecting ',' at column 779" is unactionable, and this pipeline burns a
    whole attempt on each one.
    """
    parts: list = [prompt]
    if image is not None:
        parts.append(types.Part.from_bytes(data=image, mime_type="image/png"))

    last: Exception | None = None
    clients = _clients()
    attempts = [(rnd, model, client) for rnd in range(ROUNDS) for model in _models() for client in clients]
    previous_round = 0
    for rnd, model, client in attempts:
        # Between full passes over every model and key, wait: the failure that
        # ends a run is everything 429ing at once, and a free-tier per-minute
        # quota clears on its own if you stop hammering it.
        if rnd != previous_round:
            previous_round = rnd
            time.sleep(BACKOFF_SECONDS)
        try:
            resp = client.models.generate_content(
                model=model,
                contents=parts,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.4,
                    max_output_tokens=16384,
                    # Thinking is billed against max_output_tokens on Gemini 3.x,
                    # and unbounded thinking truncated two attempts mid-string.
                    # The brief already does the reasoning; this call draws.
                    thinking_config=_thinking(model),
                ),
            )
        except Exception as exc:  # noqa: BLE001 - any API failure, try the next key
            last = exc
            logger.debug("[SYNTH] key failed: %s", " ".join(f"{exc}".split())[:140])
            continue

        text = _FENCE.sub("", (resp.text or "").strip()).strip()
        if not text:
            last = RuntimeError("model returned no text")
            continue
        try:
            # raw_decode, not loads: the model sometimes appends a second
            # document or a stray line, and "Extra data" would throw away a
            # perfectly good first object.
            return json.JSONDecoder().raw_decode(text)[0]
        except json.JSONDecodeError as exc:
            DRAFTS.mkdir(parents=True, exist_ok=True)
            (DRAFTS / "_last_raw.txt").write_text(text, encoding="utf-8")
            around = text[max(0, exc.pos - 140):exc.pos + 140]
            raise RuntimeError(
                f"{exc} (len={len(text)}, saved to drafts/_last_raw.txt) near: ...{around}..."
            ) from exc

    raise RuntimeError(f"every key failed: {last}")


# ── 1. Brief ──────────────────────────────────────────────────────────────

def brief(client: genai.Client, subject: str) -> dict:
    """Name what makes the object itself, and what a bad drawing becomes.

    `confusable_with` is the whole point. The CVT failed because nobody asked
    what a CVT drawn badly turns into; naming "fixed-ratio belt drive" up front
    gives the critic something concrete to reject.
    """
    return _json_call(client, f"""You are preparing to have a labelled teaching diagram drawn of: {subject}

Return JSON:
{{
 "name": "snake_case identifier, <=24 chars",
 "title": "how a teacher would say it",
 "defining_features": ["the 2-4 things that make this THIS and not something similar. Be geometric: say what must be VISIBLE in a drawing, not what it does."],
 "confusable_with": ["2-3 DIFFERENT objects a lazy or generic drawing of this would actually depict instead. Be specific and concrete."],
 "must_show": ["4-6 concrete visual checks, each answerable yes/no by looking at a picture"],
 "parts": ["6-10 snake_case labelable parts, most important first"]
}}

Worked example for "continuously variable transmission":
defining_features must include that each pulley is a pair of CONES whose faces slide together or apart, so the belt rides at a different radius on each — drawn as two cone pairs of visibly DIFFERENT effective diameter, not two plain circles.
confusable_with: ["fixed-ratio belt drive / bicycle chainring and cog", "simple pulley system", "gear train"]

Be this specific. A generic answer produces a generic drawing.""")


# ── 2. Draw ───────────────────────────────────────────────────────────────

def draw(client: genai.Client, spec_brief: dict, feedback: str = "", previous: bytes | None = None) -> dict:
    """Draw the spec, optionally SHOWN the last attempt as it actually rendered.

    Text-only correction plateaus fast: the critic can see the picture and the
    artist cannot, so "it still looks like a belt drive" is unactionable. Given
    the image, the model can see that it drew two plain circles and that the
    thing it believed were cones is not there.
    """
    correction = f"""
YOUR PREVIOUS ATTEMPT WAS REJECTED. The image attached to this message is what
your last spec ACTUALLY rendered as — look at it before you redraw. Fix exactly
this, and change nothing else that already worked:
{feedback}
""" if feedback else ""

    return _json_call(client, f"""Draw a labelled teaching diagram as a JSON glyph spec.

SUBJECT: {spec_brief['title']}
IT IS ONLY CORRECT IF IT SHOWS: {json.dumps(spec_brief['defining_features'])}
IT MUST NOT BE MISTAKABLE FOR: {json.dumps(spec_brief['confusable_with'])}
LABELABLE PARTS (make an anchor for each): {json.dumps(spec_brief['parts'])}
{correction}
Output ONLY a JSON object with exactly these keys:
  "name"     the string "{spec_brief['name']}"
  "width"    number, "height" number
  "aliases"  array of alternative names a student might type
  "anchors"  object mapping each snake_case part name to its [x,y] point ON that part
  "defaults" array of 4-7 anchor names — the ones worth labelling by default
  "shapes"   array of shape objects, using ONLY the ops below, drawn back to front

Emit real numbers everywhere. Never write a literal "..." or a placeholder like
[x,y] — every value must be concrete or the output is unparseable.

Canvas: width 200-660, height 160-440. Origin top-left, y grows DOWN.

SHAPE OPS — the only ones that exist:
{OPS}

R = one of these ELEVEN role names, exactly. Never a hex colour, never a name
you invent — an unknown role fails the whole spec:
{ROLES}

CONSTRUCTION RULES — each of these is a real bug that shipped:
{RULES}

The diagram is drawn on a warm cream board in a hand-drawn style. It carries NO
text of its own — labels are placed outside automatically from your anchors, so
never draw letters or numbers.

WORKED EXAMPLE (a filament lamp), showing depth ordering, poly vs blob, and
anchors that sit on the part they name:
{WORKED_EXAMPLE}

Now draw {spec_brief['title']}. Make the defining features unmistakable — that is
the only thing that matters. Output JSON only.""", previous)


# ── 3. Audit (the board's own checker, via node) ──────────────────────────

def audit(name: str, spec: dict) -> dict:
    """Write the draft, run the real auditor, return its report for this glyph."""
    DRAFTS.mkdir(parents=True, exist_ok=True)
    (DRAFTS / f"{name}.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    proc = subprocess.run(
        ["npm", "run", "glyphs:draft", "--silent"],
        cwd=FRONTEND, capture_output=True, text=True, shell=(sys.platform == "win32"),
    )
    report_path = DRAFTS / "_report.json"
    if not report_path.exists():
        return {"name": name, "ok": False,
                "problems": [f"auditor did not run: {proc.stderr[-400:] or proc.stdout[-400:]}"],
                "violations": [], "itemCount": 0}
    for entry in json.loads(report_path.read_text(encoding="utf-8")):
        if entry["name"] == name:
            return entry
    return {"name": name, "ok": False, "problems": ["auditor produced no entry"],
            "violations": [], "itemCount": 0}


def rasterize(name: str) -> bytes:
    """Render the audited SVG the way a student would see it.

    Playwright's sync API refuses to run in a thread that has a live asyncio
    loop, with "use the Async API instead" — and this is called from two
    callers that both have one. Rather than pushing that constraint onto every
    caller (where forgetting it costs a whole synthesis run, several minutes
    and a dozen Gemini calls), the constraint is answered here: if there is a
    loop on this thread, do the browser work on one that has none.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _rasterize_blocking(name)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_rasterize_blocking, name).result()


def launch_chromium(pw):
    """Launch Chromium, falling back to any browser Playwright has cached.

    The pip package pins one Chromium build; a machine that installed browsers
    through a different Playwright (the node one, say) has a perfectly good
    Chromium under another revision number, and refusing to use it would stop
    every synthesis run on a missing download.
    """
    try:
        return pw.chromium.launch()
    except Exception:  # noqa: BLE001 - fall back to a cached build
        root = pathlib.Path(os.getenv("PLAYWRIGHT_BROWSERS_PATH") or (
            pathlib.Path(os.getenv("LOCALAPPDATA", "")) / "ms-playwright" if sys.platform == "win32"
            else pathlib.Path.home() / ".cache" / "ms-playwright"))
        for exe in sorted(root.glob("chromium-*/chrome-*/chrome*"), reverse=True):
            if exe.name in ("chrome.exe", "chrome"):
                return pw.chromium.launch(executable_path=str(exe))
        raise


def shoot_html(page_path: pathlib.Path, png_path: pathlib.Path, width: int = 1200, height: int = 800) -> bytes:
    """Screenshot an HTML page at its full content size."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = launch_chromium(pw)
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(page_path.as_uri())
        page.wait_for_timeout(250)
        page.screenshot(path=str(png_path), full_page=True)
        browser.close()
    return png_path.read_bytes()


def _rasterize_blocking(name: str) -> bytes:
    from playwright.sync_api import sync_playwright

    spec = json.loads((DRAFTS / f"{name}.json").read_text(encoding="utf-8"))
    # Match the viewport to the drawing and take a plain viewport shot.
    # full_page on an SVG document hangs until the 30s screenshot timeout.
    width = min(int((spec["width"] + 24) * 2), 1600)
    height = min(int((spec["height"] + 24) * 2), 1200)
    png = DRAFTS / f"{name}.png"
    with sync_playwright() as pw:
        browser = launch_chromium(pw)
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto((DRAFTS / f"{name}.html").as_uri())
        page.wait_for_timeout(250)
        page.screenshot(path=str(png))
        browser.close()
    return png.read_bytes()


# ── 4. Critic ─────────────────────────────────────────────────────────────

def critique(client: genai.Client, spec_brief: dict, image: bytes, votes: int = VOTES) -> dict:
    """Judge the RENDERED picture, not the spec, and do it more than once.

    Looking at the image is what separates this from the checks the board
    already had: the chainring CVT was a valid spec and a clean audit, and was
    only wrong once you saw it.

    The vote is not ceremony. A single pass is noisy in BOTH directions — one
    run called a correct split-cone drawing a "fixed-ratio belt drive", which
    would have thrown away a good glyph, and a lone false PASS would ship a
    wrong one. A feature has to fail a majority before it counts as missing.
    """
    prompt = f"""Judge this teaching diagram. It is supposed to depict: {spec_brief['title']}

It is only correct if a student can SEE: {json.dumps(spec_brief['defining_features'])}
Checks: {json.dumps(spec_brief['must_show'])}
It must NOT look like any of: {json.dumps(spec_brief['confusable_with'])}

Judge ONLY what is visible. Do not give credit for something that is merely
implied, intended, or would be obvious once labelled — labels are added later
and cannot rescue a wrong drawing. Equally, do not mark a feature absent just
because it is drawn simply: a schematic cone is still a cone.

Return JSON:
{{
 "checks": [{{"check":"<copied from the list>","present":true/false,"why":"what you actually see"}}],
 "mistaken_for": "<the confusable it most resembles, or 'none'>",
 "drawing_problems": ["floating/detached parts, overlaps that hide something, parts too small to read, anything that looks broken"],
 "verdict": "pass" or "fail",
 "fixes": ["concrete, geometric instructions for the next attempt — say which shape to add, move or resize and roughly where"]
}}

Fail it if ANY check is absent, or if it resembles a confusable. A picture that
looks fine but shows the wrong mechanism is the worst outcome."""

    rounds: list[dict] = []
    for _ in range(votes):
        try:
            rounds.append(_json_call(client, prompt, image))
        except Exception as exc:  # noqa: BLE001 - a lost vote must not lose the run
            logger.debug("[SYNTH] critic vote failed: %s", exc)
    if not rounds:
        raise RuntimeError("every critic vote failed")

    need = len(rounds) // 2 + 1
    absent: dict[str, int] = {}
    confusable: dict[str, int] = {}
    fixes: list[str] = []
    problems: list[str] = []
    passes = 0

    for r in rounds:
        missing_here = {c.get("check", "") for c in r.get("checks", []) if not c.get("present")}
        for check in missing_here:
            absent[check] = absent.get(check, 0) + 1
        looks = (r.get("mistaken_for") or "none").strip().lower()
        if looks not in ("none", ""):
            confusable[looks] = confusable.get(looks, 0) + 1
        if r.get("verdict") == "pass" and not missing_here and looks in ("none", ""):
            passes += 1
        fixes.extend(f for f in r.get("fixes", []) if f not in fixes)
        problems.extend(p for p in r.get("drawing_problems", []) if p not in problems)

    majority_missing = [c for c, n in absent.items() if n >= need]
    majority_confusable = next((c for c, n in confusable.items() if n >= need), "none")
    return {
        "passed": passes >= need and not majority_missing and majority_confusable == "none",
        "votes": f"{passes}/{len(rounds)}",
        "missing": majority_missing,
        "mistaken_for": majority_confusable,
        "drawing_problems": problems,
        "fixes": fixes,
    }


# ── 5. The loop ───────────────────────────────────────────────────────────

def synthesize(subject: str, name: str | None = None, attempts: int = 4) -> dict:
    client = _client()
    logger.info("[SYNTH] briefing %r", subject)
    spec_brief = brief(client, subject)
    if name:
        spec_brief["name"] = name
    spec_brief["name"] = re.sub(r"[^a-z0-9_]", "", spec_brief["name"].lower().replace(" ", "_")) or "glyph"
    print(f"  title      : {spec_brief['title']}")
    print(f"  must show  : {spec_brief['defining_features']}")
    print(f"  NOT        : {spec_brief['confusable_with']}")

    feedback = ""
    last_render: bytes | None = None
    best: dict | None = None
    for attempt in range(1, attempts + 1):
        print(f"\n  -- attempt {attempt}/{attempts}")

        # Two budgets, deliberately separate. A malformed spec — bad JSON, an
        # invented role, geometry outside the box — is a cheap mechanical miss,
        # so it is repaired in place. Only a drawing the CRITIC rejects costs an
        # attempt, because that is the expensive kind of wrong. Without this
        # split a run spent four of five attempts on typos and never got far
        # enough to act on what the critic actually said.
        spec: dict | None = None
        for repair in range(1, REPAIRS + 1):
            try:
                spec = draw(client, spec_brief, feedback, last_render)
                spec["name"] = spec_brief["name"]
            except Exception as exc:  # noqa: BLE001 - report and repair
                feedback = f"Your previous output was not usable JSON. Fix that: {exc}"
                print(f"     repair {repair}: unusable JSON — {str(exc)[:90]}")
                spec = None
                continue

            report = audit(spec_brief["name"], spec)
            gates = report.get("problems", []) + report.get("violations", [])
            if not gates:
                print(f"     shapes={report.get('itemCount', 0)}  geometry=ok")
                break
            print(f"     repair {repair}: {gates[0][:110]}")
            # Never spend a vision call on a drawing the board would mangle.
            feedback = ("Your previous spec failed the board's checks. Fix ONLY these and keep "
                        "everything else exactly as it was:\n" + "\n".join(f"- {g}" for g in gates))
            spec = None

        if spec is None:
            print(f"     no valid spec in {REPAIRS} repairs — next attempt")
            continue

        image = rasterize(spec_brief["name"])
        last_render = image
        try:
            verdict = critique(client, spec_brief, image)
        except Exception as exc:  # noqa: BLE001 - the draft is still worth keeping
            print(f"     critic unavailable ({str(exc)[:80]}) — keeping the draft, next attempt")
            best = best or {"spec": spec, "brief": spec_brief, "verdict": {}, "attempt": attempt}
            continue
        missing = verdict["missing"]
        looks_like = verdict["mistaken_for"]
        passed = verdict["passed"]

        print(f"     critic  = {'pass' if passed else 'fail'} ({verdict['votes']} votes)"
              + (f"  missing={len(missing)}" if missing else "")
              + (f"  looks like a {looks_like}!" if looks_like != "none" else ""))
        for m in missing:
            print(f"       - {m}")
        best = {"spec": spec, "brief": spec_brief, "verdict": verdict, "attempt": attempt}
        if passed:
            print(f"\n  PASSED on attempt {attempt}: animating")
            best["spec"] = _animate(spec)
            return best

        feedback = "\n".join(
            [f"- MISSING, and it must be VISIBLE in the drawing: {m}" for m in missing]
            + ([f"- the drawing currently reads as a {looks_like}, which is exactly what it must "
                "not be. Change the geometry until it cannot be mistaken for one."]
               if looks_like != "none" else [])
            + [f"- {p}" for p in verdict.get("drawing_problems", [])]
            + [f"- {f}" for f in verdict.get("fixes", [])]
        )

    print(f"\n  gave up after {attempts} attempts — draft kept for review")
    # Not animated: a drawing the critic rejected is never published, so its
    # motion would be calls spent on nothing.
    return best or {}


def _animate(spec: dict) -> dict:
    """Fold motion into an accepted drawing (see glyph_animate.animate_spec).

    Imported here rather than at the top: glyph_animate imports this module
    for its Gemini client and rasteriser. A failure to animate never costs the
    drawing.
    """
    from backend.glyph_animate import animate_spec

    try:
        return animate_spec(spec, audit)
    except Exception as exc:  # noqa: BLE001 - the still drawing is still good
        print(f"     motion failed ({str(exc)[:80]}): keeping the still drawing")
        audit(spec["name"], spec)
        return spec


def _report(result: dict) -> str:
    """Where the human should look, once a run is over."""
    name = result["brief"]["name"]
    return (
        f"\n  draft : frontend/src/board/glyphs/drafts/{name}.json"
        f"\n  image : frontend/src/board/glyphs/drafts/{name}.png"
        "\n\n  Review the image. To ship it PERMANENTLY, move the JSON into"
        "\n  glyphs/specs/ (it registers itself by filename) and add the name to"
        "\n  GLYPH_NAMES in backend/models/glyphs.py."
    )


async def _drain_queue(limit: int, attempts: int, min_requests: int) -> int:
    """Draw the glyphs real lessons have asked for and not got.

    The API records every miss (backend/glyph_store.py) but a plain API container
    cannot draw one — no node, no Chromium. This is the other end of that: run it
    on a machine that CAN, and it works through the backlog and publishes into
    the same library the server reads at startup.

    Publishing here is immediate rather than held for review, because a human is
    already sitting in front of the run watching each critic verdict go past.
    """
    from backend import glyph_store

    wanted = await glyph_store.pending_demand(min_requests=min_requests, limit=limit)
    if not wanted:
        print("  nothing in the queue")
        return 0

    print(f"  {len(wanted)} subject(s) queued")
    published = 0
    for doc in wanted:
        key = doc["_id"]
        subject = doc.get("subject") or key.replace("_", " ")
        print(f"\n=== {key} ({doc.get('requests', 0)} request(s)) ===")
        await glyph_store.mark_attempted(key)
        try:
            # Off the loop, like the in-server worker does it: a sync genai
            # client, an npm subprocess and a headless browser.
            result = await asyncio.to_thread(synthesize, subject, key, attempts)
        except Exception as exc:  # noqa: BLE001 - one bad subject must not end the drain
            print(f"  FAILED: {exc}")
            await glyph_store.mark_failed(key, reason=f"synthesis error: {exc}")
            continue
        spec = (result or {}).get("spec")
        verdict = (result or {}).get("verdict") or {}
        if not isinstance(spec, dict):
            await glyph_store.mark_failed(key, reason="pipeline produced no spec")
            print("  no usable spec — left queued, will be retried")
            continue
        if not verdict.get("passed"):
            await glyph_store.mark_rejected(key, reason="critic rejected the drawing", draft=spec)
            print("  rejected by the critic — draft kept for review")
            continue
        await glyph_store.publish(
            key, spec,
            meta={"subject": subject[:120], "votes": verdict.get("votes", ""), "source": "cli"},
            servable=True,
        )
        published += 1
        print(_report(result))
    print(f"\n  published {published}/{len(wanted)}")
    return published


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description="Synthesise a stock glyph for review.")
    ap.add_argument("subject", nargs="?", help='what to draw, e.g. "cvt transmission"')
    ap.add_argument("--name", help="snake_case glyph name (default: from the brief)")
    ap.add_argument("--attempts", type=int, default=4)
    ap.add_argument("--from-queue", action="store_true",
                    help="draw what real lessons asked for, and publish into the glyph library")
    ap.add_argument("--limit", type=int, default=5, help="--from-queue: subjects per run")
    ap.add_argument("--min-requests", type=int, default=1,
                    help="--from-queue: how many lessons must have asked for it")
    args = ap.parse_args()

    if args.from_queue:
        asyncio.run(_drain_queue(args.limit, args.attempts, args.min_requests))
        return

    if not args.subject:
        ap.error("give a subject to draw, or --from-queue")

    result = synthesize(args.subject, args.name, args.attempts)
    if not result:
        raise SystemExit(1)
    print(_report(result))


if __name__ == "__main__":
    main()
