"""The written working for a linear equation, as a dry run.

Asked to "solve 2x + 3 = 11 step by step", a model produced boxes that ended
with "= 11" still on the board and never wrote x = 4. Solving a linear
equation is arithmetic, so it is done here, exactly, and laid out the way it
is written in an exercise book: one line of working per row, equals signs in
one column, and each term that crosses the equals sign SEEN to cross it and
change sign. See ``backend/trace_library`` for why these runs are computed
rather than asked for.
"""

from __future__ import annotations

import re
from fractions import Fraction

_VAR = r"(?<![A-Za-z])[a-z](?![A-Za-z])"
_TERM = rf"(?:\d+\s*\*?\s*{_VAR}|\d+|{_VAR})"
_SIDE = rf"[+\-−]?\s*{_TERM}(?:\s*[+\-−]\s*{_TERM})*"
_EQUATION = re.compile(rf"({_SIDE})\s*=\s*({_SIDE})")
_PIECE = re.compile(rf"([+\-−]?)\s*(\d*)\s*\*?\s*({_VAR})?")
MINUS = "−"
_GLUE = "^²³/*×÷().,+-−√|<>"   # a character that joins the matched text to more maths
_EQUALS_COL = 3     # the column every "=" sits in, so the lines line up


def _side(text: str) -> tuple[int, int, set[str]]:
    """(coefficient of the unknown, constant, letters used) of one side."""
    coef = const = 0
    letters: set[str] = set()
    for sign, digits, letter in _PIECE.findall(text):
        if not digits and not letter:
            continue
        n = (int(digits) if digits else 1) * (-1 if sign in ("-", MINUS) else 1)
        if letter:
            coef += n
            letters.add(letter)
        else:
            const += n
    return coef, const, letters


def _signed(n: int, first: bool, x: str = "") -> str:
    """A term as it is written: "2x", "+ 3", "− x"."""
    size = abs(n)
    body = f"{'' if x and size == 1 else size}{x}"
    if first:
        return f"{MINUS if n < 0 else ''}{body}"
    return f"{MINUS if n < 0 else '+'} {body}"


def _fraction(value: Fraction) -> str:
    text = str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"
    return text.replace("-", MINUS)


