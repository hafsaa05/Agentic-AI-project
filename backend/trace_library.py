"""Dry runs the board knows by heart.

A model asked to dry-run merge sort has to carry twenty positions through
thirty steps without one slip, and the weaker ones cannot: boxes get
duplicated, a merge quietly turns into a swap. But the procedures a class is
actually examined on are a short, fixed list, and a program that RUNS the
algorithm cannot get the run wrong.

So the standard ones are executed here, on the learner's own numbers when the
question gives some, and recorded as a trace (``backend/live_trace``): the
same format a model would write, checked by the same checker, played by the
same board. No model call, no tokens, no waiting. Anything not on this list
still goes to the model.
"""

from __future__ import annotations

import re

_NUMBER = re.compile(r"(?<![\w.])-?\d{1,4}(?![\w.]*\d)")


class _Run:
    """Collects items and steps; keeps the tracers below readable."""

    def __init__(self, name: str, subject: str, caption: str):
        # "trusted": the checker keeps every pointer, even one this input never moves.
        self.raw: dict = {"name": name, "subject": subject, "caption": caption, "trusted": True,
                          "items": [], "links": [], "steps": []}

    def item(self, key: str, text: object, at: list[float], kind: str = "cell", hidden: bool = False) -> str:
        entry = {"id": key, "text": str(text), "at": list(at), "kind": kind}
        if hidden:
            entry["hidden"] = True
        self.raw["items"].append(entry)
        return key

    def step(self, say: str, **changes: object) -> None:
        self.raw["steps"].append({"say": say, **{k: v for k, v in changes.items() if v}})


def _listing(values: list) -> str:
    return ", ".join(str(v) for v in values)


# ── Sorting ───────────────────────────────────────────────────────────────

def merge_sort(values: list[int]) -> dict:
    values = values[:6]
    n = len(values)
    run = _Run("merge_sort", "merge sort", f"Merge sort on {_listing(values)}")
    ids = [run.item(f"v{i}", v, [i, 0]) for i, v in enumerate(values)]
    value = dict(zip(ids, values))
    cuts: list[tuple[int, int]] = []          # (slot where a right half starts, first row it shows on)

    def col(slot: int, row: int) -> float:
        return slot + sum(1 for at, since in cuts if since <= row and at <= slot)

    def sort(group: list[str], lo: int, depth: int) -> list[str]:
        if len(group) == 1:
            return group
        mid = (len(group) + 1) // 2
        cuts.append((lo + mid, depth + 1))
        left, right = group[:mid], group[mid:]
        run.step(f"Split [{_listing(value[k] for k in group)}] into [{_listing(value[k] for k in left)}] "
                 f"and [{_listing(value[k] for k in right)}].",
                 move={k: [col(lo + i, depth + 1), depth + 1] for i, k in enumerate(group)})
        left, right = sort(left, lo, depth + 1), sort(right, lo + mid, depth + 1)
        final = depth == 0
        out: list[str] = []
        while left and right:
            a, b = left[0], right[0]
            run.step(f"Merge: compare the fronts, {value[a]} and {value[b]}.", mark={a: "compare", b: "compare"})
            small, other = (a, b) if value[a] <= value[b] else (b, a)
            (left if small == a else right).pop(0)
            run.step(f"{value[small]} is smaller than {value[other]}, so {value[small]} goes up next.",
                     move={small: [col(lo + len(out), depth), depth]},
                     mark={small: "done" if final else "plain", other: "plain"})
            out.append(small)
        rest = left or right
        run.step(f"The other side is empty: {_listing(value[k] for k in rest)} "
                 f"{'follows' if len(rest) == 1 else 'follow in order'}.",
                 move={k: [col(lo + len(out) + i, depth), depth] for i, k in enumerate(rest)},
                 mark={k: "done" for k in rest} if final else {})
        return out + rest

    order = sort(ids, 0, 0)
    run.raw["steps"][-1]["say"] = (run.raw["steps"][-1]["say"].rstrip(".")
                                   + f". Sorted: {_listing(value[k] for k in order)}.")[:118]
    return run.raw


