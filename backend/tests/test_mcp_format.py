"""Text and payload contracts for computed board traces."""

from __future__ import annotations

import json
from copy import deepcopy

import pytest

from backend import trace_tools
from backend.mcp_format import MAX_STEPS, dry_run_payload, render_dry_run, step_lines


def test_bubble_sort_exact_text():
    trace = trace_tools.call("sort", {"algorithm": "bubble", "values": [5, 2, 9]})
    expected = (
        "Bubble sort on 5, 2, 9\n"
        "Computed step by step by Sir Jee (tool: sort). These steps are exact: "
        "explain them, do not recompute them.\n"
        "\n"
        "1. Pass 1: compare 5 and 2.\n"
        "2. 5 > 2, so they swap.\n"
        "3. Pass 1: compare 5 and 9. In order, no swap.\n"
        "4. Pass 1 done: 9 has bubbled to its final place.\n"
        "5. Pass 2: compare 2 and 5. In order, no swap.\n"
        "6. No swaps in pass 2: the list is sorted: 2, 5, 9."
    )
    assert render_dry_run(trace, "sort") == expected


@pytest.mark.parametrize("tool", trace_tools.TOOLS, ids=lambda tool: tool.name)
def test_every_tool_example_keeps_says_and_includes_board_only_on_request(tool):
    trace = trace_tools.call(tool.name, tool.example[1])
    says = [step["say"] for step in trace["steps"]]
    text = render_dry_run(trace, tool.name)
    assert text.splitlines()[0] == trace["caption"]
    position = 0
    for say in says:
        position = text.index(say, position) + len(say)
    for board_text in ('"move"', '"at"', '"items"', '"links"'):
        assert board_text not in text

    payload = dry_run_payload(trace, tool.name)
    assert payload["tool"] == tool.name
    assert payload["caption"] == trace["caption"]
    assert payload["steps"] == says
    assert payload["last_step"] == says[-1]
    assert payload["note"] == text.splitlines()[1]
    assert set(payload) == {"tool", "caption", "note", "steps", "last_step"}
    json.dumps(payload, ensure_ascii=False)
    with_board = dry_run_payload(trace, tool.name, include_board=True)
    assert with_board["board"] is trace
    assert "trace" not in with_board
    assert json.loads(json.dumps(with_board))["board"] == json.loads(json.dumps(trace))
    assert {key: value for key, value in with_board.items() if key != "board"} == payload


def test_default_payloads_are_at_most_a_quarter_of_payloads_with_boards():
    small_size = board_size = 0
    for tool in trace_tools.TOOLS:
        trace = trace_tools.call(tool.name, tool.example[1])
        small_size += len(json.dumps(dry_run_payload(trace, tool.name)))
        board_size += len(json.dumps(dry_run_payload(trace, tool.name, include_board=True)))
    assert small_size <= 0.25 * board_size


def test_truncation_keeps_last_step_and_full_payload():
    trace = {"steps": [{"say": f"step {i}"} for i in range(1, 201)]}
    lines = render_dry_run(trace).splitlines()[3:]
    assert lines == [f"{i}. step {i}" for i in range(1, MAX_STEPS)] + [
        "... 120 more steps ...",
        "200. step 200",
    ]
    assert sum(line[0].isdigit() for line in lines) == MAX_STEPS
    payload = dry_run_payload(trace, "synthetic")
    assert payload["steps"] == [f"step {i}" for i in range(1, 201)]
    assert payload["last_step"] == "step 200"


@pytest.mark.parametrize("count", [MAX_STEPS - 1, MAX_STEPS, MAX_STEPS + 1])
def test_truncation_boundary(count):
    trace = {"steps": [{"say": f"step {i}"} for i in range(1, count + 1)]}
    lines = render_dry_run(trace).splitlines()[3:]
    if count <= MAX_STEPS:
        assert lines == [f"{i}. step {i}" for i in range(1, count + 1)]
    else:
        assert lines == [f"{i}. step {i}" for i in range(1, MAX_STEPS)] + [
            "... 1 more steps ...",
            f"{count}. step {count}",
        ]


@pytest.mark.parametrize(
    "trace,expected_steps",
    [
        (None, []),
        ({}, []),
        ({"steps": "x"}, []),
        ({"steps": [1, None, {"say": ""}, {"say": "  a \n b  "}]}, ["a b"]),
        ([], []),
        ("trace", []),
        ({"steps": None}, []),
        ({"steps": ({"say": "ignored"},)}, []),
        ({"steps": [{}, {"say": None}, {"say": 3}, {"say": " \t\n"}]}, []),
    ],
)
def test_odd_input_is_empty_or_normalized(trace, expected_steps):
    assert step_lines(trace) == expected_steps
    body = "1. a b" if expected_steps else "(no steps)"
    assert render_dry_run(trace) == (
        "Dry run\n"
        "Computed step by step by Sir Jee. These steps are exact: "
        "explain them, do not recompute them.\n\n" + body
    )
    assert dry_run_payload(trace, "test") == {
        "tool": "test",
        "caption": "Dry run",
        "note": "Computed step by step by Sir Jee (tool: test). These steps are exact: "
                "explain them, do not recompute them.",
        "steps": expected_steps,
        "last_step": expected_steps[-1] if expected_steps else None,
    }


@pytest.mark.parametrize(
    "caption,expected",
    [(None, "Dry run"), ("", "Dry run"), (" \n\t", "Dry run"),
     (42, "Dry run"), ("  A\n caption\t here  ", "A caption here")],
)
def test_caption_normalization_matches_payload(caption, expected):
    trace = {"caption": caption}
    assert render_dry_run(trace).splitlines()[0] == expected
    assert dry_run_payload(trace, "test")["caption"] == expected


def test_empty_tool_is_given():
    assert render_dry_run({}, "").splitlines()[1] == (
        "Computed step by step by Sir Jee (tool: ). These steps are exact: "
        "explain them, do not recompute them."
    )


def test_formatting_does_not_mutate_trace():
    trace = trace_tools.call("sort", {"algorithm": "bubble", "values": [5, 2, 9]})
    trace["caption"] = "  Bubble\n sort  "
    trace["steps"][0]["say"] = "  Compare\n neighbours.  "
    before = deepcopy(trace)
    step_lines(trace)
    render_dry_run(trace, "sort")
    payload = dry_run_payload(trace, "sort", include_board=True)
    assert trace == before
    assert payload["board"] is trace


def test_unicode_round_trips_intact():
    say = "H₂O → ∞ × ÷ −"
    trace = {"caption": "  H₂O\n → ∞  ", "steps": [{"say": say}]}
    assert step_lines(trace) == [say]
    text = render_dry_run(trace)
    assert text.splitlines()[0] == "H₂O → ∞"
    assert text.splitlines()[-1] == f"1. {say}"
    assert not text.endswith("\n")
    assert all(line == line.rstrip() for line in text.splitlines())
    payload = dry_run_payload(trace, "unicode")
    encoded = json.dumps(payload, ensure_ascii=False)
    assert say in encoded
    assert json.loads(encoded)["steps"] == [say]
