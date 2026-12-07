"""Written column methods as dry runs computed by code.

Column addition with carries, column subtraction with borrowing (across
zeros too), long multiplication, and binary addition: the four procedures a
learner does on paper one column at a time. A digit to a box so every column
lines up; a carry is seen to fly up to the column it belongs to; a borrow
rewrites the digits it changes. Same trace format as ``backend/live_trace``.
"""

from __future__ import annotations

import re

from backend.trace_library import _Run

MINUS = "−"
_PLACES = ["units", "tens", "hundreds", "thousands", "ten-thousands", "hundred-thousands", "millions"]


def _say(text: str) -> str:
    return text if len(text) <= 118 else text[:115].rstrip(" ,;") + "…"


def _digits(value: int, base: int) -> list[int]:
    """Least significant first."""
    out = []
    while True:
        out.append(value % base)
        value //= base
        if not value:
            return out


def _written(value: int, base: int) -> str:
    return "".join(str(d) for d in reversed(_digits(value, base)))


def _place(j: int, base: int) -> str:
    if base == 2:
        return f"{2 ** j}s column"
    return _PLACES[j] if j < len(_PLACES) else f"column {j + 1}"


class _Sheet:
    """A grid of written digits: column j (0 = units) sits at x = width - j."""

    def __init__(self, run: _Run, width: int):
        self.run = run
        self.width = width
        self.count = 0

    def x(self, j: int) -> float:
        return float(self.width - j)

    def new(self, text: object, j: int, row: float, kind: str = "cell", hidden: bool = True) -> str:
        self.count += 1
        return self.run.item(f"w{self.count}", text, [self.x(j), row], kind, hidden=hidden)

    def number(self, value: int, base: int, row: float, prefix: str) -> list[str]:
        """The digits of a number, written (visible) on a row; index = column."""
        return [self.run.item(f"{prefix}{j}", d, [self.x(j), row]) for j, d in enumerate(_digits(value, base))]


# ── Addition ──────────────────────────────────────────────────────────────

def column_add(a: int, b: int, base: int = 10) -> dict | None:
    if a < 0 or b < 0 or max(a, b) >= (2 ** 8 if base == 2 else 10 ** 7):
        return None
    total = a + b
    width = len(_digits(total, base))
    shown = (_written(a, base), _written(b, base), _written(total, base))
    if base == 2:
        run = _Run("binary_addition", "binary addition", f"Binary addition: {shown[0]} + {shown[1]}")
    else:
        run = _Run("column_addition", "column addition", f"Column addition: {a} + {b}")
    sheet = _Sheet(run, width)
    top = sheet.number(a, base, 1, "a")
    low = sheet.number(b, base, 2, "b")
    run.item("op", "+", [sheet.x(len(low)), 2], "note")
    run.step(_say("Add one column at a time, starting from the right" +
                  (": in binary 1 + 1 = 10, so write 0 and carry 1." if base == 2 else ", the units.")),
             mark={top[0]: "compare", low[0]: "compare"})
    carry, carry_note = 0, None
    looked: list[str] = []
    for j in range(width):
        da = _digits(a, base)[j] if j < len(top) else None
        db = _digits(b, base)[j] if j < len(low) else None
        here = [k for k in (top[j] if j < len(top) else None, low[j] if j < len(low) else None) if k]
        terms = [d for d in (da, db) if d is not None] + ([carry] if carry else [])
        s = sum(terms)
        digit, out = s % base, s // base
        answer = sheet.new(digit, j, 3)
        mark = {k: "plain" for k in looked} | {k: "compare" for k in here} | {answer: "done"}
        if carry_note:
            mark[carry_note] = "compare"
        hide: list[str] = []
        sum_text = " + ".join(str(t) for t in terms)
        if base == 2:
            worth = f"{s} = {_written(s, 2)} in binary" if s > 1 else f"{s}"
            say = f"{_place(j, base).capitalize()}: {sum_text} = {worth}."
        else:
            say = f"{_place(j, base).capitalize()}: {sum_text} = {s}."
        if len(terms) == 1 and da is None and db is None:
            say = f"Only the carried {carry} is left: write it."
        show = [answer]
        move: dict[str, list[float]] = {}
        if out:
            note = sheet.new(out, j, 3, "note")
            show.append(note)
            move[note] = [sheet.x(j + 1), 0.0]
            nxt = _place(j + 1, base)
            say += f" Write {digit}, carry {out} to the {nxt}."
            carry_note = note
        else:
            if len(terms) > 1 or da is not None or db is not None:
                say += f" Write {digit}."
            carry_note = None
        run.step(_say(say), show=show, move=move, mark=mark, hide=hide)
        looked = here
        carry = out
    answer_ids = [it["id"] for it in run.raw["items"] if it["id"].startswith("w") and it["kind"] == "cell"]
    run.step(_say(f"Answer: {shown[0]} + {shown[1]} = {shown[2]}" +
                  (f" (in decimal {a} + {b} = {total})." if base == 2 else ".")),
             mark={k: "plain" for k in looked} | {k: "done" for k in answer_ids})
    return run.raw


