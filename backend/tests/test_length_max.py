"""The `max` length tier.

MAX is not "more detailed" — breadth is identical. What it buys is FIDELITY:
one more diagram per scene, and a prompt that pushes toward drawing the object
rather than describing it. These tests pin the parts that are easy to half-wire,
which is the budget threading: the union was accepted in three separate places
and the budget was a module constant read inside the loop.
"""
import pytest
from pydantic import ValidationError

from backend.models.lesson import SCENE_MAX_DIAGRAMS, SCENE_MAX_DIAGRAMS_FIDELITY
from backend.lesson_generator import LENGTH_INSTRUCTIONS, validate_and_flatten_v2
from backend.models.requests import LessonRequest


def _scene_with_diagrams(n: int) -> dict:
    """One scene carrying n typed diagrams, all of them individually valid."""
    return {
        "title": "Test lesson",
        "scenes": [{
            "scene_title": "Test",
            "steps": [{
                "narration": "Here we go.",
                "blocks": [
                    {"block": "diagram", "kind": "bars", "unit": "%",
                     "bars": [{"text": f"A{i}", "value": 10 + i}, {"text": f"B{i}", "value": 20 + i}]}
                    for i in range(n)
                ],
            }],
        }],
    }


def test_max_is_an_accepted_length():
    assert LessonRequest(topic="Heart", name="A", length="max").length == "max"


def test_an_unknown_length_is_still_rejected():
    with pytest.raises(ValidationError):
        LessonRequest(topic="Heart", name="A", length="enormous")


def test_max_has_its_own_directive_and_does_not_reuse_detailed():
    assert "max" in LENGTH_INSTRUCTIONS
    assert LENGTH_INSTRUCTIONS["max"] != LENGTH_INSTRUCTIONS["detailed"]
    assert "MAX" in LENGTH_INSTRUCTIONS["max"]


def test_the_default_budget_still_caps_diagrams_at_two():
    result = validate_and_flatten_v2(_scene_with_diagrams(4))
    drawn = sum(
        1 for step in result["steps"] for item in step.get("blocks", [])
        if isinstance(item, dict) and item.get("block") == "diagram"
    )
    assert drawn == SCENE_MAX_DIAGRAMS


def test_the_fidelity_budget_lets_a_third_diagram_through():
    result = validate_and_flatten_v2(
        _scene_with_diagrams(4), diagram_budget=SCENE_MAX_DIAGRAMS_FIDELITY,
    )
    drawn = sum(
        1 for step in result["steps"] for item in step.get("blocks", [])
        if isinstance(item, dict) and item.get("block") == "diagram"
    )
    assert drawn == SCENE_MAX_DIAGRAMS_FIDELITY
    assert SCENE_MAX_DIAGRAMS_FIDELITY > SCENE_MAX_DIAGRAMS


def test_the_budget_is_per_scene_not_per_lesson():
    two_scenes = _scene_with_diagrams(3)
    two_scenes["scenes"].append(dict(two_scenes["scenes"][0]))
    result = validate_and_flatten_v2(two_scenes, diagram_budget=2)
    drawn = sum(
        1 for step in result["steps"] for item in step.get("blocks", [])
        if isinstance(item, dict) and item.get("block") == "diagram"
    )
    assert drawn == 4
