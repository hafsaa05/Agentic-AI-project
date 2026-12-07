"""Working a formula out on the board: write it, put the numbers in, evaluate.

Half of what a science or commerce lesson "works through" is not a named
procedure at all, it is a formula with numbers put into it: the period of a
pendulum, the pH of a solution, simple interest, the area of a sector. No
tracer can know every formula, but none has to: the model writes the formula
as an expression and the values it has, and this module does the arithmetic
itself, one operation at a time, innermost first, the way a teacher writes
the working down a board. The numbers on the board are therefore computed,
never the model's own.

    formula_run("T", "2*pi*sqrt(L/g)", {"L": "0.5 m", "g": 9.81}, "s")

The expression is parsed with ``ast`` and only arithmetic is accepted: the
four operations, powers, a minus sign, and a short list of functions.
Nothing is ever evaluated as code.
"""

from __future__ import annotations

import ast
import math
import re
from contextvars import ContextVar

from backend.trace_library import _Run


class FormulaError(ValueError):
    """The formula cannot be worked on the board; the message says what to fix."""


_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log10,
          "log10": math.log10, "ln": math.log, "exp": math.exp, "abs": abs}
_CONSTANTS = {"pi": math.pi, "e": math.e}
_SUPER = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")
_MOST_OPS = 7
_NOTE = 34
_CARD = 22
_TRIG = ("sin", "cos", "tan")
_RADIAN_UNITS = {"rad", "rads", "radian", "radians"}
# School formulas give angles in degrees ("30°"); radians only when a value says so.
_DEGREES: ContextVar[bool] = ContextVar("formula_degrees", default=True)
_FRACTION = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*(.*)$")
_THOUSANDS = re.compile(r"^\s*([-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?)(?![\d,])\s*(.*)$")
_NUMBER = re.compile(r"^\s*([-+]?\d+(?:[.,]\d+)?(?:\s*[eE]\s*[-+]?\d+)?|[-+]?\.\d+)\s*(.*)$")
_TEN_POWER = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?)\s*[x×*]\s*10\s*\^?\s*([-+]?\d+)\s*(.*)$")


def fmt(value: float) -> str:
    """A number the way a teacher writes it: four significant figures, no
    trailing zeros, powers of ten written out."""
    if value == 0:
        return "0"
    if abs(value) >= 1e6 or abs(value) < 1e-3:
        mantissa, power = f"{value:.3e}".split("e")
        mantissa = mantissa.rstrip("0").rstrip(".")
        return f"{mantissa} × 10{str(int(power)).translate(_SUPER)}".replace("-", "−")
    text = f"{value:.4g}"
    if "e" in text:
        text = f"{value:.0f}"
    return text.replace("-", "−")


def _value(raw: object) -> tuple[float, str]:
    """A given value and its unit: 9.81, "0.5 m", "3 x 10^8 m/s"."""
    if isinstance(raw, bool):
        raise FormulaError("a value must be a number")
    if isinstance(raw, (int, float)):
        return float(raw), ""
    text = " ".join(str(raw).split())
    m = _TEN_POWER.match(text)
    if m:
        number, unit = float(m.group(1)) * 10 ** int(m.group(2)), m.group(3).strip()
    elif m := _FRACTION.match(text):
        # "1/2" is one half ("3 m/s" has its unit before the slash, so is not this).
        if float(m.group(2)) == 0:
            raise FormulaError(f'the value "{text}" divides by zero')
        number, unit = float(m.group(1)) / float(m.group(2)), m.group(3).strip()
    elif m := _THOUSANDS.match(text):                           # "1,000" and "12,500.5"
        number, unit = float(m.group(1).replace(",", "")), m.group(2).strip()
    elif m := _NUMBER.match(text):
        number, unit = float(m.group(1).replace(",", ".").replace(" ", "")), m.group(2).strip()
    else:
        raise FormulaError(f'the value "{text}" must start with a number, like "0.5 m"')
    if unit and not re.match(r"[^\W\d_]|[°µΩ%$]", unit):
        # "1 000", "2.5.1", "8 /3": the rest is not a unit, and reading only
        # the leading number would silently work with the wrong value.
        raise FormulaError(f'the value "{text}" is not one number with a unit: write it like "1000" or "0.5 m"')
    return number, unit