# ── Subtraction ───────────────────────────────────────────────────────────

def column_subtract(a: int, b: int) -> dict | None:
    if a < 0 or b < 0 or max(a, b) >= 10 ** 7:
        return None
    negative = a < b
    if negative:
        a, b = b, a
    result = a - b
    top_d, low_d = _digits(a, 10), _digits(b, 10)
    width = len(top_d)
    caption = f"Column subtraction: {a} {MINUS} {b}" if not negative else \
        f"{b} {MINUS} {a}: work out {a} {MINUS} {b}, then the answer is negative"
    run = _Run("column_subtraction", "column subtraction", caption)
    sheet = _Sheet(run, width)
    top = sheet.number(a, 10, 1, "a")
    low = sheet.number(b, 10, 2, "b")
    run.item("op", MINUS, [sheet.x(len(low)), 2], "note")
    now = list(top_d)
    run.step(_say("Subtract one column at a time from the right. If the top digit is smaller, borrow from the left."),
             mark={top[0]: "compare", low[0]: "compare"})
    keep = len(str(result))                  # columns the answer actually has
    looked: list[str] = []
    answers: list[str] = []
    for j in range(width):
        bot = low_d[j] if j < len(low_d) else 0
        here = [top[j]] + ([low[j]] if j < len(low_d) else [])
        if now[j] < bot:
            k = j + 1
            while now[k] == 0:
                k += 1
            lender = now[k]
            now[k] -= 1
            for m in range(j + 1, k):
                now[m] = 9
            was = now[j]
            now[j] += 10
            changed = {top[m]: str(now[m]) for m in range(j, k + 1)}
            if k == j + 1:
                say = (f"{_place(j, 10).capitalize()}: {was} < {bot}, so borrow 1 from the {_place(k, 10)}: "
                       f"the {lender} becomes {now[k]} and the {was} becomes {now[j]}.")
            else:
                say = (f"{_place(j, 10).capitalize()}: {was} < {bot} and the next digit is 0, so borrow from the "
                       f"{_place(k, 10)}: {lender} → {now[k]}, each 0 → 9, {was} → {now[j]}.")
            run.step(_say(say), set=changed,
                     mark={k2: "plain" for k2 in looked} | {k2: "active" for k2 in changed} |
                     ({low[j]: "compare"} if j < len(low_d) else {}))
            looked = list(changed) + here
        digit = now[j] - bot
        if j >= keep:
            continue                         # a leading zero is not written
        answer = sheet.new(digit, j, 3)
        answers.append(answer)
        run.step(_say(f"{_place(j, 10).capitalize()}: {now[j]} {MINUS} {bot} = {digit}. Write {digit}."),
                 show=[answer], mark={k2: "plain" for k2 in looked} | {k2: "compare" for k2 in here} | {answer: "done"})
        looked = here
    sign = MINUS if negative else ""
    asked = f"{b} {MINUS} {a}" if negative else f"{a} {MINUS} {b}"
    extra = f" Smaller minus bigger, so {asked} = {sign}{result}." if negative else ""
    run.step(_say(f"Answer: {a} {MINUS} {b} = {result}.{extra}"),
             mark={k2: "plain" for k2 in looked} | {k2: "done" for k2 in answers})
    return run.raw


# ── Long multiplication ───────────────────────────────────────────────────

