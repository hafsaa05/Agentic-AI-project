"""Ideas explained as moving diagrams: roles, organisations, systems, processes.

"What is a forward deployed engineer?" has no numbers to trace, and a model
asked to draw it freehand makes boxes with no words and tubes with dots. A
teacher at a whiteboard does something else: names the people involved and
draws who hands what to whom, draws the loop the work goes round, puts the
idea beside the things it is confused with, and lists what to remember.

Here the model only writes that content (actors, flows, stages, a comparison,
points, one sentence each) and this module lays it out and animates it, scene
after scene on one board: cards sized to their words, arrows that light up as
what passes slides along them, a table that fills row by row. Every position is
computed here, so a small model cannot put two boxes on top of each other.
Same trace format as ``backend/live_trace``, using its "card" items.
"""

from __future__ import annotations

import math
import re

from backend.trace_chemistry import _px
from backend.trace_library import _Run

COLS = 12                    # the board always spans columns 0..11: 50 px to a column
_PX, _PY = 50.0, 57.8        # px to a column and to a row at that span (frontend trace.ts)
_CARD_H = 37.8               # a card's height in px at that span
_SAY = 118


class ConceptError(ValueError):
    """The content cannot be drawn; the message says what to fix."""


# ── Text ──────────────────────────────────────────────────────────────────

def _words(value: object) -> str:
    return " ".join(str(value or "").replace("\n", " ").split()).strip()


def clip(text: object, most: int) -> str:
    """Shorten a label to `most` characters at a word boundary, never with an
    ellipsis: "Forward Deployed Engineer (FDE)" -> "Forward Deployed Engineer"."""
    text = _words(text).strip(" .;:,")
    if len(text) <= most:
        return text
    bare = re.sub(r"\s*\([^)]*\)", "", text).strip(" .;:,")
    if bare and len(bare) <= most:
        return bare
    text = bare or text
    cut = text[:most + 1].rsplit(" ", 1)[0].strip(" .;:,-&")
    if not cut or len(cut) > most:
        cut = text[:most].strip()
    words = cut.split(" ")
    while len(words) > 1 and words[-1].lower() in {"and", "or", "of", "the", "a", "an", "to", "for", "with", "in", "on", "by"}:
        words.pop()
    return " ".join(words)


def _sentence(text: str) -> str:
    text = _words(text)
    if not text:
        return ""
    text = text[0].upper() + text[1:]
    return text if text[-1] in ".!?" else text + "."


def _break(text: str) -> int:
    """Where to split a sentence too long for one step: at the last clause
    boundary (a comma, a dash, "and", "so", "to", "which", "who") that leaves
    a reasonable first part, else at the last space."""
    room = text[:_SAY - 1]
    for pattern in (r"[,;:—]\s", r"\s(?:and|but|so|because|which|who|while|to|by)\s"):
        spots = [m.start() + (1 if pattern.startswith("[") else 0) for m in re.finditer(pattern, room)]
        spots = [p for p in spots if p >= 40]
        if spots:
            return spots[-1]
    return room.rsplit(" ", 1)[0].__len__()


def sentences(text: object) -> list[str]:
    """Split prose into sentences that each fit one spoken step.

    A sentence too long for one step is cut at a clause and the first piece
    ends with a dash, so the next step reads as its continuation ("... inside
    a customer's team —" then "to make the product solve their problem.")
    rather than as a fragment standing alone with a capital and a full stop."""
    out: list[str] = []
    for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", _words(text)):
        part = _sentence(part)
        while len(part) > _SAY:
            cut = _break(part)
            out.append(part[:cut].rstrip(" ,;:—-") + " —")
            part = part[cut:].lstrip(" ,;:—-")
        if part:
            out.append(part)
    return out


def say(text: object) -> str:
    """One step's sentence: whole sentences that fit in 118 characters."""
    parts = sentences(text)
    if not parts:
        return ""
    out = parts[0]
    for part in parts[1:]:
        if len(out) + 1 + len(part) > _SAY:
            break
        out += " " + part
    return out


def _pair(text: object, seps: str = "|:") -> tuple[str, str]:
    """"Embed: sit with the customer" -> ("Embed", "sit with the customer")."""
    text = _words(text)
    for sep in seps:
        if sep in text:
            head, tail = text.split(sep, 1)
            if head.strip() and (sep == "|" or len(head) <= 40):
                return head.strip(), tail.strip()
    return text, ""


