"""Dry runs (backend/live_trace): the checks, the replay and the routing."""

import asyncio
import time

import pytest

from backend import live_glyph, live_trace


@pytest.fixture(autouse=True)
def _no_review(monkeypatch):
    """The review is a second model call; only the test that wants it turns it on.
    So is the choosing call, which has its own tests (test_trace_tools)."""
    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_REVIEW", False)
    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_TOOLS", False)


def _run(**over) -> dict:
    raw = {
        "name": "Bubble Pass",
        "subject": "bubble sort",
        "caption": "One bubble pass on 5, 2, 8",
        "items": [
            {"id": "a", "text": 5, "at": [2, 1], "kind": "cell"},
            {"id": "b", "text": "2", "at": [3, 1]},
            {"id": "c", "text": "8", "at": [4, 1], "kind": "cell"},
            {"id": "j", "text": "j", "at": [2, 2], "kind": "pointer"},
        ],
        "links": [],
        "steps": [
            {"say": "Compare 5 and 2.", "mark": {"a": "compare", "b": "compare"}},
            {"say": "5 > 2, so they swap.", "move": {"a": [3, 1], "b": [2, 1]}, "mark": {"a": "plain", "b": "plain"}},
            {"say": "Compare 5 and 8.", "move": {"j": [3, 2]}, "mark": {"a": "compare", "c": "compare"}},
            {"say": "5 < 8: no swap. 8 is final.", "mark": {"a": "plain", "c": "done"}},
            {"say": "Second pass: compare 2 and 5.", "move": {"j": [2, 2]}, "mark": {"a": "compare", "b": "compare"}},
            {"say": "2 < 5: no swap. Sorted: 2, 5, 8.", "mark": {"a": "done", "b": "done"}},
        ],
    }
    raw.update(over)
    return raw


def test_a_clean_run_is_kept_and_moved_to_the_corner():
    spec, problems = live_trace.check_trace_spec(_run())
    assert problems == []
    assert spec["_rank"] == 2.0
    assert spec["kind"] == "trace" and spec["name"] == "live_bubble_pass"
    assert (spec["cols"], spec["rows"]) == (3, 2)
    assert spec["items"][0] == {"id": "a", "text": "5", "at": [0.0, 0.0], "kind": "cell"}
    assert spec["steps"][1]["move"] == {"a": [1.0, 0.0], "b": [0.0, 0.0]}


def test_replay_follows_every_step():
    spec, _ = live_trace.check_trace_spec(_run())
    frames = live_trace.replay(spec)
    assert len(frames) == 7
    assert frames[2]["items"]["a"]["at"] == [1.0, 0.0]
    assert frames[4]["items"]["c"]["mark"] == "done"
    text = live_trace.as_text(spec)
    assert 'STEP 2: "5 > 2, so they swap."' in text
    assert "[2]@0  [5]@1  [8]@2" in text


def test_two_boxes_in_one_slot_are_reported_and_rank_lower():
    raw = _run()
    raw["steps"][1]["move"] = {"a": [3, 1]}       # b never leaves
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec["_rank"] == 1.5
    assert any("on top of each other" in p for p in problems)


def test_a_note_lying_on_a_box_is_reported():
    raw = _run()
    raw["items"].append({"id": "t", "text": "bubble sort pass", "at": [3, 1], "kind": "note"})
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec["_rank"] < 2
    assert any("'t'" in p for p in problems)


def test_unknown_items_are_dropped_and_named():
    raw = _run()
    raw["steps"][0]["mark"]["zz"] = "compare"
    spec, problems = live_trace.check_trace_spec(raw)
    assert "zz" not in spec["steps"][0]["mark"]
    assert any("zz" in p for p in problems)


def test_a_pointer_that_never_moves_is_removed():
    raw = _run()
    raw["items"].append({"id": "top", "text": "top", "at": [4, 2], "kind": "pointer"})
    spec, _ = live_trace.check_trace_spec(raw)
    assert [it["id"] for it in spec["items"]] == ["a", "b", "c", "j"]


def test_a_run_that_changes_nothing_is_rejected():
    spec, problems = live_trace.check_trace_spec(_run(steps=[{"say": "Look."}, {"say": "Done."}]))
    assert spec is None
    assert any("not a dry run" in p for p in problems)


def test_a_thin_run_is_usable_but_asks_for_more():
    raw = _run()
    raw["steps"] = raw["steps"][:4]
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None and spec["_rank"] == 1.5
    assert any("too thin" in p for p in problems)


def test_edges_can_change_colour_step_by_step():
    raw = _run()
    raw["links"] = [{"from": "a", "to": "b"}]
    raw["steps"][0]["tint"] = [["b", "a", "compare"], ["a", "c", "done"], ["a", "b", "purple"]]
    raw["steps"][1]["tint"] = [["a", "b", "done"]]
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec["steps"][0]["tint"] == [["b", "a", "compare"]]     # no such edge a-c; no such mark
    frames = live_trace.replay(spec)
    assert [f["tints"][0] for f in frames[:3]] == ["plain", "compare", "done"]
    assert "a-b*done" in live_trace.as_text(spec)


def test_rubbish_is_rejected_not_raised():
    for raw in (None, [], {}, {"items": "x"}, {"items": [{"id": "a"}], "steps": []}):
        spec, problems = live_trace.check_trace_spec(raw)
        assert spec is None and problems


@pytest.mark.parametrize("topic,expected", [
    ("merge sort explanation", True),
    ("binary search", True),
    ("solve 2x + 3 = 11", True),
    ("stack push and pop", True),
    ("natural selection", False),
    ("loop of Henle", False),
    ("how the heart pumps blood", False),
    ("female reproductive system", False),
])
def test_routing_by_wording(topic, expected):
    assert live_trace.wants_trace(topic) is expected