def _plain(expression: str) -> str:
    """What a keyboard or a textbook writes -> what ``ast`` reads."""
    text = str(expression)
    for a, b in (("×", "*"), ("·", "*"), ("÷", "/"), ("−", "-"), ("–", "-"), ("^", "**"), ("π", "pi"),
                 ("√", "sqrt"), ("²", "**2"), ("³", "**3")):
        text = text.replace(a, b)
    text = re.sub(r"sqrt\s*([A-Za-z_]\w*|\d+(?:\.\d+)?)", r"sqrt(\1)", text)        # √L, √2
    text = re.sub(r"(\d)\s*(?=[A-Za-z_(])", r"\1*", text)                           # 2pi, 2(a+b)
    text = re.sub(r"\)\s*(?=[\w(])", ")*", text)                                    # (a)(b), (a)b

    def spaced(m: re.Match) -> str:                                                 # "m v", "pi r"
        return m.group(0) if m.group(1) in _FUNCS else f"{m.group(1)}*"
    text = re.sub(r"\b([A-Za-z_]\w*|\d+(?:\.\d+)?)\s+(?=[A-Za-z_(\d])", spaced, text)
    return text


class _Node:
    """One node of the working: a number, a name, or an operation on nodes."""

    def __init__(self, kind: str, value: object = None, kids: list["_Node"] | None = None):
        self.kind, self.value, self.kids = kind, value, kids or []

    @property
    def number(self) -> bool:
        return self.kind == "num"


def _build(node: ast.AST, names: dict[str, float]) -> _Node:
    if isinstance(node, ast.Expression):
        return _build(node.body, names)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return _Node("num", float(node.value))
    if isinstance(node, ast.Name):
        if node.id in names or node.id in _CONSTANTS:
            return _Node("name", node.id)
        raise FormulaError(f'the formula uses "{node.id}" but "values" does not give it')
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        kid = _build(node.operand, names)
        if isinstance(node.op, ast.UAdd):
            return kid
        return _Node("num", -float(kid.value)) if kid.number else _Node("neg", None, [kid])
    if isinstance(node, ast.BinOp):
        op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "^"}.get(type(node.op))
        if op is None:
            raise FormulaError("only + - * / and powers can be worked out")
        return _Node(op, None, [_build(node.left, names), _build(node.right, names)])
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1 and not node.keywords:
        if node.func.id not in _FUNCS:
            raise FormulaError(f'"{node.func.id}" is not a function the board knows (sqrt, sin, cos, tan, log, ln, exp)')
        return _Node("call", node.func.id, [_build(node.args[0], names)])
    raise FormulaError("the formula must be plain arithmetic, like 2*pi*sqrt(L/g)")


_LEVEL = {"+": 1, "-": 1, "*": 2, "/": 2, "neg": 3, "^": 4, "call": 5, "num": 6, "name": 6}


def show(node: _Node, names: dict[str, float] | None = None) -> str:
    """The node as a teacher writes it. With `names`, every name is replaced
    by its number (the formula "with the values put in")."""
    def wrap(kid: _Node, level: int, strict: bool = False) -> str:
        text = show(kid, names)
        low = _LEVEL[kid.kind] < level or (strict and _LEVEL[kid.kind] == level)
        negative = kid.number and float(kid.value) < 0
        # 6.37 × 10⁶ squared is (6.37 × 10⁶)², not 6.37 × 10⁶².
        spread = level >= 4 and " " in text
        return f"({text})" if low or negative or spread else text

    if node.kind == "num":
        return fmt(float(node.value))
    if node.kind == "name":
        if node.value == "pi":
            return "π"
        return fmt(names[node.value]) if names and node.value in names else str(node.value)
    if node.kind == "neg":
        return f"−{wrap(node.kids[0], 3)}"
    if node.kind == "call":
        inner = show(node.kids[0], names)
        return f"√({inner})" if node.value == "sqrt" else f"{node.value}({inner})"
    a, b = node.kids
    if node.kind == "^":
        if b.number and float(b.value) == int(b.value) and 0 <= int(b.value) <= 9:
            return f"{wrap(a, 5)}{str(int(b.value)).translate(_SUPER)}"
        return f"{wrap(a, 5)}^{wrap(b, 5)}"
    sign = {"+": "+", "-": "−", "*": "×", "/": "÷"}[node.kind]
    return f"{wrap(a, _LEVEL[node.kind])} {sign} {wrap(b, _LEVEL[node.kind], strict=node.kind in '-/')}"


