"""Fraction working as dry runs computed by code.

Written along one line the way a class writes it,

    1/4 + 5/6 = 3/12 + 10/12 = 13/12 = 1 1/12

each fraction a numerator box over a denominator box. A rewritten fraction is
seen to travel from where it was and change as it lands; a divisor is seen to
flip over. Same trace format as ``backend/live_trace``.
"""

from __future__ import annotations

import math
import re

from backend.trace_library import _Run

MINUS = "−"
BAR = "———"


def _say(text: str) -> str:
    return text if len(text) <= 118 else text[:115].rstrip(" ,;") + "…"


def _n(value: int) -> str:
    return str(value).replace("-", MINUS)


def _f(num: int, den: int) -> str:
    return f"{_n(num)}/{den}"


class _Line:
    """Slots along one line: a fraction takes a column, so does a sign."""

    def __init__(self, run: _Run):
        self.run = run
        self.col = 0
        self.count = 0

    def _id(self, stem: str) -> str:
        self.count += 1
        return f"{stem}{self.count}"

    def fraction(self, num: int, den: int, hidden: bool = True, at: float | None = None) -> tuple[str, str, str]:
        """(numerator box, bar, denominator box). ``at`` starts it elsewhere, to travel."""
        x = self.col if at is None else at
        top = self.run.item(self._id("t"), _n(num), [x, 0], hidden=hidden)
        bar = self.run.item(self._id("r"), BAR, [x, 0.5], "note", hidden=hidden)
        low = self.run.item(self._id("d"), den, [x, 1], hidden=hidden)
        return top, bar, low

    def take(self) -> int:
        """The next free column."""
        self.col += 1
        return self.col - 1

    def sign(self, text: str, hidden: bool = True) -> str:
        return self.run.item(self._id("s"), text, [self.take(), 0.5], "note", hidden=hidden)

    def whole(self, value: int) -> str:
        return self.run.item(self._id("w"), _n(value), [self.take(), 0.5], hidden=True)


def _to_slot(ids: tuple[str, str, str], x: int, flip: bool = False) -> dict[str, list[float]]:
    top, bar, low = ids
    return {top: [x, 1 if flip else 0], bar: [x, 0.5], low: [x, 0 if flip else 1]}


def _finish(run: _Run, line: _Line, num: int, den: int, asked: str, last: list[str]) -> None:
    """From num/den to lowest terms, then to a mixed number if improper; then the answer."""
    g = math.gcd(num, den)
    answer = [asked if asked == _f(num, den) else f"{asked} = {_f(num, den)}"]
    if g > 1:
        eq = line.sign("=")
        num, den = num // g, den // g
        if den == 1:
            w = line.whole(num)
            run.step(_say(f"Divide top and bottom by their HCF, {g}: {_f(num * g, g)} = {_n(num)}."),
                     show=[eq, w], mark={k: "plain" for k in last} | {w: "done"})
            run.step(_say(f"Answer: {' = '.join(answer + [_n(num)])}."), mark={w: "done"})
            return
        simple = line.fraction(num, den)
        line.take()
        run.step(_say(f"Divide top and bottom by their HCF, {g}: {_f(num * g, den * g)} = {_f(num, den)}."),
                 show=[eq, *simple], mark={k: "plain" for k in last} | {simple[0]: "active", simple[2]: "active"})
        answer.append(_f(num, den))
        last = [simple[0], simple[2]]
    if abs(num) > den:
        eq = line.sign("=")
        whole, rest = divmod(abs(num), den)
        sign = -1 if num < 0 else 1
        w = line.whole(sign * whole)
        shown, done = [eq, w], [w]
        if rest:
            mixed = line.fraction(rest, den)
            line.take()
            shown += list(mixed)
            done += [mixed[0], mixed[2]]
            say = (f"{_f(abs(num), den)} is more than 1: {abs(num)} ÷ {den} = {whole} remainder {rest}, "
                   f"so it is {_n(sign * whole)} {_f(rest, den)}.")
            answer.append(f"{_n(sign * whole)} {_f(rest, den)}")
        else:
            say = f"{abs(num)} ÷ {den} = {whole} exactly, so {_f(num, den)} = {_n(sign * whole)}."
            answer.append(_n(sign * whole))
        run.step(_say(say), show=shown, mark={k: "plain" for k in last} | {k: "active" for k in done})
        last = done
    run.step(_say("Answer: " + " = ".join(answer) + "."), mark={k: "done" for k in last})