def long_multiply(a: int, b: int) -> dict | None:
    if len(str(a)) < len(str(b)):
        a, b = b, a                           # the longer number goes on top
    A, B = _digits(a, 10), _digits(b, 10)
    if a < 2 or b < 2 or (len(A) == 1 and len(B) == 1) or len(A) * len(B) > 12 or len(A) > 4:
        return None
    product = a * b
    width = len(str(product))
    run = _Run("long_multiplication", "long multiplication", f"Long multiplication: {a} × {b}")
    sheet = _Sheet(run, width)
    top = sheet.number(a, 10, 1, "a")
    low = sheet.number(b, 10, 2, "b")
    run.item("op", "×", [sheet.x(len(low)), 2], "note")
    multi = len(B) > 1
    run.step(_say(f"Multiply {a} by each digit of {b}, starting with the units digit, {B[0]}."),
             mark={low[0]: "active"})
    rows: list[dict[int, str]] = []             # per partial product: column -> box id
    partial_values: list[int] = []
    carry_note: str | None = None
    looked: list[str] = []
    for i, db in enumerate(B):
        row = 3 + i
        boxes: dict[int, str] = {}
        if i:
            zeros = [sheet.new(0, z, row) for z in range(i)]
            boxes.update(dict(enumerate(zeros)))
            say = (f"Next the {_place(i, 10)} digit, {db}: it is worth {db * 10 ** i}, so first write "
                   f"{'a 0' if i == 1 else f'{i} zeros'} on the right.")
            run.step(_say(say), show=zeros, hide=[carry_note] if carry_note else [],
                     mark={k: "plain" for k in looked} | {low[i - 1]: "plain", low[i]: "active"} |
                     {z: "active" for z in zeros})
            carry_note, looked = None, list(zeros)
        carry = 0
        for j, da in enumerate(A):
            s = da * db + carry
            last = j == len(A) - 1
            text = f"{db} × {da} = {da * db}" + (f", plus the carried {carry} makes {s}" if carry else "")
            show: list[str] = []
            move: dict[str, list[float]] = {}
            hide = [carry_note] if carry_note else []
            if last:
                written = _digits(s, 10)
                for k, d in enumerate(written):
                    box = sheet.new(d, i + j + k, row)
                    boxes[i + j + k] = box
                    show.append(box)
                say = f"{text}. It is the last digit, so write {s}."
                carry_note, carry = None, 0
            else:
                d, out = s % 10, s // 10
                box = sheet.new(d, i + j, row)
                boxes[i + j] = box
                show.append(box)
                if out:
                    note = sheet.new(out, i + j, row, "note")
                    show.append(note)
                    move[note] = [sheet.x(i + j + 1), 0.0]
                    say = f"{text}. Write {d}, carry {out}."
                    carry_note = note
                else:
                    say = f"{text}. Write {d}."
                    carry_note = None
                carry = out
            here = [top[j], low[i]]
            written = [k for k in show if k in boxes.values()]
            run.step(_say(say), show=show, move=move, hide=hide,
                     mark={k: "plain" for k in looked if k not in here} | {top[j]: "compare", low[i]: "active"} |
                     {k: "active" for k in written} | ({carry_note: "compare"} if carry_note else {}))
            looked = here + written
        rows.append(boxes)
        partial_values.append(a * db * 10 ** i)
    if not multi:
        answer = list(rows[0].values())
        run.step(_say(f"Answer: {a} × {b} = {product}."), mark={k: "plain" for k in looked} | {k: "done" for k in answer})
        return run.raw
    # Add the partial products, column by column.
    total_row = 3 + len(B)
    run.item("plus", "+", [0.0, total_row - 1], "note")
    first = "Now add the rows: " + " + ".join(str(v) for v in partial_values) + "."
    run.step(_say(first), hide=[carry_note] if carry_note else [],
             mark={k: "plain" for k in looked} | {low[len(B) - 1]: "plain"} |
             {k: "plain" for r in rows for k in r.values()})
    looked = []
    carry = 0
    answers: list[str] = []
    for j in range(width):
        terms = [int(next(it["text"] for it in run.raw["items"] if it["id"] == r[j])) for r in rows if j in r]
        column = [r[j] for r in rows if j in r]
        s = sum(terms) + carry
        digit, out = s % 10, s // 10
        box = sheet.new(digit, j, total_row)
        answers.append(box)
        parts = " + ".join(str(t) for t in terms) + (f" + {carry} carried" if carry else "")
        say = f"{_place(j, 10).capitalize()}: {parts} = {s}." + (f" Write {digit}, carry {out}." if out else f" Write {digit}.")
        if j == width - 1 and out == 0 and not terms:
            say = f"Write the carried {carry}."
        run.step(_say(say), show=[box], mark={k: "plain" for k in looked} | {k: "compare" for k in column} |
                 {box: "done"})
        looked = column
        carry = out
    run.step(_say(f"Answer: {a} × {b} = {product}."), mark={k: "plain" for k in looked} | {k: "done" for k in answers})
    return run.raw


# ── Which one a question asks for ─────────────────────────────────────────