# ── Geometry (px, so cards and notes are measured as the board draws them) ─

def _card_half(text: str) -> float:
    """Half a card's width in px: its words plus padding (frontend cardWidth),
    and never less than the checker's own estimate."""
    return max(_px(text) + 22, len(text) * 7.6 + 22, 50) / 2      # 50: the checker's narrowest card


def _fit(text: object, most: int, width: float) -> str:
    """A card label at most `most` characters and `width` px wide."""
    out = clip(text, most)
    while len(out) > 1 and _card_half(out) * 2 > width:
        out = clip(out, len(out) - 1)
    return out


def _note_half(text: str) -> float:
    return max(_px(text), len(text) * 6.25) / 2 + 4


class _Box:
    """A rectangle on the board in px, centred at (x, y)."""

    def __init__(self, x: float, y: float, hw: float, hh: float):
        self.x, self.y, self.hw, self.hh = x, y, hw, hh

    def hits(self, other: "_Box", gap: float = 0.0) -> bool:
        return abs(self.x - other.x) < self.hw + other.hw + gap and abs(self.y - other.y) < self.hh + other.hh + gap


def _at(x: float, y: float) -> list[float]:
    """px -> [column, row] on the board's 1/20 grid."""
    return [round(x / _PX * 20) / 20, round(y / _PY * 20) / 20]


def _px_of(at: list[float]) -> tuple[float, float]:
    return at[0] * _PX, at[1] * _PY


def _near_segment(box: _Box, a: tuple[float, float], b: tuple[float, float], pad: float) -> bool:
    """Whether the segment a-b passes through `box` grown by `pad`."""
    for k in range(41):
        t = k / 40
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        if abs(x - box.x) < box.hw + pad and abs(y - box.y) < box.hh + pad:
            return True
    return False


def _clear_of(card: _Box, x: float, y: float) -> bool:
    """A token at (x, y) is clear of a card, by the board and by the checker."""
    dx, dy = abs(x - card.x) / _PX, abs(y - card.y) / _PY
    return dx >= card.hw / _PX + 0.09 or dy >= 0.64


def _token_path(a: _Box, b: _Box, cards: list[_Box], others: list[_Box] = ()) -> tuple[list[float], list[float]] | None:
    """Where a token leaves card a and where it stops short of card b, clear of
    every card on the board; None when the line has no such stretch."""
    def at(t: float) -> tuple[float, float]:
        return a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t

    def clear(t: float) -> bool:
        x, y = _px_of(_at(*at(t)))
        return all(_clear_of(card, x, y) for card in cards) and not any(_Box(x, y, 6, 8).hits(o) for o in others)
    ts = [k / 100 for k in range(101) if clear(k / 100)]
    if len(ts) < 2 or ts[-1] - ts[0] < 0.2:
        return None
    return _at(*at(ts[0])), _at(*at(ts[-1]))


class _Space:
    """Everything already standing in a scene, for placing labels clear of it."""

    def __init__(self) -> None:
        self.boxes: list[_Box] = []
        self.lines: list[tuple[tuple[float, float], tuple[float, float]]] = []

    def free(self, box: _Box) -> bool:
        if box.x - box.hw < -20 or box.x + box.hw > COLS * _PX - 5 or box.y < 0.8 * _PY or box.y > 8.45 * _PY:
            return False
        if any(box.hits(other, 3) for other in self.boxes):
            return False
        return not any(_near_segment(box, a, b, 2) for a, b in self.lines)

    def label(self, text: str, a: _Box, b: _Box, side: int, centre: tuple[float, float]) -> list[float] | None:
        """A spot for a link's label beside its middle, on `side` (+1/-1, or 0
        for whichever side faces away from the scene's centre)."""
        hw, hh = _note_half(text), 13.0       # 13: the checker wants notes 0.6 rows off a card
        dx, dy = b.x - a.x, b.y - a.y
        length = math.hypot(dx, dy) or 1
        nx, ny = -dy / length, dx / length
        mx, my = (a.x + b.x) / 2, (a.y + b.y) / 2
        if side == 0:
            side = 1 if (mx + nx - centre[0]) ** 2 + (my + ny - centre[1]) ** 2 >= (mx - nx - centre[0]) ** 2 + (my - ny - centre[1]) ** 2 else -1
        for t in (0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74):
            px, py = a.x + dx * t, a.y + dy * t
            for s in (1, -1) if side == 0 else (side, -side):
                for gap in (5, 12, 22, 34, 48):
                    # Distance from the line to the label's nearest edge.
                    if abs(dy) >= abs(dx):     # a steep line: step sideways until clear of it
                        reach = hw + hh * abs(dx / dy) + gap
                        sign = (1 if nx * s > 0 else -1) if nx else s
                        box = _Box(px + sign * reach, py, hw, hh)
                    else:                      # a flat line: step up or down
                        reach = hh + hw * abs(dy / dx) + gap
                        sign = (1 if ny * s > 0 else -1) if ny else s
                        box = _Box(px, py + sign * reach, hw, hh)
                    snapped = _at(box.x, box.y)
                    box = _Box(*_px_of(snapped), hw, hh)
                    if self.free(box):
                        self.boxes.append(box)
                        return snapped
        return None


