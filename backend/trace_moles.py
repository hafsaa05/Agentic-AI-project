"""Reacting amounts as a dry run computed by code.

The question that follows every balanced equation in a chemistry course:
"how many grams of water form from 4 g of hydrogen?" On paper it is three
lines, always the same three: change what you have into moles, use the
equation's numbers to go from one substance to the other, change moles into
what is asked. The board writes exactly those lines, and each number is seen
to come from where it belongs: a molar mass drops out of its formula in the
equation, the mole ratio drops out of the coefficients, and each line's answer
is carried down to start the next line.

A model gets the arithmetic of these wrong (a molar mass off by a hydrogen, a
ratio upside down), so the numbers are computed here, exactly, with the
rounded atomic masses school books use. Same trace format as
``backend/live_trace``.
"""

from __future__ import annotations

import re
from fractions import Fraction

from backend.trace_chemistry import (
    _NAMES, _REACTIONS, ChemError, Species, _equation_in, _line, _px, _written, parse_equation, read_species,
    solve,
)
from backend.trace_library import _Run

# Relative atomic masses as school books round them.
MASSES: dict[str, Fraction] = {k: Fraction(v) for k, v in {
    "H": 1, "He": 4, "Li": 7, "Be": 9, "B": 11, "C": 12, "N": 14, "O": 16, "F": 19, "Ne": 20, "Na": 23, "Mg": 24,
    "Al": 27, "Si": 28, "P": 31, "S": 32, "Cl": "35.5", "Ar": 40, "K": 39, "Ca": 40, "Cr": 52, "Mn": 55, "Fe": 56,
    "Co": 59, "Ni": 59, "Cu": "63.5", "Zn": 65, "Br": 80, "Ag": 108, "Sn": 119, "I": 127, "Ba": 137, "Au": 197,
    "Hg": 201, "Pb": 207,
}.items()}
MOLAR_VOLUME = Fraction("22.4")        # dm³ that one mole of any gas fills at STP
AVOGADRO = Fraction("6.02")            # × 10²³ particles in one mole

_UNIT = {"g": "g", "gm": "g", "gram": "g", "grams": "g", "kg": "kg", "kilogram": "kg", "kilograms": "kg",
         "mol": "mol", "mole": "mol", "moles": "mol", "dm3": "dm³", "dm³": "dm³", "l": "dm³", "litre": "dm³",
         "litres": "dm³", "liter": "dm³", "liters": "dm³"}
for _word in ("molecule", "molecules", "atom", "atoms", "particle", "particles", "ion", "ions", "formula units"):
    _UNIT[_word] = "particles"
_UNITS = (r"(kg|kilograms?|g|gm|grams?|mol|moles?|dm3|dm³|l|litres?|liters?|molecules?|atoms?|particles?|ions?"
          r"|formula units)")
_AMOUNT = r"(\d+(?:\.\d+)?(?:\s*(?:[x×*]\s*10\s*\^?\s*[-−]?\d+|[x×*]\s*10[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+|e[-−]?\d+))?)"
_GIVEN = re.compile(rf"^\s*{_AMOUNT}\s*{_UNITS}\.?\s+(?:of\s+)?(.+?)\s*$", re.I)
_FIND = re.compile(rf"^\s*{_UNITS}\.?\s+(?:of\s+)?(.+?)\s*$", re.I)
_SUP_PLAIN = str.maketrans("⁻⁰¹²³⁴⁵⁶⁷⁸⁹", "-0123456789")
_TO_SUP = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def _quantity(text: str) -> Fraction:
    """"4", "4.5", "3.01 x 10^23", "3.01×10²³", "3.01e23" -> exact value."""
    text = text.replace("−", "-").strip()
    found = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:[x×*]\s*10\s*\^?\s*(-?\d+)|[x×*]\s*10([⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+)|e(-?\d+))?",
                         text, re.I)
    if not found:
        raise ChemError(f"cannot read the amount {text!r}")
    power = found.group(2) or (found.group(3) or "").translate(_SUP_PLAIN) or found.group(4) or "0"
    return Fraction(found.group(1)) * Fraction(10) ** int(power)


def _science(value: Fraction) -> str:
    """A particle count as written: 1.204 × 10²⁴."""
    power = 0
    v = Fraction(value)
    while v >= 10:
        v /= 10
        power += 1
    while 0 < v < 1:
        v *= 10
        power -= 1
    digits = f"{float(v):.3f}".rstrip("0").rstrip(".")
    return f"{digits} × 10{str(power).translate(_TO_SUP)}"
