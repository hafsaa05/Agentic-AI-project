"""Balancing chemical equations as a dry run computed by code.

What a teacher does on the board: write the skeleton equation, count the
atoms of each element on both sides in a small table, then fix one element at
a time by writing a number in front of a formula, recounting after every
change, until every row of the table matches.

A model asked for this slips: a count that is off by one, a coefficient that
balances oxygen and quietly unbalances hydrogen. So the true coefficients are
found first, by exact linear algebra, and the run can never end on a wrong
answer. Then the order a teacher would follow is searched for: which element to
start with (metals first, hydrogen and oxygen last, an LCM when both sides
need a number), which formula each element fixes, a fraction cleared at the
end when one was needed, and an honest "by trial" step when inspection alone
gets stuck (copper and nitric acid). Every new coefficient is seen to come out
of the table and drop into place in front of its formula.

Same trace format as ``backend/live_trace``. ``balance()`` raises ChemError
with a reason a learner (or a model calling it as a tool) can act on;
``match()`` reads a learner's question and never raises.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from fractions import Fraction

from backend.trace_library import _Run

ELEMENTS = frozenset("""
H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr
Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb
Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf
Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og""".split())
_NON_METALS = frozenset("H He B C N O F Ne Si P S Cl Ar Ge As Se Br Kr Sb Te I Xe At Rn Ts Og".split())
CHARGE = "charge"

_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SUP = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_PLAIN = str.maketrans("₀₁₂₃₄₅₆₇₈₉−–", "0123456789--")
_SUP_DIGITS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_STATE = re.compile(r"\((?:s|l|g|aq)\)", re.I)
_ARROW = re.compile(r"\s*(?:<=+>|<-+>|⇌|⇄|⟶|⟹|→|-+>|=+>|=)\s*")

_MAX_SPECIES = 8
_MAX_ROWS = 7           # elements, and the charge row when there is one
_MAX_COEFFICIENT = 30


class ChemError(ValueError):
    """Why an equation cannot be run, in words a learner (or a model) can act on."""


@dataclass
class Species:
    formula: str                       # as written on the board: "Fe₂O₃", "SO₄²⁻", "e⁻"
    atoms: dict[str, int]              # element -> atoms in one formula unit
    charge: int
    side: int                          # 0 reactants, 1 products
    given: Fraction | None = None      # a coefficient the learner wrote in front
    name: str | None = None            # the word it was given as ("water")
    weight: int = field(default=0)     # atoms in one formula unit, for "the biggest formula"

    def count(self, element: str) -> int:
        return self.charge if element == CHARGE else self.atoms.get(element, 0)


# ── Reading formulas ──────────────────────────────────────────────────────

def _number(text: str, i: int) -> tuple[int, int]:
    j = i
    while j < len(text) and text[j].isdigit():
        j += 1
    return (int(text[i:j]) if j > i else 1), j


def _group(text: str, i: int, depth: int) -> tuple[dict[str, int], int]:
    counts: dict[str, int] = {}
    while i < len(text):
        ch = text[i]
        if ch in "([{":
            inner, i = _group(text, i + 1, depth + 1)
            if i >= len(text) or text[i] not in ")]}":
                raise ChemError(f"a bracket in {text} is not closed")
            times, i = _number(text, i + 1)
            for k, v in inner.items():
                counts[k] = counts.get(k, 0) + v * times
        elif ch in ")]}":
            if depth == 0:
                raise ChemError(f"{text} closes a bracket it never opened")
            return counts, i
        elif "A" <= ch <= "Z":
            pair = text[i:i + 2]
            symbol = pair if len(pair) == 2 and pair[1].islower() and pair in ELEMENTS else ch
            if symbol not in ELEMENTS:
                raise ChemError(f"{text[i:i + 2]} in {text} is not an element symbol")
            times, i = _number(text, i + len(symbol))
            counts[symbol] = counts.get(symbol, 0) + times
        else:
            raise ChemError(f"cannot read {text!r} as a formula (write symbols like H2O, Ca(OH)2)")
    if depth:
        raise ChemError(f"a bracket in {text} is not closed")
    return counts, i


def _split_charge(token: str) -> tuple[str, int]:
    """``Fe3+`` -> ("Fe", 3); ``SO4^2-`` -> ("SO4", -2); ``NH4+`` -> ("NH4", 1)."""
    found = re.search(rf"([{_SUP_DIGITS}]*)([⁺⁻])$", token)
    if found:
        size = int(found.group(1).translate(str.maketrans(_SUP_DIGITS, "0123456789")) or 1)
        return token[:found.start()], size if found.group(2) == "⁺" else -size
    for pattern, sign_first in ((r"\^\{?(\d*)([+-])\}?$", False), (r"\^\{?([+-])(\d*)\}?$", True),
                                (r"\{(\d*)([+-])\}$", False), (r"(?<=[A-Za-z)\]])([+-])(\d+)$", True)):
        found = re.search(pattern, token)
        if found:
            sign, size = (found.group(1), found.group(2)) if sign_first else (found.group(2), found.group(1))
            size = int(size or 1)
            return token[:found.start()], size if sign == "+" else -size
    found = re.search(r"(\d*)([+-])$", token)
    if not found:
        return token, 0
    digits, sign, body = found.group(1), found.group(2), token[:found.start()]
    size = 1
    if digits and (re.fullmatch(r"[A-Z][a-z]?", body) or body.endswith("]")):
        size = int(digits)                              # Fe3+, [Cu(NH3)4]2+: the digits are the charge
    elif len(digits) >= 2:
        size, body = int(digits[-1]), body + digits[:-1]    # SO42-, Cr2O72-: the last digit is the charge
    else:
        body += digits                                  # NH4+, MnO4-: a subscript, then a single charge
    return body, size if sign == "+" else -size


def _display(body: str, charge: int) -> str:
    text = re.sub(r"[•∙*.]", "·", body)
    text = re.sub(r"(?<=[A-Za-z)\]}])\d+", lambda m: m.group(0).translate(_SUB), text)
    if charge:
        text += ("" if abs(charge) == 1 else str(abs(charge)).translate(_SUP)) + ("⁺" if charge > 0 else "⁻")
    return text


def read_species(token: str, side: int = 0) -> Species:
    """One substance as written: an optional coefficient, a formula with any
    brackets, hydrate dots and state symbols, and an optional charge."""
    text = _STATE.sub("", token).replace("↑", "").replace("↓", "").replace("−", "-").replace("–", "-").strip()
    text = re.sub(r"\s+(?=\^?\{?\d*[+-]\}?$)", "", text)          # "SO4 2-" -> "SO42-"
    given = None
    found = re.match(r"(\d+(?:/\d+)?)\s*(?=[A-Z(\[e])", text)
    if found:
        given = Fraction(found.group(1))
        text = text[found.end():]
    body, charge = _split_charge(text.strip())
    body = body.translate(_PLAIN).strip()
    if body in ("e", "") and charge in (0, -1) and text.strip().startswith("e"):
        return Species("e⁻", {}, -1, side, given, weight=0)
    if not body:
        raise ChemError(f"{token!r} has no formula")
    atoms: dict[str, int] = {}
    for n, part in enumerate(re.split(r"\s*[·•∙*.]\s*", body)):
        times, start = _number(part, 0) if n else (1, 0)
        counts, _ = _group(part[start:], 0, 0)
        if not counts:
            raise ChemError(f"{token!r} has no element in it")
        for k, v in counts.items():
            atoms[k] = atoms.get(k, 0) + v * times
    if any(v > 99 for v in atoms.values()):
        raise ChemError(f"{token} has more atoms than a school equation")
    return Species(_display(body, charge), atoms, charge, side, given, weight=sum(atoms.values()))


def parse_equation(equation: str) -> list[Species]:
    """Both sides of ``reactants -> products``, in the order written."""
    text = _STATE.sub("", equation or "").strip().rstrip(".")
    parts = _ARROW.split(text)
    if len(parts) != 2 or not all(p.strip() for p in parts):
        raise ChemError("write it as reactants -> products, with exactly one arrow")
    spaced = bool(re.search(r"\s\+\s", text))
    species: list[Species] = []
    for side, part in enumerate(parts):
        chunks = re.split(r"\s+\+\s+", part.strip()) if spaced else part.split("+")
        if any(not c.strip() for c in chunks):
            raise ChemError("put spaces around each + that joins two substances (Fe3+ + e- -> Fe2+)")
        species += [read_species(c, side) for c in chunks]
    written = [(s.formula, s.side) for s in species]
    for f in {f for f, _ in written}:
        if (f, 0) in written and (f, 1) in written:
            raise ChemError(f"{f} is on both sides of the arrow")
    if len(species) > _MAX_SPECIES:
        raise ChemError(f"{len(species)} substances is too many for one board (at most {_MAX_SPECIES})")
    return species


# ── The true coefficients ─────────────────────────────────────────────────

def _elements(species: list[Species]) -> list[str]:
    """Rows of the atom table: elements in the order they first appear, then the charge."""
    out: list[str] = []
    for s in species:
        for e in s.atoms:
            if e not in out:
                out.append(e)
    if any(s.charge for s in species):
        out.append(CHARGE)
    return out


def _nullspace(rows: list[list[Fraction]], n: int) -> list[list[Fraction]]:
    m = [row[:] for row in rows]
    pivots: list[int] = []
    r = 0
    for c in range(n):
        p = next((i for i in range(r, len(m)) if m[i][c] != 0), None)
        if p is None:
            continue
        m[r], m[p] = m[p], m[r]
        lead = m[r][c]
        m[r] = [x / lead for x in m[r]]
        for i in range(len(m)):
            if i != r and m[i][c] != 0:
                f = m[i][c]
                m[i] = [a - f * b for a, b in zip(m[i], m[r])]
        pivots.append(c)
        r += 1
        if r == len(m):
            break
    basis = []
    for free in (c for c in range(n) if c not in pivots):
        v = [Fraction(0)] * n
        v[free] = Fraction(1)
        for i, c in enumerate(pivots):
            v[c] = -m[i][free]
        basis.append(v)
    return basis


def solve(species: list[Species]) -> list[int]:
    """The smallest whole-number coefficients that balance every element (and
    the charge). Raises ChemError when there are none, or more than one set."""
    elements = _elements(species)
    for e in elements:
        sides = {s.side for s in species if s.count(e)}
        # An element on one side only can never balance. A charge can: Zn -> Zn²⁺ + 2e⁻.
        if len(sides) == 1 and e != CHARGE:
            raise ChemError(f"{e} appears only on the {'left' if sides == {0} else 'right'}: check the formulas")
    rows = [[Fraction(s.count(e) * (1 if s.side == 0 else -1)) for s in species] for e in elements]
    basis = _nullspace(rows, len(species))
    if not basis:
        raise ChemError("these formulas cannot be balanced: check each formula and which side it is on")
    if len(basis) > 1:
        raise ChemError("this can be balanced in more than one way: it is two reactions written as one")
    v = basis[0]
    if all(x < 0 for x in v):
        v = [-x for x in v]
    if not all(x > 0 for x in v):
        raise ChemError("it cannot be balanced as written: one substance would have to change sides")
    scale = math.lcm(*(x.denominator for x in v))
    whole = [int(x * scale) for x in v]
    g = math.gcd(*whole)
    whole = [x // g for x in whole]
    if max(whole) > _MAX_COEFFICIENT:
        raise ChemError("the coefficients come out too large for a board run")
    return whole


# ── The order a teacher balances in ───────────────────────────────────────

def _rank(element: str) -> int:
    """Metals first, then the other non-metals, hydrogen, oxygen, the charge."""
    if element == CHARGE:
        return 4
    if element == "O":
        return 3
    if element == "H":
        return 2
    return 1 if element in _NON_METALS else 0


@dataclass
class _Act:
    kind: str                          # start | anchor | solve | trial | clear | reduce
    element: str | None
    changes: dict[int, Fraction]       # species index -> its new coefficient
    factor: Fraction = Fraction(1)
    keep: bool = False                 # nothing on the board changes


def _next_solve(species: list[Species], elements: list[str], has: dict[str, list[int]],
                coef: list[Fraction | None]) -> tuple[str, int, Fraction] | None:
    """The element to balance next: one whose formulas all have a number but one."""
    ready = [e for e in elements if sum(1 for s in has[e] if coef[s] is None) == 1]
    if not ready:
        return None
    e = min(ready, key=lambda x: (_rank(x), elements.index(x)))
    u = next(s for s in has[e] if coef[s] is None)
    left = sum((coef[s] * species[s].count(e) for s in has[e] if s != u and species[s].side == 0), Fraction(0))
    right = sum((coef[s] * species[s].count(e) for s in has[e] if s != u and species[s].side == 1), Fraction(0))
    k = species[u].count(e)
    return e, u, ((right - left) if species[u].side == 0 else (left - right)) / k


def _simulate(species: list[Species], true: list[int], elements: list[str], has: dict[str, list[int]],
              kind: str, what: object) -> list[_Act] | None:
    n = len(species)
    coef: list[Fraction | None] = [None] * n
    acts: list[_Act] = []
    if kind == "element":
        e = str(what)
        l = next(s for s in has[e] if species[s].side == 0)
        r = next(s for s in has[e] if species[s].side == 1)
        a, b = abs(species[l].count(e)), abs(species[r].count(e))
        lcm = a * b // math.gcd(a, b)
        coef[l], coef[r] = Fraction(lcm, a), Fraction(lcm, b)
        acts.append(_Act("start", e, {l: coef[l], r: coef[r]}, keep=coef[l] == coef[r] == 1))
    else:
        coef[int(what)] = Fraction(1)
        acts.append(_Act("anchor", None, {int(what): Fraction(1)}, keep=True))
    while any(c is None for c in coef):
        found = _next_solve(species, elements, has, coef)
        if found:
            e, u, value = found
            if value <= 0:
                return None
            coef[u] = value
            acts.append(_Act("solve", e, {u: value}, keep=value == 1))
            continue
        # Stuck: every unbalanced element still has two formulas without a
        # number. Take what is set to its true size and try one more formula,
        # the one that lets inspection finish the rest.
        unknown = [s for s in range(n) if coef[s] is None]

        def leftover(pick: int) -> int:
            trial = [Fraction(true[s]) if (c is not None or s == pick) else None for s, c in enumerate(coef)]
            while (step := _next_solve(species, elements, has, trial)) is not None:
                trial[step[1]] = step[2]
            return sum(c is None for c in trial)

        pick = min(unknown, key=lambda s: (leftover(s), species[s].weight, s))
        changes = {s: Fraction(true[s]) for s in range(n) if coef[s] is not None and coef[s] != true[s]}
        changes[pick] = Fraction(true[pick])
        for s, v in changes.items():
            coef[s] = v
        acts.append(_Act("trial", None, changes))
    final = [c for c in coef if c is not None]
    if any(c.denominator != 1 for c in final):
        times = math.lcm(*(c.denominator for c in final))
        final = [c * times for c in final]
        acts.append(_Act("clear", None, dict(enumerate(final)), factor=Fraction(times)))
    if final != [Fraction(t) for t in true]:
        over = final[0] / true[0]
        if over.denominator != 1 or any(final[s] != over * true[s] for s in range(n)):
            return None
        acts.append(_Act("reduce", None, {s: Fraction(true[s]) for s in range(n)}, factor=over))
    return acts


def _cost(act: _Act) -> int:
    return 1 if act.keep or act.kind in ("trial", "clear", "reduce", "anchor") else 2


def plan(species: list[Species], true: list[int]) -> list[_Act]:
    """The teaching order: tries every sensible start and keeps the run with
    no trial if possible, then no fraction, then the fewest steps, then the
    usual order (metals, other non-metals, hydrogen, oxygen)."""
    elements = _elements(species)
    has = {e: [s for s in range(len(species)) if species[s].count(e)] for e in elements}
    starts: list[tuple[str, object, int]] = []
    for e in elements:
        if e != CHARGE:
            sides = [species[s].side for s in has[e]]
            if sides.count(0) == 1 and sides.count(1) == 1:
                starts.append(("element", e, _rank(e)))
    biggest = max(range(len(species)), key=lambda s: species[s].weight)
    starts += [("anchor", s, 5 if s == biggest else 6) for s in range(len(species))]
    best: tuple[tuple, list[_Act]] | None = None
    for kind, what, rank in starts:
        acts = _simulate(species, true, elements, has, kind, what)
        if acts is None:
            continue
        score = (sum(a.kind == "trial" for a in acts), sum(a.kind in ("clear", "reduce") for a in acts),
                 sum(_cost(a) for a in acts), rank)
        if best is None or score < best[0]:
            best = (score, acts)
    if best is None:
        raise ChemError("no way to balance this one step at a time was found")
    return best[1]


# ── Writing it on the board ───────────────────────────────────────────────

def _n(value: Fraction) -> str:
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def _signed(value: Fraction) -> str:
    if value == 0:
        return "0"
    return ("+" if value > 0 else "−") + _n(abs(value))


def _written(coef: Fraction, formula: str) -> str:
    """A formula with its coefficient as a learner writes it: 2H₂O, 3/2 O₂, Fe."""
    if coef == 1:
        return formula
    return f"{_n(coef)} {formula}" if coef.denominator != 1 else f"{_n(coef)}{formula}"


def _spoken(coef: Fraction, formula: str) -> str:
    return f"{_n(coef)} {formula}"


def _listing(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


# Glyph widths of the board's note font (Plus Jakarta Sans, 600, 12.5 px),
# measured in a browser canvas, so a line of formulas can be spaced evenly.
_GLYPH = dict(zip(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789()[]{}/·+→ =≠×÷−.:",
    [8.65, 8.65, 9.71, 9.26, 7.51, 7.3, 10.16, 9.17, 3.4, 4.88, 8.39, 6.74, 10.92, 9.24, 10.97, 8.07, 10.97, 8.17,
     8.09, 6.65, 8.9, 8.52, 12.6, 8.0, 8.1, 7.2, 7.22, 8.38, 7.57, 8.38, 7.66, 5.02, 8.19, 7.32, 3.06, 3.06, 7.09,
     3.06, 11.49, 7.32, 8.16, 8.38, 8.38, 4.52, 6.4, 5.06, 7.32, 6.88, 10.69, 6.69, 7.11, 5.89, 8.95, 4.9, 7.47,
     7.64, 8.07, 7.69, 7.51, 6.92, 7.89, 7.51, 4.39, 4.39, 4.77, 4.77, 4.64, 4.64, 6.01, 4.34, 8.02, 10.78, 2.19,
     8.02, 8.68, 8.02, 8.02, 8.02, 4.34, 4.34]))


def _px(text: str) -> float:
    """How wide a note is on the board, in pixels."""
    return sum(_GLYPH.get(ch, 4.8 if ch in "₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻" else 8.0) for ch in text)


def _half(value: float) -> float:
    return round(value * 2) / 2


def _line(widths: list[float], pitch: float) -> list[float]:
    """Columns for a line of notes `widths` pixels wide: evenly spaced by
    their edges, on the twentieth-of-a-column grid a computed run may use."""
    centres = [widths[0] / 2]
    for i in range(1, len(widths)):
        centres.append(centres[-1] + widths[i - 1] / 2 + 14 + widths[i] / 2)
    return [math.ceil((c - centres[0]) / pitch * 20 - 1e-9) / 20 for c in centres]


def _fit(*parts: str) -> str:
    """The first part, then each further part while the sentence stays short."""
    out = parts[0]
    for part in parts[1:]:
        if part and len(out) + 1 + len(part) <= 118:
            out += " " + part
    return out


def board_pitch(raw: dict) -> float:
    """The column width (px) the board will give this run: it divides its
    width by how many columns the run spans (frontend trace.ts)."""
    xs = [it["at"][0] for it in raw["items"]] + [at[0] for s in raw["steps"] for at in s.get("move", {}).values()]
    return max(26.0, min(58.0, 600.0 / (max(xs) - min(xs) + 1)))


def balance(equation: str, names: list[str] | None = None, title: str | None = None) -> dict:
    """The dry run that balances one equation. Raises ChemError when it cannot.

    A line of formulas is spaced in pixels, but placed in columns whose width
    the board only fixes once it knows the whole run's span; so the run is
    laid out, measured, and laid out again at the width it will really get."""
    raw = _balance(equation, names, title, None)
    for _ in range(3):
        actual = board_pitch(raw)
        if abs(actual - raw["_pitch"]) < 0.5:
            break
        raw = _balance(equation, names, title, actual)
    raw.pop("_pitch", None)
    return raw


def _balance(equation: str, names: list[str] | None, title: str | None, fixed: float | None) -> dict:
    species = parse_equation(equation)
    if names is not None and len(names) == len(species):
        for s, name in zip(species, names):
            s.name = name
    else:
        names = None
    true = solve(species)
    elements = _elements(species)
    if len(elements) > _MAX_ROWS:
        raise ChemError(f"{len(elements)} rows of atoms is too many for one board (at most {_MAX_ROWS})")
    n = len(species)
    label = {e: ("charge" if e == CHARGE else e) for e in elements}

    wrote = any(s.given is not None for s in species)
    start = [s.given if s.given is not None else Fraction(1) for s in species]
    over = start[0] / true[0]
    checking = wrote and all(start[s] == over * true[s] for s in range(n))
    if checking:
        acts = [] if over == 1 else [_Act("reduce", None, {s: Fraction(true[s]) for s in range(n)}, factor=over)]
    elif true == [1] * n:
        acts = []
    else:
        acts = plan(species, true)

    # ── Layout: the equation on one line, the atom table under it ──
    seen = [{start[s], Fraction(1)} for s in range(n)]
    for act in acts:
        for s, v in act.changes.items():
            seen[s].add(v)
    widest = [max(_px(_written(v, species[s].formula)) for v in seen[s]) for s in range(n)]
    order: list[tuple[str, object]] = []
    for side in (0, 1):
        group = [s for s in range(n) if species[s].side == side]
        for k, s in enumerate(group):
            if k:
                order.append(("op", "+"))
            order.append(("sp", s))
        if side == 0:
            order.append(("op", "→"))
    widths = [widest[int(w)] if kind == "sp" else _px(str(w)) for kind, w in order]
    # The board's column width depends on how many columns the run uses, so
    # place, measure, and place again until the two agree.
    pitch = fixed or 58.0
    for _ in range(8):
        xs = _line(widths, pitch)
        where = {int(w): x for (kind, w), x in zip(order, xs) if kind == "sp"}
        arrow = next(x for (kind, w), x in zip(order, xs) if kind == "op" and w == "→")
        lefts = [where[s] for s in range(n) if species[s].side == 0]
        rights = [where[s] for s in range(n) if species[s].side == 1]
        x_left = _half((min(lefts) + max(lefts)) / 2)
        x_right = _half((min(rights) + max(rights)) / 2)
        if x_right - x_left < 2:                     # room for "=" between the two counts
            push = 2 - (x_right - x_left)
            xs = [x + push if (x > arrow or (kind == "sp" and species[int(w)].side == 1)) else x
                  for (kind, w), x in zip(order, xs)]
            where = {int(w): x for (kind, w), x in zip(order, xs) if kind == "sp"}
            x_right += push
        x_mid = _half((x_left + x_right) / 2)
        x_name = x_left - 1.5
        shift = max(0.0, -x_name)
        xs = [x + shift for x in xs]
        where = {s: x + shift for s, x in where.items()}
        arrow += shift
        x_left, x_right, x_mid, x_name = x_left + shift, x_right + shift, x_mid + shift, x_name + shift
        board = min(58.0, 600.0 / (max(xs + [x_right]) + 1))
        if fixed or board >= pitch - 0.01:
            break
        pitch = board
    if max(xs + [x_right]) + 1 > 16:
        raise ChemError("this equation is too long to fit on one board line")

    chip_row, eq_row, head_row, top = 0.0, 1.0, 2.0, 3.0
    row = {e: top + j for j, e in enumerate(elements)}
    skeleton = " + ".join(s.formula for s in species if s.side == 0) + " → " + \
        " + ".join(s.formula for s in species if s.side == 1)
    if names:
        words = " + ".join(names[s] for s in range(n) if species[s].side == 0) + " → " + \
            " + ".join(names[s] for s in range(n) if species[s].side == 1)
        caption = words if len(words) <= 80 else f"Balance {skeleton}"
    else:
        caption = f"{title}: {skeleton}" if title and len(title) + len(skeleton) <= 78 else f"Balance {skeleton}"
    if len(caption) > 80:
        caption = "Balancing a chemical equation"
    run = _Run("balance_equation", "balancing a chemical equation", caption)
    run.raw["_pitch"] = pitch
    run.raw["fine"] = True                 # positions on a 1/20-column grid (live_trace._slot)

    shown = list(start)

    def totals(e: str) -> tuple[Fraction, Fraction]:
        left = sum((shown[s] * species[s].count(e) for s in range(n) if species[s].side == 0), Fraction(0))
        right = sum((shown[s] * species[s].count(e) for s in range(n) if species[s].side == 1), Fraction(0))
        return left, right

    def amount(e: str, value: Fraction) -> str:
        return _signed(value) if e == CHARGE else _n(value)

    # Room is kept for the widest number each formula will get, but the line
    # is always spaced by what is written NOW: when a number is written in
    # front of a formula, the line slides apart to make room for it.
    centre = (xs[0] + xs[-1]) / 2
    tokens: list[str] = []
    for kind, w in order:
        tokens.append(f"s{w}" if kind == "sp" else f"o{sum(1 for t in tokens if t.startswith('o'))}")

    def place(coefs: list[Fraction]) -> dict[str, float]:
        now = [_px(_written(coefs[int(w)], species[int(w)].formula)) if kind == "sp" else _px(str(w))
               for kind, w in order]
        line = _line(now, pitch)
        off = round((centre - (line[0] + line[-1]) / 2) * 20) / 20
        return {t: x + off for t, x in zip(tokens, line)}

    cur = place(start)

    def reflow() -> dict[str, list[float]]:
        new = place(shown)
        moves = {t: [x, eq_row] for t, x in new.items() if x != cur[t]}
        cur.update(new)
        return moves

    for s in range(n):
        run.item(f"s{s}", _written(start[s], species[s].formula), [cur[f"s{s}"], eq_row], "note", hidden=bool(names))
    ops = [(str(w), t) for (kind, w), t in zip(order, tokens) if kind == "op"]
    for text, t in ops:
        run.item(t, text, [cur[t], eq_row], "note", hidden=bool(names))
    arrow_id = next(t for text, t in ops if text == "→")
    run.item("hl", "reactants", [x_left, head_row], "note", hidden=True)
    run.item("hr", "products", [x_right, head_row], "note", hidden=True)
    for j, e in enumerate(elements):
        left, right = totals(e)
        run.item(f"e{j}", label[e], [x_name, row[e]], "note", hidden=True)
        run.item(f"l{j}", amount(e, left), [x_left, row[e]], "cell", hidden=True)
        run.item(f"r{j}", amount(e, right), [x_right, row[e]], "cell", hidden=True)
        run.item(f"q{j}", "=" if left == right else "≠", [x_mid, row[e]], "note", hidden=True)

    base: dict[str, str] = {}
    lit: set[str] = set()

    def emit(say: str, *, glance: dict[str, str] | None = None, mark: dict[str, str] | None = None,
             **changes: object) -> None:
        """One step. `mark` changes what an item stays as; `glance` lights an
        item for this step only, and the next step returns it to what it was."""
        marks = {k: base.get(k, "plain") for k in lit}
        lit.clear()
        for k, v in (mark or {}).items():
            base[k] = marks[k] = v
        for k, v in (glance or {}).items():
            lit.add(k)
            marks[k] = v
        run.step(say, mark=marks, **changes)

    def rows(which: list[str]) -> tuple[dict[str, str], dict[str, str]]:
        texts: dict[str, str] = {}
        marks: dict[str, str] = {}
        for e in which:
            j = elements.index(e)
            left, right = totals(e)
            status = "done" if left == right else "wrong"
            texts |= {f"l{j}": amount(e, left), f"r{j}": amount(e, right), f"q{j}": "=" if left == right else "≠"}
            marks |= {f"l{j}": status, f"r{j}": status, f"q{j}": status, f"e{j}": status}
        return texts, marks

    def change(values: dict[int, Fraction]) -> tuple[list[str], dict[str, str], dict[str, str]]:
        """Write new coefficients; returns the rows that changed, and the new texts and marks."""
        before = {e: totals(e) for e in elements}
        for s, v in values.items():
            shown[s] = v
        moved = [e for e in elements if totals(e) != before[e]]
        texts, marks = rows(moved)
        texts |= {f"s{s}": _written(shown[s], species[s].formula) for s in values}
        return moved, texts, marks

    def side_word(side: int) -> str:
        return "left" if side == 0 else "right"

    def news(moved: list[str], but: str | None) -> list[str]:
        out = []
        for e in moved:
            if e == but:
                continue
            left, right = totals(e)
            out.append(f"{label[e].capitalize() if e == CHARGE else e} balances too." if left == right
                       else f"{label[e].capitalize() if e == CHARGE else e} is now {amount(e, left)} vs {amount(e, right)}.")
        return out

    # ── The run ──
    if names:
        pairs = [f"{species[s].name} {species[s].formula}" for s in range(n)]
        emit(_fit("Write each substance as its formula:", ", ".join(pairs) + ".")
             if len(", ".join(pairs)) < 82 else "Write each substance as its formula.",
             show=[f"s{s}" for s in range(n)] + [t for _, t in ops])

    table = ["hl", "hr"] + [f"{p}{j}" for j in range(len(elements)) for p in "elrq"]
    _, first_marks = rows(elements)
    off = [label[e] for e in elements if totals(e)[0] != totals(e)[1]]
    law = ("Atoms and charge are not made or lost, so count both on each side." if CHARGE in elements
           else "Atoms are not made or lost, so count each element on both sides.")
    if off:
        tail = f"{_listing(off)} {'does' if len(off) == 1 else 'do'} not match yet."
        emit(_fit(law, tail[0].upper() + tail[1:]), show=table, mark=first_marks)
    else:
        emit("Count each element on both sides: every element matches." if not wrote
             else "Count each element on both sides, with the numbers written: every element matches.",
             show=table, mark=first_marks)
    if wrote and not checking:
        _, texts, marks = change({s: Fraction(1) for s in range(n)})
        emit("Those numbers do not balance it. Start again from the plain formulas.", set=texts, mark=marks,
             move=reflow())

    chips = 0

    def chip(s: int, e: str, value: Fraction) -> str:
        nonlocal chips
        chips += 1
        x = x_left if species[s].side == 0 else x_right
        return run.item(f"c{chips}", _n(value), [x, row[e]], "note", hidden=True)

    def fly(e: str, values: dict[int, Fraction], reason: str, landed: str) -> None:
        """A new number comes out of the element's row, rises above its
        formula, then drops into place in front of it."""
        j = elements.index(e)
        flying = {s: chip(s, e, v) for s, v in values.items() if v != shown[s]}
        emit(reason, show=list(flying.values()), move={k: [cur[f"s{s}"], chip_row] for s, k in flying.items()},
             glance={f"s{s}": "active" for s in flying} | {f"e{j}": "active"})
        moved, texts, marks = change({s: values[s] for s in flying})
        slide = reflow()
        left, right = totals(e)
        emit(_fit(landed, f"{label[e].capitalize() if e == CHARGE else e}: {amount(e, left)} = {amount(e, right)}.",
                  *news(moved, e)),
             hide=list(flying.values()), move=slide | {k: [cur[f"s{s}"], eq_row] for s, k in flying.items()},
             set=texts, mark=marks, glance={f"s{s}": "active" for s in flying})

    times_used = False
    for act in acts:
        if act.kind == "start":
            e = act.element or ""
            l, r = sorted(act.changes, key=lambda s: species[s].side)
            a, b = abs(species[l].count(e)), abs(species[r].count(e))
            if act.keep:
                emit(f"Start with {e}: {a} on each side, so {species[l].formula} and {species[r].formula} "
                     "stay as they are.", glance={f"s{l}": "compare", f"s{r}": "compare"})
                continue
            new = [_written(v, species[s].formula) for s, v in sorted(act.changes.items()) if v != shown[s]]
            lcm = a * b // math.gcd(a, b)
            fly(e, act.changes,
                _fit(f"Start with {e}: {a} in {species[l].formula}, {b} in {species[r].formula}.",
                     f"Their LCM is {lcm}, so write {_listing(new)}."),
                f"Write {_listing(new)}.")
        elif act.kind == "anchor":
            (s, _), = act.changes.items()
            emit(f"Start from {species[s].formula}, the formula with the most atoms: keep 1 {species[s].formula} for now.",
                 glance={f"s{s}": "active"})
        elif act.kind == "solve":
            e = act.element or ""
            (u, value), = act.changes.items()
            f = species[u].formula
            name = label[e].capitalize() if e == CHARGE else e
            j = elements.index(e)
            if act.keep:
                left, _ = totals(e)
                emit(f"{name}: {amount(e, left)} on each side with one {f}, so {f} stays as it is.",
                     glance={f"s{u}": "compare", f"e{j}": "active"})
                continue
            side = species[u].side
            k = species[u].count(e)
            others = [s for s in range(n) if s != u and species[s].count(e)]
            need = sum((shown[s] * species[s].count(e) for s in others if species[s].side != side), Fraction(0))
            have = sum((shown[s] * species[s].count(e) for s in others if species[s].side == side), Fraction(0))
            if e == CHARGE:
                reason = (f"Charge: {_signed(need)} on the {side_word(1 - side)}, {_signed(have)} on the "
                          f"{side_word(side)} without {f}. Each {f} is {_signed(Fraction(k))}, so {_spoken(value, f)}.")
            elif have == 0 and k == 1:
                reason = f"{e}: {_n(need)} on the {side_word(1 - side)}, so the {side_word(side)} needs {_spoken(value, f)}."
            elif have == 0:
                reason = f"{e}: {_n(need)} on the {side_word(1 - side)}. Each {f} has {k}, so {_spoken(value, f)} gives {_n(need)}."
            else:
                reason = (f"{e}: {_n(need)} on the {side_word(1 - side)}; {_n(have)} already on the {side_word(side)}. "
                          f"{f} must add {_n(need - have)}, so {_spoken(value, f)}.")
            fly(e, act.changes, reason, f"Write {_written(value, f)}.")
        elif act.kind == "trial":
            stuck = [label[e] for e in elements if totals(e)[0] != totals(e)[1]] or [label[e] for e in elements]
            _, texts, marks = change(act.changes)
            new = [_written(v, species[s].formula) for s, v in sorted(act.changes.items())]
            emit(_fit(f"Inspection is stuck: {_listing(stuck)} each need two numbers at once.",
                      f"By trial: {_listing(new)}."),
                 set=texts, mark=marks, move=reflow(), glance={f"s{s}": "active" for s in act.changes})
        else:                                           # clear or reduce
            times = act.factor
            key = "times" if not times_used else "times2"
            run.item(key, f"× {_n(times)}" if act.kind == "clear" else f"÷ {_n(times)}", [cur[arrow_id], eq_row],
                     "note", hidden=True)
            times_used = True
            _, texts, marks = change(act.changes)
            slide = reflow()
            say = (f"Coefficients must be whole numbers: multiply every one by {_n(times)}." if act.kind == "clear"
                   else f"Every coefficient divides by {_n(times)}: write the smallest whole numbers.")
            emit(say, show=[key], move=slide | {key: [cur[arrow_id], chip_row]}, set=texts, mark=marks,
                 glance={f"s{s}": "active" for s in act.changes})

    final = " + ".join(_written(shown[s], species[s].formula) for s in range(n) if species[s].side == 0) + " → " + \
        " + ".join(_written(shown[s], species[s].formula) for s in range(n) if species[s].side == 1)
    if [shown[s] for s in range(n)] != [Fraction(t) for t in true]:
        raise ChemError("internal: the run did not end on the balanced equation")
    hide = [k for k in ("times", "times2") if any(it["id"] == k for it in run.raw["items"])]
    emit(_fit(f"Balanced: {final}.", "Every element has the same count on both sides.")
         if acts or not wrote else _fit(f"It is balanced: {final}.", "Every element has the same count on both sides."),
         hide=hide, mark={f"s{s}": "done" for s in range(n)})
    return run.raw


# ── Which equation a question asks for ────────────────────────────────────

# What a substance is called -> its formula. Diatomic elements react as molecules.
_NAMES = {
    "hydrogen": "H2", "oxygen": "O2", "nitrogen": "N2", "chlorine": "Cl2", "fluorine": "F2", "bromine": "Br2",
    "iodine": "I2", "sodium": "Na", "potassium": "K", "lithium": "Li", "calcium": "Ca", "magnesium": "Mg",
    "aluminium": "Al", "aluminum": "Al", "iron": "Fe", "copper": "Cu", "zinc": "Zn", "silver": "Ag", "gold": "Au",
    "lead": "Pb", "tin": "Sn", "carbon": "C", "sulfur": "S", "sulphur": "S",
    "water": "H2O", "steam": "H2O", "carbon dioxide": "CO2", "carbon monoxide": "CO", "methane": "CH4",
    "ethane": "C2H6", "propane": "C3H8", "butane": "C4H10", "ethene": "C2H4", "ethylene": "C2H4",
    "ethyne": "C2H2", "acetylene": "C2H2", "ethanol": "C2H5OH", "glucose": "C6H12O6", "ammonia": "NH3",
    "hydrogen peroxide": "H2O2", "ozone": "O3", "sodium chloride": "NaCl", "hydrochloric acid": "HCl",
    "hydrogen chloride": "HCl", "sulfuric acid": "H2SO4", "sulphuric acid": "H2SO4", "nitric acid": "HNO3",
    "phosphoric acid": "H3PO4", "carbonic acid": "H2CO3", "sodium hydroxide": "NaOH",
    "potassium hydroxide": "KOH", "calcium hydroxide": "Ca(OH)2", "slaked lime": "Ca(OH)2",
    "limewater": "Ca(OH)2", "lime water": "Ca(OH)2", "magnesium hydroxide": "Mg(OH)2",
    "calcium carbonate": "CaCO3", "limestone": "CaCO3", "calcium oxide": "CaO", "quicklime": "CaO",
    "magnesium oxide": "MgO", "sodium oxide": "Na2O", "aluminium oxide": "Al2O3", "aluminum oxide": "Al2O3",
    "zinc oxide": "ZnO", "copper oxide": "CuO", "copper(ii) oxide": "CuO", "iron oxide": "Fe2O3",
    "iron(iii) oxide": "Fe2O3", "iron(ii) oxide": "FeO", "rust": "Fe2O3", "magnesium chloride": "MgCl2",
    "calcium chloride": "CaCl2", "zinc chloride": "ZnCl2", "iron(iii) chloride": "FeCl3",
    "iron(ii) chloride": "FeCl2", "copper(ii) chloride": "CuCl2", "aluminium chloride": "AlCl3",
    "aluminum chloride": "AlCl3", "potassium chloride": "KCl", "potassium chlorate": "KClO3",
    "potassium iodide": "KI", "potassium nitrate": "KNO3", "potassium permanganate": "KMnO4",
    "sodium carbonate": "Na2CO3", "sodium bicarbonate": "NaHCO3", "sodium hydrogen carbonate": "NaHCO3",
    "baking soda": "NaHCO3", "sodium sulfate": "Na2SO4", "sodium sulphate": "Na2SO4", "sodium nitrate": "NaNO3",
    "copper sulfate": "CuSO4", "copper sulphate": "CuSO4", "copper(ii) sulfate": "CuSO4",
    "zinc sulfate": "ZnSO4", "zinc sulphate": "ZnSO4", "iron sulfate": "FeSO4", "iron(ii) sulfate": "FeSO4",
    "magnesium sulfate": "MgSO4", "calcium sulfate": "CaSO4", "barium sulfate": "BaSO4",
    "barium sulphate": "BaSO4", "barium chloride": "BaCl2", "silver nitrate": "AgNO3",
    "silver chloride": "AgCl", "lead nitrate": "Pb(NO3)2", "lead(ii) nitrate": "Pb(NO3)2",
    "lead iodide": "PbI2", "lead(ii) iodide": "PbI2", "copper nitrate": "Cu(NO3)2",
    "copper(ii) nitrate": "Cu(NO3)2", "iron sulfide": "FeS", "iron(ii) sulfide": "FeS", "zinc sulfide": "ZnS",
    "hydrogen sulfide": "H2S", "sulfur dioxide": "SO2", "sulphur dioxide": "SO2", "sulfur trioxide": "SO3",
    "sulphur trioxide": "SO3", "nitrogen dioxide": "NO2", "nitrogen monoxide": "NO", "nitric oxide": "NO",
    "ammonium chloride": "NH4Cl", "ammonium nitrate": "NH4NO3",
}

# Reactions asked for by name. Only used when the question asks for the equation.
_REACTIONS: list[tuple[re.Pattern, str, str]] = [(re.compile(p, re.I), eq, title) for p, eq, title in [
    (r"photosynthes", "CO2 + H2O -> C6H12O6 + O2", "Photosynthesis"),
    (r"\brespiration\b", "C6H12O6 + O2 -> CO2 + H2O", "Respiration"),
    (r"\b(combustion|burning|burn\w*)\b.{0,12}\bmethane|\bmethane\b.{0,12}\b(burn|combust)", "CH4 + O2 -> CO2 + H2O",
     "Burning methane"),
    (r"\b(combustion|burning|burn\w*)\b.{0,12}\bpropane|\bpropane\b.{0,12}\b(burn|combust)", "C3H8 + O2 -> CO2 + H2O",
     "Burning propane"),
    (r"\b(combustion|burning|burn\w*)\b.{0,12}\bbutane|\bbutane\b.{0,12}\b(burn|combust)", "C4H10 + O2 -> CO2 + H2O",
     "Burning butane"),
    (r"\b(combustion|burning|burn\w*)\b.{0,12}\bethane|\bethane\b.{0,12}\b(burn|combust)", "C2H6 + O2 -> CO2 + H2O",
     "Burning ethane"),
    (r"\b(combustion|burning|burn\w*)\b.{0,12}\bethanol|\bethanol\b.{0,12}\b(burn|combust)",
     "C2H5OH + O2 -> CO2 + H2O", "Burning ethanol"),
    (r"\b(combustion|burning|burn\w*)\b.{0,12}\bmagnesium|\bmagnesium\b.{0,12}\b(burn|combust|ribbon)",
     "Mg + O2 -> MgO", "Burning magnesium"),
    (r"\b(combustion|burning|burn\w*)\b.{0,12}\bhydrogen|\bhydrogen\b.{0,12}\b(burn|combust)", "H2 + O2 -> H2O",
     "Burning hydrogen"),
    (r"\brust(ing|s)?\b", "Fe + O2 -> Fe2O3", "Rusting"),
    (r"\bhaber\b|\bammonia\b.{0,20}\b(making|synthesis|production)", "N2 + H2 -> NH3", "Haber process"),
    (r"\bcontact process\b", "SO2 + O2 -> SO3", "Contact process"),
    (r"\b(electrolysis|decomposition|splitting)\b.{0,10}\bwater\b", "H2O -> H2 + O2", "Electrolysis of water"),
    (r"\bthermite\b", "Fe2O3 + Al -> Al2O3 + Fe", "Thermite reaction"),
    (r"\bneutrali[sz]", "H2SO4 + NaOH -> Na2SO4 + H2O", "Neutralisation"),
    (r"\b(calcium carbonate|limestone)\b", "CaCO3 -> CaO + CO2", "Heating limestone"),
    (r"\bpotassium chlorate\b", "KClO3 -> KCl + O2", "Heating potassium chlorate"),
    (r"\bhydrogen peroxide\b", "H2O2 -> H2O + O2", "Decomposition of hydrogen peroxide"),
    (r"\bsodium\b.{0,20}\bwater\b", "Na + H2O -> NaOH + H2", "Sodium and water"),
    (r"\bzinc\b.{0,25}\b(hydrochloric acid|hcl)\b", "Zn + HCl -> ZnCl2 + H2", "Zinc and hydrochloric acid"),
    (r"\bcopper\b.{0,25}\bsilver nitrate\b", "Cu + AgNO3 -> Cu(NO3)2 + Ag", "Copper and silver nitrate"),
    (r"\blead nitrate\b.{0,30}\bpotassium iodide\b|\bpotassium iodide\b.{0,30}\blead nitrate\b",
     "Pb(NO3)2 + KI -> PbI2 + KNO3", "Lead nitrate and potassium iodide"),
]]
_DEFAULT = ("CH4 + O2 -> CO2 + H2O", "Burning methane")

_ASKS = re.compile(r"\bbalanc\w*|\bequations?\b", re.I)
_CHEMISTRY = re.compile(r"\b(chemical|chemistry|reactions?|reactants?|products?)\b", re.I)
# Other procedures on an equation: worth their own run, not this one.
_ELSEWHERE = re.compile(
    r"\b(oxidation (number|state)s?|ion[\s-]electron|half[\s-]equation method|equilibrium constant|k[cp]|"
    r"rate of|enthalpy|moles?|grams?|mass of|volume of|stoichiometr\w*|limiting|yield|molar|concentration|"
    r"titration|ionic bond\w*|covalent|electron configuration|quadratic|simultaneous|linear)\b", re.I)


def _tokens(text: str) -> list[str]:
    out: list[str] = []
    for raw in text.split():
        raw = raw.strip(",;:!?\"'")
        if raw.endswith(".") and len(raw) > 1 and raw[-2].isalnum():
            raw = raw[:-1]
        if not raw:
            continue
        core = raw.rstrip("+")
        if "+" in core:                                  # "H2+O2": a plus written without spaces
            parts = core.split("+")
            for k, p in enumerate(parts):
                if k:
                    out.append("+")
                if p:
                    out.append(p + (raw[len(core):] if k == len(parts) - 1 else ""))
            continue
        out.append(raw)
    merged: list[str] = []
    for tok in out:
        if merged and re.fullmatch(r"\d+[+-]", tok) and _is_species(merged[-1]):
            merged[-1] += tok                            # "SO4 2-"
        elif merged and re.fullmatch(r"\d+(/\d+)?", merged[-1]) and _is_species(tok):
            merged[-1] += tok                            # "2 H2O"
        else:
            merged.append(tok)
    return merged


def _is_species(token: str) -> bool:
    if token in ("+", "→") or not re.search(r"[A-Z]|^e", token):
        return False
    try:
        read_species(token)
        return True
    except (ChemError, ValueError, ZeroDivisionError):
        return False


def _equation_in(text: str) -> str | None:
    """A formula equation written somewhere in a question: "balance Fe + O2 -> Fe2O3 please"."""
    text = _ARROW.sub(" → ", text)
    if text.count("→") != 1:
        return None
    left, right = text.split("→")
    picked: list[list[str]] = []
    for side, tokens in ((0, list(reversed(_tokens(left)))), (1, _tokens(right))):
        got: list[str] = []
        want = True
        for tok in tokens:
            if want and _is_species(tok):
                got.append(tok)
                want = False
            elif not want and tok == "+":
                got.append(tok)
                want = True
            else:
                break
        if got and got[-1] == "+":
            got.pop()
        if not got:
            return None
        picked.append(list(reversed(got)) if side == 0 else got)
    return " ".join(picked[0]) + " -> " + " ".join(picked[1])


def _named(chunk: str, how: str) -> tuple[str, str] | None:
    """The substance a few words name: `how` is "end" for the first chunk of
    the left side (words may come before it), "start" for the last of the
    right side, "all" for the rest."""
    words = re.sub(r"[^a-z()\s]", " ", chunk.lower()).split()
    if how != "end":
        while words and words[0] in ("the", "a", "an", "some"):
            words.pop(0)
    for size in range(min(3, len(words)), 0, -1):
        name = " ".join(words[-size:] if how == "end" else words[:size])
        if name in _NAMES and (how != "all" or size == len(words)):
            return name, _NAMES[name]
    return None


_YIELDS = re.compile(r"\b(?:to (?:form|give|produce|make)|forms?|gives?|produces?|makes?|yields?)\b", re.I)
_JOINS = re.compile(r"\s*\+\s*|\s+and\s+|\s+(?:reacts?|combines?|burns?|is heated)\s+(?:with|in)\s+|\s+with\s+", re.I)


def _word_equation_in(text: str) -> tuple[str, list[str]] | None:
    """"hydrogen + oxygen -> water", "magnesium burns in oxygen to form
    magnesium oxide" -> ("Mg + O2 -> MgO", names). Every substance must be a
    name the board knows, or nothing is read."""
    parts = _ARROW.split(text)
    if len(parts) == 1:
        parts = _YIELDS.split(text, maxsplit=1)
    if len(parts) != 2:
        return None
    sides: list[list[tuple[str, str]]] = []
    for side, part in enumerate(parts):
        chunks = [c for c in _JOINS.split(part.strip()) if c.strip()]
        if not chunks:
            return None
        found = []
        for k, chunk in enumerate(chunks):
            how = "end" if side == 0 and k == 0 else "start" if side == 1 and k == len(chunks) - 1 else "all"
            hit = _named(chunk, how)
            if hit is None:
                return None
            found.append(hit)
        sides.append(found)
    equation = " + ".join(f for _, f in sides[0]) + " -> " + " + ".join(f for _, f in sides[1])
    return equation, [name for side in sides for name, _ in side]


def match(topic: str | None) -> dict | None:
    """The balancing run a question asks for, or None. Never raises."""
    if not topic or _ELSEWHERE.search(topic):
        return None
    if re.search(r"\d\s*(?:g|kg|mg|mol|dm3|dm³|cm3|cm³)\b", topic):
        return None                     # an amount to work out (backend/trace_moles), not only a balancing
    try:
        equation = _equation_in(topic)
        if equation:
            return balance(equation)
        words = _word_equation_in(topic)
        if words:
            return balance(words[0], names=words[1])
        if not _ASKS.search(topic):
            return None
        for pattern, equation, title in _REACTIONS:
            if pattern.search(topic):
                return balance(equation, title=title)
        if _CHEMISTRY.search(topic) and re.search(r"\bbalanc\w*|\bchemical equations?\b", topic, re.I):
            return balance(_DEFAULT[0], title=_DEFAULT[1])
    except (ChemError, ValueError, ZeroDivisionError):
        return None
    return None