def bubble_sort(values: list[int]) -> dict:
    values = values[:6]
    n = len(values)
    run = _Run("bubble_sort", "bubble sort", f"Bubble sort on {_listing(values)}")
    row = [run.item(f"v{i}", v, [i, 0]) for i, v in enumerate(values)]
    value = dict(zip(row, values))
    run.item("j", "j", [0, 1], "pointer")
    last: dict[str, str] = {}
    for done in range(n - 1):
        swapped = False
        for j in range(n - 1 - done):
            a, b = row[j], row[j + 1]
            reset = {k: "plain" for k in last if k not in (a, b)}
            if value[a] > value[b]:
                run.step(f"Pass {done + 1}: compare {value[a]} and {value[b]}.",
                         move={"j": [j, 1]}, mark={**reset, a: "compare", b: "compare"})
                run.step(f"{value[a]} > {value[b]}, so they swap.", move={a: [j + 1, 0], b: [j, 0]})
                row[j], row[j + 1] = b, a
                swapped = True
            else:
                run.step(f"Pass {done + 1}: compare {value[a]} and {value[b]}. In order, no swap.",
                         move={"j": [j, 1]}, mark={**reset, a: "compare", b: "compare"})
            last = {a: "compare", b: "compare"}
        settled = row[n - 1 - done]
        reset = {k: "plain" for k in last if k != settled}
        if not swapped:
            run.step(f"No swaps in pass {done + 1}: the list is sorted: {_listing(value[k] for k in row)}.",
                     mark={k: "done" for k in row}, hide=["j"])
            return run.raw
        run.step(f"Pass {done + 1} done: {value[settled]} has bubbled to its final place.",
                 mark={**reset, settled: "done"})
        last = {}
    run.step(f"Only {value[row[0]]} is left, so it is in place. Sorted: {_listing(value[k] for k in row)}.",
             mark={row[0]: "done"}, hide=["j"])
    return run.raw


def selection_sort(values: list[int]) -> dict:
    values = values[:6]
    n = len(values)
    run = _Run("selection_sort", "selection sort", f"Selection sort on {_listing(values)}")
    row = [run.item(f"v{i}", v, [i, 0]) for i, v in enumerate(values)]
    value = dict(zip(row, values))
    run.item("i", "i", [0, 1], "pointer")
    for i in range(n - 1):
        low = i
        run.step(f"Position {i}: assume {value[row[i]]} is the smallest of the unsorted part.",
                 move={"i": [i, 1]}, mark={row[i]: "active"})
        for j in range(i + 1, n):
            if value[row[j]] < value[row[low]]:
                run.step(f"{value[row[j]]} < {value[row[low]]}: {value[row[j]]} is the new smallest.",
                         mark={row[low]: "plain", row[j]: "active"})
                low = j
            else:
                run.step(f"{value[row[j]]} is not smaller than {value[row[low]]}: keep {value[row[low]]}.",
                         mark={row[j]: "compare"})
                run.raw["steps"][-1]["mark"][row[j]] = "compare"
        reset = {k: "plain" for k in row[i + 1:] if k != row[low]}
        if low == i:
            run.step(f"{value[row[i]]} is already the smallest: it stays at position {i}.",
                     mark={**reset, row[i]: "done"})
        else:
            a, b = row[i], row[low]
            run.step(f"Swap the smallest, {value[b]}, with {value[a]} at position {i}.",
                     move={a: [low, 0], b: [i, 0]}, mark={**reset, b: "done", a: "plain"})
            row[i], row[low] = b, a
    run.step(f"The last value, {value[row[-1]]}, is in place. Sorted: {_listing(value[k] for k in row)}.",
             mark={row[-1]: "done"}, hide=["i"])
    return run.raw


