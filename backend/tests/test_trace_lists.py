"""Linked list dry runs computed by code (backend/trace_lists).

The board's arrows ARE the list: each run is replayed and the list is read by
following the arrows from head, before and after, the way a learner would.
"""

import random

import pytest

from backend import live_trace, trace_library, trace_lists


def _checked(raw: dict) -> tuple[dict, list[dict]]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not any("on top of each other" in p or "do not exist" in p for p in problems), problems
    assert len(spec["steps"]) <= 40 and spec["cols"] <= live_trace.MAX_COLS
    return spec, live_trace.replay(spec)


def _follow(spec: dict, frame: dict) -> list[int]:
    """The list as the arrows on the board spell it, from head to NULL."""
    nxt = {}
    for link, on in zip(spec["links"], frame["links"]):
        if on:
            assert link["from"] not in nxt, f"{link['from']} has two next arrows"
            nxt[link["from"]] = link["to"]
    out, at = [], nxt.get("head")
    while at and at != "null":
        assert frame["items"][at]["on"], f"arrow to a hidden node {at}"
        out.append(int(frame["items"][at]["text"]))
        at = nxt.get(at)
        assert len(out) <= 10, "the arrows loop"
    return out


def test_insert_in_the_middle_repoints_in_the_safe_order():
    raw = trace_library.match("insert 25 at position 3 in linked list 10 20 30 40")
    spec, frames = _checked(raw)
    assert _follow(spec, frames[0]) == [10, 20, 30, 40]
    assert _follow(spec, frames[-1]) == [10, 20, 25, 30, 40]
    says = [s["say"] for s in spec["steps"]]
    first = next(i for i, s in enumerate(says) if s.startswith("new.next"))
    second = next(i for i, s in enumerate(says) if s.startswith("temp.next = new"))
    assert first < second                    # the other order would lose 30


@pytest.mark.parametrize("topic,before,after", [
    ("insert 5 at the beginning of a linked list 10, 20, 30", [10, 20, 30], [5, 10, 20, 30]),
    ("insert 50 at the end of linked list 10 20 30 40", [10, 20, 30, 40], [10, 20, 30, 40, 50]),
    ("insert 35 after 30 in the linked list 10 20 30 40", [10, 20, 30, 40], [10, 20, 30, 35, 40]),
    ("insert 15 before 20 in linked list 10 20 30", [10, 20, 30], [10, 15, 20, 30]),
    ("insert at index 1 in linked list 7 8 9", [7, 8, 9], [7, 25, 8, 9]),
    ("linked list 10 20 30 40 delete 30", [10, 20, 30, 40], [10, 20, 40]),
    ("delete 10 from linked list 10 20 30", [10, 20, 30], [20, 30]),
    ("delete the last node of linked list 10 20 30 40", [10, 20, 30, 40], [10, 20, 30]),
    ("delete from beginning of linked list", [10, 20, 30, 40], [20, 30, 40]),
    ("delete 35 from linked list 10 20 30 40", [10, 20, 30, 40], [10, 20, 30, 40]),
])
def test_topics_change_the_list_the_learner_wrote(topic, before, after):
    spec, frames = _checked(trace_library.match(topic))
    assert _follow(spec, frames[0]) == before
    assert _follow(spec, frames[-1]) == after


def test_random_operations_match_python_lists():
    rng = random.Random(4)
    for trial in range(200):
        values = [rng.randint(1, 99) for _ in range(rng.randint(2, 6))]
        if trial % 3 == 0:
            value, pos = rng.randint(1, 99), rng.randint(1, len(values) + 1)
            raw, want = trace_lists.insert(values, value, pos), values[:pos - 1] + [value] + values[pos - 1:]
        elif trial % 3 == 1:
            value = rng.choice(values)
            raw, want = trace_lists.delete(values, value=value), list(values)
            want.remove(value)
        else:
            pos = rng.randint(1, len(values))
            raw, want = trace_lists.delete(values, position=pos), values[:pos - 1] + values[pos:]
        spec, frames = _checked(raw)
        assert _follow(spec, frames[-1]) == want, (trial, values)


def test_search_and_traverse():
    spec, frames = _checked(trace_library.match("search 30 in linked list 10 20 30 40"))
    assert frames[-1]["items"]["v2"]["mark"] == "done"
    spec, frames = _checked(trace_library.match("search 99 in linked list 10 20 30 40"))
    assert "99 is not in the list" in spec["steps"][-1]["say"]
    spec, frames = _checked(trace_library.match("traversal of a linked list"))
    assert spec["steps"][-1]["say"].endswith("Printed 10, 20, 30, 40.")


def test_no_arrow_is_declared_both_ways():
    for topic in ("insert 25 at position 3 in linked list 10 20 30 40", "linked list 10 20 30 40 delete 30",
                  "insert 5 at the beginning of a linked list 10, 20, 30"):
        links = trace_library.match(topic)["links"]
        pairs = [frozenset((l["from"], l["to"])) for l in links]
        assert len(pairs) == len(set(pairs))


@pytest.mark.parametrize("topic", [
    "reverse a linked list", "doubly linked list insertion", "circular linked list",
    "implement stack using linked list", "difference between array and linked list",
])
def test_other_list_questions_go_to_the_model(topic):
    assert trace_library.match(topic) is None