# ── Content the model writes ──────────────────────────────────────────────

def _items(value: object, most: int) -> list:
    if isinstance(value, str):
        value = [v for v in re.split(r"\s*[\n;]\s*", value) if v.strip()]
    return list(value)[:most] if isinstance(value, (list, tuple)) else []


def _name_of(value: object) -> str:
    if isinstance(value, dict):
        value = value.get("name") or value.get("label") or value.get("title") or ""
    return _words(value)


def _flow_of(value: object) -> tuple[str, str, str, str] | None:
    """"A -> B: label | sentence" (or a dict) -> (a, b, label, sentence)."""
    if isinstance(value, dict):
        a = _words(value.get("from") or value.get("source"))
        b = _words(value.get("to") or value.get("target"))
        label = _words(value.get("label") or value.get("what") or value.get("gives"))
        line = _words(value.get("say") or value.get("sentence") or value.get("why"))
        return (a, b, label, line) if a and b else None
    text = _words(value)
    m = re.match(r"(.+?)\s*(?:->|→|=>|—>|-->|\bto\b)\s*(.+)$", text)
    if not m:
        return None
    a, rest = m.group(1).strip(), m.group(2)
    line = ""
    if "|" in rest:
        rest, line = rest.split("|", 1)
    if ":" in rest:
        b, label = rest.split(":", 1)
    else:
        b, label = rest, ""
    return a.strip(), b.strip(), label.strip(), line.strip()


def _match_actor(name: str, actors: list[str]) -> int | None:
    low = name.lower().strip(" .")
    for i, actor in enumerate(actors):
        if actor.lower() == low:
            return i
    for i, actor in enumerate(actors):
        a = actor.lower()
        if low and (low in a or a in low):
            return i
    initials = "".join(w[0] for w in low.split() if w)
    for i, actor in enumerate(actors):
        short = "".join(w[0] for w in actor.lower().split() if w)
        if len(low) >= 2 and (low == short or initials == actor.lower()):
            return i
    return None


# ── Scenes ────────────────────────────────────────────────────────────────

_SLOTS = {                     # [column, row] centres for 2-5 actors; the first is the main one
    2: [(2.6, 4.5), (8.4, 4.5)],
    3: [(5.5, 1.9), (8.5, 6.9), (2.5, 6.9)],
    4: [(2.7, 2.0), (8.3, 2.0), (8.3, 6.9), (2.7, 6.9)],
    5: [(5.5, 1.7), (9.1, 4.2), (7.7, 7.2), (3.3, 7.2), (1.9, 4.2)],
}


