"""Arithmetic a class is examined on, as dry runs computed by code.

Same idea as ``backend/trace_library``: where the working is a fixed
procedure with one right answer, a program carries it out and the board only
has to show it. Here: HCF by repeated division (and the LCM from it), prime
factorisation by the division ladder, decimal to binary by repeated halving,
and quadratic equations by factorising or, failing that, by the formula.

Every function returns a raw trace (see ``backend/live_trace``) or None when
the numbers do not suit a board (too long a run, too big a value).
"""

from __future__ import annotations

import math
import re
from fractions import Fraction

MINUS = "−"


def _n(value: int) -> str:
    """An integer as written by hand: a real minus sign."""
    return str(value).replace("-", MINUS)


# ── HCF and LCM ───────────────────────────────────────────────────────────

def hcf(a: int, b: int, want_lcm: bool = False) -> dict | None:
    """Euclid's repeated division, one line of working per division."""
    from backend.trace_library import _Run

    if a < b:
        a, b = b, a
    if b < 1 or a > 9999 or a == b:
        return None
    lines: list[tuple[int, int, int, int]] = []
    x, y = a, b
    while y:
        lines.append((x, y, x // y, x % y))
        x, y = y, x % y
    if len(lines) > 7:
        return None
    answer = x
    what = "LCM" if want_lcm else "HCF"
    run = _Run("hcf_by_division", "HCF by repeated division", f"{what} of {a} and {b} by repeated division")
    ids: list[dict[str, str]] = []
    for i, (p, q, times, rest) in enumerate(lines):
        # The first line is written out; on later lines the two numbers arrive
        # from the line above, so they start hidden where they come from.
        start_p = [0, 0] if i == 0 else [2, i - 1]
        start_q = [2, 0] if i == 0 else [6, i - 1]
        ids.append({
            "p": run.item(f"p{i}", p, start_p, hidden=i > 0),
            "eq": run.item(f"eq{i}", "=", [1, i], "note", hidden=True),
            "q": run.item(f"q{i}", q, start_q, hidden=i > 0),
            "x": run.item(f"x{i}", "×", [3, i], "note", hidden=True),
            "t": run.item(f"t{i}", times, [4, i], hidden=True),
            "plus": run.item(f"plus{i}", "+", [5, i], "note", hidden=True),
            "r": run.item(f"r{i}", rest, [6, i], hidden=True),
        })
    result = run.item("result", f"HCF = {answer}", [8.5, len(lines) - 1], "note", hidden=True)

    run.step(f"Divide the larger number by the smaller: {a} ÷ {b}. Keep dividing until nothing is left over.",
             mark={ids[0]["p"]: "compare", ids[0]["q"]: "compare"})
    for i, (p, q, times, rest) in enumerate(lines):
        k = ids[i]
        if i > 0:
            before = ids[i - 1]
            run.step(f"The remainder is not 0. The divisor {p} and the remainder {q} start the next line.",
                     show=[k["p"], k["q"]], move={k["p"]: [0, i], k["q"]: [2, i]},
                     mark={before["q"]: "plain", before["r"]: "plain", k["p"]: "compare", k["q"]: "compare"})
        run.step(f"{q} goes into {p} {'once' if times == 1 else f'{times} times'}: {times} × {q} = {times * q}.",
                 show=[k["eq"], k["x"], k["t"]], mark={k["p"]: "plain", k["q"]: "plain", k["t"]: "active"})
        if rest:
            run.step(f"{p} {MINUS} {times * q} = {rest}, so the remainder is {rest}.",
                     show=[k["plus"], k["r"]], mark={k["t"]: "plain", k["q"]: "compare", k["r"]: "compare"})
        else:
            run.step(f"{p} {MINUS} {times * q} = 0: nothing is left over, so the division stops here.",
                     show=[k["plus"], k["r"]], mark={k["t"]: "plain", k["r"]: "active"})
    last = ids[-1]
    run.step(f"The last divisor is the HCF: the HCF of {a} and {b} is {answer}.",
             show=[result], mark={last["q"]: "done", last["r"]: "plain", result: "done"})
    if want_lcm:
        lcm = a * b // answer
        if lcm > 99_999_999:
            return None
        note = run.item("lcm", f"LCM = {a} × {b} ÷ {answer} = {lcm}"[:34], [4, len(lines)], "note", hidden=True)
        run.step(f"LCM = product ÷ HCF = {a} × {b} ÷ {answer} = {lcm}.", show=[note], mark={note: "done"})
    return run.raw


# ── Prime factorisation ───────────────────────────────────────────────────

def prime_factors(n: int) -> dict | None:
    """The division ladder: divide by the smallest prime that goes, repeat."""
    from backend.trace_library import _Run

    if n < 4 or n > 99_999:
        return None
    ladder: list[tuple[int, int, list[int]]] = []     # (number, prime that divides it, primes that failed first)
    value, prime = n, 2
    while value > 1:
        failed: list[int] = []
        while value % prime:
            failed.append(prime)
            prime += 1 if prime == 2 else 2
            while any(prime % d == 0 for d in range(3, int(prime ** 0.5) + 1, 2)):
                prime += 2
            if prime * prime > value:
                prime = value
        ladder.append((value, prime, failed))
        value //= prime
    if len(ladder) < 2 or len(ladder) > 7:
        return None     # a prime (nothing to factorise) or too long a ladder
    primes = [p for _, p, _ in ladder]
    run = _Run("prime_factorisation", "prime factorisation", f"Prime factors of {n} by repeated division")
    divisors = [run.item(f"d{i}", p, [0, i], hidden=True) for i, p in enumerate(primes)]
    numbers = [run.item(f"n{i}", v, [1, i], hidden=i > 0) for i, (v, _, _) in enumerate(ladder)]
    numbers.append(run.item("one", 1, [1, len(ladder)], hidden=True))
    product = " × ".join(str(p) for p in primes)
    result = run.item("result", f"{n} = {product}"[:34], [4.5, len(ladder) / 2], "note", hidden=True)

    run.step(f"Divide {n} by the smallest prime that goes into it, and keep going until 1 is left.",
             mark={numbers[0]: "compare"})
    for i, (v, p, failed) in enumerate(ladder):
        tried = ""
        if failed:
            tried = f"{' and '.join(str(f) for f in failed[-2:])} {'do' if len(failed) > 1 else 'does'} not divide {v}. "
        how = f"{v} is itself a prime" if p == v else f"{tried}{p} divides {v}"
        run.step(f"{how}: write {p} on the left.",
                 show=[divisors[i]], mark={numbers[i]: "compare", divisors[i]: "active"})
        run.step(f"{v} ÷ {p} = {v // p}" + (": 1 is left, so the ladder ends." if v // p == 1 else "."),
                 show=[numbers[i + 1]], mark={numbers[i]: "plain", divisors[i]: "done",
                                             numbers[i + 1]: "plain" if v // p == 1 else "compare"})
    powers = " × ".join(f"{p}{'²³⁴⁵⁶⁷'[primes.count(p) - 2] if primes.count(p) > 1 else ''}"
                        for p in sorted(set(primes)))
    tail = f" = {powers}" if powers != product else ""
    run.step(f"Multiply the primes on the left: {n} = {product}{tail}."[:118], show=[result], mark={result: "done"})
    return run.raw


# ── Decimal to binary ─────────────────────────────────────────────────────

def to_binary(n: int) -> dict | None:
    """Repeated division by 2; the remainders read upwards are the answer."""
    from backend.trace_library import _Run

    if n < 2 or n > 255:
        return None
    lines: list[tuple[int, int, int]] = []
    value = n
    while value:
        lines.append((value, value // 2, value % 2))
        value //= 2
    d = len(lines)
    bits = "".join(str(r) for _, _, r in reversed(lines))
    run = _Run("decimal_to_binary", "decimal to binary", f"{n} in binary by repeated division by 2")
    rows: list[dict[str, str]] = []
    for i, (v, q, r) in enumerate(lines):
        rows.append({
            "v": run.item(f"v{i}", v, [0, i] if i == 0 else [2, i - 1], hidden=i > 0),
            "op": run.item(f"op{i}", "÷ 2 =", [1, i], "note", hidden=True),
            "q": run.item(f"q{i}", q, [2, i], hidden=True),
            "rem": run.item(f"rem{i}", "r", [3, i], "note", hidden=True),
            "r": run.item(f"r{i}", r, [4, i], hidden=True),
        })
    # The answer is written to the right, read from the bottom remainder up.
    answer = [run.item(f"b{j}", lines[d - 1 - j][2], [4, d - 1 - j], hidden=True) for j in range(d)]
    title = run.item("title", "Binary:", [6, 0], "note", hidden=True)

    run.step(f"Divide {n} by 2 again and again, writing down each remainder (0 or 1).", mark={rows[0]["v"]: "compare"})
    for i, (v, q, r) in enumerate(lines):
        k = rows[i]
        change: dict = {"show": [k["op"], k["q"], k["rem"], k["r"]], "mark": {k["v"]: "plain", k["r"]: "active"}}
        lead = ""
        if i > 0:
            change["show"].append(k["v"])
            change["move"] = {k["v"]: [0, i]}
            change["mark"][rows[i - 1]["r"]] = "plain"
            lead = f"Carry the {v} down. "
        end = " The quotient is 0, so stop." if q == 0 else ""
        run.step(f"{lead}{v} ÷ 2 = {q} remainder {r}.{end}", **change)
    for j, key in enumerate(answer):
        source = rows[d - 1 - j]["r"]
        say = ("Read the remainders from the BOTTOM up: the last one is the first digit." if j == 0
               else f"Next remainder up: {lines[d - 1 - j][2]}. So far {bits[:j + 1]}.")
        run.step(say, show=[key] + ([title] if j == 0 else []), move={key: [7 + j, 0]},
                 mark={key: "done", source: "compare", **({rows[d - j]["r"]: "plain"} if j else {rows[-1]["r"]: "compare"})})
    run.step(f"{n} in binary is {bits}.", mark={rows[0]["r"]: "plain", title: "done"})
    return run.raw


# ── Quadratic equations ───────────────────────────────────────────────────

_VAR = r"(?<![A-Za-z])[a-z](?![A-Za-z])"
_POWER = r"(?:\s*\^\s*2|²)"
_TERM = rf"(?:\d+\s*\*?\s*{_VAR}{_POWER}?|{_VAR}{_POWER}?|\d+)"
_SIDE = rf"[+\-−]?\s*{_TERM}(?:\s*[+\-−]\s*{_TERM})*"
_EQUATION = re.compile(rf"({_SIDE})\s*=\s*({_SIDE})")
_PIECE = re.compile(rf"([+\-−]?)\s*(\d*)\s*\*?\s*(?:({_VAR})({_POWER})?)?")
_GLUE = "^²³/*×÷().,+-−√|<>"
# Asked for by name, these are a different working from the one written here.
_OTHER_METHOD = re.compile(r"completing the square|quadratic formula|by formula|graph|sketch|plot|"
                           r"discriminant|nature of (the )?roots|sum and product of roots", re.I)


def _poly(text: str) -> tuple[list[int], set[str]]:
    """[constant, x coefficient, x² coefficient] of one side, and its letters."""
    coefs = [0, 0, 0]
    letters: set[str] = set()
    for sign, digits, letter, power in _PIECE.findall(text):
        if not digits and not letter:
            continue
        size = (int(digits) if digits else 1) * (-1 if sign in ("-", MINUS) else 1)
        if letter:
            letters.add(letter)
        coefs[2 if power else 1 if letter else 0] += size
    return coefs, letters


def _term(coef: int, x: str, first: bool) -> str:
    """One term as written: "x²", "− 5x", "+ 6"."""
    size = abs(coef)
    body = f"{'' if x and size == 1 else size}{x}"
    if first:
        return f"{MINUS if coef < 0 else ''}{body}"
    return f"{MINUS if coef < 0 else '+'} {body}"


def _expr(a: int, b: int, c: int, x: str) -> str:
    parts = [_term(a, f"{x}²", True)]
    if b:
        parts.append(_term(b, x, False))
    if c:
        parts.append(_term(c, "", False))
    return " ".join(parts)


def _bracket(p: int, q: int, x: str) -> str:
    """(px + q) as written: "(x − 2)", "(2x + 3)"."""
    return f"({_term(p, x, True)} {_term(q, '', False)})" if q else f"{_term(p, x, True)}"


def _frac(value: Fraction) -> str:
    return _n(value.numerator) if value.denominator == 1 else f"{_n(value.numerator)}/{value.denominator}"


def quadratic(topic: str) -> dict | None:
    """Solve the quadratic written in `topic` by factorising (splitting the
    middle term) when whole numbers allow it, otherwise by the formula."""
    from backend.trace_library import _Run

    topic = topic or ""
    found = _EQUATION.search(topic)
    if not found or topic.count("=") != 1 or _OTHER_METHOD.search(topic):
        return None
    lead, after = topic[:found.start()], topic[found.end():].lstrip()
    before = lead.rstrip()
    if before and (before[-1] in _GLUE or (before[-1].isalnum() and before == lead and not found.group(0)[0].isspace())):
        return None
    if after and after[0] in _GLUE and not (after[0] in ".," and not after[1:2].isdigit()):
        return None
    left, lv = _poly(found.group(1))
    right, rv = _poly(found.group(2))
    letters = lv | rv
    c, b, a = (l - r for l, r in zip(left, right))
    if len(letters) != 1 or a == 0 or max(abs(v) for v in (a, b, c)) > 999:
        return None
    x = next(iter(letters))
    moved = any(right)
    if a < 0:
        a, b, c = -a, -b, -c
        moved = True
    shared = math.gcd(math.gcd(a, abs(b)), abs(c))
    original = " ".join(found.group(0).replace("-", MINUS).replace("^2", "²").replace("^ 2", "²").split())

    run = _Run("quadratic_equation", "solving a quadratic equation", f"Solve {original}"[:78])
    row = 0
    count = 0
    lines: list[str] = []

    def line(text: str, kind: str = "note", col: float = 3.0) -> str:
        """The next line of working, hidden until a step shows it."""
        nonlocal row, count
        count += 1
        key = run.item(f"l{count}", text[:34] if kind == "note" else text, [col, row], kind, hidden=count > 1)
        row += 1
        return key

    def write(say: str, text: str, mark: str = "active") -> str:
        key = line(text)
        older = {k: "dim" for k in lines}
        lines.append(key)
        run.step(say, show=[key], mark={**older, key: mark})
        return key

    first = line(original if len(original) <= 34 else f"{_expr(*[l - r for l, r in zip(left[::-1], right[::-1])], x)} = 0")
    lines.append(first)
    run.step(f"A quadratic equation in {x}. Get 0 on one side, then split it into two brackets.", mark={first: "active"})
    if moved:
        write("Bring every term to the left so the right side is 0.", f"{_expr(a, b, c, x)} = 0")
    if shared > 1:
        a, b, c = a // shared, b // shared, c // shared
        write(f"Every term divides by {shared}: divide both sides by {shared}.", f"{_expr(a, b, c, x)} = 0")

    disc = b * b - 4 * a * c
    root = math.isqrt(disc) if disc >= 0 else 0
    if c == 0:
        # No constant term: x is a factor of both terms.
        inner = _bracket(a, b, x)
        write(f"Both terms contain {x}, so take {x} out as a common factor.", f"{x}{inner} = 0")
        write("A product is 0 only when one of its factors is 0.", f"{x} = 0  or  {inner[1:-1]} = 0")
        roots = [Fraction(0), Fraction(-b, a)]
    elif disc >= 0 and root * root == disc:
        # Split the middle term: two whole numbers with product a·c and sum b.
        target, total = a * c, b
        pairs = [(p, target // p) for p in range(1, abs(target) + 1) if target % p == 0 and p <= abs(target // p)]
        if target > 0:
            trials = [(-p, -q) if total < 0 else (p, q) for p, q in pairs]
            hint = f"The product is positive, so both are {'negative' if total < 0 else 'positive'}."
        else:
            trials = [(p, -abs(q)) if total < 0 else (-p, abs(q)) for p, q in pairs]
            hint = "The product is negative, so the signs differ."
        hit = next((i for i, (p, q) in enumerate(trials) if p + q == total), None)
        if hit is None or hit > 7:
            return None
        need = write(f"Find two numbers: product {'a×c = ' if a != 1 else ''}{_n(target)}, sum {_n(total)}. {hint}",
                     f"product {_n(target)}, sum {_n(total)}", "compare")
        p_box = run.item("p", _n(trials[0][0]), [1.5, row], hidden=True)
        q_box = run.item("q", _n(trials[0][1]), [2.5, row], hidden=True)
        verdict = run.item("verdict", "", [5, row], "note", hidden=True)
        row += 1
        for i, (p, q) in enumerate(trials[:hit + 1]):
            good = i == hit
            text = f"sum {_n(p + q)} {'✓' if good else '✗'}"
            run.step(f"Try {_n(p)} and {_n(q)}: product {_n(p * q)}, sum {_n(p + q)}. "
                     + ("That is the pair." if good else f"The sum must be {_n(total)}: no."),
                     show=[p_box, q_box, verdict] if i == 0 else [], set={p_box: _n(p), q_box: _n(q), verdict: text},
                     mark={need: "dim", first: "dim", p_box: "done" if good else "wrong",
                           q_box: "done" if good else "wrong", verdict: "done" if good else "wrong"})
        p, q = trials[hit]
        lines.extend([p_box, q_box, verdict])
        if a == 1:
            factors = ((1, p), (1, q))
            write(f"So the expression is ({x} {_term(p, '', False)})({x} {_term(q, '', False)}): multiply out to check.",
                  f"{_bracket(1, p, x)}{_bracket(1, q, x)} = 0")
        else:
            write(f"Split the middle term {_term(b, x, True)} into {_term(p, x, True)} {_term(q, x, False)}.",
                  f"{_term(a, f'{x}²', True)} {_term(p, x, False)} {_term(q, x, False)} {_term(c, '', False)} = 0")
            g1 = math.gcd(a, abs(p))
            g2 = math.gcd(abs(q), abs(c)) * (-1 if q < 0 else 1)
            inner = (a // g1, p // g1)
            write(f"Factorise in pairs: {_term(g1, x, True)} comes out of the first two terms, "
                  f"{_n(g2)} out of the last two.",
                  f"{_term(g1, x, True)}{_bracket(*inner, x)} {_term(g2, '', False)}{_bracket(*inner, x)} = 0")
            factors = (inner, (g1, g2))
            write(f"{_bracket(*inner, x)} is common to both parts, so take it out.",
                  f"{_bracket(*inner, x)}{_bracket(g1, g2, x)} = 0")
        roots = [Fraction(-k, m) for m, k in factors]
        write("A product is 0 only when one of its brackets is 0.",
              f"{_bracket(*factors[0], x)[1:-1]} = 0  or  {_bracket(*factors[1], x)[1:-1]} = 0"[:34])
    else:
        write(f"It does not split into whole-number brackets, so use the formula with a = {_n(a)}, b = {_n(b)}, c = {_n(c)}.",
              f"{x} = ({MINUS}b ± √(b² {MINUS} 4ac)) ÷ 2a")
        write(f"Work out b² {MINUS} 4ac = {b * b} {MINUS} 4×{_n(a)}×{_n(c)} = {_n(disc)}."[:118],
              f"b² {MINUS} 4ac = {b * b} {_term(-4 * a * c, '', False)} = {_n(disc)}", "compare")
        if disc < 0:
            end = write(f"b² {MINUS} 4ac is negative, and a negative number has no real square root.",
                        "No real roots", "done")
            run.step(f"So {_expr(a, b, c, x)} = 0 has no real solution.", mark={end: "done"})
            return run.raw
        if root * root != disc:
            write(f"Put the numbers into the formula. √{disc} is not a whole number, so it stays as a root.",
                  f"{x} = ({_n(-b)} ± √{disc}) ÷ {2 * a}", "done")
            plus = (-b + math.sqrt(disc)) / (2 * a)
            minus = (-b - math.sqrt(disc)) / (2 * a)
            end = line(f"{x} ≈ {_n(round(plus, 2))}  or  {x} ≈ {_n(round(minus, 2))}".replace("-", MINUS))
            run.step(f"As decimals: {x} ≈ {round(plus, 2)} or {x} ≈ {round(minus, 2)}.".replace("-", MINUS),
                     show=[end], mark={end: "done"})
            return run.raw
        write(f"√{disc} = {root}. Put the numbers into the formula.", f"{x} = ({_n(-b)} ± {root}) ÷ {2 * a}")
        roots = [Fraction(-b + root, 2 * a), Fraction(-b - root, 2 * a)]

    roots = sorted(set(roots))
    answer = f"{x} = {_frac(roots[0])}" if len(roots) == 1 else f"{x} = {_frac(roots[0])}  or  {x} = {_frac(roots[1])}"
    end = line(answer)
    said = answer.replace("  ", " ")
    run.step(f"So {said}." + (" Both brackets give the same root." if len(roots) == 1 else ""),
             show=[end], mark={**{k: "dim" for k in lines}, end: "done"})
    check = roots[-1]
    value = a * check * check + b * check + c
    if value == 0 and check.denominator == 1:
        r = int(check)
        shown = f"({_n(r)})" if r < 0 else str(r)
        note = line(f"Check: {_n(a * r * r)} {_term(b * r, '', False)} {_term(c, '', False)} = 0 ✓")
        run.step(f"Check {x} = {_n(r)} in {_expr(a, b, c, x)}: put {shown} in place of {x} and the total is 0.",
                 show=[note], mark={note: "done"})
    return run.raw


# ── Long division ─────────────────────────────────────────────────────────

def long_division(a: int, b: int) -> dict | None:
    """The bus-stop layout, a digit to a box so every column lines up: quotient
    above, each product under the number it is taken from, each next digit
    seen to come down."""
    from backend.trace_library import _Run

    if b < 2 or b > 999 or a < b or a > 99_999:
        return None
    digits = [int(ch) for ch in str(a)]
    left = 2                                        # column of the first dividend digit
    run = _Run("long_division", "long division", f"Long division: {a} ÷ {b}")
    run.item("divisor", b, [0, 1])
    run.item("bar", ")", [1, 1], "note")
    top = [run.item(f"n{i}", d, [left + i, 1]) for i, d in enumerate(digits)]
    count = 0

    def new(text: object, at: list[float], kind: str = "cell") -> str:
        nonlocal count
        count += 1
        return run.item(f"w{count}", text, at, kind, hidden=True)

    def place(value: int, last_col: int, row: int) -> list[str]:
        """The digits of `value`, units in `last_col`."""
        text = str(value)
        return [new(ch, [last_col - len(text) + 1 + k, row]) for k, ch in enumerate(text)]

    run.step(f"Work from the left. How many times does {b} go into the first digits of {a}?",
             mark={"divisor": "active"})
    current: list[str] = []         # the boxes spelling the number now being divided
    value = 0
    row = 1                         # the row that number is written on
    started = False
    quotient: list[str] = []
    for i, digit in enumerate(digits):
        if i == 0 or (not started and row == 1):
            current.append(top[i])                  # still reading along the dividend itself
        else:
            came = new(digit, [left + i, 1])        # a copy: the dividend stays written
            run.step(f"Bring down the {digit}: the number to divide is now {value * 10 + digit}.",
                     show=[came], move={came: [left + i, row]},
                     mark={**{k: "plain" for k in current}, came: "active"})
            current.append(came)
        value = value * 10 + digit
        if value < b and not started:
            if i < len(digits) - 1:
                run.step(f"{b} does not go into {value}, so take the next digit as well: {value * 10 + digits[i + 1]}.",
                         mark={k: "compare" for k in current + [top[i + 1]]})
            continue
        started = True
        times = value // b
        q = new(times, [left + i, 0])
        quotient.append(q)
        if times == 0:
            run.step(f"{b} does not go into {value}: write 0 above the {digit}.",
                     show=[q], mark={**{k: "compare" for k in current}, q: "active"})
            continue
        run.step(f"{b} goes into {value} {'once' if times == 1 else f'{times} times'}: write {times} above the {digit}.",
                 show=[q], mark={**{k: "compare" for k in current}, q: "active", "divisor": "plain"})
        product = place(times * b, left + i, row + 1)
        minus = new(MINUS, [left + i - len(product), row + 1], "note")
        run.step(f"{times} × {b} = {times * b}: write {times * b} underneath, ready to subtract.",
                 show=product + [minus], mark={q: "plain", **{k: "active" for k in product}})
        rest = value - times * b
        final = i == len(digits) - 1
        after = place(rest, left + i, row + 2) if rest or final else []
        say = f"{value} {MINUS} {times * b} = {rest}."
        if final:
            say += " No digits are left to bring down."
        elif not rest:
            say += " Nothing is left over here."
        run.step(say, show=after, mark={**{k: "plain" for k in current + product}, **{k: "compare" for k in after}})
        current, value, row = list(after), rest, row + 2
        if row > 9:
            return None
    result = f"{a} ÷ {b} = {a // b}" + (f" remainder {a % b}" if a % b else "")
    run.step(f"The answer is on top: {result}.",
             mark={**{k: "done" for k in quotient}, **{k: "done" if a % b else "plain" for k in current}})
    return run.raw


# ── Which of these a question asks for ────────────────────────────────────

_NUMBER = re.compile(r"(?<![\w.])\d{1,5}(?![\w.]*\d)")
_HCF = re.compile(r"\b(hcf|gcd|gcf|highest common factor|greatest common (divisor|factor)|euclid\w*)\b", re.I)
_LCM = re.compile(r"\b(lcm|l\.c\.m|least common multiple|lowest common multiple)\b", re.I)
_PRIME = re.compile(r"\bprime factor\w*|\bfactor tree\b|\bproduct of (its )?primes?\b", re.I)
_BINARY = re.compile(r"\b(decimal|denary|number)?\s*(in|into|to)\s+binary\b|\bbinary (form|equivalent|representation|of)\b", re.I)
_DIVISION = re.compile(r"\b(long division|divide|divided|division|bus[\s-]?stop)\b|÷", re.I)
_NOT_DIVISION = re.compile(r"polynomial|algebra|cell|binary|fraction|decimal|synthetic|mitosis|meiosis|labou?r|"
                           r"\d\s*\.\s*\d|[a-z]\s*\^|\bby zero\b", re.I)
_DIVIDE = re.compile(r"(?<![\w.])(\d{1,5})\s*(?:÷|/|divided by)\s*(\d{1,3})(?![\w.]*\d)", re.I)
_DIVIDE_BY = re.compile(r"\bdivid\w*\s+(\d{1,5})\s+by\s+(\d{1,3})(?![\w.]*\d)", re.I)
_NOT_BINARY = re.compile(r"\bbinary\s+to\b|\b(hexa?decimal|octal|fraction|negative|float|search|tree|add|subtract)", re.I)


def arithmetic(topic: str) -> dict | None:
    """The computed run a question names, on its own numbers; None if none."""
    topic = topic or ""
    numbers = [int(n) for n in _NUMBER.findall(topic)]
    lcm, hcf_asked = bool(_LCM.search(topic)), bool(_HCF.search(topic))
    if lcm or hcf_asked:
        if len(numbers) > 2:
            return None                 # three numbers is a different layout: the model's
        a, b = numbers if len(numbers) == 2 else ((12, 18) if lcm else (48, 18))
        return hcf(a, b, want_lcm=lcm and not hcf_asked)
    if _DIVISION.search(topic) and not _NOT_DIVISION.search(topic):
        asked = _DIVIDE.search(topic) or _DIVIDE_BY.search(topic)
        if asked:
            return long_division(int(asked.group(1)), int(asked.group(2)))
        return long_division(156, 12) if not numbers and re.search(r"long division", topic, re.I) else None
    if _PRIME.search(topic):
        if len(numbers) > 1:
            return None
        return prime_factors(numbers[0] if numbers else 84)
    if _BINARY.search(topic) and not _NOT_BINARY.search(topic):
        if len(numbers) > 1:
            return None
        return to_binary(numbers[0] if numbers else 13)
    return None