def insertion_sort(values: list[int]) -> dict:
    values = values[:6]
    n = len(values)
    run = _Run("insertion_sort", "insertion sort", f"Insertion sort on {_listing(values)}")
    row = [run.item(f"v{i}", v, [i, 0]) for i, v in enumerate(values)]
    value = dict(zip(row, values))
    run.step(f"A single value is sorted on its own: start with {value[row[0]]}.", mark={row[0]: "done"})
    for i in range(1, n):
        key = row[i]
        run.step(f"Take the next value, {value[key]}, out as the key.", move={key: [i, 1]}, mark={key: "active"})
        slot = i
        while slot > 0 and value[row[slot - 1]] > value[key]:
            moved = row[slot - 1]
            run.step(f"{value[moved]} > {value[key]}, so {value[moved]} shifts one place right.",
                     move={moved: [slot, 0]})
            row[slot] = moved
            slot -= 1
        row[slot] = key
        why = ("nothing left to compare" if slot == 0
               else f"{value[row[slot - 1]]} is not bigger than {value[key]}")
        run.step(f"{why[0].upper() + why[1:]}: insert {value[key]} at position {slot}.",
                 move={key: [slot, 0]}, mark={key: "done"})
    run.raw["steps"][-1]["say"] = (run.raw["steps"][-1]["say"].rstrip(".")
                                   + f". Sorted: {_listing(value[k] for k in row)}.")[:118]
    return run.raw


def quick_sort(values: list[int]) -> dict:
    values = values[:6]
    n = len(values)
    run = _Run("quick_sort", "quick sort", f"Quick sort on {_listing(values)} (last value as pivot)")
    row = [run.item(f"v{i}", v, [i, 0]) for i, v in enumerate(values)]
    value = dict(zip(row, values))
    run.item("i", "i", [0, 1], "pointer", hidden=True)

    def sort(lo: int, hi: int) -> None:
        if lo > hi:
            return
        if lo == hi:
            run.step(f"{value[row[lo]]} is alone in its part, so it is in place.", mark={row[lo]: "done"})
            return
        pivot = row[hi]
        run.step(f"Part [{_listing(value[k] for k in row[lo:hi + 1])}]: pivot is {value[pivot]}. "
                 "i marks where the next smaller value goes.",
                 mark={pivot: "active"}, move={"i": [lo, 1]}, show=["i"])
        i = lo
        for j in range(lo, hi):
            at_j = row[j]
            reset = {k: "plain" for k in row[lo:hi] if k != at_j}
            if value[at_j] < value[pivot]:
                if i == j:
                    run.step(f"{value[at_j]} < pivot {value[pivot]}: it is already at i, so i moves on.",
                             mark={**reset, at_j: "compare"}, move={"i": [i + 1, 1]})
                else:
                    other = row[i]
                    run.step(f"{value[at_j]} < pivot {value[pivot]}: swap it with {value[other]} at i, then i moves on.",
                             mark={**reset, at_j: "compare"},
                             move={at_j: [i, 0], other: [j, 0], "i": [i + 1, 1]})
                    row[i], row[j] = at_j, other
                i += 1
            else:
                run.step(f"{value[at_j]} is not smaller than pivot {value[pivot]}: it stays.",
                         mark={**reset, at_j: "compare"})
        reset = {k: "plain" for k in row[lo:hi]}
        if i == hi:
            run.step(f"Everything is smaller than the pivot: {value[pivot]} is already in its final place.",
                     mark={**reset, pivot: "done"})
        else:
            other = row[i]
            run.step(f"Put the pivot in place: swap {value[pivot]} with {value[other]} at i. "
                     f"{value[pivot]} is now final.",
                     move={pivot: [i, 0], other: [hi, 0]}, mark={**reset, pivot: "done"})
            row[i], row[hi] = pivot, other
        sort(lo, i - 1)
        sort(i + 1, hi)

    sort(0, n - 1)
    run.step(f"Every value is in its final place. Sorted: {_listing(value[k] for k in row)}.", hide=["i"],
             mark={k: "done" for k in row})
    return run.raw


