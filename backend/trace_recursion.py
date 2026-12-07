"""Recursion as a dry run computed by code: the tree of calls.

What confuses a learner about recursion is the order: a call that cannot
finish until the calls it makes have finished, and values that travel back
UP. The board grows the call tree in the exact order the computer makes the
calls, marks the base cases, and when a call returns, its value is seen to
rise along the edge to the caller that was waiting for it. Fibonacci also
says how often the same call was repeated, the reason memoisation exists.
Same trace format as ``backend/live_trace``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.trace_library import _Run


def _say(text: str) -> str:
    return text if len(text) <= 118 else text[:117].rsplit(" ", 1)[0].rstrip(",;:") + "."


@dataclass
class _Call:
    label: str                       # written in the circle: "f(3)"
    args: tuple
    children: list["_Call"] = field(default_factory=list)
    value: int = 0
    base: bool = False
    x: float = 0.0
    depth: int = 0
    key: str = ""


@dataclass(frozen=True)
class _Rule:
    """One recursive function: how a call splits, and how its value is made."""
    name: str
    title: str                       # "factorial"
    caption: str                     # "f(n) = n × f(n − 1), f(1) = 1"
    label: object                    # args -> "f(3)"
    children: object                 # args -> list of child args ([] at a base case)
    combine: object                  # (args, child values) -> (value, how it is worked out)
    base_say: object                 # args -> "f(1) = 1: the base case"


def _factorial() -> _Rule:
    return _Rule(
        "factorial", "factorial", "f(n) = n × f(n − 1), and f(1) = 1",
        lambda a: f"f({a[0]})",
        lambda a: [] if a[0] <= 1 else [(a[0] - 1,)],
        lambda a, v: (1, "1") if not v else (a[0] * v[0], f"{a[0]} × {v[0]} = {a[0] * v[0]}"),
        lambda a: f"f({a[0]}) = 1: the base case, no more calls")


def _fibonacci() -> _Rule:
    return _Rule(
        "fibonacci", "Fibonacci", "F(n) = F(n − 1) + F(n − 2), F(1) = 1, F(0) = 0",
        lambda a: f"F({a[0]})",
        lambda a: [] if a[0] <= 1 else [(a[0] - 1,), (a[0] - 2,)],
        lambda a, v: (a[0], str(a[0])) if not v else (v[0] + v[1], f"{v[0]} + {v[1]} = {v[0] + v[1]}"),
        lambda a: f"F({a[0]}) = {a[0]}: a base case, no more calls")


def _power(x: int) -> _Rule:
    return _Rule(
        "power", f"powers of {x}", f"p(n) = {x} × p(n − 1), and p(0) = 1, so p(n) = {x}ⁿ",
        lambda a: f"p({a[0]})",
        lambda a: [] if a[0] == 0 else [(a[0] - 1,)],
        lambda a, v: (1, "1") if not v else (x * v[0], f"{x} × {v[0]} = {x * v[0]}"),
        lambda a: "p(0) = 1: the base case, no more calls")


def _digits() -> _Rule:
    return _Rule(
        "sum_of_digits", "sum of digits", "s(n) = last digit + s(n without it), and s(0) = 0",
        lambda a: f"s({a[0]})",
        lambda a: [] if a[0] == 0 else [(a[0] // 10,)],
        lambda a, v: (0, "0") if not v else (a[0] % 10 + v[0], f"{a[0] % 10} + {v[0]} = {a[0] % 10 + v[0]}"),
        lambda a: "s(0) = 0: the base case, no digits left")


def _gcd() -> _Rule:
    return _Rule(
        "gcd", "Euclid's GCD", "gcd(a, b) = gcd(b, a mod b), and gcd(a, 0) = a",
        lambda a: f"g({a[0]},{a[1]})",
        lambda a: [] if a[1] == 0 else [(a[1], a[0] % a[1])],
        lambda a, v: (a[0], str(a[0])) if not v else (v[0], f"{v[0]}"),
        lambda a: f"gcd({a[0]}, 0) = {a[0]}: the base case")


def _build(rule: _Rule, args: tuple, depth: int = 0) -> _Call:
    call = _Call(rule.label(args), args, depth=depth)
    kids = rule.children(args)
    call.children = [_build(rule, k, depth + 1) for k in kids]
    call.base = not kids
    call.value = rule.combine(args, [c.value for c in call.children])[0]
    return call


def _place(root: _Call, gap: float) -> list[_Call]:
    """Leaves in slots left to right; each parent centred over its children."""
    calls: list[_Call] = []
    slot = [0.0]

    def walk(c: _Call) -> None:
        calls.append(c)
        for k in c.children:
            walk(k)
        if not c.children:
            c.x = slot[0]
            slot[0] += gap
        else:
            c.x = (c.children[0].x + c.children[-1].x) / 2

    walk(root)
    for n, c in enumerate(calls):
        c.key = f"c{n}"
    return calls


def call_tree(rule: _Rule, args: tuple) -> dict | None:
    root = _build(rule, args)
    calls = _place(root, 1.5)
    if len(calls) > 15 or max(c.depth for c in calls) > 6:
        return None
    row = 1.7 if max(c.depth for c in calls) <= 4 else 1.35
    run = _Run(f"recursion_{rule.name}", f"recursion: {rule.title}", f"{root.label}, where {rule.caption}"[:80])
    run.raw["fine"] = True
    for c in calls:
        run.item(c.key, c.label, [c.x, c.depth * row], "node", hidden=c is not root)
    links = []
    beside: dict[str, list[float]] = {}
    for c in calls:
        for k in c.children:
            links.append({"from": c.key, "to": k.key, "hidden": True})
            # The value a call returns starts on the call and comes to rest
            # beside the middle of the edge up to its caller.
            mx, my = (c.x + k.x) / 2, (c.depth + k.depth) * row / 2
            side = 0.45 if k.x >= c.x else -0.45
            beside[f"v{k.key}"] = [round((mx + side) * 20) / 20, round(my * 20) / 20]
            run.item(f"v{k.key}", str(k.value), [k.x, k.depth * row], "note", hidden=True)
    run.raw["links"] = links
    run.item("ans", f"= {root.value}", [root.x + 1.1, 0], "note", hidden=True)
    # The call stack beside the tree: a frame is pushed when a call is made and
    # popped when it returns, so the stack is exactly the path of waiting calls.
    deepest = max(c.depth for c in calls)
    sx = max(c.x for c in calls) + 2.2
    bottom = deepest * row
    run.item("st", "call stack", [sx, bottom + 0.9], "note")
    for c in calls:
        run.item(f"k{c.key}", c.label, [c.x, c.depth * row], "cell", hidden=True)

    def slot(c: _Call) -> list[float]:
        return [sx, round((bottom - c.depth) * 20) / 20]

    lit: list[str] = []
    seen_counts: dict[str, int] = {}

    def step(say: str, **changes: object) -> None:
        nonlocal lit
        marks = dict.fromkeys(lit, "plain")
        marks.update(changes.pop("mark", {}) or {})
        lit = [k for k, v in marks.items() if v == "active"]
        run.step(_say(say), mark=marks, **changes)

    done: set[str] = set()

    def visit(c: _Call, parent: _Call) -> None:
        if not c.base:
            seen_counts[c.label] = seen_counts.get(c.label, 0) + 1
        push = {f"k{c.key}": slot(c)}
        frames = {f"k{c.key}": "active", f"k{parent.key}": "plain"}
        if c.base:
            step(rule.base_say(c.args) + ".", show=[c.key, f"k{c.key}"], link=[[parent.key, c.key]], move=push,
                 mark={parent.key: "compare", c.key: "active", **frames})
        else:
            need = " and ".join(k.label for k in c.children)
            step(f"{parent.label} waits. {c.label} needs {need} first.", show=[c.key, f"k{c.key}"],
                 link=[[parent.key, c.key]], move=push, mark={parent.key: "compare", c.key: "active", **frames})
            for k in c.children:
                visit(k, c)
        # Return: the frame is popped and the value rises along the edge to the caller.
        value, worked = rule.combine(c.args, [k.value for k in c.children])
        lead = f"{c.label} = {worked}" if not c.base else f"{c.label} = {value}"
        step(f"{lead}, returned to {parent.label}.", show=[f"v{c.key}"], hide=[f"k{c.key}"],
             move={f"v{c.key}": beside[f"v{c.key}"], f"k{c.key}": [c.x, c.depth * row]},
             tint=[[parent.key, c.key, "done"]],
             mark={c.key: "done", f"v{c.key}": "done", parent.key: "active", f"k{parent.key}": "active"})
        done.add(c.key)

    need = " and ".join(k.label for k in root.children)
    step(f"Call {root.label}, where {rule.caption}." + (f" It needs {need} first." if need else ""),
         show=[f"k{root.key}"], move={f"k{root.key}": slot(root)}, mark={root.key: "active", f"k{root.key}": "active"})
    for k in root.children:
        visit(k, root)
    value, worked = rule.combine(root.args, [k.value for k in root.children])
    repeats = sorted(((label, n) for label, n in seen_counts.items() if n > 1), key=lambda kv: kv[0], reverse=True)
    extra = ""
    if repeats:
        (a, n1), *more = repeats
        named = f"{a} ran {n1} times" + (f" and {more[0][0]} {more[0][1]} times" if more else "")
        extra = f" {named}: memoisation runs each once."
    root_line = f"{root.label} = {worked}" if root.children else f"{root.label} = {value}"
    step(_say(f"{root_line}. {'The stack is empty.' if extra else 'All calls have returned; the stack is empty.'}{extra}"),
         show=["ans"], hide=[f"k{root.key}"], move={f"k{root.key}": [root.x, 0]},
         mark={root.key: "done", "ans": "done"})
    return run.raw


def factorial(n: int) -> dict | None:
    return call_tree(_factorial(), (max(1, min(n, 7)),)) if 1 <= n <= 7 else None


def fibonacci(n: int) -> dict | None:
    return call_tree(_fibonacci(), (n,)) if 2 <= n <= 5 else None


def power(x: int, n: int) -> dict | None:
    return call_tree(_power(x), (n,)) if 1 <= n <= 6 and abs(x) <= 12 else None


def sum_of_digits(n: int) -> dict | None:
    return call_tree(_digits(), (n,)) if 10 <= n <= 999999 else None


def gcd(a: int, b: int) -> dict | None:
    # Kept in the order asked: gcd(12, 18) really calls gcd(18, 12) next, and
    # gcd(100, 0) is the base case at once.
    if a <= 0 or b < 0:
        return None
    return call_tree(_gcd(), (a, b))


# ── Which question asks for one ───────────────────────────────────────────

_RECURSIVE = re.compile(r"\brecurs\w*|\bcall (?:tree|stack)\b|\brecursion tree\b", re.I)
_NOT_THIS = re.compile(r"\b(vs\.?|versus|difference|iterative|loop|complexity|tail|mutual|memoi[sz]ed|dynamic programming|"
                       r"hanoi|binary search|merge sort|quick sort|tree traversal|backtrack)\b", re.I)


def match(topic: str | None) -> dict | None:
    """The call-tree run a question asks for, or None. Never raises."""
    if not topic or not _RECURSIVE.search(topic) or _NOT_THIS.search(topic):
        return None
    numbers = [int(n) for n in re.findall(r"(?<![\w.])\d{1,6}(?![\w.])", topic)]
    try:
        if re.search(r"\bfactorial|\b\d!", topic, re.I):
            return factorial(numbers[0] if numbers else 4)
        if re.search(r"\bfib\w*", topic, re.I):
            return fibonacci(numbers[0] if numbers else 4)
        if re.search(r"\bpower\b|\bexponent|\b\d+\s*\^\s*\d+", topic, re.I):
            found = re.search(r"(\d+)\s*\^\s*(\d+)", topic)
            x, n = (int(found.group(1)), int(found.group(2))) if found else ((numbers + [2, 4])[0], (numbers + [2, 4])[1] if len(numbers) > 1 else 4)
            return power(x, n)
        if re.search(r"\bsum of (?:the )?digits\b", topic, re.I):
            return sum_of_digits(numbers[0] if numbers else 472)
        if re.search(r"\bgcd\b|\bhcf\b|\bgreatest common divisor\b|\beuclid", topic, re.I):
            a, b = (numbers + [48, 18])[:2] if len(numbers) >= 2 else (48, 18)
            return gcd(a, b)
        if re.search(r"\brecursion\b|\brecursive\b", topic, re.I) and not numbers:
            return factorial(4)
    except (ValueError, IndexError, RecursionError):
        return None
    return None