def add_sub(n1: int, d1: int, n2: int, d2: int, minus: bool = False) -> dict | None:
    if min(d1, d2) < 1 or max(d1, d2, abs(n1), abs(n2)) > 999:
        return None
    op = MINUS if minus else "+"
    asked = f"{_f(n1, d1)} {op} {_f(n2, d2)}"
    run = _Run("fraction_subtraction" if minus else "fraction_addition",
               "subtracting fractions" if minus else "adding fractions", f"Work out {asked}")
    line = _Line(run)
    xa = line.take()
    a = line.fraction(n1, d1, hidden=False, at=xa)
    line.sign(op, hidden=False)
    xb = line.take()
    b = line.fraction(n2, d2, hidden=False, at=xb)
    lcm = d1 * d2 // math.gcd(d1, d2)
    tops = (n1, n2)
    used = [a[0], b[0], a[2], b[2]]
    if d1 != d2:
        k1, k2 = lcm // d1, lcm // d2
        run.step(_say(f"The bottoms differ, {d1} and {d2}. Their LCM is {lcm}, so rewrite both fractions "
                      f"over {lcm}."), mark={a[2]: "compare", b[2]: "compare"})
        eq = line.sign("=")
        x1 = line.take()
        c1 = line.fraction(n1, d1, at=xa)            # a copy of 1/4 sets off from where 1/4 is written
        sign2 = line.sign(op)
        x2 = line.take()
        c2 = line.fraction(n2, d2, at=xb)
        tops = (n1 * k1, n2 * k2)
        run.step(_say(f"{_f(n1, d1)} is already over {lcm}." if k1 == 1 else
                      f"{_f(n1, d1)} = {_f(tops[0], lcm)}: multiply top and bottom by {k1}."),
                 show=[eq, *c1], move=_to_slot(c1, x1), set={c1[0]: _n(tops[0]), c1[2]: str(lcm)},
                 mark={a[2]: "plain", b[2]: "plain", c1[0]: "active", c1[2]: "active"})
        run.step(_say(f"{_f(n2, d2)} is already over {lcm}." if k2 == 1 else
                      f"{_f(n2, d2)} = {_f(tops[1], lcm)}: multiply top and bottom by {k2}."),
                 show=[sign2, *c2], move=_to_slot(c2, x2), set={c2[0]: _n(tops[1]), c2[2]: str(lcm)},
                 mark={c1[0]: "plain", c1[2]: "plain", c2[0]: "active", c2[2]: "active"})
        used = [c1[0], c2[0], c2[2]]
    else:
        run.step(_say(f"Both fractions are over {d1} already: just {'subtract' if minus else 'add'} the tops."),
                 mark={a[2]: "compare", b[2]: "compare"})
    total = tops[0] - tops[1] if minus else tops[0] + tops[1]
    eq = line.sign("=")
    result = line.fraction(total, lcm)
    line.take()
    run.step(_say(f"{'Subtract' if minus else 'Add'} the tops: {_n(tops[0])} {op} {_n(tops[1])} = {_n(total)}. "
                  f"The bottom stays {lcm}."),
             show=[eq, *result], mark={k: "plain" for k in used} | {result[0]: "active", result[2]: "active"})
    if total == 0:
        run.step(_say(f"Answer: {asked} = 0."), mark={result[0]: "done", result[2]: "done"})
        return run.raw
    _finish(run, line, total, lcm, asked, [result[0], result[2]])
    return run.raw


def multiply(n1: int, d1: int, n2: int, d2: int, divide: bool = False) -> dict | None:
    if min(d1, d2) < 1 or max(d1, d2, abs(n1), abs(n2)) > 99 or (divide and n2 == 0):
        return None
    op = "÷" if divide else "×"
    asked = f"{_f(n1, d1)} {op} {_f(n2, d2)}"
    run = _Run("fraction_division" if divide else "fraction_multiplication",
               "dividing fractions" if divide else "multiplying fractions", f"Work out {asked}")
    line = _Line(run)
    xa = line.take()
    a = line.fraction(n1, d1, hidden=False, at=xa)
    line.sign(op, hidden=False)
    xb = line.take()
    b = line.fraction(n2, d2, hidden=False, at=xb)
    tops, lows = (a[0], b[0]), (a[2], b[2])
    if divide:
        # Dividing is multiplying by the flipped fraction: its two boxes swap places.
        eq = line.sign("=")
        xc = line.take()
        keep = line.fraction(n1, d1, at=xa)
        times = line.sign("×")
        xf = line.take()
        flip = line.fraction(n2, d2, at=xb)
        sign = -1 if n2 < 0 else 1
        n2, d2 = sign * d2, abs(n2)
        run.step(_say(f"Keep {_f(n1, d1)}, change ÷ to ×, and flip the second fraction over: {_f(n2, d2)}."),
                 show=[eq, *keep, times, *flip], move=_to_slot(keep, xc) | _to_slot(flip, xf, flip=True),
                 set={flip[2]: _n(n2), flip[0]: str(d2)} if sign < 0 else {},
                 mark={flip[0]: "active", flip[2]: "active"})
        tops, lows = (keep[0], flip[2]), (keep[2], flip[0])     # the old bottom box is the new top
    num, den = n1 * n2, d1 * d2
    eq = line.sign("=")
    result = line.fraction(num, den)
    line.take()
    run.step(_say(f"Multiply the tops: {_n(n1)} × {_n(n2)} = {_n(num)}. Multiply the bottoms: {d1} × {d2} = {den}."),
             show=[eq, *result], mark={k: "compare" for k in (*tops, *lows)} |
             {result[0]: "active", result[2]: "active"})
    if num == 0:
        run.step(_say(f"Answer: {asked} = 0."), mark={result[0]: "done", result[2]: "done"})
        return run.raw
    _finish(run, line, num, den, asked, [*tops, *lows, result[0], result[2]])
    return run.raw