# ── Searching ─────────────────────────────────────────────────────────────

def binary_search(values: list[int], target: int) -> dict:
    values = sorted(set(values))[:10]
    n = len(values)
    run = _Run("binary_search", "binary search", f"Binary search for {target} in {_listing(values)}")
    row = [run.item(f"v{i}", v, [i, 0]) for i, v in enumerate(values)]
    run.item("low", "low", [0, 1], "pointer")
    run.item("high", "high", [n - 1, 2], "pointer")
    run.item("mid", "mid", [0, 3], "pointer", hidden=True)
    low, high = 0, n - 1
    run.step(f"The list is sorted. Look for {target} between low = 0 and high = {high}.")
    probed: str | None = None
    while low <= high:
        mid = (low + high) // 2
        reset = {probed: "dim"} if probed else {}
        run.step(f"mid = ({low} + {high}) // 2 = {mid}. Look at {values[mid]}.",
                 move={"mid": [mid, 3]}, show=["mid"], mark={**reset, row[mid]: "compare"})
        probed = row[mid]
        if values[mid] == target:
            run.step(f"{values[mid]} = {target}: found at index {mid}.", mark={row[mid]: "done"})
            return run.raw
        if values[mid] < target:
            run.step(f"{values[mid]} < {target}: it can only be to the right. low = {mid + 1}.",
                     move={"low": [min(mid + 1, n - 1), 1]}, mark={k: "dim" for k in row[low:mid + 1]})
            low = mid + 1
        else:
            run.step(f"{values[mid]} > {target}: it can only be to the left. high = {mid - 1}.",
                     move={"high": [max(mid - 1, 0), 2]}, mark={k: "dim" for k in row[mid:high + 1]})
            high = mid - 1
    run.step(f"low has passed high: nothing is left to check. {target} is not in the list.",
             mark={k: "wrong" for k in row}, hide=["mid"])
    run.raw["steps"][-1]["mark"]["low"] = "done"
    return run.raw


def linear_search(values: list[int], target: int) -> dict:
    values = values[:8]
    run = _Run("linear_search", "linear search", f"Linear search for {target} in {_listing(values)}")
    row = [run.item(f"v{i}", v, [i, 0]) for i, v in enumerate(values)]
    run.item("i", "i", [0, 1], "pointer")
    run.step(f"Check the values one by one from the left, looking for {target}.")
    for i, v in enumerate(values):
        run.step(f"Index {i}: is {v} equal to {target}?", move={"i": [i, 1]}, mark={row[i]: "compare"})
        if v == target:
            run.step(f"Yes: {target} is found at index {i} after {i + 1} "
                     f"{'check' if i == 0 else 'checks'}.", mark={row[i]: "done"})
            return run.raw
        run.step(f"No, {v} is not {target}: move on.", mark={row[i]: "dim"})
    run.step(f"The end of the list is reached: {target} is not in it.", hide=["i"], mark={row[-1]: "wrong"})
    return run.raw


# ── Stack and queue ───────────────────────────────────────────────────────

