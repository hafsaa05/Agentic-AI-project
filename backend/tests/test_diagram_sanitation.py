"""Regression tests for the diagram defects seen on a real ECL lesson.

Every case here was reproduced against the parser before it was fixed: a bezier
that escaped its box and scribbled over the board, a centered label whose half
width hung outside, markdown drawn literally, two labels stamped on the same
spot, and a gutter label cut mid-token to "Expected Credit Loss (".

Also covers the seven typed kinds added so the model never has to hand-place a
primitive for content that has a shape.
"""

import pytest

from backend.models.lesson import (
    DiagramBlock,
    TextBlock,
    _est_text_width,
    _path_bbox,
    _strip_markdown,
    _word_truncate,
    parse_block,
)


def _figure(items, **overrides):
    raw = {
        "block": "diagram", "kind": "figure", "placement": "full",
        "width": 300, "height": 200, "items": items,
    }
    raw.update(overrides)
    return raw


def _items(block):
    assert isinstance(block, DiagramBlock)
    return block.items


# ── Path containment (the stray scribble) ─────────────────────────────


@pytest.mark.parametrize("d", [
    "M200 -80 C 900 -300 1400 900 250 40",  # absolute, wildly outside
    "m20 20 c 40 -10 80 10 900 0",          # relative, escapes to the right
    "M10 10 V -400",                        # vertical escape
    "M10 10 H 800",                         # horizontal escape
    "not a path at all",                    # unparseable
    "M10",                                  # truncated command
])
def test_paths_that_escape_their_box_are_dropped(d):
    block = parse_block(_figure([{"type": "path", "d": d, "stroke": "ink"}]))
    # Nothing drawable is left, so the whole diagram degrades rather than
    # putting a scribble on the board.
    assert block is None or not [i for i in _items(block) if i["type"] == "path"]


@pytest.mark.parametrize("d", [
    "M10 10 C 60 20 100 40 140 60",
    "m10 10 c 20 10 40 20 60 30",
    "M20 20 H 120 V 120 Z",
    "M10 10 A 20 20 0 0 1 60 60",
])
def test_paths_inside_their_box_are_kept(d):
    block = parse_block(_figure([{"type": "path", "d": d, "stroke": "ink"}]))
    assert [i for i in _items(block) if i["type"] == "path"]


def test_path_bbox_follows_the_cursor_through_relative_commands():
    assert _path_bbox("M10 10 l 90 0") == (10.0, 10.0, 100.0, 10.0)
    # Control points count toward the box, not just the endpoints.
    assert _path_bbox("M0 100 C0 -50 200 -50 200 100")[1] == -50.0


# ── Centered text hanging outside the box ─────────────────────────────


def test_centered_text_is_inset_by_its_half_width():
    block = parse_block(_figure([
        {"type": "text", "x": 0, "y": 100, "content": "A fairly long centered label", "fontSize": 12},
    ]))
    item = _items(block)[0]
    half = _est_text_width(item["content"], item["fontSize"]) / 2
    assert item["x"] >= half - 0.01
    assert item["x"] <= 300 - half + 0.01


def test_text_too_wide_for_the_box_shrinks_then_truncates():
    block = parse_block(_figure([
        {"type": "text", "x": 150, "y": 100, "content": "x" * 200, "fontSize": 24},
    ], width=200))
    item = _items(block)[0]
    assert item["fontSize"] >= 11.0
    assert _est_text_width(item["content"], item["fontSize"]) <= 200


# ── Text spilling out of the rect it labels ───────────────────────────


def test_text_is_fitted_to_the_rect_it_sits_in():
    block = parse_block(_figure([
        {"type": "rect", "x": 60, "y": 40, "w": 120, "h": 50, "stroke": "process"},
        {"type": "text", "x": 120, "y": 68, "content": "Loss recognized ONLY when incurred", "fontSize": 14},
    ]))
    text = [i for i in _items(block) if i["type"] == "text"][0]
    assert _est_text_width(text["content"], text["fontSize"]) <= 120 - 12 + 0.01


def test_text_outside_every_rect_is_left_alone():
    block = parse_block(_figure([
        {"type": "rect", "x": 10, "y": 10, "w": 60, "h": 30, "stroke": "ink"},
        {"type": "text", "x": 150, "y": 150, "content": "Caption below", "fontSize": 14},
    ]))
    text = [i for i in _items(block) if i["type"] == "text"][0]
    assert text["content"] == "Caption below"
    assert text["fontSize"] == 14.0


# ── Markdown drawn literally ──────────────────────────────────────────


