"""Unit tests for the v1 geometry sanitizer (backend/lesson_generator.py)."""

from backend.lesson_generator import (
    _SAFE_X0,
    _SAFE_X1,
    _SAFE_Y0,
    _SAFE_Y1,
    _text_bbox,
    sanitize_geometry,
    validate_and_flatten,
)


def _step(draws, scene=0):
    return {"narration": "n", "draws": draws, "scene": scene, "scene_title": "t"}


def test_shapes_clamped_into_safe_area():
    circle = {"type": "circle", "cx": 900, "cy": 10, "r": 30, "fill": "none", "stroke": "#fff"}
    rect = {"type": "rect", "x": 700, "y": 610, "w": 200, "h": 100}
    line = {"type": "line", "x1": -50, "y1": 0, "x2": 900, "y2": 700}
    steps = [_step([circle, rect, line])]

    sanitize_geometry(steps)

    assert _SAFE_X0 + circle["r"] <= circle["cx"] <= _SAFE_X1 - circle["r"]
    assert _SAFE_Y0 + circle["r"] <= circle["cy"] <= _SAFE_Y1 - circle["r"]
    assert rect["x"] >= _SAFE_X0 and rect["x"] + rect["w"] <= _SAFE_X1
    assert rect["y"] >= _SAFE_Y0 and rect["y"] + rect["h"] <= _SAFE_Y1
    for key, lo, hi in (("x1", _SAFE_X0, _SAFE_X1), ("x2", _SAFE_X0, _SAFE_X1),
                        ("y1", _SAFE_Y0, _SAFE_Y1), ("y2", _SAFE_Y0, _SAFE_Y1)):
        assert lo <= line[key] <= hi


def test_over_wide_text_shrinks_to_fit():
    content = "x" * 60
    text = {"type": "text", "x": 390, "y": 300, "content": content, "fontSize": 24}
    steps = [_step([text])]

    sanitize_geometry(steps)

    width = len(content) * text["fontSize"] * 0.45
    assert width <= 600.5
    box = _text_bbox(text)
    assert box[0] >= _SAFE_X0 and box[2] <= _SAFE_X1


def test_fake_bullet_circle_moved_before_text():
    text = {"type": "text", "x": 390, "y": 300, "content": "Hello world tokens", "fontSize": 20}
    bullet = {"type": "circle", "cx": 390, "cy": 295, "r": 12, "fill": "#e8e4d9", "stroke": "#e8e4d9"}
    steps = [_step([text, bullet])]

    sanitize_geometry(steps)

    box = _text_bbox(text)
    assert bullet["cx"] < box[0]  # marker now sits before the line
    assert bullet["r"] == 4.0
    assert abs(bullet["cy"] - (box[1] + box[3]) / 2) < 0.01


def test_diagram_circle_not_treated_as_bullet():
    # Large or unfilled circles are diagram shapes, not fake bullets.
    text = {"type": "text", "x": 390, "y": 300, "content": "Hello world tokens", "fontSize": 20}
    big = {"type": "circle", "cx": 390, "cy": 295, "r": 40, "fill": "#e07050"}
    hollow = {"type": "circle", "cx": 390, "cy": 295, "r": 10, "fill": "none"}
    steps = [_step([text, big, hollow])]

    sanitize_geometry(steps)

    assert big["r"] == 40
    assert hollow["r"] == 10


def test_line_through_text_becomes_underline():
    text = {"type": "text", "x": 390, "y": 300, "content": "Myth: one token = one word", "fontSize": 20}
    strike = {"type": "line", "x1": 300, "y1": 298, "x2": 640, "y2": 298, "stroke": "#e07050"}
    steps = [_step([text, strike])]

    sanitize_geometry(steps)

    box = _text_bbox(text)
    assert strike["y1"] == strike["y2"] == box[3] + 6.0
    assert strike["x1"] == box[0] and strike["x2"] == box[2]


def test_overlapping_texts_pushed_apart():
    a = {"type": "text", "x": 390, "y": 300, "content": "First line of text", "fontSize": 20}
    b = {"type": "text", "x": 390, "y": 302, "content": "Second line of text", "fontSize": 20}
    steps = [_step([a]), _step([b])]

    sanitize_geometry(steps)

    box_a, box_b = _text_bbox(a), _text_bbox(b)
    assert box_b[1] >= box_a[3]  # no vertical overlap left


def test_sanitizer_scoped_per_scene():
    # Same coordinates in different scenes never collide (fresh board per scene).
    a = {"type": "text", "x": 390, "y": 300, "content": "Scene zero text", "fontSize": 20}
    b = {"type": "text", "x": 390, "y": 300, "content": "Scene one text!", "fontSize": 20}
    steps = [_step([a], scene=0), _step([b], scene=1)]

    sanitize_geometry(steps)

    assert a["y"] == b["y"] == 300


def test_validate_and_flatten_marks_v1_and_sanitizes():
    data = {
        "title": "T",
        "scenes": [{
            "scene_title": "S1",
            "steps": [{
                "narration": "hello",
                "draws": [{"type": "circle", "cx": 2000, "cy": 300, "r": 30, "fill": "none"}],
            }],
        }],
    }

    result = validate_and_flatten(data)

    assert result["dsl_version"] == 1
    circle = result["steps"][0]["draws"][0]
    assert circle["cx"] <= _SAFE_X1 - circle["r"]