def stack(values: list[int]) -> dict:
    values = (values or [5, 8, 3, 7])[:4]
    while len(values) < 4:
        values.append(values[-1] + 2)
    a, b, c, d = values
    ops = [("push", a), ("push", b), ("push", c), ("pop", None), ("push", d), ("pop", None), ("pop", None)]
    run = _Run("stack_push_pop", "stack push and pop", f"Stack: push {a}, {b}, {c}, pop, push {d}, pop, pop")
    depth = 3                                        # most values held at once
    run.item("title", "Stack (last in, first out)", [3.5, 0], "note")
    run.item("top", "← top", [1.25, depth], "note", hidden=True)
    held: list[str] = []
    gone: str | None = None
    for n, (op, v) in enumerate(ops):
        hide = [gone] if gone else []
        gone = None
        if op == "push":
            key = run.item(f"s{n}", v, [3, 1], hidden=True)
            held.append(key)
            level = depth - (len(held) - 1)
            run.step(f"push({v}): {v} goes on top of the stack.", show=[key, "top"], hide=hide,
                     move={key: [0, level], "top": [1.25, level]}, mark={key: "active"} | {k: "plain" for k in held[:-1]})
        else:
            key = held.pop()
            text = next(it["text"] for it in run.raw["items"] if it["id"] == key)
            level = depth - (len(held) - 1)
            below = (f"{next(it['text'] for it in run.raw['items'] if it['id'] == held[-1])} is the top again"
                     if held else "the stack is empty")
            run.step(f"pop(): the top value, {text}, leaves first; {below}.", hide=hide + ([] if held else ["top"]),
                     move={key: [3, 1], **({"top": [1.25, level]} if held else {})},
                     mark={key: "wrong"} | ({held[-1]: "active"} if held else {}))
            gone = key
    left = [next(it["text"] for it in run.raw["items"] if it["id"] == k) for k in held]
    run.step(f"Last in, first out. Left on the stack: {_listing(left) or 'nothing'}.",
             hide=[gone] if gone else [], mark={k: "done" for k in held})
    return run.raw


def queue(values: list[int]) -> dict:
    values = (values or [4, 9, 2, 6])[:4]
    while len(values) < 4:
        values.append(values[-1] + 3)
    a, b, c, d = values
    ops = [("enqueue", a), ("enqueue", b), ("enqueue", c), ("dequeue", None), ("enqueue", d), ("dequeue", None)]
    run = _Run("queue_enqueue_dequeue", "queue enqueue and dequeue",
               f"Queue: enqueue {a}, {b}, {c}, dequeue, enqueue {d}, dequeue")
    run.item("title", "Queue (first in, first out)", [3, 0], "note")
    run.item("front", "front", [1, 2], "pointer", hidden=True)
    run.item("rear", "rear", [1, 3], "pointer", hidden=True)
    text: dict[str, object] = {}
    held: list[tuple[str, int]] = []
    slot = 1
    gone: str | None = None
    for n, (op, v) in enumerate(ops):
        hide = [gone] if gone else []
        gone = None
        if op == "enqueue":
            key = run.item(f"q{n}", v, [7, 1], hidden=True)
            text[key] = v
            held.append((key, slot))
            run.step(f"enqueue({v}): {v} joins at the rear.", show=[key, "front", "rear"], hide=hide,
                     move={key: [slot, 1], "rear": [slot, 3], "front": [held[0][1], 2]},
                     mark={key: "active"} | {k: "plain" for k, _ in held[:-1]})
            slot += 1
        else:
            key, _at = held.pop(0)
            after = f"{text[held[0][0]]} is the new front" if held else "the queue is empty"
            run.step(f"dequeue(): the front value, {text[key]}, leaves first; {after}.", hide=hide,
                     move={key: [0, 0], **({"front": [held[0][1], 2]} if held else {})},
                     mark={key: "wrong"} | {k: "plain" for k, _ in held})
            gone = key
    run.step(f"First in, first out. Still waiting: {_listing(text[k] for k, _ in held) or 'nobody'}.",
             hide=[gone] if gone else [], mark={k: "done" for k, _ in held})
    return run.raw


# ── Which one a topic asks for ────────────────────────────────────────────

_DEFAULT = [38, 27, 43, 3, 9]
_SORTED = [3, 9, 14, 23, 31, 38, 45, 52]

