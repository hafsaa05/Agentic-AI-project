"""Dry runs: a procedure played on the board, one step at a time.

``backend/live_glyph`` draws OBJECTS: an outline, its parts, something moving
through it. Merge sort has no outline. Neither has binary search, a stack, long
division or balancing an equation. Asked for one of those, the drawing model
produced unlabelled boxes with dots drifting between them: a picture of an
algorithm instead of the algorithm.

What a teacher does for these is a dry run: write real values in boxes, then
compare, move and cross them out step by step, saying each step aloud. A
*trace* is that, as data:

    items   cells, nodes, pointers and notes, each with text, on a grid
    links   lines between items that follow them (tree edges, list arrows)
    steps   each says one sentence and moves / marks / shows / hides /
            rewrites items

The model writes only this logic. It places nothing in pixels and times
nothing: ``frontend/src/board/glyphs/trace.ts`` owns the layout, the colours
and the playback. This module owns the prompt and the checks, and can replay a
trace as text so a second call can mark the run for mistakes.
"""

from __future__ import annotations

import json
import re

MARKS = ("plain", "compare", "active", "done", "wrong", "dim")
KINDS = ("cell", "node", "pointer", "note", "card")
MAX_COLS, MAX_ROWS = 16, 10
_MAX_ITEMS = 60
_MAX_STEPS = 40
_MIN_STEPS = 6
_TEXT_LIMIT = {"cell": 8, "node": 8, "pointer": 10, "note": 34, "card": 30}
_SAY_LIMIT = 120
_PASSING = ("compare", "active")    # marks that are a glance, not a state

# Topics that are a procedure on values, in the words learners use. Only a
# first guess at which prompt to send: either prompt can hand the topic to the
# other one ({"switch": ...}), so a miss costs one call, not a wrong figure.
_PROCEDURE = re.compile(
    r"\b("
    r"sort(ing|ed)?|(binary|linear|sequential) search|algorithm\w*|dry[\s-]?run|step[\s-]by[\s-]step|pseudo\s?code|"
    r"stack|queue|deque|linked[\s-]?list|array|hash(ing| table| map)?|heap|recursion|recursive|"
    r"travers\w+|bfs|dfs|breadth[\s-]first|depth[\s-]first|dijkstra|kruskal|prim'?s|binary (tree|search|number|addition|conversion)|"
    r"bst|avl|inorder|preorder|postorder|two[\s-]pointers?|sliding window|dynamic programming|knapsack|"
    r"fibonacci|factorial|tower of hanoi|sieve|gcd|hcf|lcm|euclid\w*|prime factor\w*|"
    r"long division|long multiplication|solve|solving|simplif\w+|factori[sz]\w+|"
    r"balanc(e|ing) (the |a |an )?(chemical )?equation|convert\w* .* to (binary|decimal|hexadecimal|octal)|"
    r"binary to decimal|decimal to binary|truth table|matrix (multiplication|addition)|determinant|"
    r"worked example|bodmas|pemdas|for loop|while loop|nested loop"
    r")\b",
    re.I,
)


def wants_trace(*texts: str | None) -> bool:
    """Does this topic read as a procedure to dry-run, not an object to draw?"""
    return any(_PROCEDURE.search(t) for t in texts if t)


# ── Prompt ────────────────────────────────────────────────────────────────