class _Builder:
    def __init__(self, title: str, topic: str):
        self.run = _Run("concept", "concept", clip(title, 70))
        self.run.item("pinL", "·", [0, 0], "note", hidden=True)       # fixes the board's span: 50 px a column
        self.run.item("pinR", "·", [COLS - 1, 0], "note", hidden=True)
        self.run.item("head", "", [5.5, 0], "note")
        self.scene: list[str] = []         # ids standing in the current scene
        self.links: list[list[str]] = []   # links standing in the current scene
        self.n = 0

    def key(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}{self.n}"

    def card(self, text: str, at: list[float]) -> str:
        key = self.run.item(self.key("c"), text, at, "card", hidden=True)
        return key

    def note(self, text: str, at: list[float]) -> str:
        return self.run.item(self.key("n"), text, at, "note", hidden=True)

    def link(self, a: str, b: str, arrow: bool) -> None:
        self.run.raw["links"].append({"from": a, "to": b, "arrow": arrow, "hidden": True})

    def step(self, said: str, **changes: object) -> None:
        # A line that already fits is said as is: re-splitting it would
        # capitalise the second half of a sentence cut in two ("... sites —"
        # then "often in hard places.") into a fragment of its own.
        line = _words(said)
        said = line if 0 < len(line) <= _SAY and line[-1] in ".!?—" else say(line)
        if said:
            self.run.step(said, **changes)

    def open_scene(self, heading: str) -> dict:
        """Changes that clear the last scene away and put up the new heading."""
        changes: dict = {"set": {"head": clip(heading, 34)}}
        if self.scene:
            changes["hide"] = list(self.scene)
        if self.links:
            changes["unlink"] = [list(l) for l in self.links]
        self.scene, self.links = [], []
        return changes


