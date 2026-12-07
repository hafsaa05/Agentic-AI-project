"""Singly linked list dry runs the board runs itself.

The list is drawn the way a textbook draws it: a head box, nodes joined by
arrows, NULL at the end. Inserting or deleting re-points arrows one at a time,
in the order a program does it, and only then does the drawing close up, so
the learner sees why the order of the two pointer updates matters.
"""

from __future__ import annotations

import re

from backend.trace_library import _NUMBER, _Run, _listing

_DEFAULT = [10, 20, 30, 40]
# Columns from one node to the next: room for the arrow. The checker snaps
# every position to half a column, so the layout keeps to halves.
_GAP = 1.5
_MAX_NODES = 6


def _say(text: str) -> str:
    return text if len(text) <= 118 else text[:115].rstrip(" ,;") + "…"


def _slot(k: int) -> list[float]:
    return [1.5 + k * _GAP, 1.0]


def _under(k: int) -> list[float]:
    return [1.5 + k * _GAP, 2.0]


def _null_at(count: int) -> list[float]:
    return [1.5 + count * _GAP, 1.0]


class _List:
    """The drawing: head box, node boxes in a row, a NULL note, two pointers."""

    def __init__(self, run: _Run, values: list[int], extra: int | None = None):
        self.run = run
        self.order = [f"v{k}" for k in range(len(values))]      # node ids in list order
        self.text = {key: str(v) for key, v in zip(self.order, values)}
        run.item("head", "head", [0, 1])
        for k, key in enumerate(self.order):
            run.item(key, values[k], _slot(k))
        run.item("null", "NULL", _null_at(len(values)), "note")
        run.item("temp", "temp", _under(0), "pointer", hidden=True)
        run.item("prev", "prev", _under(0), "pointer", hidden=True)
        if extra is not None:
            self.text["new"] = str(extra)
            run.item("new", extra, [0, 0], hidden=True)
        self.start = [("head", self.order[0])] + list(zip(self.order, self.order[1:])) + [(self.order[-1], "null")]

    def name(self, key: str) -> str:
        return self.text.get(key, "NULL")

    def closed_up(self) -> dict[str, list[float]]:
        """Where everything stands once the drawing is straightened."""
        out = {key: _slot(k) for k, key in enumerate(self.order)}
        out["null"] = _null_at(len(self.order))
        return out

    def finish(self) -> dict:
        """Declare each arrow once, in the direction it is drawn.

        The board matches link/unlink by the pair alone, so an arrow may never
        be declared both ways round."""
        seen: dict[frozenset, dict] = {}
        for a, b in self.start:
            seen[frozenset((a, b))] = {"from": a, "to": b, "arrow": True}
        for step in self.run.raw["steps"]:
            for a, b in step.get("link", []):
                seen.setdefault(frozenset((a, b)), {"from": a, "to": b, "arrow": True, "hidden": True})
        self.run.raw["links"] = list(seen.values())
        return self.run.raw


def _walk(run: _Run, lst: _List, stop: int, why: str = "") -> None:
    """temp from the first node to node index ``stop`` (0-based), one hop per step."""
    first = lst.order[0]
    run.step(_say(f"temp starts at the first node, {lst.name(first)}{why if stop == 0 else ''}."), show=["temp"],
             move={"temp": _under(0)}, mark={first: "compare"})
    for k in range(1, stop + 1):
        run.step(_say(f"temp = temp.next: temp moves to {lst.name(lst.order[k])}{why if k == stop else ''}."),
                 move={"temp": _under(k)}, mark={lst.order[k - 1]: "plain", lst.order[k]: "compare"})


def insert(values: list[int], value: int, position: int) -> dict | None:
    """Insert ``value`` so that it becomes node number ``position`` (1-based)."""
    values = values[:_MAX_NODES]
    if not values:
        return None
    count = len(values)
    position = max(1, min(position, count + 1))
    where = ("at the head" if position == 1 else "at the end" if position == count + 1
             else f"at position {position}")
    run = _Run("linked_list_insert", "linked list insertion",
               f"Insert {value} {where} of the linked list {_listing(values)}")
    lst = _List(run, values, value)
    k = position - 1                                  # index the new node will have
    before = lst.order[k - 1] if k > 0 else "head"
    after = lst.order[k] if k < count else "null"
    # The new node is made above the gap it will fill.
    above = [_slot(k)[0] - 0.5, 0.0] if k < count else [_null_at(count)[0], 0.0]
    next(it for it in run.raw["items"] if it["id"] == "new")["at"] = above
    run.step(_say(f"Make a new node holding {value}."), show=["new"], mark={"new": "active"})
    pointed = lst.name(after)
    if before == "head":
        run.step(_say(f"new.next = head: {value} points to {pointed}, the old first node."),
                 link=[["new", after]], mark={after: "compare"} if after != "null" else {})
        run.step(_say(f"head = new: head now points to {value}."), unlink=[["head", after]],
                 link=[["head", "new"]], mark={"head": "compare"})
    else:
        _walk(run, lst, k - 1, ", the node the new one goes after" if k < count else ", the last node")
        owner = lst.name(before)
        run.step(_say(f"new.next = temp.next: {value} points to {pointed}."), link=[["new", after]])
        lost = f" Doing it the other way round would lose {pointed}." if after != "null" else ""
        run.step(_say(f"temp.next = new: {owner} now points to {value}.{lost}"),
                 unlink=[[before, after]], link=[[before, "new"]])
    lst.order.insert(k, "new")
    run.step(_say(f"Straighten the drawing. The list is now {_listing(lst.name(x) for x in lst.order)}."),
             move=lst.closed_up(), hide=["temp"],
             mark={x: "plain" for x in lst.order if x != "new"} | {"new": "done", "head": "plain"})
    return lst.finish()