@pytest.mark.parametrize("raw,expected", [
    ("Loss on *expected* defaults", "Loss on expected defaults"),
    ("**Bold** and _italic_", "Bold and italic"),
    ("`code` span", "code span"),
    ("- leading bullet", "leading bullet"),
    ("## heading marker", "heading marker"),
    ("~~struck~~ through", "struck through"),
    ("*unpaired emphasis", "unpaired emphasis"),
    # A standalone operator is arithmetic, not markdown — it must survive.
    ("2 * 3 = 6", "2 * 3 = 6"),
    ("F = m * a", "F = m * a"),
    ("x_1 + x_2", "x1 + x2"),
])
def test_markdown_is_stripped(raw, expected):
    assert _strip_markdown(raw) == expected


def test_markdown_stripped_from_diagram_text_items():
    block = parse_block(_figure([
        {"type": "text", "x": 150, "y": 100, "content": "based on *expected* defaults", "fontSize": 12},
    ]))
    assert "*" not in _items(block)[0]["content"]


def test_markdown_stripped_from_text_blocks():
    block = parse_block({"block": "para", "text": "Tokens are **not** whole words"})
    assert isinstance(block, TextBlock)
    assert block.text == "Tokens are not whole words"


# ── Truncation on a word boundary ─────────────────────────────────────


def test_labels_truncate_on_a_word_boundary():
    # The exact defect: this used to render as "Expected Credit Loss (".
    assert _word_truncate("Expected Credit Loss (IFRS 9)", 22) == "Expected Credit Loss…"


def test_truncation_keeps_short_text_untouched():
    assert _word_truncate("Short", 22) == "Short"


def test_single_long_token_still_truncates():
    out = _word_truncate("Supercalifragilisticexpialidocious", 12)
    assert out.endswith("…") and len(out) <= 12


def test_figure_labels_use_word_truncation():
    block = parse_block(_figure(
        [{"type": "circle", "cx": 150, "cy": 100, "r": 40, "stroke": "ink"}],
        labels=[{"text": "Expected Credit Loss (IFRS 9)", "x": 150, "y": 100}],
    ))
    assert block.labels[0]["text"] == "Expected Credit Loss…"


# ── Label stacking on the figure path ─────────────────────────────────


def test_figure_labels_are_nudged_apart():
    block = parse_block(_figure([
        {"type": "text", "x": 150, "y": 100, "content": "Label A", "fontSize": 12},
        {"type": "text", "x": 150, "y": 102, "content": "Label B", "fontSize": 12},
    ]))
    ys = [i["y"] for i in _items(block) if i["type"] == "text"]
    assert abs(ys[0] - ys[1]) >= 12


# ── The seven typed kinds ─────────────────────────────────────────────


TYPED_CASES = {
    "stack": ({"kind": "stack", "shape": "pyramid", "layers": [
        {"text": "Self-actualization", "note": "purpose"}, {"text": "Esteem"}, {"text": "Safety"}]},
        lambda b: len(b.layers) == 3 and b.shape == "pyramid"),
    "timeline": ({"kind": "timeline", "events": [
        {"at": "2008", "text": "Crisis"}, {"at": "2018", "text": "IFRS 9"}]},
        lambda b: [e["at"] for e in b.events] == ["2008", "2018"]),
    "tree": ({"kind": "tree", "root": "Vertebrates", "branches": [
        {"text": "Mammals", "children": ["Primates", "Whales"]}, {"text": "Birds"}]},
        lambda b: b.root["text"] == "Vertebrates" and len(b.branches) == 2),
    "matrix": ({"kind": "matrix", "x": "Urgency", "y": "Importance", "quadrants": [
        {"text": "A"}, {"text": "B"}, {"text": "C"}, {"text": "D"}]},
        lambda b: len(b.quadrants) == 4 and b.x == "Urgency"),
    "venn": ({"kind": "venn", "sets": [
        {"text": "Prokaryote", "items": ["No nucleus"]}, {"text": "Eukaryote"}], "overlap": ["DNA"]},
        lambda b: len(b.sets) == 2 and b.overlap == ["DNA"]),
    "bars": ({"kind": "bars", "unit": "%", "bars": [
        {"text": "Nitrogen", "value": 78}, {"text": "Oxygen", "value": 21}]},
        lambda b: [x["value"] for x in b.bars] == [78.0, 21.0] and b.unit == "%"),
    "equation": ({"kind": "equation", "expr": "F = m a", "terms": [
        {"sym": "m", "text": "mass"}, {"sym": "a", "text": "acceleration"}]},
        lambda b: b.expr == "F = m a" and len(b.terms) == 2),
}


@pytest.mark.parametrize("name", sorted(TYPED_CASES))
def test_typed_kinds_normalize(name):
    raw, check = TYPED_CASES[name]
    block = parse_block({"block": "diagram", **raw})
    assert isinstance(block, DiagramBlock), f"{name} failed to parse"
    assert block.kind == name
    assert check(block), f"{name} normalized to an unexpected payload"


