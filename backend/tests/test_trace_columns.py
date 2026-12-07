"""Written column methods computed by code (backend/trace_columns).

Each run is replayed and the answer is read off the board's bottom row, the
way a learner reads it, then compared with Python's own arithmetic.
"""

import random

import pytest

from backend import live_trace, trace_columns, trace_library


def _checked(raw: dict) -> tuple[dict, list[dict]]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not any("on top of each other" in p or "do not exist" in p for p in problems), problems
    assert len(spec["steps"]) <= 40 and spec["cols"] <= live_trace.MAX_COLS and spec["rows"] <= live_trace.MAX_ROWS
    assert all(len(s["say"]) <= 118 and not s["say"].endswith("…") for s in spec["steps"])
    return spec, live_trace.replay(spec)


def _bottom(spec: dict, frame: dict) -> str:
    kinds = {it["id"]: it["kind"] for it in spec["items"]}
    cells = [(v["at"], v["text"]) for k, v in frame["items"].items() if v["on"] and kinds[k] == "cell"]
    low = max(at[1] for at, _ in cells)
    return "".join(text for at, text in sorted(cells) if at[1] == low)


def test_column_addition_matches_python():
    rng = random.Random(1)
    cases = [(345, 278), (999, 1), (4785, 2367), (10, 5), (99999, 99999)]
    cases += [(rng.randint(0, 99999), rng.randint(0, 9999)) for _ in range(150)]
    for a, b in cases:
        spec, frames = _checked(trace_columns.column_add(a, b))
        assert _bottom(spec, frames[-1]) == str(a + b), (a, b)


def test_carries_fly_up_to_the_next_column():
    spec, frames = _checked(trace_columns.column_add(345, 278))
    notes = [it for it in spec["items"] if it["kind"] == "note" and it["text"] == "1"]
    assert len(notes) == 2                                   # 5 + 8 and 4 + 7 + 1 both carry
    assert all(frames[-1]["items"][n["id"]]["at"][1] < frames[-1]["items"]["a0"]["at"][1] for n in notes)


def test_column_subtraction_matches_python_including_borrowing_across_zeros():
    rng = random.Random(2)
    cases = [(5003, 1786), (1000, 1), (345, 278), (100, 99), (52, 87), (70000, 1)]
    cases += [(rng.randint(10, 999999), rng.randint(0, 99999)) for _ in range(150)]
    for a, b in cases:
        spec, frames = _checked(trace_columns.column_subtract(a, b))
        assert _bottom(spec, frames[-1]) == str(abs(a - b)), (a, b)
        if a < b:
            assert f"= −{b - a}" in spec["steps"][-1]["say"]


def test_long_multiplication_matches_python():
    rng = random.Random(3)
    cases = [(234, 56), (1234, 23), (47, 6), (6, 1234), (99, 99), (100, 10), (999, 999)]
    cases += [(rng.randint(2, 9999), rng.randint(2, 99)) for _ in range(150)]
    for a, b in cases:
        raw = trace_columns.long_multiply(a, b)
        if raw is None:
            continue
        spec, frames = _checked(raw)
        assert _bottom(spec, frames[-1]) == str(a * b), (a, b)


def test_binary_addition_matches_python():
    rng = random.Random(4)
    for _ in range(100):
        a, b = rng.randint(0, 255), rng.randint(0, 255)
        spec, frames = _checked(trace_columns.column_add(a, b, base=2))
        assert _bottom(spec, frames[-1]) == bin(a + b)[2:], (a, b)


@pytest.mark.parametrize("topic,name,answer", [
    ("345 + 278", "column_addition", "623"),
    ("add 4785 and 2367", "column_addition", "7152"),
    ("what is 999 + 1?", "column_addition", "1000"),
    ("5003 - 1786", "column_subtraction", "3217"),
    ("subtract 278 from 345", "column_subtraction", "67"),
    ("1000 − 1", "column_subtraction", "999"),
    ("234 x 56", "long_multiplication", "13104"),
    ("multiply 1234 by 23", "long_multiplication", "28382"),
    ("add 1011 and 110 in binary", "binary_addition", "10001"),
    ("binary addition", "binary_addition", "10001"),
])
def test_topics(topic, name, answer):
    raw = trace_library.match(topic)
    assert raw["name"] == name
    spec, frames = _checked(raw)
    assert _bottom(spec, frames[-1]) == answer


@pytest.mark.parametrize("topic", [
    "class 9-10 physics motion", "chapter 10-12 biology", "pages 10-20 summary", "2x3 matrix",
    "1/2 + 1/3", "2.5 + 1.3", "7 x 8", "a + 5", "convert 13 to binary",
])
def test_not_a_column_sum(topic):
    raw = trace_library.match(topic)
    assert raw is None or raw["name"] not in ("column_addition", "column_subtraction", "long_multiplication")
