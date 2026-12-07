"""Fraction working computed by code (backend/trace_fractions).

The last value written on the board's line is read back as a number (a mixed
number, a fraction or a whole number) and compared with Python's Fraction.
"""

import random
from fractions import Fraction

import pytest

from backend import live_trace, trace_fractions, trace_library


def _checked(raw: dict) -> tuple[dict, list[dict]]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not any("on top of each other" in p or "do not exist" in p for p in problems), problems
    assert spec["cols"] <= live_trace.MAX_COLS and spec["rows"] <= live_trace.MAX_ROWS
    assert all(len(s["say"]) <= 118 and not s["say"].endswith("…") for s in spec["steps"])
    return spec, live_trace.replay(spec)


def _last_value(spec: dict, frame: dict) -> Fraction:
    """The value written furthest right on the line."""
    kinds = {it["id"]: it["kind"] for it in spec["items"]}
    columns: dict[float, dict[float, str]] = {}
    for k, v in frame["items"].items():
        if v["on"] and kinds[k] == "cell":
            columns.setdefault(v["at"][0], {})[v["at"][1]] = v["text"].replace("−", "-")
    xs = sorted(columns)
    last = columns[xs[-1]]
    if 0.5 in last:                                   # a whole number on its own
        return Fraction(int(last[0.5]))
    value = Fraction(int(last[0]), int(last[1]))
    before = columns.get(xs[-2], {}) if len(xs) > 1 else {}
    if 0.5 in before and xs[-1] - xs[-2] == 1:         # the whole part of a mixed number
        whole = int(before[0.5])
        return whole - value if whole < 0 else whole + value
    return value


def test_add_and_subtract_match_python():
    rng = random.Random(6)
    for _ in range(200):
        n1, d1, n2, d2 = rng.randint(1, 20), rng.randint(2, 20), rng.randint(1, 20), rng.randint(2, 20)
        for minus in (False, True):
            raw = trace_fractions.add_sub(n1, d1, n2, d2, minus=minus)
            spec, frames = _checked(raw)
            want = Fraction(n1, d1) - Fraction(n2, d2) if minus else Fraction(n1, d1) + Fraction(n2, d2)
            assert _last_value(spec, frames[-1]) == want, (n1, d1, n2, d2, minus)


def test_multiply_and_divide_match_python():
    rng = random.Random(7)
    for _ in range(200):
        n1, d1, n2, d2 = rng.randint(1, 12), rng.randint(2, 12), rng.randint(1, 12), rng.randint(2, 12)
        for divide in (False, True):
            spec, frames = _checked(trace_fractions.multiply(n1, d1, n2, d2, divide=divide))
            want = Fraction(n1, d1) / Fraction(n2, d2) if divide else Fraction(n1, d1) * Fraction(n2, d2)
            assert _last_value(spec, frames[-1]) == want, (n1, d1, n2, d2, divide)


def test_the_answer_is_in_lowest_terms():
    spec, frames = _checked(trace_fractions.multiply(4, 5, 5, 8))
    assert spec["steps"][-1]["say"] == "Answer: 4/5 × 5/8 = 20/40 = 1/2."


def test_division_flips_the_second_fraction():
    raw = trace_fractions.multiply(3, 4, 1, 2, divide=True)
    spec, frames = _checked(raw)
    flip = spec["steps"][0]
    assert "flip" in flip["say"]
    moved = flip["move"]
    tops = [k for k, at in moved.items() if at[1] == 0]
    lows = [k for k, at in moved.items() if at[1] == 1]
    # One box that started as a denominator is moved up to be a numerator.
    start = {it["id"]: it["at"] for it in spec["items"]}
    assert any(start[k][1] == 1 for k in tops) and any(start[k][1] == 0 for k in lows)


def test_simplify():
    for (num, den), want in [((12, 18), "12/18 = 2/3"), ((7, 2), "7/2 = 3 1/2"), ((18, 6), "18/6 = 3")]:
        spec, frames = _checked(trace_fractions.simplify(num, den))
        assert spec["steps"][-1]["say"] == f"Answer: {want}."
    assert trace_fractions.simplify(2, 3) is None


@pytest.mark.parametrize("topic,name", [
    ("1/4 + 5/6", "fraction_addition"),
    ("add 2/3 and 1/6", "fraction_addition"),
    ("subtract 1/3 from 3/4", "fraction_subtraction"),
    ("2/3 of 9/10", "fraction_multiplication"),
    ("multiply 4/5 by 5/8", "fraction_multiplication"),
    ("divide 3/4 by 1/2", "fraction_division"),
    ("5/6 divided by 5/12", "fraction_division"),
    ("simplify 12/18", "simplify_fraction"),
    ("convert 22/7 to a mixed number", "simplify_fraction"),
])
def test_topics(topic, name):
    assert trace_library.match(topic)["name"] == name


def test_subtract_from_means_the_other_way_round():
    spec, frames = _checked(trace_library.match("subtract 1/3 from 3/4"))
    assert _last_value(spec, frames[-1]) == Fraction(5, 12)


@pytest.mark.parametrize("topic", ["2 1/3 + 1 1/4", "speed = 60 km/h", "probability of 1/6"])
def test_not_handled_here(topic):
    raw = trace_library.match(topic)
    assert raw is None or not raw["name"].startswith(("fraction", "simplify"))