_N = r"(?<![\w.])(\d{1,7})(?![\w.]*\d)"
_ADD = re.compile(_N + r"\s*(?:\+|plus)\s*" + _N, re.I)
_ADD_WORDS = re.compile(r"\b(?:add|sum of)\s+" + _N + r"\s+(?:and|to|\+)\s+" + _N, re.I)
_SUB = re.compile(_N + r"\s*(?:-|−|–|minus)\s*" + _N, re.I)
_SUB_FROM = re.compile(r"\bsubtract\s+" + _N + r"\s+from\s+" + _N, re.I)
_TAKE = re.compile(r"\b(?:take|take away)\s+" + _N + r"\s+from\s+" + _N, re.I)
_MUL = re.compile(r"(?<![\w.])(\d{1,4})\s*(?:×|\*|x|X|times|multiplied by)\s*(\d{1,4})(?![\w.]*\d)")
_MUL_BY = re.compile(r"\bmultiply\s+(\d{1,4})\s+(?:by|and|with)\s+(\d{1,4})(?![\w.]*\d)", re.I)
_BIN = r"(?<![\w.])([01]{1,8})(?![\w.]*\d)"
_BIN_ADD = re.compile(_BIN + r"\s*(?:\+|plus|and)\s*" + _BIN, re.I)
_BINARY_WORD = re.compile(r"\bbinary\b", re.I)
# "Class 9-10" or "chapters 10-12" is a range, not a sum: a bare + or - between
# two numbers counts only beside words that ask for a calculation.
_SUM_CUE = re.compile(r"\b(add\w*|sum|plus|total|subtract\w*|minus|take away|difference|calculate|compute|"
                      r"evaluate|work out|what is|what's|find|solve|column|carry\w*|borrow\w*)\b|[=?−]", re.I)
_BARE = re.compile(r"[\d\s+\-−–×x*=?().]+")
# Not a sum of two whole numbers written in columns.
_NOT_COLUMNS = re.compile(r"[a-wyz]\s*[\^²]|\d\s*\.\s*\d|\d\s*/\s*\d|=\s*[a-z]|[a-z]\s*=|\bmatri\w*|\bvector|"
                          r"\bfraction|\bdecimal|\bpercent|%|\binteger|\bnegative|\bpolynomial|\bmodulo|\bmod\b|"
                          r"\bprobabilit|\bdimension|\bresolution|\bpixel|\bgrid|\btable\b|\bboard\b|\bcm\b|\bmm\b|"
                          r"\binch|\bmeter|\bmetre|\bfeet|\bft\b|\bsize\b|\bkg\b|\bhex|\boctal", re.I)


def match(topic: str) -> dict | None:
    """The column method a question names, on its own numbers; None if none."""
    topic = topic or ""
    if _BINARY_WORD.search(topic) and re.search(r"\b(add\w*|sum|plus)\b|\+", topic, re.I):
        found = _BIN_ADD.search(topic)
        if found:
            return column_add(int(found.group(1), 2), int(found.group(2), 2), base=2)
        if not re.search(r"\d", topic):
            return column_add(0b1011, 0b110, base=2)
        return None
    if _NOT_COLUMNS.search(topic) or re.search(r"[a-z]\s*[+\-−]\s*\d|\d\s*[+\-−]\s*[a-z]\b", topic.lower().replace("x", " ")):
        return None
    found = _MUL_BY.search(topic) or _MUL.search(topic)
    if found:
        return long_multiply(int(found.group(1)), int(found.group(2)))
    found = _SUB_FROM.search(topic) or _TAKE.search(topic)
    if found:
        return _sub(int(found.group(2)), int(found.group(1)))
    bare_ok = bool(_SUM_CUE.search(topic)) or bool(_BARE.fullmatch(topic.strip()))
    found = _ADD_WORDS.search(topic) or (_ADD.search(topic) if bare_ok else None)
    if found:
        a, b = int(found.group(1)), int(found.group(2))
        return column_add(a, b) if max(a, b) >= 10 else None
    found = _SUB.search(topic) if bare_ok else None
    if found:
        return _sub(int(found.group(1)), int(found.group(2)))
    if re.search(r"\blong multiplication\b", topic, re.I):
        return long_multiply(234, 56)
    if re.search(r"\bcolumn (addition|method of addition)\b", topic, re.I):
        return column_add(4785, 2367)
    if re.search(r"\b(column subtraction|subtraction with borrowing|borrowing)\b", topic, re.I):
        return column_subtract(5003, 1786)
    return None


def _sub(a: int, b: int) -> dict | None:
    return column_subtract(a, b) if max(a, b) >= 10 else None