_FORMAT = """\
Output ONLY a JSON object with exactly these keys, in this order:
  "plan"    WRITE THIS FIRST, it is your working-out and is never shown:
            {"input": the small concrete example you will run, with its real values,
             "states": [one string per step: every value, row by row, as it stands AFTER
                        that step]}
            Work the WHOLE run out here, by hand, before writing anything else. The steps
            below must then reproduce exactly these states.
__EXTRA__  "name"    snake_case identifier
  "items"   array of things on the board:
            {"id": short unique id, "text": what is written on it, "at": [col,row],
             "kind": "cell" | "node" | "pointer" | "note", "hidden": true (optional)}
  "links"   array of {"from": id, "to": id, "arrow": true|false, "hidden": true (optional)}
            (may be empty)
  "steps"   array of steps, in order. Each is {"say": one sentence} plus any of:
            "move":   {id: [col,row], ...}   those items glide to new slots
            "mark":   {id: mark, ...}        those items change colour
            "show":   [ids]   "hide": [ids]  items appear / disappear
            "set":    {id: "new text", ...}  what is written on an item changes
            "link":   [[id,id], ...]   "unlink": [[id,id], ...]   a link appears / disappears

THE BOARD is a grid. "at" is [column, row]: columns 0-15 left to right, rows 0-8 top to
bottom. Halves are allowed ([2.5, 0] centres a parent over two children). One slot holds one
box. The board sizes and spaces everything: you never write pixels.

KINDS
  cell     a square box holding a value: an array element, a stack entry, a digit, a term of
           an equation, a table entry. Text of 1-6 characters.
  node     a circle: a tree node, a graph vertex, a linked-list node, a state.
  pointer  a small arrow with a name (i, j, low, mid, high, top, head, min). It sits in its
           own slot and points UP at the slot above it: put it in the row directly below
           the cell it marks, and move it as the index moves.
  note     plain text with no box, at most 28 characters: a row title ("Left half"), an
           operator, a result ("27 < 38"), a line of working. It is centred on its slot and
           takes about one column per 4 characters, so keep the slots beside it empty.

MARKS stay until changed, so reset them (to "plain") when the step is over.
  compare  amber: being looked at or compared right now
  active   blue: the current one, the chosen one, the one in hand
  done     green: final, sorted, visited, the answer
  wrong    red: rejected, removed, not the one
  dim      faded: out of play (the half a search discarded)
  plain    back to normal

HOW TO RUN IT
- Use a small real input: 5-8 values for a sort or a search, a tree of at most 7 nodes, a
  short expression. If the question gives the values, use exactly those. Otherwise choose
  an input on which the procedure does real work: a search that needs at least three
  probes, a sort whose values start well out of order. Never one that is over in a step.
- Do EVERY real operation of the procedure, in the true order, one decision per step: mark
  what is compared, then move what the comparison decided. Never skip to the result, never
  summarise ("and so on").
- 8-26 steps, covering the whole run from the start to the final result. If the full run
  needs more than 26 steps, choose a smaller input; never cut a run short.
- "say" is at most 90 characters and gives the actual values and the reason: "27 < 38, so 27
  goes first", not "we compare the elements".
- The movement must show the idea. Splitting: the halves move down a row and apart, with an
  empty column between groups. Merging: boxes move up one at a time into their sorted
  slots. Swapping: the two boxes trade slots in the same step. Push and pop: the box moves
  onto or off the pile. Searching: pointers move and the discarded part is dimmed.
- Never leave two boxes in one slot at the end of a step: a box may enter an occupied slot
  only if the occupant moves out in the same step.
- Maths working: each term is a cell or a note, and what happens to a term happens to its
  box (the +3 moves across the equals sign and "set" rewrites it as -3), or each new line
  of working appears on the next row with "show".
- Moving an item takes it away from where it was. When the original must stay where it is
  written (a digit brought down in long division, a value copied into a queue or a result
  row, a term rewritten on the next line), give the copy its own item: "hidden": true in
  the slot of the original, then "show" it and "move" it in the same step.
- Written working is laid out as on paper: digits of one number in neighbouring columns,
  units under units, the quotient ABOVE the dividend, each new line on the next row down.
- Sorted order is EARNED one value at a time: merging two groups takes one step per value
  placed (compare the two front values, move the smaller); a group of two or more values
  never becomes sorted, merged or "done" in a single step.
- A mark means something only while few boxes carry it: never colour the whole row at the
  start. Add a pointer only if it moves during the run, and a note only if it titles a row
  or changes; put notes in slots that no box ever uses.
- The last step marks the result "done" and says the result.
- Write "say", titles and notes in the language of the question.
"""

_EXAMPLE = """\
A tiny example of the FORMAT only (one pass of comparing neighbours), not of your topic:
{"plan":{"input":"5, 2, 8","states":["5 2 8 (5 and 2 compared)","2 5 8","2 5 8 (5 and 8 compared)","2 5 8 done"]},
 "name":"compare_neighbours",
 "items":[{"id":"a","text":"5","at":[0,0],"kind":"cell"},{"id":"b","text":"2","at":[1,0],"kind":"cell"},
          {"id":"c","text":"8","at":[2,0],"kind":"cell"},{"id":"j","text":"j","at":[0,1],"kind":"pointer"}],
 "links":[],
 "steps":[{"say":"Compare 5 and 2: 5 is bigger.","mark":{"a":"compare","b":"compare"}},
          {"say":"5 > 2, so they swap.","move":{"a":[1,0],"b":[0,0]},"mark":{"a":"plain","b":"plain"}},
          {"say":"Move on: compare 5 and 8.","move":{"j":[1,1]},"mark":{"a":"compare","c":"compare"}},
          {"say":"5 < 8, no swap. 8 is in its final place.","mark":{"a":"plain","c":"done"}}]}
"""