def _merge(a: dict, b: dict) -> dict:
    out = {k: (list(v) if isinstance(v, list) else dict(v)) for k, v in a.items()}
    for k, v in b.items():
        if k in out and isinstance(v, list):
            out[k] = out[k] + v
        elif k in out and isinstance(v, dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def _definition(bd: _Builder, title: str, definition: str) -> None:
    lines = sentences(definition) or [f"{title} is the idea this board explains."]
    key = bd.card(clip(title, 30), [5.5, 4.3])
    bd.step(lines[0], **_merge(bd.open_scene("What it is"), {"show": [key], "mark": {key: "active"}}))
    bd.scene.append(key)
    last = 3
    while last < len(lines) and lines[last - 1].endswith("—"):     # never stop on a half sentence
        last += 1
    for n, line in enumerate(lines[1:last]):
        bd.step(line, mark={key: "done" if n % 2 == 0 else "active"})


def _flows(bd: _Builder, actors: list[str], flows: list[tuple[int, int, str, str]], intro: str) -> None:
    count = {i: 0 for i in range(len(actors))}
    for a, b, _, _ in flows:
        count[a] += 1
        count[b] += 1
    order = sorted(range(len(actors)), key=lambda i: (-count[i], i))
    most = 26 if len(actors) <= 4 else 20
    slots = _SLOTS[len(actors)]
    keys: dict[int, str] = {}
    boxes: dict[int, _Box] = {}
    space = _Space()
    for slot, i in zip(slots, order):
        text = _fit(actors[i], most, 205.0 if len(actors) == 5 else 270.0)
        x, y = slot[0] * _PX, slot[1] * _PY
        keys[i] = bd.card(text, [slot[0], slot[1]])
        boxes[i] = _Box(x, y, _card_half(text), _CARD_H / 2)
        space.boxes.append(boxes[i])
    pairs: dict[frozenset, list[int]] = {}
    for n, (a, b, _, _) in enumerate(flows):
        pairs.setdefault(frozenset((a, b)), []).append(n)
    for pair in pairs:
        a, b = sorted(pair)
        space.lines.append(((boxes[a].x, boxes[a].y), (boxes[b].x, boxes[b].y)))
    centre = (sum(b.x for b in boxes.values()) / len(boxes), sum(b.y for b in boxes.values()) / len(boxes))
    # What passes along each link is its label, and the label itself travels:
    # it starts beside the sender and slides along the line to its place.
    movers: dict[int, tuple[str, list[float]]] = {}
    for pair, ns in pairs.items():
        sides = [0] if len(ns) == 1 else [1, -1]
        for n, side in zip(ns, sides + [0] * len(ns)):
            a, b, label, _ = flows[n]
            # Both directions of a pair are measured along one line (low -> high),
            # so "+1" and "-1" are opposite sides whichever way each flow runs.
            lo, hi = sorted((a, b))
            text = clip(label, 24)
            at = space.label(text, boxes[lo], boxes[hi], side, centre) if text else None
            if text and at is None:
                text = clip(label, 14)
                at = space.label(text, boxes[lo], boxes[hi], side, centre) if text else None
            if at is not None:
                x, y = _px_of(at)
                mx, my = (boxes[a].x + boxes[b].x) / 2, (boxes[a].y + boxes[b].y) / 2
                begin = _at(x + (boxes[a].x - mx) * 0.7, y + (boxes[a].y - my) * 0.7)
                movers[n] = (bd.note(text, begin), at)
            else:                       # nothing written to carry: a dot runs along the line
                path = _token_path(boxes[a], boxes[b], list(boxes.values()), space.boxes)
                if path:
                    movers[n] = (bd.note("●", path[0]), path[1])

    first = _merge(bd.open_scene("Who works with whom"), {"show": [keys[i] for i in order]})
    bd.scene += [keys[i] for i in order]
    first["mark"] = {keys[order[0]]: "active"}
    names = [actors[i] for i in order]
    listed = f"{', '.join(names[:-1])} and {names[-1]}"
    bd.step(intro or (f"Three sides make this work: {listed}." if len(names) == 3 else f"Who is involved: {listed}."),
            **first)
    lit: list[str] = []
    told: list[str] = []
    dot = None
    for n, (a, b, label, line) in enumerate(flows):
        pair = frozenset((a, b))
        lo, hi = sorted((a, b))
        key, stop = movers.get(n, (None, None))
        changes: dict = {"show": [key] if key else [], "move": {key: stop} if key else {},
                         "mark": {**{k: "plain" for k in lit}, keys[a]: "done", keys[b]: "active"}}
        ends = next((l for l in bd.links if set(l) == {keys[a], keys[b]}), None)
        if ends is None:
            arrow = len({flows[m][0] for m in pairs[pair]}) == 1
            ends = [keys[a], keys[b]] if arrow else [keys[lo], keys[hi]]
            bd.link(*ends, arrow)
            bd.links.append(ends)
            changes["link"] = [list(ends)]
        changes["tint"] = [[ends[0], ends[1], "active"]]
        for prev in range(n):          # the links already walked turn quiet green
            if frozenset(flows[prev][:2]) != pair:
                e = next(l for l in bd.links if set(l) == {keys[flows[prev][0]], keys[flows[prev][1]]})
                if [e[0], e[1], "done"] not in changes["tint"]:
                    changes["tint"].append([e[0], e[1], "done"])
        if dot:
            changes["hide"] = [dot]
        dot = key if key and next(it for it in bd.run.raw["items"] if it["id"] == key)["text"] == "●" else None
        # The label being told is in colour; the ones already told step back,
        # so four labels round one card never leave the eye guessing which.
        if key and not dot:
            changes["mark"][key] = "active"
        for old in told:
            changes["mark"][old] = "dim"
        told = [key] if key and not dot else []
        if key:
            bd.scene.append(key)
        lit = [keys[a], keys[b]]
        line = line or f"{actors[a]} to {actors[b]}: {label or 'they work together'}."
        bd.step(line, **changes)


_COMES_ROUND = re.compile(r"\b(cycl\w*|loops?|again|repeat\w*|iterat\w*|feedback|feeds?\s+back|fed\s+back|continuous\w*|"
                          r"ongoing|circular|recur\w*|start(?:s)?\s+over|round\s+and\s+round)\b", re.I)


def _cycle(bd: _Builder, stages: list[tuple[str, str]], intro: str, loops: bool = True) -> None:
    """Stages told one after another round a ring. `loops` False is a chain
    that ends at its last stage: the causes of a war, the steps of a policy,
    do not "run again, a little better each time"."""
    n = len(stages)
    cx, cy, rx, ry = 5.5, 4.85, 3.7, 2.85
    keys: list[str] = []
    boxes: list[_Box] = []
    for i, (name, _) in enumerate(stages):
        angle = -math.pi / 2 + 2 * math.pi * i / n
        at = [round((cx + rx * math.cos(angle)) * 20) / 20, round((cy + ry * math.sin(angle)) * 20) / 20]
        text = _fit(name, 20, 165.0)
        keys.append(bd.card(text, at))
        boxes.append(_Box(at[0] * _PX, at[1] * _PY, _card_half(text), _CARD_H / 2))
    for i in range(n if loops else n - 1):
        bd.link(keys[i], keys[(i + 1) % n], True)
    for i, (name, detail) in enumerate(stages):
        changes: dict = {"show": [keys[i]], "mark": {keys[i]: "active"}}
        if i == 0:
            changes = _merge(bd.open_scene("How the work runs"), changes)
            line = intro + " " if intro else ""
            line += f"First, {name}: {detail}" if detail else f"First, {name}."
        else:
            prev = keys[i - 1]
            changes["mark"][prev] = "done"
            changes["link"] = [[prev, keys[i]]]
            changes["tint"] = [[prev, keys[i], "active"]] + ([[keys[i - 2], prev, "done"]] if i >= 2 else [])
            line = f"Then {name}: {detail}" if detail else f"Then {name}."
        bd.scene += changes["show"]
        bd.links += changes.get("link", [])
        bd.step(say(line) or f"{name}.", **changes)
    if not loops:
        bd.run.raw["steps"][-1].setdefault("mark", {})[keys[-1]] = "done"
    elif n >= 3:
        changes = {"link": [[keys[-1], keys[0]]],
                   "mark": {keys[-1]: "done", keys[0]: "active"},
                   "tint": [[keys[-1], keys[0], "active"], [keys[-2], keys[-1], "done"]]}
        bd.links.append([keys[-1], keys[0]])
        bd.step(f"Then back to {stages[0][0]}: the loop runs again, a little better each time round.", **changes)


def _compare(bd: _Builder, columns: list[str], rows: list[tuple[str, list[str]]], hero: str) -> None:
    xs = {2: [5.2, 9.2], 3: [4.3, 7.5, 10.7]}[len(columns)]
    most = {2: 22, 3: 17}[len(columns)]
    room = {2: 190.0, 3: 154.0}[len(columns)]           # px: neighbours are 200 / 160 px apart
    top = round((4.4 - len(rows) * 0.6) * 20) / 20       # the table sits in the middle of the board
    heads = [bd.card(_fit(c, most, room), [x, top]) for c, x in zip(columns, xs)]
    first = _merge(bd.open_scene("How it differs"), {"show": heads, "mark": {heads[0]: "active"}})
    bd.scene += heads
    others = columns[1:]
    bd.step(f"How is {columns[0]} different from {' and '.join(others)}?", **first)
    previous: list[str] = []
    for r, (label, cells) in enumerate(rows):
        row = round((top + 1.2 * (r + 1)) * 20) / 20
        name = bd.note(clip(label, 13), [1.3, row])
        keys = [bd.card(_fit(c, most, room) or "-", [x, row]) for c, x in zip(cells, xs)]
        changes = {"show": [name] + keys,
                   "mark": {**{k: "plain" for k in previous}, keys[0]: "active", **{k: "compare" for k in keys[1:]}}}
        if r == 0:
            changes["mark"][heads[0]] = "plain"
        bd.scene += changes["show"]
        previous = keys
        line = f"{label}"
        for i in range(len(columns)):
            if not cells[i]:
                continue
            part = f"{' —' if line == label else ';'} {columns[i]}: {cells[i]}"
            if len(line) + len(part) + 1 > _SAY:
                break
            line += part
        line = line + "."
        bd.step(line, **changes)
    if previous:
        bd.run.raw["steps"][-1]["mark"] = {**bd.run.raw["steps"][-1]["mark"]}


def _points(bd: _Builder, points: list[tuple[str, str]], summary: str) -> None:
    rows = [4.4 - (len(points) - 1) * 0.7 + 1.4 * i for i in range(len(points))]
    keys = [bd.card(clip(short, 30), [5.5, round(r * 20) / 20]) for (short, _), r in zip(points, rows)]
    for i, (short, line) in enumerate(points):
        changes: dict = {"show": [keys[i]], "mark": {keys[i]: "active"}}
        if i == 0:
            changes = _merge(bd.open_scene("Remember"), changes)
        else:
            changes["mark"][keys[i - 1]] = "done"
        bd.scene.append(keys[i])
        bd.step(line or short, **changes)
    if summary:
        bd.step(summary, mark={k: "done" for k in keys}, set={"head": "In short"})
    elif keys:
        bd.run.raw["steps"][-1]["mark"][keys[-1]] = "done"


def explain(content: dict, topic: str = "") -> dict:
    """The moving explainer for one idea. Raises ConceptError when there is
    too little to draw (the message says what to add)."""
    if not isinstance(content, dict):
        raise ConceptError("the arguments must be a JSON object")
    title = clip(content.get("title") or topic or "This idea", 60)
    definition = _words(content.get("definition") or content.get("what"))

    actors = [clip(_name_of(a), 40) for a in _items(content.get("actors") or content.get("who"), 5)]
    actors = [a for a in dict.fromkeys(actors) if a]
    flows: list[tuple[int, int, str, str]] = []
    for value in _items(content.get("flows") or content.get("arrows"), 8):
        flow = _flow_of(value)
        if flow is None:
            continue
        a, b, label, line = flow
        ia, ib = _match_actor(a, actors), _match_actor(b, actors)
        for side, name in (("a", a), ("b", b)):
            if (ia if side == "a" else ib) is None and len(actors) < 5:
                actors.append(clip(name, 40))
                if side == "a":
                    ia = len(actors) - 1
                else:
                    ib = len(actors) - 1
        if ia is None or ib is None or ia == ib:
            continue
        flows.append((ia, ib, label, line))
    flows = flows[:6]
    used = sorted({i for f in flows for i in f[:2]})
    if len(used) < len(actors) and len(used) >= 2:
        # Actors nobody hands anything to are dropped: the picture is the flows.
        remap = {old: new for new, old in enumerate(used)}
        actors = [actors[i] for i in used]
        flows = [(remap[a], remap[b], l, s) for a, b, l, s in flows]

    stages = []
    for value in _items(content.get("cycle") or content.get("stages") or content.get("steps"), 6):
        if isinstance(value, dict):
            name, detail = _words(value.get("name") or value.get("stage")), _words(value.get("detail") or value.get("say"))
        else:
            name, detail = _pair(value)
        if name:
            stages.append((name, detail))

    compare = content.get("compare") or content.get("comparison") or {}
    columns: list[str] = []
    rows: list[tuple[str, list[str]]] = []
    if isinstance(compare, dict):
        columns = [_words(c) for c in _items(compare.get("columns"), 3) if _words(c)]
        for value in _items(compare.get("rows"), 5):
            if isinstance(value, dict):
                label = _words(value.get("label") or value.get("row"))
                cells = [_words(c) for c in _items(value.get("cells") or value.get("values"), 3)]
            elif isinstance(value, (list, tuple)):
                label, cells = _words(value[0]) if value else "", [_words(c) for c in value[1:4]]
            else:
                label, rest = _pair(value, ":")
                cells = [c.strip() for c in rest.split("|")] if rest else []
            if label and cells:
                cells = (cells + [""] * len(columns))[:len(columns)]
                rows.append((label, cells))

    points = []
    for value in _items(content.get("points") or content.get("key_points"), 5):
        short, line = _pair(value, "|")
        if not line:
            line = short
            short = clip(short.split(":")[0] if ":" in short and len(short.split(":")[0]) <= 30 else short, 30)
        if short:
            points.append((short, line))
    summary = _words(content.get("summary"))

    has_flow = len(actors) >= 2 and flows
    has_cycle = len(stages) >= 3
    has_compare = 2 <= len(columns) <= 3 and rows
    if not (has_flow or has_cycle or has_compare or len(points) >= 2):
        raise ConceptError('nothing to draw: give "actors" with "flows" ("A -> B: what passes | one sentence"), '
                           'or a "cycle" of 3-6 stages, or a "compare" table, or 2-5 "points"')

    bd = _Builder(title, topic)
    _definition(bd, title, definition)
    if has_flow:
        _flows(bd, actors, flows, _words(content.get("flow_intro")))
    if has_cycle:
        loops = content.get("loop")
        if not isinstance(loops, bool):
            # Not said: a loop only when the words say it comes round again.
            told = " ".join([title, definition, _words(content.get("cycle_intro"))] + [f"{a} {b}" for a, b in stages])
            loops = bool(_COMES_ROUND.search(told))
        _cycle(bd, stages, _words(content.get("cycle_intro")), loops)
    if has_compare:
        _compare(bd, columns, rows[:5], title)
    if len(points) >= 1:
        _points(bd, points, summary)
    elif summary:
        bd.step(summary, set={"head": "In short"})
    raw = bd.run.raw
    raw["fine"] = True
    for step in raw["steps"]:
        for k in [k for k, v in step.items() if v in ([], {})]:
            del step[k]
    return raw