_LINE_X = [0.0, 1.5, 3.0, 4.0, 5.5, 7.0, 8.0, 9.5]     # number, unit, sign, factor, its unit, =, answer, unit


def molar_mass(species: Species) -> tuple[Fraction, str]:
    """The molar mass and how it adds up: H₂O -> (18, "2×1 + 16")."""
    missing = [e for e in species.atoms if e not in MASSES]
    if missing or not species.atoms:
        raise ChemError(f"no atomic mass on the board for {', '.join(missing) or species.formula}")
    parts = [f"{n}×{_num(MASSES[e])[0]}" if n > 1 else _num(MASSES[e])[0] for e, n in species.atoms.items()]
    return sum((MASSES[e] * n for e, n in species.atoms.items()), Fraction(0)), " + ".join(parts)


def _num(value: Fraction) -> tuple[str, bool]:
    """A number as written in working, and whether it is exact."""
    if value.denominator == 1:
        return str(value.numerator), True
    for places in range(1, 5):
        scaled = value * 10 ** places
        if scaled.denominator == 1:
            return f"{float(value):.{places}f}", True
    v = float(value)
    text = f"{v:.0f}" if abs(v) >= 100 else f"{v:.1f}" if abs(v) >= 10 else f"{v:.2f}" if abs(v) >= 1 else f"{v:.3g}"
    return (text.rstrip("0").rstrip(".") if "." in text else text), False


def _substance(text: str) -> Species:
    text = re.sub(r"\b(?:at\s+s\.?t\.?p\.?|gas(?:eous)?|excess|dilute|concentrated|aqueous|solution|pure|solid|"
                  r"liquid)\b", " ", text, flags=re.I)
    words = " ".join(text.lower().split()).strip(" .?")
    for size in range(3, 0, -1):
        name = " ".join(words.split()[:size])
        if name in _NAMES and size == len(words.split()):
            return read_species(_NAMES[name])
    return read_species(text.strip().split()[0] if text.strip() else text)