def trace_prompt(subject: str | None, topic: str, feedback: str = "", outline: str = "",
                 review: str = "", skill: str = "") -> str:
    """The prompt for one dry run. `outline` is the lesson as spoken (auto mode
    inside a lesson); `review` is a replay of a previous attempt to be marked;
    `skill` is the layout card for this family of procedure (backend/skills)."""
    extra = """  "subject" 2-5 plain words naming the procedure
  "caption" one line, at most 70 characters, naming the run and its input, e.g. "Merge sort
            on 38, 27, 43, 3, 9, 82"
"""
    if outline:
        extra += '  "step"    the number of the lesson step above where the teacher walks through this\n'
    heard = f"THE LESSON, as the teacher says it:\n{outline}\n\n" if outline else ""
    what = f'"{subject}" (the lesson is about: "{topic}")' if subject else f'"{topic}"'
    correction = f"""
YOUR PREVIOUS ATTEMPT WAS REJECTED by the board's checks. Fix exactly these and keep
everything that already worked:
{feedback}
""" if feedback else ""
    if review:
        correction = f"""
YOUR PREVIOUS ATTEMPT is replayed below exactly as the board will play it: what is said at
each step, then where every item stands after it. Mark it as a strict examiner who knows
the procedure by heart:
- is each step what the real procedure does next, with nothing skipped or out of order?
- is every comparison and every result true for the values shown?
- does what is SAID match what MOVES?
- is the final state the correct result, and is it marked done?
- do two boxes ever share a slot, or does a box jump somewhere that makes no sense?
List what is wrong in "plan" under an extra key "faults" (short strings, worst first), then
output the corrected, COMPLETE run in the same format. If the run is already entirely
correct, output only {{"ok": true}}.

{review}
{("The board's checks also reported:" + chr(10) + feedback) if feedback else ""}
"""
    return f"""You are a teacher at the whiteboard, about to DRY-RUN {what} for a learner: real values
written in boxes, then compared, moved and marked ONE STEP AT A TIME, each step said aloud.
The learner must be able to follow the run and repeat it alone in an exam, so the run has to
be the real procedure, complete and correct. A picture of boxes that does not actually carry
out the procedure is worthless.

{heard}{correction}
{_FORMAT.replace("__EXTRA__", extra)}
{_EXAMPLE}
{(skill.strip() + chr(10) + "Follow this card for the layout; the rules above still hold." + chr(10)) if skill else ""}
If the topic is NOT a procedure carried out on values or symbols, but a physical object, a
structure or a natural process to be drawn (an organ, a machine, a cycle, an orbit), output
only {{"switch": "figure"}}.

Now work out the run in "plan", then write it."""


# ── Checks ────────────────────────────────────────────────────────────────

def _num(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) < 1e6


def _slot(value: object, steps: int = 2) -> list[float] | None:
    """[col, row] snapped to 1/steps of a slot: halves for a model's run,
    twentieths for a run computed by code (a line of writing spaced by the
    width of its text needs the finer grid to look even)."""
    if isinstance(value, (list, tuple)) and len(value) == 2 and all(_num(v) for v in value):
        return [round(float(value[0]) * steps) / steps, round(float(value[1]) * steps) / steps]
    return None