def test_equation_drops_a_symbol_missing_from_the_expression():
    block = parse_block({"block": "diagram", "kind": "equation", "expr": "F = m a", "terms": [
        {"sym": "Q", "text": "not in the expression"},
        {"sym": "m", "text": "mass"},
    ]})
    assert [t["sym"] for t in block.terms] == ["m"]


def test_bars_drops_entries_with_no_number():
    block = parse_block({"block": "diagram", "kind": "bars", "bars": [
        {"text": "Nitrogen", "value": 78}, {"text": "Mystery"}, {"text": "Oxygen", "value": 21},
    ]})
    assert [b["text"] for b in block.bars] == ["Nitrogen", "Oxygen"]


def test_matrix_without_four_quadrants_degrades_to_bullets():
    blocks = parse_block({"block": "diagram", "kind": "matrix", "quadrants": [
        {"text": "Only"}, {"text": "Three"}, {"text": "Here"},
    ]})
    # Not a matrix, and no freeform items to fall back on — salvaged as text.
    assert blocks is None or isinstance(blocks, TextBlock)


@pytest.mark.parametrize("alias,expected", [
    ("pyramid", "stack"), ("layers", "stack"), ("history", "timeline"),
    ("taxonomy", "tree"), ("swot", "matrix"), ("quadrant", "matrix"),
    ("bar-chart", "bars"), ("formula", "equation"), ("sets", "venn"),
])
def test_kind_aliases_resolve(alias, expected):
    payloads = {
        "stack": {"layers": [{"text": "A"}, {"text": "B"}]},
        "timeline": {"events": [{"text": "A"}, {"text": "B"}]},
        "tree": {"root": "R", "branches": [{"text": "A"}]},
        "matrix": {"quadrants": [{"text": "A"}, {"text": "B"}, {"text": "C"}, {"text": "D"}]},
        "bars": {"bars": [{"text": "A", "value": 1}, {"text": "B", "value": 2}]},
        "equation": {"expr": "E = m c"},
        "venn": {"sets": [{"text": "A"}, {"text": "B"}]},
    }
    block = parse_block({"block": "diagram", "kind": alias, **payloads[expected]})
    assert isinstance(block, DiagramBlock)
    assert block.kind == expected


@pytest.mark.parametrize("payload,expected", [
    ({"quadrants": [{"text": "A"}, {"text": "B"}, {"text": "C"}, {"text": "D"}]}, "matrix"),
    ({"layers": [{"text": "A"}, {"text": "B"}]}, "stack"),
    ({"events": [{"text": "A"}, {"text": "B"}]}, "timeline"),
    ({"root": "R", "branches": [{"text": "A"}]}, "tree"),
    ({"sets": [{"text": "A"}, {"text": "B"}]}, "venn"),
    ({"bars": [{"text": "A", "value": 1}, {"text": "B", "value": 2}]}, "bars"),
    ({"expr": "E = m c"}, "equation"),
])
def test_kind_is_inferred_when_the_model_forgets_it(payload, expected):
    block = parse_block({"block": "diagram", **payload})
    assert isinstance(block, DiagramBlock)
    assert block.kind == expected


# ── Provider fallback chain ───────────────────────────────────────────
# A model-wide outage must degrade inside Gemini, never escape to the paid
# backstop. Regression: gemini-3.7-flash returning 503 "high demand" surfaced
# to the learner as "Generation failed: HTTP Error 402: Payment Required",
# because only the lesson agent had a downgrade rung — research, the FIRST
# Gemini call, had none.


def _models(runners):
    return [getattr(r.agent.model, "model", r.agent.model) for r in runners]


def test_every_agent_has_a_downgrade_rung():
    import backend.lesson_generator as lg

    for label, runners in (
        ("research", lg._research_runners),
        ("lesson", lg._lesson_runners),
        ("quiz", lg._quiz_runners),
    ):
        models = _models(runners)
        assert len(set(models)) == 2, f"{label} chain has no downgrade model: {models}"
        # Primary first, downgrade after — order is what makes the rung a fallback.
        assert models[0] != models[-1], label


def test_research_chain_is_not_the_odd_one_out():
    import backend.lesson_generator as lg

    assert len(set(_models(lg._research_runners))) == len(set(_models(lg._lesson_runners)))


@pytest.mark.parametrize("message", [
    "503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand.'}}",
    "404 NOT_FOUND. models/gemini-9.9 is not found",
    "The model is overloaded. Please try again later.",
])
def test_model_wide_errors_are_recognized(message):
    from backend.lesson_generator import _is_model_wide_error

    assert _is_model_wide_error(RuntimeError(message))


@pytest.mark.parametrize("message", [
    "429 RESOURCE_EXHAUSTED. Quota exceeded for this key.",
    "401 UNAUTHENTICATED. API key not valid.",
    "Connection reset by peer",
])
def test_key_specific_errors_still_rotate_keys(message):
    from backend.lesson_generator import _is_model_wide_error

    assert not _is_model_wide_error(RuntimeError(message))
