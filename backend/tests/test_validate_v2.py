"""Unit tests for the v2 semantic-DSL validator and block parsing."""

import pytest

from backend.lesson_generator import validate_and_flatten_v2, validate_lesson
from backend.models.lesson import (
    SCENE_MAX_TEXT_BLOCKS,
    SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY,
    parse_block,
)


def _v2_lesson(blocks):
    return {
        "title": "Tokens",
        "scenes": [{
            "scene_title": "Basics",
            "steps": [{"narration": "hi", "blocks": blocks}],
        }],
    }


def test_valid_v2_lesson_flattens():
    data = {
        "title": "Tokens",
        "scenes": [
            {"scene_title": "A", "steps": [
                {"narration": "one", "blocks": [{"block": "heading", "text": "What is a Token?"}]},
                {"narration": "two", "blocks": [{"block": "bullet", "text": "Subwords, not words"}]},
            ]},
            {"scene_title": "B", "steps": [
                {"narration": "three", "blocks": [{"block": "para", "text": "Context windows are finite."}]},
            ]},
        ],
    }

    result = validate_and_flatten_v2(data)

    assert result["dsl_version"] == 2
    assert result["scene_count"] == 2
    assert len(result["steps"]) == 3
    assert result["steps"][0]["scene"] == 0 and result["steps"][2]["scene"] == 1
    assert result["steps"][0]["blocks"][0]["block"] == "heading"
    assert result["steps"][0]["draws"] == []


def test_unknown_block_with_text_coerced_to_para():
    result = validate_and_flatten_v2(_v2_lesson([{"block": "note", "text": "hello there"}]))
    block = result["steps"][0]["blocks"][0]
    assert block["block"] == "para"
    assert block["text"] == "hello there"


def test_garbage_blocks_dropped_but_lesson_survives():
    blocks = [
        {"block": "heading", "text": "Real"},
        {"nonsense": True},
        "not even a dict",
        {"block": "bullet", "text": ""},
    ]
    result = validate_and_flatten_v2(_v2_lesson(blocks))
    kinds = [b["block"] for b in result["steps"][0]["blocks"]]
    assert kinds == ["heading"]


def test_scene_text_budget_enforced():
    blocks = [{"block": "para", "text": f"p{i}"} for i in range(SCENE_MAX_TEXT_BLOCKS + 4)]
    result = validate_and_flatten_v2(_v2_lesson(blocks))
    assert len([b for b in result["steps"][0]["blocks"] if b["block"] != "diagram"]) == SCENE_MAX_TEXT_BLOCKS


def test_teach_only_text_budget_is_larger():
    """Teaching-only lessons get the raised per-scene text allowance."""
    blocks = [{"block": "para", "text": f"p{i}"} for i in range(SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY + 4)]
    result = validate_and_flatten_v2(
        _v2_lesson(blocks), text_budget=SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY
    )
    assert SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY > SCENE_MAX_TEXT_BLOCKS
    assert len([b for b in result["steps"][0]["blocks"] if b["block"] != "diagram"]) == SCENE_MAX_TEXT_BLOCKS_TEACH_ONLY


def test_long_text_truncated_and_emphasis_normalized():
    blocks = [{"block": "para", "text": "y" * 400, "emphasis": "sparkle", "indent": 3}]
    result = validate_and_flatten_v2(_v2_lesson(blocks))
    block = result["steps"][0]["blocks"][0]
    assert len(block["text"]) <= 150
    assert block["text"].endswith("…")
    assert block["emphasis"] == "none"
    assert block["indent"] == 1


def test_diagram_items_clamped_into_local_box():
    diagram = {
        "block": "diagram", "placement": "right", "width": 300, "height": 200,
        "items": [
            {"type": "circle", "cx": 900, "cy": -50, "r": 500, "fill": "#fff"},
            {"type": "hologram", "x": 1},
            {"type": "text", "x": 500, "y": 500, "content": "Sun", "fontSize": 99},
        ],
    }
    result = validate_and_flatten_v2(_v2_lesson([diagram]))
    block = result["steps"][0]["blocks"][0]
    items = block["items"]

    assert len(items) == 2  # hologram dropped
    circle = items[0]
    assert circle["r"] <= 100  # min(w, h) / 2
    assert circle["cx"] + circle["r"] <= 300 and circle["cx"] - circle["r"] >= 0
    label = items[1]
    assert label["x"] <= 300 and label["y"] <= 200
    assert label["fontSize"] <= 24


def test_wide_right_diagram_promoted_to_full():
    diagram = {"block": "diagram", "placement": "right", "width": 500, "height": 200,
               "items": [{"type": "line", "x1": 0, "y1": 0, "x2": 100, "y2": 100}]}
    result = validate_and_flatten_v2(_v2_lesson([diagram]))
    assert result["steps"][0]["blocks"][0]["placement"] == "full"


def test_empty_diagram_dropped_and_empty_scene_skipped():
    diagram = {"block": "diagram", "items": [{"type": "wat"}]}
    with pytest.raises(ValueError):
        validate_and_flatten_v2(_v2_lesson([diagram]))  # only scene has no content


def test_flat_steps_root_wrapped_into_scene():
    data = {
        "title": "T",
        "steps": [{"narration": "n", "blocks": [{"block": "para", "text": "hi"}]}],
    }
    result = validate_and_flatten_v2(data)
    assert result["scene_count"] == 1
    assert result["steps"][0]["scene"] == 0


def test_validate_lesson_dispatches_on_shape():
    v1 = {
        "title": "T",
        "scenes": [{"scene_title": "S", "steps": [
            {"narration": "n", "draws": [{"type": "text", "x": 390, "y": 100, "content": "hi"}]},
        ]}],
    }
    v2 = _v2_lesson([{"block": "para", "text": "hi"}])

    assert validate_lesson(v1)["dsl_version"] == 1
    assert validate_lesson(v2)["dsl_version"] == 2


def test_parse_block_diagram_shape_detection():
    block = parse_block({"items": [{"type": "circle", "cx": 10, "cy": 10, "r": 5}], "width": 200, "height": 150})
    assert block is not None and block.block == "diagram"