_KNOWN: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bmerge[\s-]?sort", re.I), "merge_sort"),
    (re.compile(r"\bbubble[\s-]?sort", re.I), "bubble_sort"),
    (re.compile(r"\bselection[\s-]?sort", re.I), "selection_sort"),
    (re.compile(r"\binsertion[\s-]?sort", re.I), "insertion_sort"),
    (re.compile(r"\bquick[\s-]?sort", re.I), "quick_sort"),
    (re.compile(r"\bbinary[\s-]?search(?!\s+tree)", re.I), "binary_search"),
    (re.compile(r"\b(linear|sequential)[\s-]?search", re.I), "linear_search"),
    (re.compile(r"\bstack\b(?!\s+(overflow|frame|trace))", re.I), "stack"),
    (re.compile(r"\b(queue|enqueue|dequeue)\b(?!.*\b(priority|circular)\b)", re.I), "queue"),
]
# A stack or a queue inside a bigger question ("how recursion uses the stack")
# is not a request to watch push and pop.
_NOT_THE_SUBJECT = re.compile(r"\b(recursion|recursive|function call|memory|operating system|cpu|process|bfs|dfs|"
                              r"travers\w+|using (a |two )?(stack|queue)s?|infix|postfix|prefix|parenthes\w+|"
                              r"priority|circular|deque|difference|vs\.?|versus|compare|linked[\s-]?lists?)\b", re.I)


def match(topic: str | None) -> dict | None:
    """The raw trace for a topic this module can run itself, else None.

    Numbers written in the question become the input. Never raises: a tracer
    that trips on odd input simply leaves the topic to the model.
    """
    if not topic:
        return None
    try:
        from backend.trace_chemistry import match as chemistry_run
        from backend.trace_dp import match as dp_run
        from backend.trace_moles import match as amount_run
        from backend.trace_equation import linear_equation
        from backend.trace_columns import match as column_run
        from backend.trace_fractions import match as fraction_run
        from backend.trace_graphs import match as graph_run
        from backend.trace_lists import match as list_run
        from backend.trace_maths import arithmetic, quadratic
        from backend.trace_recursion import match as recursion_run
        from backend.trace_weighted import match as weighted_run

        # Chemistry first: it needs real formulas around an arrow (or a named
        # reaction and the word "equation"), which no maths question has.
        # Recursion before arithmetic: "recursive gcd of 48 and 18" is a call tree, not the division ladder.
        solved = (amount_run(topic) or chemistry_run(topic) or dp_run(topic) or recursion_run(topic) or linear_equation(topic)
                  or quadratic(topic) or arithmetic(topic)
                  or fraction_run(topic) or column_run(topic) or weighted_run(topic) or graph_run(topic)
                  or list_run(topic))
    except Exception:  # noqa: BLE001
        solved = None
    if solved is not None:
        return solved
    for pattern, name in _KNOWN:
        if not pattern.search(topic):
            continue
        if name in ("stack", "queue") and _NOT_THE_SUBJECT.search(topic):
            return None
        numbers = [int(m) for m in _NUMBER.findall(topic)]
        try:
            if name in ("binary_search", "linear_search"):
                target = None
                asked = re.search(r"\b(?:for|find|search(?:ing)? for|target(?: is| =)?|key(?: is| =)?)\s+(?:the\s+)?(?:(?:number|value|element|item|key|target)\s+)?(-?\d{1,4})\b", topic, re.I)
                if asked:
                    target = int(asked.group(1))
                    numbers.remove(target) if target in numbers else None
                base = numbers if len(numbers) >= 4 else list(_SORTED)
                if target is None:
                    ordered = sorted(set(base))
                    target = ordered[-2] if name == "binary_search" else base[min(len(base) - 1, 4)]
                elif len(numbers) < 4:
                    # Only the target was given: build a list around it in which
                    # the search needs three probes, not a lucky first one.
                    base = ([target + off for off in (-17, -14, -11, -9, -6, -2, 0, 4)] if target >= 18
                            else sorted(set(base[:7] + [target])))
                return binary_search(base, target) if name == "binary_search" else linear_search(base, target)
            if name in ("stack", "queue"):
                return (stack if name == "stack" else queue)(numbers)
            values = numbers if len(numbers) >= 3 else list(_DEFAULT)
            return {"merge_sort": merge_sort, "bubble_sort": bubble_sort, "selection_sort": selection_sort,
                    "insertion_sort": insertion_sort, "quick_sort": quick_sort}[name](values)
        except Exception:  # noqa: BLE001 - the model gets the topic instead
            return None
    return None