def amount(given: str, find: str, equation: str | None = None) -> dict:
    """The run that turns `given` ("4 g H2") into `find` ("g H2O") through
    `equation` (none needed when both are the same substance)."""
    got = _GIVEN.match(given or "")
    want = _FIND.match(find or "")
    if not got:
        raise ChemError('"given" must be an amount, a unit and a substance, like "4 g H2"')
    if not want:
        raise ChemError('"find" must be a unit and a substance, like "g H2O"')
    value, unit_in, have = _quantity(got.group(1)), _UNIT[got.group(2).lower()], _substance(got.group(3))
    unit_out, wanted = _UNIT[want.group(1).lower()], _substance(want.group(2))
    word_in, word_out = got.group(2).lower(), want.group(1).lower()
    if value <= 0:
        raise ChemError("the amount must be more than zero")
    # One particle per formula unit is all this run counts: atoms of a single
    # element (C, Fe), molecules or formula units of anything, ions of an ion.
    for word, sp in ((word_in, have), (word_out, wanted)):
        if word.startswith("atom") and sum(sp.atoms.values()) != 1:
            raise ChemError(f"{sp.formula} has {sum(sp.atoms.values())} atoms in each unit: ask for molecules instead")
        if word.startswith("ion") and not sp.charge:
            raise ChemError(f"{sp.formula} is not an ion: ask for molecules or formula units instead")
    # Particle counts are worked in units of 10²³, the way the working is written.
    grams_in = value * 1000 if unit_in == "kg" else value / 10 ** 23 if unit_in == "particles" else value
    unit_in = "g" if unit_in == "kg" else unit_in
    kilo_out = unit_out == "kg"
    unit_out = "g" if kilo_out else unit_out

    species: list[Species]
    coef: list[int]
    if equation:
        species = parse_equation(equation)
        coef = solve(species)
        index = {s.formula: i for i, s in enumerate(species)}
        for sp in (have, wanted):
            if sp.formula not in index:
                raise ChemError(f"{sp.formula} is not in the equation {equation}")
        gi, fi = index[have.formula], index[wanted.formula]
    else:
        if have.formula != wanted.formula:
            raise ChemError(f"give the equation that links {have.formula} and {wanted.formula}")
        species, coef, gi, fi = [have], [1], 0, 0
    if gi == fi and unit_in == unit_out:
        raise ChemError("that asks for the amount it gives: nothing to work out")

    # ── The three lines of working (some may not be needed) ──
    lines: list[dict] = []
    moles = grams_in
    if unit_in != "mol":
        in_unit = f"{unit_in} {have.formula}"
        if unit_in == "g":
            mass, sums = molar_mass(have)
            factor, factor_text, source = mass, "g/mol", gi
            why = f"Molar mass of {have.formula}: {sums} = {_num(mass)[0]} g/mol."
        elif unit_in == "particles":
            factor, factor_text, source = AVOGADRO, "×10²³/mol", None
            why = "One mole of anything is 6.02 × 10²³ particles."
            in_unit = f"×10²³ {word_in}"
        else:
            factor, factor_text, source = MOLAR_VOLUME, "dm³/mol", None
            why = "At STP one mole of any gas takes up 22.4 dm³."
        moles = grams_in / factor
        lines.append({"in": grams_in, "in_unit": in_unit, "sign": "÷", "factor": factor,
                      "factor_text": factor_text, "source": source, "out": moles, "out_unit": f"mol {have.formula}",
                      "why": why, "what": f"Moles of {have.formula}"})
    if gi != fi:
        ratio = Fraction(coef[fi], coef[gi])
        out = moles * ratio
        lines.append({"in": moles, "in_unit": f"mol {have.formula}", "sign": "×", "factor": ratio,
                      "factor_label": f"{coef[fi]}/{coef[gi]}", "factor_text": f"{wanted.formula}/{have.formula}",
                      "source": fi, "out": out, "out_unit": f"mol {wanted.formula}",
                      "why": f"The equation links {coef[gi]} {have.formula} with {coef[fi]} {wanted.formula}: "
                             f"multiply by {coef[fi]}/{coef[gi]}.",
                      "what": f"Moles of {wanted.formula}"})
        moles = out
    if unit_out != "mol":
        out_unit = f"{unit_out} {wanted.formula}"
        if unit_out == "g":
            mass, sums = molar_mass(wanted)
            factor, factor_text, source = mass, "g/mol", fi
            why = f"Molar mass of {wanted.formula}: {sums} = {_num(mass)[0]} g/mol."
            what = f"Mass of {wanted.formula}"
        elif unit_out == "particles":
            factor, factor_text, source = AVOGADRO, "×10²³/mol", None
            why = "One mole of anything is 6.02 × 10²³ particles."
            what = f"Number of {word_out}"
            out_unit = f"×10²³ {word_out}"
        else:
            factor, factor_text, source = MOLAR_VOLUME, "dm³/mol", None
            why = "At STP one mole of any gas takes up 22.4 dm³."
            what = f"Volume of {wanted.formula}"
        lines.append({"in": moles, "in_unit": f"mol {wanted.formula}", "sign": "×", "factor": factor,
                      "factor_text": factor_text, "source": source, "out": moles * factor,
                      "out_unit": out_unit, "why": why, "what": what})
    answer = lines[-1]["out"]

    # ── Layout ──
    n = len(species)
    balanced = [_written(Fraction(c), s.formula) for c, s in zip(coef, species)]
    written = [_written(s.given or Fraction(1), s.formula) for s in species]
    order: list[tuple[str, object]] = []
    for side in (0, 1):
        group = [i for i in range(n) if species[i].side == side]
        for k, i in enumerate(group):
            if k:
                order.append(("op", "+"))
            order.append(("sp", i))
        if side == 0 and equation:
            order.append(("op", "→"))
    widths = [max(_px(balanced[int(w)]), _px(written[int(w)])) if kind == "sp" else _px(str(w)) for kind, w in order]
    pitch = 58.0
    for _ in range(6):
        xs = _line(widths, pitch)
        span = max(xs[-1], _LINE_X[-1])
        board = min(58.0, 600.0 / (span + 1.5))
        if board >= pitch - 0.01:
            break
        pitch = board
    offset = max(0.0, round((_LINE_X[-1] - xs[-1]) / 2 * 2) / 2)
    xs = [x + offset for x in xs]
    where = {int(w): x for (kind, w), x in zip(order, xs) if kind == "sp"}
    if max(xs + _LINE_X) + 1 > 16:
        raise ChemError("this equation is too long to fit on one board line")

    def unit_label(word: str) -> str:
        return word if _UNIT[word] == "particles" else _UNIT[word]

    given_text = _science(value) if unit_in == "particles" else _num(value)[0]
    caption = f"{given_text} {unit_label(word_in)} of {have.formula} → ? {unit_label(word_out)} of {wanted.formula}"
    run = _Run("reacting_amounts", "moles from a chemical equation", caption[:80])
    run.raw["fine"] = True                 # positions on a 1/20-column grid (live_trace._slot)
    for i in range(n):
        run.item(f"s{i}", written[i], [where[i], 0], "note")
    for k, ((kind, w), x) in enumerate((t, x) for t, x in zip(order, xs) if t[0] == "op"):
        run.item(f"o{k}", str(w), [x, 0], "note")

    marks_now: dict[str, str] = {}

    def step(say: str, **changes: object) -> None:
        run.step(say if len(say) <= 118 else say[:117].rsplit(" ", 1)[0] + ".", **changes)

    if equation and written != balanced:
        step(f"First balance the equation: {' + '.join(balanced[i] for i in range(n) if species[i].side == 0)} → "
             f"{' + '.join(balanced[i] for i in range(n) if species[i].side == 1)}.",
             set={f"s{i}": balanced[i] for i in range(n) if written[i] != balanced[i]},
             mark={f"s{i}": "active" for i in range(n) if written[i] != balanced[i]})
        marks_now = {f"s{i}": "active" for i in range(n) if written[i] != balanced[i]}

    previous: str | None = None
    for row, line in enumerate(lines, 1):
        y = float(row)
        ids = {k: f"{k}{row}" for k in ("n", "u", "x", "m", "v", "e", "r", "w")}
        start_in = [_LINE_X[6], y - 1] if previous else [_LINE_X[0], y]
        run.item(ids["n"], _num(line["in"])[0], start_in, "cell", hidden=True)
        run.item(ids["u"], line["in_unit"], [_LINE_X[1], y], "note", hidden=True)
        run.item(ids["x"], line["sign"], [_LINE_X[2], y], "note", hidden=True)
        label = line.get("factor_label") or _num(line["factor"])[0]
        source = line["source"]
        start_factor = [where[source], 0] if source is not None else [_LINE_X[3], y]
        run.item(ids["m"], label, start_factor, "cell", hidden=True)
        run.item(ids["v"], line["factor_text"], [_LINE_X[4], y], "note", hidden=True)
        run.item(ids["e"], "=", [_LINE_X[5], y], "note", hidden=True)
        run.item(ids["r"], _num(line["out"])[0], [_LINE_X[6], y], "cell", hidden=True)
        run.item(ids["w"], line["out_unit"], [_LINE_X[7], y], "note", hidden=True)

        reset = {k: "plain" for k, v in marks_now.items() if v in ("active", "compare")}
        lit = {}
        if source is not None:
            lit[f"s{source}"] = "compare"
        if line["sign"] == "×" and line.get("factor_label"):
            lit[f"s{gi}"] = "compare"
        if previous:
            lit[previous] = "plain"
        why = line["why"]
        if row == 1 and unit_in == "g" and value != grams_in:
            why = f"{_num(value)[0]} kg = {_num(grams_in)[0]} g. " + why
        step(why, show=[ids[k] for k in ("n", "u", "x", "m", "v")],
             move={ids["n"]: [_LINE_X[0], y], ids["m"]: [_LINE_X[3], y]},
             mark={**reset, **lit, ids["m"]: "active"})
        marks_now = {**lit, ids["m"]: "active"}
        a, a_exact = _num(line["in"])
        b = label
        c, c_exact = _num(line["out"])
        equals = "=" if (a_exact and c_exact) else "≈"
        final = row == len(lines)
        unit = line["out_unit"].split()[0]
        result = f"{c} × 10²³" if unit == "×10²³" else f"{c} {unit}"
        cancel = " (the × 10²³ cancel)" if line["in_unit"].startswith("×10²³") else ""
        step(f"{line['what']} = {a} {line['sign']} {b} {equals} {result}{cancel}.",
             show=[ids["e"], ids["r"], ids["w"]],
             mark={**{k: "plain" for k in marks_now}, ids["r"]: "done" if final else "active"})
        marks_now = {ids["r"]: "done" if final else "active"}
        previous = ids["r"]

    text, exact = _num(answer)
    unit_word = lines[-1]["out_unit"].split()[0]
    shown = f"{text} {unit_word}"
    if unit_out == "particles":
        shown, exact = f"{_science(answer * 10 ** 23)} {word_out}", True
    if kilo_out:
        shown += f" = {_num(answer / 1000)[0]} kg"
    step(f"Answer: {'about ' if not exact else ''}{shown} of {wanted.formula}.",
         mark={f"s{fi}": "done", f"r{len(lines)}": "done"})
    return run.raw