def delete(values: list[int], value: int | None = None, position: int | None = None) -> dict | None:
    """Delete the first node holding ``value``, or node number ``position`` (1-based)."""
    values = values[:_MAX_NODES]
    if len(values) < 2:
        return None
    count = len(values)
    if value is None:
        position = max(1, min(position or count // 2 + 1, count))
    what = (f"Delete {value} from" if value is not None else "Delete the first node of" if position == 1
            else "Delete the last node of" if position == count else f"Delete node {position} of")
    run = _Run("linked_list_delete", "linked list deletion", f"{what} the linked list {_listing(values)}")
    lst = _List(run, values)
    if value is not None and value not in values:
        run.step(_say(f"Look for {value}: temp starts at the first node, {values[0]}."), show=["temp"],
                 move={"temp": _under(0)}, mark={lst.order[0]: "compare"})
        for k in range(1, count):
            run.step(_say(f"{values[k - 1]} is not {value}: temp moves on to {values[k]}."),
                     move={"temp": _under(k)}, mark={lst.order[k - 1]: "dim", lst.order[k]: "compare"})
        run.step(_say(f"{values[-1]} is not {value} and temp.next is NULL: {value} is not in the list. "
                      "Nothing is deleted."), mark={lst.order[-1]: "dim", "null": "wrong"}, hide=["temp"])
        return lst.finish()
    k = values.index(value) if value is not None else position - 1
    gone = lst.order[k]
    nxt = lst.order[k + 1] if k + 1 < count else "null"
    shown = lst.name(nxt)
    lifted = {gone: [_slot(k)[0], 0.0]}
    if k == 0:
        run.step(_say(f"The node to delete, {lst.name(gone)}, is the first: temp = head."), show=["temp"],
                 move={"temp": _under(0)}, mark={gone: "wrong"})
        run.step(_say(f"head = head.next: head now points to {shown}."), unlink=[["head", gone]],
                 link=[["head", nxt]], move=lifted, hide=["temp"])
    else:
        found = (lambda j: f"{values[j - 1]} is not {value}: ") if value is not None else (lambda j: "")
        run.step(_say(f"temp starts at the first node, {values[0]}; prev will trail one node behind."),
                 show=["temp"], move={"temp": _under(0)}, mark={lst.order[0]: "compare"})
        for j in range(1, k + 1):
            run.step(_say(f"{found(j)}prev = temp, temp = temp.next. temp is at {values[j]}."),
                     show=["prev"] if j == 1 else [], move={"prev": _under(j - 1), "temp": _under(j)},
                     mark={lst.order[j - 1]: "plain", lst.order[j]: "compare"})
        owner = lst.name(lst.order[k - 1])
        hit = f"Found {value}. " if value is not None else ""
        run.step(_say(f"{hit}prev.next = temp.next: {owner} now points to {shown}, skipping {lst.name(gone)}."),
                 unlink=[[lst.order[k - 1], gone]], link=[[lst.order[k - 1], nxt]],
                 move=lifted, mark={gone: "wrong"}, hide=["temp"])
    run.step(_say(f"Free the node holding {lst.name(gone)}: nothing points to it any more."), hide=[gone])
    lst.order.remove(gone)
    run.step(_say(f"Close the gap. The list is now {_listing(lst.name(x) for x in lst.order)}."),
             move=lst.closed_up(), hide=["prev"], mark={x: "done" for x in lst.order})
    return lst.finish()


def search(values: list[int], value: int) -> dict | None:
    values = values[:_MAX_NODES]
    if len(values) < 2:
        return None
    run = _Run("linked_list_search", "linked list search", f"Search for {value} in the linked list {_listing(values)}")
    lst = _List(run, values)
    run.step(_say(f"Start at the head: temp points to the first node, {values[0]}."), show=["temp"],
             move={"temp": _under(0)}, mark={lst.order[0]: "compare"})
    for k, key in enumerate(lst.order):
        if values[k] == value:
            run.step(_say(f"{values[k]} = {value}: found at position {k + 1}."), mark={key: "done"})
            return lst.finish()
        if k + 1 < len(values):
            run.step(_say(f"{values[k]} is not {value}: temp = temp.next, now at {values[k + 1]}."),
                     move={"temp": _under(k + 1)}, mark={key: "dim", lst.order[k + 1]: "compare"})
    run.step(_say(f"{values[-1]} is not {value} and temp.next is NULL: {value} is not in the list."),
             mark={lst.order[-1]: "dim", "null": "wrong"}, hide=["temp"])
    return lst.finish()


def traverse(values: list[int]) -> dict | None:
    values = values[:_MAX_NODES]
    if len(values) < 2:
        return None
    run = _Run("linked_list_traversal", "linked list traversal", f"Traverse the linked list {_listing(values)}")
    lst = _List(run, values)
    run.step(_say(f"temp = head: start at the first node and print {values[0]}."), show=["temp"],
             move={"temp": _under(0)}, mark={lst.order[0]: "done"})
    for k in range(1, len(values)):
        run.step(_say(f"temp = temp.next: print {values[k]}."), move={"temp": _under(k)},
                 mark={lst.order[k]: "done"})
    run.step(_say(f"temp.next is NULL: stop. Printed {_listing(values)}."), mark={"null": "done"}, hide=["temp"])
    return lst.finish()


# ── Which one a topic asks for ────────────────────────────────────────────

_LIST = re.compile(r"\blinked[\s-]?lists?\b", re.I)
_NOT_THIS = re.compile(r"\b(doubly|double|circular|reverse|reversal|reversing|merge|cycle|loop|polynomial|"
                       r"sort\w*|stack|queue|implement\w*|vs\.?|versus|difference|compare|comparison|"
                       r"advantages?|disadvantages?|applications?|arrays?)\b", re.I)
_VALUE = r"(?:\s+(?:a\s+|the\s+)?(?:new\s+)?(?:node\s+)?(?:with\s+)?(?:value\s+|data\s+)?(-?\d{1,4})\b)?"
_INSERT = re.compile(r"\b(insert\w*|add|adding|push\w*|append\w*)\b" + _VALUE, re.I)
_DELETE = re.compile(r"\b(delet\w*|remov\w*|pop\w*)\b" + _VALUE, re.I)
_FIND = re.compile(r"\b(search\w*|find\w*|look\w*\s+for)\b(?:\s+(?:for\s+)?(-?\d{1,4})\b)?", re.I)
_TRAVERSE = re.compile(r"\b(travers\w*|print\w*|display\w*)\b", re.I)
_HEAD = re.compile(r"\b(beginning|start|front|head|first)\b", re.I)
_TAIL = re.compile(r"\b(end|tail|last)\b", re.I)
_AT = re.compile(r"\b(?:at|in|from)\s+(?:the\s+)?(position|index|pos\.?)\s*(\d{1,2})\b", re.I)
_AFTER = re.compile(r"\b(after|before)\s+(?:the\s+)?(?:node\s+)?(?:with\s+)?(?:value\s+)?(-?\d{1,4})\b", re.I)


def match(topic: str) -> dict | None:
    if not _LIST.search(topic) or _NOT_THIS.search(topic):
        return None
    numbers = [(m.start(), int(m.group())) for m in _NUMBER.finditer(topic)]
    used: set[int] = set()                    # text offsets of numbers that are not list values

    def take(found: re.Match | None, group: int) -> int | None:
        if not found or found.group(group) is None:
            return None
        used.add(found.start(group))
        return int(found.group(group))

    def the_list() -> list[int]:
        rest = [v for start, v in numbers if start not in used]
        return rest if len(rest) >= 2 else list(_DEFAULT)

    ins, dele, find = _INSERT.search(topic), _DELETE.search(topic), _FIND.search(topic)
    at = _AT.search(topic)
    position = take(at, 2)
    if position is not None and at.group(1).lower() == "index":
        position += 1                         # index 2 is the third node
    anchored = _AFTER.search(topic)
    anchor = take(anchored, 2)

    if dele and (not ins or dele.start() < ins.start()):
        value = take(dele, 2)
        values = the_list()
        if value is None and position is None:
            tail_text = topic[dele.start():]
            if _HEAD.search(tail_text) or dele.group(1).lower().startswith("pop"):
                position = 1
            elif _TAIL.search(tail_text):
                position = len(values[:_MAX_NODES])
        return delete(values, value, position)
    if ins:
        value = take(ins, 2)
        values = the_list()[:_MAX_NODES]
        value = 25 if value is None else value
        if anchor is not None and anchor in values:
            position = values.index(anchor) + (2 if anchored.group(1).lower() == "after" else 1)
        elif position is None:
            tail_text = topic[ins.start():]
            tail = ins.group(1).lower().startswith("append") or bool(_TAIL.search(tail_text))
            head = bool(_HEAD.search(tail_text)) or ins.group(1).lower().startswith("push")
            position = 1 if head and not tail else len(values) + 1 if tail else min(3, len(values) + 1)
        return insert(values, value, position)
    if find:
        value = take(find, 2)
        values = the_list()
        return search(values, value if value is not None else values[min(2, len(values) - 1)])
    if _TRAVERSE.search(topic):
        return traverse(the_list())
    # "Linked list" on its own: the most telling operation, an insertion in the middle.
    return insert(the_list(), 25, 3)
