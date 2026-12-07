"""Dry runs computed by code (backend/trace_library, backend/trace_equation).

These are trusted without a model's review, so the tests replay every run and
check the thing a learner would: the final board is the right answer, and no
two boxes ever share a slot on the way there.
"""

import asyncio
import random
import time
from fractions import Fraction

import pytest

from backend import live_glyph, live_trace, trace_library
from backend.trace_equation import linear_equation

SORTS = [trace_library.merge_sort, trace_library.bubble_sort, trace_library.selection_sort,
         trace_library.insertion_sort, trace_library.quick_sort]


def _checked(raw: dict) -> tuple[dict, list[dict]]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not any("on top of each other" in p or "do not exist" in p for p in problems), problems
    return spec, live_trace.replay(spec)


def _row(frame: dict, row: float = 0.0) -> list[str]:
    """Texts of the visible boxes on one row, left to right."""
    cells = [(v["at"][0], v["text"]) for v in frame["items"].values() if v["on"] and v["at"][1] == row
             and v["text"].lstrip("-").isdigit()]
    return [text for _, text in sorted(cells)]


@pytest.mark.parametrize("sort", SORTS, ids=lambda f: f.__name__)
def test_every_sort_ends_sorted_on_many_inputs(sort):
    rng = random.Random(7)
    inputs = [[38, 27, 43, 3, 9], [1, 2, 3, 4], [4, 3, 2, 1], [5, 5, 2, 5], [9, 1, 8]]
    inputs += [[rng.randint(1, 99) for _ in range(rng.randint(3, 6))] for _ in range(40)]
    for values in inputs:
        spec, frames = _checked(sort(list(values)))
        assert _row(frames[0]) == [str(v) for v in values]
        assert _row(frames[-1]) == [str(v) for v in sorted(values)], (sort.__name__, values)
        boxes = [v for v in frames[-1]["items"].values() if v["text"].lstrip("-").isdigit()]
        assert all(v["mark"] == "done" for v in boxes), (sort.__name__, values)
        assert len(spec["steps"]) <= 40


def test_merge_sort_really_splits_then_merges():
    spec, frames = _checked(trace_library.merge_sort([38, 27, 43, 3, 9]))
    says = [s["say"] for s in spec["steps"]]
    assert says[0].startswith("Split [38, 27, 43, 3, 9] into [38, 27, 43] and [3, 9]")
    assert any(s.startswith("Merge: compare the fronts") for s in says)
    # After the first split the halves sit one row down with a gap between them.
    first = frames[1]["items"]
    assert {v["at"][1] for v in first.values()} == {1.0}
    assert first["v3"]["at"][0] - first["v2"]["at"][0] == 2


def test_binary_search_finds_the_target_and_takes_real_probes():
    raw = trace_library.match("binary search for 23 in a sorted array")
    spec, frames = _checked(raw)
    assert sum("mid =" in s["say"] for s in spec["steps"]) >= 3
    found = [v for v in frames[-1]["items"].values() if v["mark"] == "done"]
    assert [v["text"] for v in found] == ["23"]


def test_binary_search_reports_a_missing_value():
    spec, _ = _checked(trace_library.binary_search([3, 9, 14, 23, 31], 10))
    assert "not in the list" in spec["steps"][-1]["say"]


def test_searches_use_the_numbers_in_the_question():
    spec, frames = _checked(trace_library.match("linear search for 7 in 4, 9, 7, 1"))
    assert _row(frames[0]) == ["4", "9", "7", "1"]
    assert "found at index 2" in spec["steps"][-1]["say"]


def test_stack_and_queue_leave_the_right_values():
    spec, frames = _checked(trace_library.stack([5, 8, 3, 7]))
    assert sorted(v["text"] for v in frames[-1]["items"].values() if v["mark"] == "done") == ["5"]
    spec, frames = _checked(trace_library.queue([4, 9, 2, 6]))
    assert sorted(v["text"] for v in frames[-1]["items"].values() if v["mark"] == "done") == ["2", "6"]