def molar_mass_run(formula: str) -> dict:
    """The molar mass of one substance, atom by atom: each subscript drops out
    of the formula into its own line of working, then the lines are added."""
    sp = _substance(formula)
    total, _sums = molar_mass(sp)
    parts = list(sp.atoms.items())
    if len(parts) > 6:
        raise ChemError("too many elements for one board (at most 6)")
    run = _Run("molar_mass", "molar mass", f"Molar mass of {sp.formula}")
    run.raw["fine"] = True
    x_name, x_count, x_times, x_mass, x_eq, x_sub, x_unit = 0.0, 1.25, 2.25, 3.25, 4.25, 5.25, 6.5
    run.item("f", sp.formula, [x_mass, 0], "note")
    subtotals = []
    for k, (e, count) in enumerate(parts):
        y = float(k + 1)
        sub = MASSES[e] * count
        subtotals.append(_num(sub)[0])
        run.item(f"e{k}", e, [x_name, y], "note", hidden=True)
        run.item(f"c{k}", str(count), [x_mass, 0], "cell", hidden=True)
        run.item(f"x{k}", "×", [x_times, y], "note", hidden=True)
        run.item(f"m{k}", _num(MASSES[e])[0], [x_mass, y], "cell", hidden=True)
        run.item(f"q{k}", "=", [x_eq, y], "note", hidden=True)
        run.item(f"t{k}", subtotals[-1], [x_sub, y], "cell", hidden=True)
        atoms = "atom" if count == 1 else "atoms"
        run.step(f"{e}: {count} {atoms} in {sp.formula}, each {_num(MASSES[e])[0]}: "
                 f"{count} × {_num(MASSES[e])[0]} = {subtotals[-1]}.",
                 show=[f"{p}{k}" for p in "excmqt"], move={f"c{k}": [x_count, y]},
                 mark={f"t{k}": "active", "f": "compare"} | ({f"t{k - 1}": "plain"} if k else {}))
    y = float(len(parts) + 1)
    run.item("tn", "total", [x_name, y], "note", hidden=True)
    run.item("tt", _num(total)[0], [x_sub, y], "cell", hidden=True)
    run.item("tu", "g/mol", [x_unit, y], "note", hidden=True)
    run.step(f"Add them: {' + '.join(subtotals)} = {_num(total)[0]} g/mol." if len(parts) > 1
             else f"Molar mass of {sp.formula} = {_num(total)[0]} g/mol.",
             show=["tn", "tt", "tu"], mark={"tt": "done", "f": "done", f"t{len(parts) - 1}": "plain"})
    return run.raw