def _compute(node: _Node, names: dict[str, float]) -> float:
    try:
        if node.kind == "num":
            return float(node.value)
        if node.kind == "name":
            return names.get(node.value, _CONSTANTS.get(node.value))
        if node.kind == "neg":
            return -_compute(node.kids[0], names)
        if node.kind == "call":
            inner = _compute(node.kids[0], names)
            if node.value in _TRIG and _DEGREES.get():
                if node.value == "tan" and (inner - 90) % 180 == 0:
                    # In floating point tan(90°) is 1.6 × 10¹⁶, not "undefined".
                    raise FormulaError(f"tan({fmt(inner)}°) is undefined: cos is 0 there")
                inner = math.radians(inner)
            elif node.value == "tan" and abs(math.cos(inner)) < 1e-12:
                raise FormulaError("tan is undefined at that angle: cos is 0 there")
            return float(_FUNCS[node.value](inner))
        a, b = (_compute(k, names) for k in node.kids)
        if node.kind == "+":
            return a + b
        if node.kind == "-":
            return a - b
        if node.kind == "*":
            return a * b
        if node.kind == "/":
            return a / b
        power = a ** b
        if isinstance(power, complex):
            raise FormulaError("these values have no real answer (a negative number to a fractional power)")
        return float(power)
    except ZeroDivisionError:
        raise FormulaError("these values divide by zero") from None
    except FormulaError:
        raise
    except (ValueError, OverflowError):
        raise FormulaError("these values cannot be worked out (root or log of a negative, or too large)") from None


def _leaf(node: _Node) -> bool:
    return node.kind in ("num", "name")


def _next(node: _Node) -> _Node | None:
    """The innermost, leftmost operation whose inputs are all plain values."""
    for kid in node.kids:
        found = _next(kid)
        if found is not None:
            return found
    return node if node.kids and all(_leaf(k) for k in node.kids) else None