def simplify(num: int, den: int) -> dict | None:
    if den < 2 or not 0 < num <= 9999 or den > 9999:
        return None
    g = math.gcd(num, den)
    if g == 1 and num < den:
        return None                              # already in lowest terms: nothing to run
    asked = _f(num, den)
    run = _Run("simplify_fraction", "simplifying fractions", f"Simplify {asked}")
    line = _Line(run)
    xa = line.take()
    a = line.fraction(num, den, hidden=False, at=xa)
    run.step(_say(f"Find the HCF of {num} and {den}: it is {g}." if g > 1 else
                  f"{num} and {den} share no factor, but {asked} is more than 1."),
             mark={a[0]: "compare", a[2]: "compare"})
    _finish(run, line, num, den, asked, [a[0], a[2]])
    return run.raw


# ── Which one a question asks for ─────────────────────────────────────────

_FRAC = r"(-?\d{1,3})\s*/\s*(\d{1,3})"
_PAIR = re.compile(r"(?<![\w./])" + _FRAC + r"\s*(\+|-|−|–|plus|minus|×|\*|x|times|of|÷|divided by|by)\s*"
                   + _FRAC + r"(?![\w./]*\d)", re.I)
_WORDS = re.compile(r"\b(add|subtract|multiply|divide)\s+" + _FRAC + r"\s+(?:and|from|by|with|to)\s+"
                    + _FRAC + r"(?![\w./]*\d)", re.I)
_ONE = re.compile(r"(?<![\w./])" + _FRAC + r"(?![\w./]*\d)")
_MIXED = re.compile(r"\d\s+\d{1,3}\s*/\s*\d")
_NOT_FRACTIONS = re.compile(r"[a-wyz]\s*/|/\s*[a-wyz]|\bdate|\bper\b|\brate\b|\bratio\b|\bspeed\b|\bprobabilit", re.I)


def match(topic: str) -> dict | None:
    topic = topic or ""
    if _MIXED.search(topic) or _NOT_FRACTIONS.search(topic):
        return None
    found = _WORDS.search(topic)
    if found:
        verb = found.group(1).lower()
        n1, d1, n2, d2 = (int(found.group(i)) for i in range(2, 6))
        if verb == "subtract":                       # "subtract a from b" means b − a
            return add_sub(n2, d2, n1, d1, minus=True)
        if verb == "add":
            return add_sub(n1, d1, n2, d2)
        return multiply(n1, d1, n2, d2, divide=verb == "divide")
    found = _PAIR.search(topic)
    if found:
        n1, d1, op, n2, d2 = (found.group(1), found.group(2), found.group(3).lower(), found.group(4),
                              found.group(5))
        n1, d1, n2, d2 = int(n1), int(d1), int(n2), int(d2)
        if op in ("+", "plus"):
            return add_sub(n1, d1, n2, d2)
        if op in ("-", "−", "–", "minus"):
            return add_sub(n1, d1, n2, d2, minus=True)
        if op in ("÷", "divided by") or (op == "by" and re.search(r"\bdivid", topic, re.I)):
            return multiply(n1, d1, n2, d2, divide=True)
        return multiply(n1, d1, n2, d2)
    if re.search(r"\b(simplif\w*|lowest terms|simplest form|reduce|mixed number|improper)\b", topic, re.I):
        one = _ONE.search(topic)
        if one:
            return simplify(int(one.group(1)), int(one.group(2)))
    if re.fullmatch(r"\s*(adding|addition of|add)\s+fractions\s*", topic, re.I):
        return add_sub(1, 4, 5, 6)
    return None