def _ident(value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    key = re.sub(r"[^A-Za-z0-9_]", "_", str(value).strip())[:24]
    return key or None


_TYPED = [  # what a keyboard forces a model to type -> what a teacher writes
    (re.compile(r"\s*<-+>\s*"), " ⇌ "), (re.compile(r"\s*[-=]+>\s*"), " → "),
    (re.compile(r"<="), "≤"), (re.compile(r">="), "≥"), (re.compile(r"!="), "≠"),
    (re.compile(r"\^2(?!\d)"), "²"), (re.compile(r"\^3(?!\d)"), "³"),
    (re.compile(r"(?<=[\d)]) [xX*] (?=[\d(])"), " × "),
    (re.compile(r"(?<=[\dA-Za-z)])\*(?=[\dA-Za-z(])"), "×"),
    (re.compile(r"\bsqrt\s*\(?(\w+)\)?"), r"√\1"),
]
_CHEMICAL = re.compile(r"chemi|balanc|reaction|molecul|compound|combustion|electrolysis|photosynth|respiration|"
                       r"neutrali[sz]|oxid|reduc", re.I)
_FORMULA = re.compile(r"(?<![A-Za-z0-9₀-₉])\d*(?:\(?[A-Z][a-z]?\d*\)?\d*)+(?![A-Za-z0-9])")
_SUBSCRIPT = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def _typeset(text: str, chemical: bool = False) -> str:
    """Arrows, powers and multiplication signs as written by hand; in a
    chemistry run, formula subscripts too (H2O -> H₂O, 2H2O -> 2H₂O)."""
    for pattern, written in _TYPED:
        text = pattern.sub(written, text)
    if chemical:
        def lower(found: re.Match) -> str:
            token = found.group(0)
            lead = len(token) - len(token.lstrip("0123456789"))
            body = token[lead:]
            if not re.search(r"[A-Za-z)]\d", body):
                return token
            return token[:lead] + re.sub(r"(?<=[A-Za-z)])\d+", lambda m: m.group(0).translate(_SUBSCRIPT), body)
        text = _FORMULA.sub(lower, text)
    return " ".join(text.split())


def _text(value: object, limit: int, chemical: bool = False) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    if isinstance(value, float) and value == int(value):
        value = int(value)
    text = _typeset(" ".join(str(value).split()), chemical)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _squeeze(values: list[float], keep: float) -> dict[float, float]:
    """Old coordinate -> new one, with every unused stretch cut down to `keep`.

    A model spreads a run over the grid ("queue on row 4, result on row 6"),
    and each row it skips is a band of empty board that pushes the working
    apart and shrinks it. Order and adjacency are kept; only gaps close.
    """
    out: dict[float, float] = {}
    last_old = last_new = 0.0
    for n, v in enumerate(sorted(set(values))):
        new = 0.0 if n == 0 else last_new + min(v - last_old, keep)
        out[v] = new
        last_old, last_new = v, new
    return out


def _pairs(value: object, ids: set[str]) -> list[list[str]]:
    out = []
    for pair in value if isinstance(value, list) else []:
        if isinstance(pair, dict):
            pair = [pair.get("from"), pair.get("to")]
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            a, b = _ident(pair[0]), _ident(pair[1])
            if a in ids and b in ids and a != b:
                out.append([a, b])
    return out


def replay(spec: dict) -> list[dict]:
    """The state after the opening frame and after every step:
    ``[{"say", "items": {id: {"at", "on", "mark", "text"}}, "links": [bool], "tints": [mark]}]``."""
    state = {it["id"]: {"at": list(it["at"]), "on": not it.get("hidden"), "mark": it.get("mark", "plain"),
                        "text": it["text"]} for it in spec["items"]}
    links = [not link.get("hidden") for link in spec.get("links", [])]
    tints = [link.get("mark", "plain") for link in spec.get("links", [])]

    def find(a: str, b: str) -> int:
        for i, link in enumerate(spec.get("links", [])):
            if {link["from"], link["to"]} == {a, b}:
                return i
        return -1

    def snap(say: str) -> dict:
        return {"say": say, "items": {k: {**v, "at": list(v["at"])} for k, v in state.items()}, "links": list(links),
                "tints": list(tints)}

    frames = [snap(spec.get("caption") or "")]
    for step in spec["steps"]:
        for key, at in step.get("move", {}).items():
            state[key]["at"] = list(at)
        for key, mark in step.get("mark", {}).items():
            state[key]["mark"] = mark
        for key, text in step.get("set", {}).items():
            state[key]["text"] = text
        for key in step.get("show", []):
            state[key]["on"] = True
        for key in step.get("hide", []):
            state[key]["on"] = False
        for a, b in step.get("link", []):
            if find(a, b) >= 0:
                links[find(a, b)] = True
        for a, b in step.get("unlink", []):
            if find(a, b) >= 0:
                links[find(a, b)] = False
        for a, b, mark in step.get("tint", []):
            if find(a, b) >= 0:
                tints[find(a, b)] = mark
        frames.append(snap(step["say"]))
    return frames


def _half_width(kind: str, text: str) -> float:
    """Half a box's width in columns: a cell or node fills its slot, a card is
    as wide as its words (about 50 px to a column)."""
    return max(0.5, (len(text) * 7.6 + 22) / 100) if kind == "card" else 0.495


def _clashes(frame: dict, kinds: dict[str, str]) -> list[tuple[str, str]]:
    """Pairs of visible boxes that sit on top of each other in this frame."""
    boxes = [(k, v["at"], _half_width(kinds[k], v["text"])) for k, v in frame["items"].items()
             if v["on"] and kinds[k] in ("cell", "node", "card")]
    out = []
    for i, (a, pa, ha) in enumerate(boxes):
        for b, pb, hb in boxes[i + 1:]:
            if abs(pa[0] - pb[0]) < ha + hb and abs(pa[1] - pb[1]) < 0.99:
                out.append((a, b))
    # A note is as wide as its text: about one column per eight characters.
    for key, item in frame["items"].items():
        if not item["on"] or kinds[key] != "note":
            continue
        half = len(item["text"]) / 16
        # A rule (a fraction bar, the line under a sum) is drawn in the gap
        # between two rows of boxes: half a row away is where it belongs.
        reach = 0.3 if set(item["text"]) <= set("—―─-_") else 0.6
        for b, pb, hb in boxes:
            if abs(item["at"][0] - pb[0]) < half + hb + 0.005 and abs(item["at"][1] - pb[1]) < reach:
                out.append((key, b))
    return out


def as_text(spec: dict) -> str:
    """The run as a reader would see it, for a model to mark: one block per
    step with every visible item row by row."""
    kinds = {it["id"]: it.get("kind", "cell") for it in spec["items"]}
    lines: list[str] = []
    for n, frame in enumerate(replay(spec)):
        lines.append(f"START: {frame['say']}" if n == 0 else f"STEP {n}: \"{frame['say']}\"")
        rows: dict[float, list[tuple[float, str]]] = {}
        for key, item in frame["items"].items():
            if not item["on"]:
                continue
            kind = kinds[key]
            text = item["text"]
            shown = {"cell": f"[{text}]", "card": f"[{text}]", "node": f"({text})", "pointer": f"^{text}", "note": f'"{text}"'}[kind]
            if item["mark"] != "plain":
                shown += f"*{item['mark']}"
            rows.setdefault(item["at"][1], []).append((item["at"][0], f"{shown}@{item['at'][0]:g}"))
        for row in sorted(rows):
            lines.append(f"   row {row:g}: " + "  ".join(text for _, text in sorted(rows[row])))
        on = [f"{l['from']}-{l['to']}" + (f"*{tint}" if tint != "plain" else "")
              for l, shown, tint in zip(spec.get("links", []), frame["links"], frame["tints"]) if shown]
        if on:
            lines.append("   links: " + ", ".join(on))
    return "\n".join(lines)


def check_trace_spec(raw: object) -> tuple[dict | None, list[str]]:
    """Clean a model's trace into the spec the board plays, or reject it.

    Returns ``(spec, problems)``. A None spec is unusable; a spec with problems
    is usable but worth one more try. ``spec["_rank"]`` is 2 for a clean run,
    lower when boxes collide or the run is too thin to teach anything.
    """
    if not isinstance(raw, dict):
        return None, ["output must be one JSON object"]
    problems: list[str] = []
    chemical = bool(_CHEMICAL.search(" ".join(str(raw.get(k) or "") for k in ("name", "subject", "caption"))))
    # Halves, as the prompt teaches; a computed run that spaces a line of
    # writing by its text asks for the fine grid ("fine": true).
    grid = 20 if raw.get("trusted") is True and raw.get("fine") is True else 2

    items: list[dict] = []
    seen: set[str] = set()
    for entry in raw.get("items") if isinstance(raw.get("items"), list) else []:
        if not isinstance(entry, dict):
            continue
        key, at = _ident(entry.get("id")), _slot(entry.get("at"), grid)
        kind = entry.get("kind") if entry.get("kind") in KINDS else "cell"
        text = _text(entry.get("text", ""), _TEXT_LIMIT[kind], chemical)
        if key is None or key in seen or at is None or text is None:
            problems.append(f"item {entry.get('id')!r} needs a unique id, text and at:[col,row]")
            continue
        seen.add(key)
        item = {"id": key, "text": text, "at": at, "kind": kind}
        if entry.get("hidden") is True:
            item["hidden"] = True
        if entry.get("mark") in MARKS and entry["mark"] != "plain":
            item["mark"] = entry["mark"]
        items.append(item)
        # A run computed by code may carry a whole table; a model's is held to less.
        if len(items) >= (_MAX_ITEMS * 2 if raw.get("trusted") is True else _MAX_ITEMS):
            break
    if len(items) < 2:
        return None, problems + ["needs at least 2 items, each {id, text, at:[col,row], kind}"]
    kinds = {it["id"]: it["kind"] for it in items}

    links: list[dict] = []
    for entry in raw.get("links") if isinstance(raw.get("links"), list) else []:
        pair = _pairs([entry], seen)
        if not pair:
            continue
        link = {"from": pair[0][0], "to": pair[0][1]}
        if isinstance(entry, dict) and entry.get("arrow") is True:
            link["arrow"] = True
        if isinstance(entry, dict) and entry.get("hidden") is True:
            link["hidden"] = True
        if isinstance(entry, dict) and entry.get("mark") in MARKS and entry["mark"] != "plain":
            link["mark"] = entry["mark"]
        links.append(link)
    linked = [{link["from"], link["to"]} for link in links]

    steps: list[dict] = []
    raw_steps = raw.get("steps") if isinstance(raw.get("steps"), list) else []
    if len(raw_steps) > _MAX_STEPS:
        problems.append(f"{len(raw_steps)} steps is too long to watch: use a smaller input so the whole run fits in 26")
    effective = 0
    now = {it["id"]: it.get("mark", "plain") for it in items}
    settled = dict(now)
    for n, entry in enumerate(raw_steps[:_MAX_STEPS], 1):
        if not isinstance(entry, dict):
            continue
        say = _text(entry.get("say", ""), _SAY_LIMIT, chemical) or ""
        if not say:
            problems.append(f"step {n} says nothing: every step needs \"say\"")
        step: dict = {"say": say}
        unknown: list[str] = []

        def known(mapping: object) -> list[tuple[str, object]]:
            out = []
            for k, v in (mapping.items() if isinstance(mapping, dict) else []):
                key = _ident(k)
                if key in seen:
                    out.append((key, v))
                else:
                    unknown.append(str(k))
            return out

        move = {k: _slot(v, grid) for k, v in known(entry.get("move")) if _slot(v, grid) is not None}
        mark = {k: v for k, v in known(entry.get("mark")) if v in MARKS}
        for k, v in mark.items():
            # "Reset to plain" after a look at a finished box must not un-finish
            # it: the box goes back to what it was before it was looked at.
            if v == "plain" and now.get(k) in _PASSING and settled.get(k) == "done":
                mark[k] = v = "done"
            now[k] = v
            if v not in _PASSING:
                settled[k] = v
        new_text = {k: _text(v, _TEXT_LIMIT[kinds[k]], chemical) for k, v in known(entry.get("set"))
                    if _text(v, _TEXT_LIMIT[kinds[k]], chemical) is not None}
        for name, value in (("move", move), ("mark", mark), ("set", new_text)):
            if value:
                step[name] = value
        for name in ("show", "hide"):
            ids = [_ident(v) for v in entry.get(name) if _ident(v) in seen] if isinstance(entry.get(name), list) else []
            if ids:
                step[name] = ids
        for name in ("link", "unlink"):
            pairs = _pairs(entry.get(name), seen)
            if pairs:
                step[name] = pairs
        # "tint": [[a, b, mark], ...] colours the line between a and b (an edge
        # being looked at, taken into a tree, or rejected).
        tint = []
        for triple in entry.get("tint") if isinstance(entry.get("tint"), list) else []:
            if isinstance(triple, (list, tuple)) and len(triple) == 3 and triple[2] in MARKS:
                a, b = _ident(triple[0]), _ident(triple[1])
                if {a, b} in linked:
                    tint.append([a, b, triple[2]])
        if tint:
            step["tint"] = tint
        if unknown:
            problems.append(f"step {n} names items that do not exist: {', '.join(unknown[:4])}")
        if len(step) > 1:
            effective += 1
        steps.append(step)
    if effective == 0:
        return None, problems + ["no step moves, marks, shows or changes anything: this is not a dry run"]

    # Bring the run to the top-left corner and size the grid to what it uses.
    used = [it["at"] for it in items] + [at for s in steps for at in s.get("move", {}).values()]
    min_c, min_r = min(p[0] for p in used), min(p[1] for p in used)
    if min_c or min_r:
        for p in used:
            p[0], p[1] = p[0] - min_c, p[1] - min_r
    if raw.get("trusted") is not True:
        # Close the bands of board nothing ever stands on. One empty column
        # may stay (it separates groups); empty rows go entirely.
        across = _squeeze([p[0] for p in used], 2.0)
        down = _squeeze([p[1] for p in used], 1.0)
        for p in used:
            p[0], p[1] = across[p[0]], down[p[1]]
    cols = int(max(p[0] for p in used) + 1.5)
    rows = int(max(p[1] for p in used) + 1.5)
    if cols > MAX_COLS or rows > MAX_ROWS:
        problems.append(f"the run uses {cols} columns and {rows} rows: keep it inside {MAX_COLS} x {MAX_ROWS} "
                        "(smaller input, or reuse rows)")
    if cols > 24 or rows > 14:
        return None, problems

    name = _ident(raw.get("name")) or "dry_run"
    name = re.sub(r"_+", "_", name.lower()).strip("_") or "dry_run"
    spec: dict = {"kind": "trace", "name": f"live_{name}", "cols": cols, "rows": rows,
                  "items": items, "links": links, "steps": steps}
    caption = _text(raw.get("caption"), 80, chemical) if isinstance(raw.get("caption"), str) else None
    if caption:
        spec["caption"] = caption

    rank = 2.0
    frames = replay(spec)
    clashing = [(n, pair) for n, frame in enumerate(frames) for pair in _clashes(frame, kinds)]
    if clashing:
        rank -= 0.5
        for n, (a, b) in clashing[:4]:
            at = frames[n]["items"][a]["at"]
            where = "at the start" if n == 0 else f"after step {n}"
            problems.append(f"{where}, {a!r} and {b!r} sit on top of each other near [{at[0]:g},{at[1]:g}]: "
                            "give each its own slot (move the occupant out in the same step; keep notes in "
                            "slots no box ever uses)")
    idle = [it["id"] for it in items if it["kind"] == "pointer"
            and not any(it["id"] in s.get(k, {}) for s in steps for k in ("move", "set"))
            and not any(it["id"] in s.get(k, []) for s in steps for k in ("show", "hide"))]
    if idle and raw.get("trusted") is not True:
        # A pointer that never moves points at nothing in particular.
        for it in [it for it in items if it["id"] in idle]:
            items.remove(it)
        for step in steps:
            for key in idle:
                step.get("mark", {}).pop(key, None)
        spec["links"] = [l for l in links if l["from"] not in idle and l["to"] not in idle]
        frames = replay(spec)
    moved = any("move" in s or "show" in s or "set" in s for s in steps)
    if len(steps) < _MIN_STEPS or effective < len(steps) / 2 or not moved:
        rank -= 0.5
        problems.append(
            f"too thin to be a dry run: {len(steps)} steps, {effective} of them change the board. Carry out "
            "EVERY operation of the procedure as its own step (8-26 steps), moving the values themselves")
    if not any(v["mark"] == "done" for v in frames[-1]["items"].values()):
        problems.append('the final step must mark the result "done"')

    spec["_rank"] = rank
    if isinstance(raw.get("subject"), str) and raw["subject"].strip():
        spec["_subject"] = " ".join(raw["subject"].split())[:60]
    if caption:
        spec["_caption"] = caption
    if _num(raw.get("step")):
        spec["_step"] = int(raw["step"])
    return spec, problems


def public(spec: dict) -> dict:
    return {k: v for k, v in spec.items() if not k.startswith("_")}


def review_text(spec: dict) -> str:
    """What a reviewing call is shown: the replay, then the spec it came from."""
    return (f"THE RUN AS IT PLAYS ([x] cell, (x) node, ^x pointer, \"x\" note, *mark, @column):\n{as_text(spec)}\n\n"
            f"The spec that produced it:\n{json.dumps(public(spec), separators=(',', ':'), ensure_ascii=False)}")