def linear_equation(topic: str) -> dict | None:
    """A raw trace solving the linear equation written in `topic`, or None when
    there is none (or it is not linear in one unknown)."""
    from backend.trace_library import _Run

    topic = topic or ""
    found = _EQUATION.search(topic)
    if not found or topic.count("=") != 1:
        return None
    # The match must be the whole equation. "x^2 - 5x + 6 = 0" also contains
    # "2 - 5x + 6 = 0", and solving that fragment teaches a wrong answer: so
    # nothing mathematical may touch either end of what was matched.
    lead, after = topic[:found.start()], topic[found.end():].lstrip()
    before = lead.rstrip()
    if before and (before[-1] in _GLUE or (before[-1].isalnum() and before == lead
                                             and not found.group(0)[0].isspace())):
        return None
    if after and after[0] in _GLUE and not (after[0] in ".," and not after[1:2].isdigit()):
        return None
    a, b, left_vars = _side(found.group(1))
    c, d, right_vars = _side(found.group(2))
    letters = left_vars | right_vars
    if len(letters) != 1 or a == c or max(abs(v) for v in (a, b, c, d)) > 999:
        return None
    x = next(iter(letters))
    if a == 0:                      # "11 = 2x + 3": read it the other way round
        a, b, c, d = c, d, a, b
    if a == 1 and b == 0 and c == 0:
        return None                 # "x = 5" is already solved
    a0, b0, c0, d0 = a, b, c, d
    answer = Fraction(d - b, a - c)
    shown = _fraction(answer)

    original = " ".join(found.group(0).replace("-", MINUS).split())
    run = _Run("linear_equation", "solving a linear equation", f"Solve {original}")
    lines: list[list[str]] = []
    count = 0
    row = 0

    def new(text: str, at: list[float], kind: str = "cell", hidden: bool = True) -> str:
        nonlocal count
        count += 1
        return run.item(f"t{count}", text, at, kind, hidden)

    def left_col(i: int, terms: int) -> int:
        return _EQUALS_COL - terms + i

    def write(left: list[str | None], right: list[str | None], hidden: bool = True) -> list[str]:
        """One line of working on `row`. None leaves a gap for a term on its way."""
        ids = [new(t, [left_col(i, len(left)), row], hidden=hidden) for i, t in enumerate(left) if t is not None]
        ids.append(new("=", [_EQUALS_COL, row], "note", hidden))
        ids += [new(t, [_EQUALS_COL + 1 + j, row], hidden=hidden) for j, t in enumerate(right) if t is not None]
        lines.append(ids)
        return ids

    def older() -> dict[str, str]:
        return {k: "dim" for line in lines[:-1] for k in line}

    def carry(say: str, src: list[float], text_from: str, text_to: str, left: list[str | None],
              right: list[str | None], dest_col: int) -> None:
        """The next line: unchanged terms are written, one term travels to it."""
        nonlocal row
        mover = new(text_from, src)
        row += 1
        ids = write(left, right)
        lines[-1].append(mover)
        run.step(say, show=ids + [mover], move={mover: [dest_col, row]}, set={mover: text_to},
                 mark={**older(), mover: "active"})

    def settle(say: str, left: list[str], right: list[str], changed: str, final: bool = False) -> None:
        """The next line: the arithmetic is done. `changed` is the new value."""
        nonlocal row
        row += 1
        ids = write(left, right)
        mark = older()
        if final:
            mark.update({k: "done" for k in ids})
        else:
            texts = {it["id"]: it["text"] for it in run.raw["items"]}
            mark.update({k: "compare" for k in ids if texts[k] == changed})
        run.step(say, show=ids, mark=mark)

    first_left = [_signed(a, True, x)] + ([_signed(b, False)] if b else [])
    first_right = ([_signed(c, True, x)] + ([_signed(d, False)] if d else [])) if c else [_signed(d, True)]
    write(first_left, first_right, hidden=False)
    run.step(f"Goal: get {x} alone on one side. Whatever is done to one side is done to the other.")

    if c:
        if d:
            # Keep one thing moving at a time: constants first leave the right.
            carry(f"{'Subtract' if d > 0 else 'Add'} {abs(d)} {'from' if d > 0 else 'to'} both sides: "
                  f"{_signed(d, False)} crosses over as {_signed(-d, False)}.",
                  [_EQUALS_COL + 2, row], _signed(d, False), _signed(-d, False),
                  [_signed(a, True, x)] + ([_signed(b, False)] if b else []) + [None], [_signed(c, True, x)],
                  left_col(2 if b else 1, 3 if b else 2))
            total = b - d
            if b:
                settle(f"Work it out: {_signed(b, True)} {_signed(-d, False)} = {_signed(total, True)}.",
                       [_signed(a, True, x)] + ([_signed(total, False)] if total else []), [_signed(c, True, x)],
                       _signed(total, False))
            b, d = total, 0
        terms = 3 if b else 2
        carry(f"{'Subtract' if c > 0 else 'Add'} {_signed(abs(c), True, x)} {'from' if c > 0 else 'to'} both sides: "
              f"the {x} term crosses over and changes sign.",
              [_EQUALS_COL + 1, row], _signed(c, True, x), _signed(-c, False, x),
              [_signed(a, True, x), None] + ([_signed(b, False)] if b else []), ["0"], left_col(1, terms))
        combined = a - c
        settle(f"Collect the {x} terms: {_signed(a, True, x)} {_signed(-c, False, x)} = {_signed(combined, True, x)}.",
               [_signed(combined, True, x)] + ([_signed(b, False)] if b else []), ["0"], _signed(combined, True, x))
        a, c = combined, 0
    if b:
        carry(f"{'Subtract' if b > 0 else 'Add'} {abs(b)} {'from' if b > 0 else 'to'} both sides: "
              f"{_signed(b, False)} crosses over as {_signed(-b, False)}.",
              [left_col(1, 2), row], _signed(b, False), _signed(-b, False),
              [_signed(a, True, x)], [_signed(d, True), None], _EQUALS_COL + 2)
        result = d - b
        settle(f"Work it out: {_signed(d, True)} {_signed(-b, False)} = {_signed(result, True)}."
               + (f" So {x} = {shown}." if a == 1 else ""),
               [_signed(a, True, x)], [_signed(result, True)], _signed(result, True), final=(a == 1))
        d, b = result, 0
    if a != 1:
        divisor = str(a) if a > 0 else f"({MINUS}{abs(a)})"
        carry(f"{x} is multiplied by {_signed(a, True)}, so divide both sides by {_signed(a, True)}.",
              [left_col(0, 1), row], _signed(a, True, x), f"÷ {divisor}", [x], [_signed(d, True), None],
              _EQUALS_COL + 2)
        settle(f"Work it out: {_signed(d, True)} ÷ {divisor} = {shown}. So {x} = {shown}.", [x], [shown], shown,
               final=True)

    value = a0 * answer + b0
    text = f"Check: both sides = {_fraction(value)} ✓"
    if c0 == 0 and answer.denominator == 1:
        product = f"{a0}×{shown}" if answer >= 0 else f"{a0}×({shown})"
        text = f"Check: {product} {_signed(b0, False)} = {d0} ✓" if b0 else f"Check: {product} = {d0} ✓"
    check = new(text.replace("-", MINUS), [_EQUALS_COL, row + 1], "note")
    run.step(f"Check: put {x} = {shown} back into the first line. Both sides agree.",
             show=[check], mark={check: "done"})
    return run.raw
