"""Recursion call trees computed by code (backend/trace_recursion).

Every run is replayed: calls must appear in the order a computer makes them,
the call stack must hold exactly the calls still waiting, every value that
rises up an edge must be what that call returns, and the answer must be right.
"""

import math
import re

import pytest

from backend import live_trace, trace_library, trace_recursion as rec


def _played(raw: dict) -> tuple[dict, list[dict]]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not [p for p in problems if "too thin" not in p], problems
    assert spec["cols"] <= 16 and spec["rows"] <= 10
    assert all(len(s["say"]) <= 118 and "…" not in s["say"] for s in spec["steps"])
    return spec, live_trace.replay(spec)


def _fib(n):
    return n if n < 2 else _fib(n - 1) + _fib(n - 2)


def _digits(n):
    return sum(int(d) for d in str(n))


@pytest.mark.parametrize("raw,answer", [
    *[(rec.factorial(n), math.factorial(n)) for n in range(1, 8)],
    *[(rec.fibonacci(n), _fib(n)) for n in range(2, 6)],
    *[(rec.power(x, n), x ** n) for x, n in [(2, 5), (3, 4), (5, 2), (10, 3)]],
    *[(rec.sum_of_digits(n), _digits(n)) for n in (472, 90817, 10, 555555)],
    *[(rec.gcd(a, b), math.gcd(a, b)) for a, b in [(48, 18), (18, 48), (17, 5), (100, 75), (1071, 462)]],
])
def test_the_answer_is_right(raw, answer):
    spec, frames = _played(raw)
    assert frames[-1]["items"]["ans"]["text"] == f"= {answer}"
    assert f"= {answer}." in spec["steps"][-1]["say"]


def test_calls_appear_in_execution_order_and_the_stack_holds_the_waiting_calls():
    spec, frames = _played(rec.fibonacci(4))
    labels = {it["id"]: it["text"] for it in spec["items"]}
    kids: dict[str, list[str]] = {}
    for link in spec["links"]:
        kids.setdefault(link["from"], []).append(link["to"])
    order: list[str] = []

    def walk(k: str) -> None:                       # pre-order: the order calls are made
        order.append(k)
        for c in kids.get(k, []):
            walk(c)
    walk("c0")
    shown = [k for n, f in enumerate(frames[1:]) for k in order if f["items"][k]["on"] and not frames[n]["items"][k]["on"]]
    assert shown == order[1:]
    for frame in frames[1:-1]:
        items = frame["items"]
        waiting = {k for k in order if items[k]["on"] and items[k]["mark"] != "done"}
        stacked = {k[1:] for k, v in items.items() if re.fullmatch(r"kc\d+", k) and v["on"]}
        assert stacked == waiting                   # the stack is exactly the calls not yet returned
        assert len({items[f"k{k}"]["at"][1] for k in stacked}) == len(stacked)     # one frame per slot


def test_every_value_that_rises_is_what_that_call_returns():
    spec, frames = _played(rec.fibonacci(5))
    final = frames[-1]["items"]
    labels = {it["id"]: it["text"] for it in spec["items"]}
    for link in spec["links"]:
        child = link["to"]
        n = int(re.search(r"\d+", labels[child]).group())
        assert final[f"v{child}"]["text"] == str(_fib(n))
    assert all(t == "done" for t in frames[-1]["tints"])                    # every edge has returned


def test_fibonacci_points_out_the_repeated_work():
    assert "F(3) ran 2 times and F(2) 3 times" in rec.fibonacci(5)["steps"][-1]["say"]


@pytest.mark.parametrize("topic,name,answer", [
    ("recursive factorial of 5", "recursion_factorial", "= 120"),
    ("fibonacci recursion tree for 4", "recursion_fibonacci", "= 3"),
    ("recursion: 2^5", "recursion_power", "= 32"),
    ("sum of digits of 472 using recursion", "recursion_sum_of_digits", "= 13"),
    ("recursive gcd of 48 and 18", "recursion_gcd", "= 6"),
    ("how recursion uses the stack", "recursion_factorial", "= 24"),
    ("show how a recursive function computes 5!", "recursion_factorial", "= 120"),
    ("show me how the computer works out 2 to the power 4 using recursion", "recursion_power", "= 16"),
])
def test_questions_find_their_call_tree(topic, name, answer):
    raw = trace_library.match(topic)
    assert raw["name"] == name
    assert any(it["id"] == "ans" and it["text"] == answer for it in raw["items"])


@pytest.mark.parametrize("topic", ["tower of hanoi recursion", "recursion vs iteration", "factorial of 5",
                                   "recursive merge sort", "tail recursion"])
def test_other_questions_are_left_alone(topic):
    assert rec.match(topic) is None