# ── Which question asks for one ───────────────────────────────────────────

_MOLAR = re.compile(r"\b(?:molar|molecular|relative formula|relative molecular|formula)\s+mass\s+of\s+(?:an?\s+|the\s+)?"
                    r"([A-Za-z][A-Za-z0-9()\[\]·.]*(?:\s+[a-z]+){0,2})\s*[?.!]?\s*$", re.I)

_SUBST = r"([A-Za-z][A-Za-z0-9()\s]{0,30}?)"
_LINK = r"(?:from|by|with|when|if|using|to\s+(?:burn|make|produce|form|prepare|react\s+with|neutrali[sz]e))"
# Only these words may stand between the substance asked for and the link, so
# "mass of magnesium oxide formed when ..." keeps "oxide" in the substance.
_FILLER = (r"(?:(?:is|are|was|were|will|would|be|been|can|could|do|does|i|we|you|need|needed|required|formed|form|"
           r"produced|obtained|made|released|given|liberated|evolved|used|consumed|left|got|get)\s+){0,4}")
_AFTER = r"(?:\s+(?:burns?|reacts?|is|are|completely|react|in|according|using|by|with|on|heated)\b|[?.,:]|$)"
# Each pattern, and which of its groups hold: unit asked for (0 = the unit
# given), substance asked for, amount given, its unit, substance given.
_ASK: list[tuple[re.Pattern, tuple[int, int, int, int, int]]] = [
    # how many grams of water form from 4 g of hydrogen
    (re.compile(rf"how (?:many|much)\s+{_UNITS}\s+of\s+{_SUBST}\s+{_FILLER}{_LINK}\s+"
                rf"{_AMOUNT}\s*{_UNITS}\s+of\s+{_SUBST}{_AFTER}", re.I), (1, 2, 3, 4, 5)),
    # mass of water formed from 4 g of hydrogen
    (re.compile(rf"\b(mass|moles?|volume)\s+of\s+{_SUBST}\s+{_FILLER}{_LINK}\s+"
                rf"{_AMOUNT}\s*{_UNITS}\s+of\s+{_SUBST}{_AFTER}", re.I), (1, 2, 3, 4, 5)),
    # how much iron from 320 g of iron oxide (asked in the unit it is given in)
    (re.compile(rf"how (?:much|many)\s+(?!{_UNITS}\s)(?:of\s+)?{_SUBST}\s+{_FILLER}{_LINK}\s+"
                rf"{_AMOUNT}\s*{_UNITS}\s+of\s+{_SUBST}{_AFTER}", re.I), (0, 2, 3, 4, 5)),
    # if 10 g of calcium carbonate is heated, what mass of calcium oxide is produced
    (re.compile(rf"{_AMOUNT}\s*{_UNITS}\s+of\s+{_SUBST}\s+(?:is|are)\s+\w+[,:;]?\s+(?:what|how much|how many)\s+"
                rf"(mass|moles?|volume|{_UNITS[1:-1]})\s+of\s+{_SUBST}(?:\s+(?:is|are|will be|would be)\b.*)?\s*[?.]?$",
                re.I), (4, 5, 1, 2, 3)),
]
_ONE = [
    # how many moles are in 36 g of water / how many molecules are in 2 moles of water
    (re.compile(rf"\b(?:how many\s+)?(moles?|mol|molecules|atoms|particles|ions)\s+(?:are\s+|is\s+)?(?:there\s+)?"
                rf"(?:in|of)\s+{_AMOUNT}\s*{_UNITS}\s+(?:of\s+)?{_SUBST}(?:[?.,]|$)", re.I), None),
    # mass of 2 moles of carbon dioxide
    (re.compile(rf"\b(mass|volume)\s+of\s+{_AMOUNT}\s*{_UNITS}\s+(?:of\s+)?{_SUBST}(?:\s+at stp)?(?:[?.,]|$)", re.I),
     None),
]