def formula_run(result: object, expression: object, values: object, unit: object = "") -> dict:
    """The run for ``result = expression`` with `values` put in."""
    name = " ".join(str(result or "").split())[:12] or "Answer"
    # A model that has already put the numbers in ("0.5*60*5^2") sends no
    # values: the working is the same, there is only nothing to list first.
    values = {} if values in (None, "", []) else values
    if not isinstance(values, dict):
        raise FormulaError('"values" must give each letter of the formula a number, like {"L": "0.5 m", "g": 9.81}')
    if len(values) > 4:
        raise FormulaError("at most 4 values fit the board")
    given: dict[str, float] = {}
    units: dict[str, str] = {}
    for key, raw in values.items():
        key = str(key).strip()
        if not re.fullmatch(r"[A-Za-z_]\w{0,7}", key) or key in _FUNCS:
            raise FormulaError(f'"{key}" is not a usable name for a value: use a short letter like L or v0')
        given[key], units[key] = _value(raw)
    _DEGREES.set(not any(u.casefold() in _RADIAN_UNITS for u in units.values()))
    source = _plain(str(expression or ""))
    if "=" in source:
        source = source.split("=")[-1]
    try:
        tree = _build(ast.parse(source.strip(), mode="eval"), given)
    except SyntaxError:
        raise FormulaError('the formula could not be read: write it like "2*pi*sqrt(L/g)"') from None
    unused = [k for k in given if not re.search(rf"\b{re.escape(k)}\b", source)]
    if unused:
        raise FormulaError(f'"values" gives {", ".join(unused)} but the formula does not use it')
    unit = " ".join(str(unit or "").split())[:10]
    written = f"{name} = {show(tree)}"
    if len(written) > _NOTE:
        raise FormulaError("the formula is too long for the board: use shorter names or a simpler formula")

    run = _Run("formula", "working out a formula", f"Work out {name}"[:60])
    run.raw["fine"] = True
    mid = 4.0
    run.item("pinL", "·", [0, 0], "note", hidden=True)       # fixes the board's span
    run.item("pinR", "·", [8, 0], "note", hidden=True)
    run.item("f", written, [mid, 0], "note")
    trig = re.search(r"\b(?:sin|cos|tan)\s*\(", source)
    angles = (" Angles are in degrees." if _DEGREES.get() else " Angles are in radians.") if trig else ""
    run.step(f"The formula: {written}.{angles}", mark={"f": "active"})

    texts = []
    cards: list[str] = []
    for key, number in given.items():
        text = f"{key} = {fmt(number)}{' ' + units[key] if units[key] else ''}"
        texts.append(text if len(text) <= _CARD else f"{key} = {fmt(number)}")
    # Short cards stand in one row; long ones (powers of ten) two to a row.
    longest = max((len(t) for t in texts), default=0)
    two_rows = len(texts) == 4 or (len(texts) == 3 and longest > 13)
    if texts:
        if two_rows:
            places = [[2.0 + 4.0 * (i % 2), 1.3 + (i // 2)] for i in range(len(texts))]
        else:
            xs = {1: [4.0], 2: [2.2, 5.8], 3: [1.3, 4.0, 6.7]}[len(texts)]
            places = [[x, 1.3] for x in xs]
        cards = [run.item(f"v{i}", text, places[i], "card", hidden=True) for i, text in enumerate(texts)]
        listed = [f"{k} = {fmt(v)}{' ' + units[k] if units[k] else ''}" for k, v in given.items()]
        known = ", ".join(listed[:-1]) + (" and " if len(listed) > 1 else "") + listed[-1]
        told = f"What we know: {known}."
        run.step(told if len(told) <= 118 else f"What we know: the {len(listed)} values written on the board.",
                 show=cards, mark={"f": "plain", **{c: "compare" for c in cards}})

    # Constants used by name are numbers from here on; then the working, one
    # operation a line, innermost first.
    lines: list[tuple[str, str]] = []
    guard = 0
    while not _leaf(tree):
        guard += 1
        op = _next(tree)
        if op is None or guard > 40:
            raise FormulaError("the formula could not be worked out step by step")
        value = _compute(op, given)
        if op.kind != "neg":              # a minus sign is not a line of working
            shown = show(op, given)
            if len(shown) + 3 + len(fmt(value)) > _NOTE:
                shown = show(op)          # too long in numbers: in letters
            lines.append((shown, fmt(value)))
        op.kind, op.value, op.kids = "num", value, []
    answer = _compute(tree, given)
    if not lines:                         # the formula was a single value
        lines.append((show(tree, given), fmt(answer)))
    if len(lines) > _MOST_OPS:
        raise FormulaError(f"that is {len(lines)} operations: too many for one board, use a simpler formula")

    row = 3.6 if two_rows else 2.6 if texts else 1.4
    previous = None
    for i, (work, value) in enumerate(lines):
        text = f"{work} = {value}"
        if len(text) > _NOTE:
            text = f"= {value}"
        key = run.item(f"w{i}", text, [mid, row + i * 0.9], "note", hidden=True)
        first = "Put the numbers in. First" if texts else "First"
        lead = first if i == 0 else "Then" if i < len(lines) - 1 else "Last"
        mark = {key: "active", **({previous: "plain"} if previous else {})}
        if i == 0:
            mark.update({c: "plain" for c in cards})
        run.step(f"{lead}: {text}."[:118], show=[key], mark=mark)
        previous = key
    final = f"{name} = {fmt(answer)}{' ' + unit if unit else ''}"
    done = run.item("ans", final[:_CARD + 6], [mid, row + len(lines) * 0.9 + 0.8], "card", hidden=True)
    run.step(f"So {final}.", show=[done], mark={done: "done", previous: "plain", "f": "done"})
    return run.raw