@pytest.mark.parametrize("text,answer", [
    ("solve 2x + 3 = 11 step by step", Fraction(4)),
    ("solve 5x - 7 = 2x + 8", Fraction(5)),
    ("3 - 4y = 15", Fraction(-3)),
    ("2x = 7", Fraction(7, 2)),
    ("11 = 2x + 3", Fraction(4)),
    ("x + 5 = 5", Fraction(0)),
    ("4a + 6 = a - 9", Fraction(-5)),
    ("-x + 2 = 10", Fraction(-8)),
])
def test_linear_equations_are_solved_exactly(text, answer):
    spec, frames = _checked(linear_equation(text))
    shown = str(answer.numerator) if answer.denominator == 1 else f"{answer.numerator}/{answer.denominator}"
    shown = shown.replace("-", "−")
    final = [v["text"] for v in frames[-1]["items"].values() if v["on"] and v["mark"] == "done"]
    assert shown in final, (text, final)
    assert any(t.startswith("Check:") for t in final)


def test_every_line_of_working_is_a_true_equation():
    """Each written line must hold for the answer, not only the last one."""
    spec, frames = _checked(linear_equation("5x - 7 = 2x + 8"))
    x = Fraction(5)

    def value(texts: list[str]) -> Fraction:
        total, divide = Fraction(0), None
        for t in texts:
            t = t.replace("−", "-").replace(" ", "")
            if t.startswith("÷"):
                divide = Fraction(t[1:].strip("()"))
                continue
            sign = -1 if t.startswith("-") else 1
            body = t.lstrip("+-")
            total += sign * (Fraction(body[:-1] or 1) * x if body.endswith("x") else Fraction(body))
        return total / divide if divide else total

    final = frames[-1]["items"]
    rows = sorted({v["at"][1] for v in final.values()})
    kinds = {it["id"]: it["kind"] for it in spec["items"]}
    for row in rows[:-1]:                       # the last row is the check note
        line = sorted((v["at"][0], k) for k, v in final.items() if v["at"][1] == row)
        split = next(i for i, (_, k) in enumerate(line) if kinds[k] == "note")
        left = [final[k]["text"] for _, k in line[:split]]
        right = [final[k]["text"] for _, k in line[split + 1:]]
        assert value(left) == value(right), (row, left, right)


@pytest.mark.parametrize("text", [
    "x = 5", "x + y = 3", "x^2 = 9", "2x + 3", "what is photosynthesis", "x/2 = 4",
    # A linear-looking fragment of something else must never be solved on its own.
    "solve x^2 - 5x + 6 = 0", "solve x² - 5x + 6 = 0", "x/2 + 3 = x", "2.5x + 1 = 6", "2x + 3 = 11/2",
    "3(x+2) = x", "2x+3=11 and x-1=3",
])
def test_what_is_not_a_linear_equation_is_left_alone(text):
    assert linear_equation(text) is None


@pytest.mark.parametrize("topic", ["tower of hanoi recursion", "AVL tree rotation",
                                   "difference between stack and queue", "natural selection", "the heart"])
def test_topics_outside_the_library_go_to_the_model(topic):
    assert trace_library.match(topic) is None


def test_binary_search_tree_is_not_binary_search():
    # Its own run (backend/trace_graphs), not the array search.
    assert trace_library.match("binary search tree insertion")["name"] == "bst_insert"


def test_a_library_topic_costs_no_model_call(monkeypatch):
    async def never(prompt, deadline):
        raise AssertionError("the model was asked")

    monkeypatch.setattr(live_glyph, "_ask", never)
    for topic in ("merge sort explanation", "solve 2x + 3 = 11 step by step", "x + 5 = 5"):
        spec = asyncio.run(live_glyph.draw_live(None, topic, [], deadline=time.monotonic() + 30))
        assert spec["kind"] == "trace" and spec["_rank"] == 2.0