def _formula_of(text: str) -> str | None:
    try:
        return _substance(text).formula
    except (ChemError, ValueError):
        return None


def _reaction_with(given: str, wanted: str) -> str | None:
    """A known reaction holding both substances, preferring the one that
    turns what is given into what is asked for."""
    either = None
    for _pattern, equation, _title in _REACTIONS:
        sides = {s.formula: s.side for s in parse_equation(equation)}
        if given in sides and wanted in sides:
            if sides[given] == 0 and sides[wanted] == 1:
                return equation
            either = either or equation
    return either


def match(topic: str | None) -> dict | None:
    """The reacting-amount run a question asks for, or None. Never raises."""
    if not topic or not re.search(r"\b(grams?|moles?|mol|mass|volume|kg|dm3|dm³|litres?|molecules|atoms|particles)\b"
                                  r"|\d\s*(?:g|kg|mol|dm3|dm³)\b", topic, re.I):
        return None
    try:
        found = _MOLAR.search(topic)
        if found:
            return molar_mass_run(found.group(1))
        for pattern, order in _ASK:
            found = pattern.search(topic)
            if not found:
                continue
            ask_unit, ask_what, value, unit, of_what = (found.group(i) if i else None for i in order)
            ask_unit = ask_unit or unit
            ask_unit = {"mass": "g", "moles": "mol", "mole": "mol", "volume": "dm3"}.get(ask_unit.lower(), ask_unit)
            equation = _equation_in(topic) or next((eq for p, eq, _t in _REACTIONS if p.search(topic)), None)
            if equation is None:
                a, b = _formula_of(of_what), _formula_of(ask_what)
                equation = _reaction_with(a, b) if a and b else None
            if equation is None:
                return None
            return amount(f"{value} {unit} {of_what}", f"{ask_unit} {ask_what}", equation)
        for pattern, fixed in _ONE:
            found = pattern.search(topic)
            if not found:
                continue
            what, value, unit, substance = found.groups()
            ask = fixed or {"mass": "g", "volume": "dm3", "mole": "mol", "moles": "mol"}.get(what.lower(), what.lower())
            return amount(f"{value} {unit} {substance}", f"{ask} {substance}")
    except (ChemError, ValueError, ZeroDivisionError, KeyError):
        return None
    return None