def test_draw_live_dry_runs_a_procedure(monkeypatch):
    prompts = []

    async def fake_ask(prompt, deadline):
        prompts.append(prompt)
        return _run()

    monkeypatch.setattr(live_glyph, "_ask", fake_ask)
    spec = asyncio.run(live_glyph.draw_live(None, "radix sort", [], deadline=time.monotonic() + 30))
    assert spec["kind"] == "trace"
    assert len(prompts) == 1 and "DRY-RUN" in prompts[0]
    block = live_glyph._auto_block(spec)
    assert block["glyph_spec"]["kind"] == "trace"
    assert block["labels"] == [] and block["caption"] == "One bubble pass on 5, 2, 8"
    assert not any(k.startswith("_") for k in block["glyph_spec"])


def test_the_figure_prompt_can_hand_a_topic_to_the_dry_run(monkeypatch):
    prompts = []

    async def fake_ask(prompt, deadline):
        prompts.append(prompt)
        return {"switch": "trace"} if len(prompts) == 1 else _run()

    monkeypatch.setattr(live_glyph, "_ask", fake_ask)
    spec = asyncio.run(live_glyph.draw_live(None, "how a deck of cards is put in order", [],
                                            deadline=time.monotonic() + 30))
    assert spec["kind"] == "trace"
    assert len(prompts) == 2 and "DRY-RUN" in prompts[1] and "DRY-RUN" not in prompts[0]


def test_a_reviewed_run_takes_the_correction(monkeypatch):
    fixed = _run(caption="Corrected pass")
    fixed["plan"] = {"faults": ["step 2 said the wrong thing"]}
    fixed["steps"][1]["say"] = "5 is bigger than 2, so they trade places."
    answers = [_run(), fixed, {"ok": True}]

    async def fake_ask(prompt, deadline):
        return answers.pop(0)

    monkeypatch.setattr(live_glyph, "_ask", fake_ask)
    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_REVIEW", True)
    spec = asyncio.run(live_glyph.draw_live(None, "radix sort", [], deadline=time.monotonic() + 120))
    assert spec["steps"][1]["say"] == "5 is bigger than 2, so they trade places."
    assert answers == []


# ── What the checker tidies for the model ─────────────────────────────────

def _spread_run() -> dict:
    """A correct run laid out the way a model does it: rows and columns skipped."""
    items = [{"id": "a", "text": "5", "at": [0, 0], "kind": "cell"}, {"id": "b", "text": "2", "at": [1, 0], "kind": "cell"},
             {"id": "t", "text": "Result", "at": [0, 4], "kind": "note"},
             {"id": "r", "text": "7", "at": [9, 4], "kind": "cell", "hidden": True}]
    steps = [{"say": "Look at 5.", "mark": {"a": "compare"}}, {"say": "5 is kept.", "mark": {"a": "done"}},
             {"say": "Look at 2.", "mark": {"b": "compare"}}, {"say": "Look at 5 again.", "mark": {"a": "compare"}},
             {"say": "Reset.", "mark": {"a": "plain", "b": "plain"}},
             {"say": "5 + 2 = 7.", "show": ["r"], "mark": {"r": "done"}}]
    return {"name": "spread", "items": items, "links": [], "steps": steps}


def test_unused_rows_and_columns_are_closed_up():
    spec, _ = live_trace.check_trace_spec(_spread_run())
    at = {it["id"]: it["at"] for it in spec["items"]}
    assert at["t"] == [0.0, 1.0]            # rows 1-3 were never used
    assert at["r"] == [3.0, 1.0]            # eight empty columns shrink to one
    assert (spec["cols"], spec["rows"]) == (4, 2)


def test_a_trusted_run_keeps_its_own_layout():
    raw = {**_spread_run(), "trusted": True}
    spec, _ = live_trace.check_trace_spec(raw)
    assert {it["id"]: it["at"] for it in spec["items"]}["r"] == [9.0, 4.0]


def test_resetting_a_glance_does_not_unfinish_a_box():
    spec, _ = live_trace.check_trace_spec(_spread_run())
    final = live_trace.replay(spec)[-1]["items"]
    assert final["a"]["mark"] == "done"     # was done, glanced at, "reset to plain"
    assert final["b"]["mark"] == "plain"    # was never done


@pytest.mark.parametrize("typed,written", [
    ("48 = 2 x 18 + 12", "48 = 2 × 18 + 12"), ("x^2 - 5x + 6", "x² - 5x + 6"), ("p*q = 6", "p×q = 6"),
    ("a <= b", "a ≤ b"), ("0x1F", "0x1F"), ("A -> B", "A → B"), ("H2O", "H2O"),
])
def test_typed_symbols_are_written_as_on_a_board(typed, written):
    assert live_trace._typeset(typed) == written


def test_chemical_formulas_get_subscripts_only_in_a_chemistry_run():
    raw = {"name": "balance", "caption": "Balancing H2 + O2 -> H2O",
           "items": [{"id": "a", "text": "H2", "at": [0, 0]}, {"id": "b", "text": "H2O", "at": [2, 0]}], "links": [],
           "steps": [{"say": "Put a 2 in front of H2O.", "set": {"b": "2H2O"}, "mark": {"b": "done"}}]}
    spec, _ = live_trace.check_trace_spec(raw)
    assert spec["caption"] == "Balancing H₂ + O₂ → H₂O"
    assert [it["text"] for it in spec["items"]] == ["H₂", "H₂O"]
    assert spec["steps"][0]["set"] == {"b": "2H₂O"} and spec["steps"][0]["say"] == "Put a 2 in front of H₂O."
