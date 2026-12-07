"""Live figures: a moving glyph drawn for one lesson, during its own request."""

import asyncio
import copy

import pytest

from backend import live_glyph
from backend.lesson_generator import validate_and_flatten_v2
from backend.live_glyph import attach_live_glyphs, check_live_spec

@pytest.fixture(autouse=True)
def _figures_saved_to_tmp(monkeypatch, tmp_path):
    from backend import config
    monkeypatch.setattr(config, "LIVE_FIGURE_DIR", str(tmp_path / "figures"))


@pytest.fixture(autouse=True)
def _small_fixtures_and_no_network(monkeypatch):
    # The fixtures here are deliberately tiny, and the review step talks to
    # Gemini directly: neither belongs in a unit test unless it asks for it.
    # The choosing call (backend/trace_tools) is tested in test_trace_tools.
    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_REVIEW", False)
    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_TOOLS", False)
    monkeypatch.setattr(live_glyph, "_FULL_SHAPES", 0)
    monkeypatch.setattr(live_glyph, "_FULL_ANCHORS", 0)
    monkeypatch.setattr(live_glyph, "_crop_to_content", lambda raw: raw)


GOOD = {
    "name": "Bicycle Pump",
    "width": 300,
    "height": 320,
    "anchors": {"barrel": [150, 200], "handle": [150, 30], "piston": [150, 120], "hose": [230, 290], "ghost": [900, 10]},
    "defaults": ["barrel", "handle", "nonsense"],
    "labels": {"Cylinder": "barrel", "Plunger": "piston", "Nozzle": "hose", "Wheel": "missing_anchor"},
    "shapes": [
        {"op": "rect", "at": [120, 90], "size": [60, 200], "role": "structure", "fill": True},
        {"op": "rect", "at": [124, 110], "size": [52, 18], "role": "process", "fill": True, "part": "Plunger"},
        {"op": "line", "from": [150, 30], "to": [150, 110], "role": "ink", "w": 3, "part": "plunger"},
        {"op": "line", "from": [110, 30], "to": [190, 30], "role": "ink", "w": 4, "part": "plunger"},
        {"op": "tube", "points": [[176, 280], [210, 290], [250, 285]], "width": 10, "role": "process", "fill": True},
        {"op": "arrow", "from": [150, 240], "to": [150, 275], "role": "water", "part": "air"},
        {"op": "circle", "at": [150, 286], "r": 5, "role": "highlight", "fill": True},
    ],
    "motion": {"period": 3, "motions": [
        {"part": "plunger", "type": "slide", "by": [0, 90]},
        {"part": "air", "type": "flow", "speed": 4},
    ]},
}


def test_a_good_spec_is_cleaned_into_what_the_board_accepts():
    spec, problems = check_live_spec(copy.deepcopy(GOOD), "bicycle pump")
    assert problems == []
    assert spec["name"] == "live_bicycle_pump"
    assert set(spec["anchors"]) == {"barrel", "handle", "piston", "hose"}  # the out-of-box one is gone
    assert spec["defaults"] == ["barrel", "handle"]
    assert [s.get("part") for s in spec["shapes"]] == [None, "plunger", "plunger", "plunger", None, "air", None]
    assert [m["type"] for m in spec["motion"]["motions"]] == ["slide", "flow"]
    assert spec["_labels"] == {"cylinder": "barrel", "plunger": "piston", "nozzle": "hose"}


def test_unusable_drawings_are_refused_with_reasons_a_model_can_act_on():
    assert check_live_spec("a pump", "pump") == (None, ["output must be one JSON object"])

    few = copy.deepcopy(GOOD)
    few["shapes"] = few["shapes"][:3]
    spec, problems = check_live_spec(few, "pump")
    assert spec is None and "at least 6" in problems[-1]

    bad = copy.deepcopy(GOOD)
    bad["shapes"][0]["role"] = "#ff0000"
    bad["shapes"][4]["op"] = "spline"
    spec, problems = check_live_spec(bad, "pump")
    assert spec is None
    assert any("unknown role" in p and "ink" in p for p in problems)
    assert any("unknown op 'spline'" in p for p in problems)

    escaped = copy.deepcopy(GOOD)
    for shape in escaped["shapes"][:4]:
        shape["op"], shape["at"], shape["r"] = "circle", [290, 310], 60
    spec, problems = check_live_spec(escaped, "pump")
    assert spec is None and any("leaves the" in p for p in problems)


def test_a_drawing_that_lost_its_motion_is_kept_still_and_says_so():
    still = copy.deepcopy(GOOD)
    still["motion"] = {"motions": [{"part": "nothing", "type": "rotate"}]}
    spec, problems = check_live_spec(still, "pump")
    assert spec is not None and "motion" not in spec
    assert all("part" not in s for s in spec["shapes"])
    assert any("nothing moves" in p for p in problems)


# ── In a lesson ───────────────────────────────────────────────────────


def _lesson() -> dict:
    figure = {
        "block": "diagram", "kind": "figure", "glyph": "bicycle_pump", "width": 300, "height": 220,
        "items": [{"type": "rect", "x": 20, "y": 20, "w": 140, "h": 80, "stroke": "structure"}],
        "labels": [{"text": "Cylinder", "x": 40, "y": 40}, {"text": "Plunger", "x": 90, "y": 60},
                   {"text": "Valve", "x": 100, "y": 90}],
    }
    return validate_and_flatten_v2({"title": "Pumps", "scenes": [{"scene_title": "A pump", "steps": [
        {"narration": "Look.", "blocks": [{"block": "heading", "text": "A pump"}, figure]},
    ]}]})


def _figure(lesson: dict) -> dict:
    return next(b for s in lesson["steps"] for b in s["blocks"] if b.get("kind") == "figure")


def _run(lesson: dict, replies: list, monkeypatch) -> list[str]:
    prompts: list[str] = []

    async def fake_ask(prompt: str, deadline: float = 0) -> dict:
        prompts.append(prompt)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return copy.deepcopy(reply)

    monkeypatch.setattr(live_glyph, "_ask", fake_ask)
    asyncio.run(attach_live_glyphs(lesson, "How a bicycle pump works"))
    return prompts


def test_the_figure_remembers_what_it_wanted_and_keeps_its_own_drawing():
    block = _figure(_lesson())
    assert block["glyph_wanted"] == "bicycle_pump"
    assert block["glyph"] is None and len(block["items"]) == 1


def test_a_drawn_spec_rides_on_the_block_with_labels_pointed_at_it(monkeypatch):
    lesson = _lesson()
    prompts = _run(lesson, [GOOD], monkeypatch)
    block = _figure(lesson)
    assert len(prompts) == 1 and "bicycle pump" in prompts[0] and '"Cylinder", "Plunger", "Valve"' in prompts[0]
    spec = block["glyph_spec"]
    assert spec["name"] == "live_bicycle_pump" and "_labels" not in spec
    assert [(l["text"], l.get("part")) for l in block["labels"]] == [
        ("Cylinder", "barrel"), ("Plunger", "piston"), ("Valve", None)]
    # The model's own drawing stays as the fallback, with its label points.
    assert len(block["items"]) == 1 and block["labels"][0]["x"] == 40


def test_a_rejected_first_drawing_gets_one_correction(monkeypatch):
    lesson = _lesson()
    broken = copy.deepcopy(GOOD)
    broken["shapes"] = broken["shapes"][:2]
    prompts = _run(lesson, [broken, GOOD], monkeypatch)
    assert len(prompts) == 2
    assert "PREVIOUS ATTEMPT WAS REJECTED" in prompts[1] and "at least 6" in prompts[1]
    assert "glyph_spec" in _figure(lesson)


@pytest.mark.parametrize("replies", [[RuntimeError("quota")], ["nonsense", "more nonsense"]])
def test_a_failed_drawing_costs_the_lesson_nothing(monkeypatch, replies):
    lesson = _lesson()
    before = copy.deepcopy(_figure(lesson))
    _run(lesson, replies, monkeypatch)
    assert _figure(lesson) == before


def test_stock_art_and_the_off_switch_are_left_alone(monkeypatch):
    lesson = _lesson()
    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_ENABLED", False)
    assert _run(lesson, [GOOD], monkeypatch) == []

    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_ENABLED", True)
    stock = validate_and_flatten_v2({"title": "Heart", "scenes": [{"scene_title": "Heart", "steps": [
        {"narration": "Look.", "blocks": [{"block": "heading", "text": "Heart"},
                                         {"block": "diagram", "kind": "figure", "glyph": "heart",
                                          "labels": [{"text": "Aorta", "part": "aorta"}]}]},
    ]}]})
    assert _run(stock, [GOOD], monkeypatch) == []
    assert _figure(stock).get("glyph_spec") is None


# ── Auto mode: the lesson has no figure, so one is chosen for it ──────────

AUTO = {**GOOD, "subject": "Bicycle pump", "caption": "Air squeezed into the tyre", "step": 2,
        "names": {"barrel": "Cylinder", "piston": "Plunger", "ghost": "Nope"}}


def _plain_lesson(picture_at: int | None = None) -> dict:
    """Four steps and no diagram; optionally an emoji picture on one step."""
    steps = [{"narration": f"Narration {i}.", "scene": 0, "scene_title": "A pump",
              "blocks": [{"block": "para", "text": f"Point {i}."}]} for i in range(4)]
    if picture_at is not None:
        steps[picture_at]["blocks"].append({"block": "diagram", "kind": "picture", "caption": "Cycle", "items": []})
    return {"title": "Pumps", "steps": steps}


def _diagrams(lesson: dict) -> list[tuple[int, str]]:
    return [(i, b["kind"]) for i, s in enumerate(lesson["steps"]) for b in s["blocks"] if b["block"] == "diagram"]


def test_a_lesson_with_no_figure_gets_one_the_model_chose(monkeypatch):
    lesson = _plain_lesson()
    prompts = _run(lesson, [AUTO], monkeypatch)
    assert len(prompts) == 1 and "you choose" in prompts[0] and "step 2: Narration 2." in prompts[0]
    assert _diagrams(lesson) == [(2, "figure")]
    block = _figure(lesson)
    assert block["caption"] == "Air squeezed into the tyre" and block["glyph_wanted"] == "bicycle_pump"
    assert block["glyph_spec"]["name"] == "live_bicycle_pump"
    assert all(not k.startswith("_") for k in block["glyph_spec"])
    assert [(l["text"], l["part"]) for l in block["labels"]] == [("Cylinder", "barrel"), ("Handle", "handle")]


def test_an_emoji_picture_gives_its_place_to_the_drawing(monkeypatch):
    lesson = _plain_lesson(picture_at=2)
    _run(lesson, [AUTO], monkeypatch)
    assert _diagrams(lesson) == [(2, "figure")]


def test_auto_mode_stands_down_when_it_should(monkeypatch):
    # The model may say there is nothing worth animating.
    lesson = _plain_lesson()
    assert len(_run(lesson, [{"skip": True}], monkeypatch)) == 1
    assert _diagrams(lesson) == []

    # A still drawing nobody asked for is not added.
    still = {**AUTO, "motion": {}}
    lesson = _plain_lesson()
    _run(lesson, [still, still], monkeypatch)
    assert _diagrams(lesson) == []

    # Switched off, or a figure already there: no call at all.
    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_AUTO", False)
    assert _run(_plain_lesson(), [AUTO], monkeypatch) == []


def test_every_drawn_figure_is_saved_and_can_be_read_back(monkeypatch):
    from backend.live_figure_store import list_figures, load_figure

    _run(_lesson(), [GOOD], monkeypatch)       # a figure the lesson asked for
    _run(_plain_lesson(), [AUTO], monkeypatch)  # one chosen for it
    saved = list_figures()
    assert sorted(f["source"] for f in saved) == ["lesson", "lesson_auto"]
    assert all(f["shapes"] == 7 and f["motions"] == ["slide", "flow"] for f in saved)
    record = load_figure(saved[0]["id"])
    assert record["block"]["glyph_spec"]["name"] == "live_bicycle_pump"
    assert load_figure("../../etc/passwd") is None and load_figure("nope-20260101-000000") is None


def test_the_studio_draws_only_the_figure(monkeypatch):
    prompts: list[str] = []

    async def fake_ask(prompt: str, deadline: float = 0) -> dict:
        prompts.append(prompt)
        return copy.deepcopy(AUTO)

    monkeypatch.setattr(live_glyph, "_ask", fake_ask)
    block, figure_id = asyncio.run(live_glyph.draw_figure_for_topic("How a bicycle pump works", timeout=30))
    assert len(prompts) == 1 and "THE LESSON, as the teacher says it" not in prompts[0]
    assert block["kind"] == "figure" and block["glyph_spec"]["motion"]["motions"]
    assert figure_id and figure_id.startswith("bicycle_pump-")


# ── Quality: orbits, real motion, anchors that touch something ────────────

SOLAR = {
    "name": "solar_system", "width": 400, "height": 300,
    "anchors": {"sun": [200, 150], "earth": [315, 150], "saturn": [370, 150], "sunlight": [50, 260]},
    "shapes": [
        {"op": "ellipse", "at": [200, 150], "r": [170, 120], "role": "muted"},
        {"op": "ellipse", "at": [200, 150], "r": [115, 80], "role": "muted"},
        {"op": "circle", "at": [200, 150], "r": 20, "role": "heat", "fill": True, "part": "sun"},
        {"op": "circle", "at": [315, 150], "r": 9, "role": "water", "fill": True, "part": "earth"},
        {"op": "circle", "at": [370, 150], "r": 11, "role": "heat", "fill": True, "part": "saturn"},
        {"op": "line", "from": [20, 250], "to": [60, 290], "role": "energy"},
        {"op": "dot", "at": [30, 30], "r": 3, "role": "muted"},
    ],
    "motion": {"period": 6, "motions": [
        {"part": "sun", "type": "rotate", "pivot": [200, 150]},
        {"part": "earth", "type": "rotate", "pivot": [200, 150], "turns": 2},
        {"part": "saturn", "type": "orbit", "around": [200, 150], "r": [170, 120], "turns": -0.4},
    ]},
}


def test_a_body_going_around_something_rides_its_drawn_orbit():
    spec, _ = check_live_spec(copy.deepcopy(SOLAR), "solar system")
    sun, earth, saturn = spec["motion"]["motions"]
    assert sun["type"] == "rotate"  # turning about its own centre is still a rotate
    assert earth["type"] == "travel" and earth["cycles"] == 2
    assert earth["path"][0] == [315.0, 150.0] == earth["path"][-1]
    # Not the circle a rotate would trace: it follows the 115 x 80 line it sits on.
    assert all(abs(((x - 200) / 115) ** 2 + ((y - 150) / 80) ** 2 - 1) < 0.02 for x, y in earth["path"])
    assert saturn["type"] == "travel" and saturn["cycles"] == 1
    assert saturn["path"][1][1] < 150  # negative turns: the other way round
    assert all(8 <= x <= 392 and 8 <= y <= 292 for x, y in saturn["path"])


def test_an_anchor_in_empty_space_is_moved_onto_the_shape():
    spec, _ = check_live_spec(copy.deepcopy(SOLAR), "solar system")
    assert spec["anchors"]["sun"] == [200.0, 150.0]
    x, y = spec["anchors"]["sunlight"]  # was floating beside the ray
    assert [x, y] == [40.0, 270.0]


def test_a_figure_that_only_crawls_and_breathes_is_asked_for_again(monkeypatch):
    weak = copy.deepcopy(GOOD)
    weak["motion"] = {"motions": [{"part": "air", "type": "flow"}, {"part": "plunger", "type": "pulse"}]}
    spec, problems = check_live_spec(copy.deepcopy(weak), "pump")
    assert spec is not None and any("nothing visibly MOVES" in p for p in problems)

    lesson = _lesson()
    prompts = _run(lesson, [weak, GOOD], monkeypatch)
    assert len(prompts) == 2 and "nothing visibly MOVES" in prompts[1]
    assert [m["type"] for m in _figure(lesson)["glyph_spec"]["motion"]["motions"]] == ["slide", "flow"]

    # If the second try is no better, the first is still shown rather than nothing.
    lesson = _lesson()
    _run(lesson, [weak, weak], monkeypatch)
    assert "_weak" not in _figure(lesson)["glyph_spec"]
    assert _figure(lesson)["glyph_spec"]["motion"]["motions"][0]["type"] == "flow"


# ── Textbook pass: crop, bare figures, and the review that looks at the picture ──

_REAL_CROP = live_glyph._crop_to_content


def test_a_small_drawing_in_a_big_box_is_cropped_by_shifting_only():
    raw = copy.deepcopy(GOOD)
    raw["width"], raw["height"] = 560, 400          # the pump occupies x 110-255, y 26-320
    raw["motion"]["motions"].append({"part": "air", "type": "travel", "path": [[150, 240], [150, 275]]})
    out = _REAL_CROP(raw)
    assert out["width"] == 220 and 280 < out["height"] < 330    # was 560 x 400
    dx = out["shapes"][0]["at"][0] - 120
    dy = out["shapes"][0]["at"][1] - 90
    assert dx < 0 and out["shapes"][0]["size"] == [60, 200]            # moved, never scaled
    assert out["anchors"]["barrel"] == [150 + dx, 200 + dy]
    assert out["motion"]["motions"][0]["by"] == [0, 90]                # a distance, not a place
    assert out["motion"]["motions"][2]["path"] == [[150 + dx, 240 + dy], [150 + dx, 275 + dy]]
    assert raw["width"] == 560                                         # the input is not touched
    spec, _ = check_live_spec(out, "pump")
    assert spec is not None and len(spec["shapes"]) == 7               # still inside its new box


def test_a_drawing_that_fills_its_box_is_left_alone():
    raw = copy.deepcopy(GOOD)
    raw["width"], raw["height"] = 230, 300
    assert _REAL_CROP(raw) is raw


def test_a_bare_figure_is_usable_but_asks_for_the_full_one(monkeypatch):
    monkeypatch.setattr(live_glyph, "_FULL_SHAPES", 11)
    monkeypatch.setattr(live_glyph, "_FULL_ANCHORS", 5)
    spec, problems = check_live_spec(copy.deepcopy(GOOD), "pump")
    assert spec is not None and spec["_thin"] is True
    assert any("too bare" in p and "7 shapes" in p for p in problems)
    full = copy.deepcopy(spec)
    del full["_thin"]
    assert live_glyph._rank(full) > live_glyph._rank(spec) > 1         # bare beats still, loses to full


def test_an_anchor_inside_the_bend_of_a_tube_is_moved_onto_the_tube():
    shapes = [{"op": "tube", "points": [[20, 100], [60, 20], [100, 100]], "width": 8, "role": "ink", "fill": True}]
    anchors = {"duct": [60.0, 90.0]}                                   # under the arch: inside the bbox, on nothing
    assert live_glyph._snap_anchors(anchors, shapes) == 1
    assert anchors["duct"][0] != 60.0 and anchors["duct"][1] < 90      # onto one leg of the arch


def _review_setup(monkeypatch, replies, verdict):
    """A drawing, then whatever the review and the judge are scripted to say."""
    seen = {"review_prompts": [], "judged": 0}

    async def fake_ask(prompt, deadline=0):
        return copy.deepcopy(GOOD)

    async def fake_gemini(prompt, deadline, images=None, *, quick=False):
        if quick:
            seen["judged"] += 1
            return {"better": verdict}
        seen["review_prompts"].append((prompt, images))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(live_glyph, "LIVE_GLYPH_REVIEW", True)
    monkeypatch.setattr(live_glyph, "GEMINI_API_KEYS", ["k"])
    monkeypatch.setattr(live_glyph, "_REVIEW_ROUNDS", 1)
    monkeypatch.setattr(live_glyph, "_ask", fake_ask)
    monkeypatch.setattr(live_glyph, "_ask_gemini", fake_gemini)
    monkeypatch.setattr(live_glyph, "_proof", lambda spec: b"png:" + spec["name"].encode())
    return seen


def _draw(timeout=200.0):
    import time
    return asyncio.run(live_glyph.draw_live("bicycle pump", "pumps", [], deadline=time.monotonic() + timeout))


def test_the_review_shows_the_model_its_picture_and_keeps_the_correction(monkeypatch):
    fixed = copy.deepcopy(GOOD)
    fixed["name"] = "pump fixed"
    fixed["plan"] = {"faults": ["hose misses the barrel"]}
    seen = _review_setup(monkeypatch, [fixed], "B")
    spec = _draw()
    assert spec["name"] == "live_pump_fixed"
    prompt, images = seen["review_prompts"][0]
    assert images == [b"png:live_bicycle_pump"]
    assert "THE ATTACHED PICTURE" in prompt and '"live_bicycle_pump"' in prompt and "_labels" not in prompt
    assert seen["judged"] == 1


def test_the_first_drawing_stays_when_the_judge_prefers_it(monkeypatch):
    worse = copy.deepcopy(GOOD)
    worse["name"] = "pump worse"
    worse["plan"] = {"faults": ["something"]}
    _review_setup(monkeypatch, [worse], "A")
    assert _draw()["name"] == "live_bicycle_pump"


def test_the_first_drawing_stays_when_the_review_fails_finds_nothing_or_gets_worse(monkeypatch):
    clean = copy.deepcopy(GOOD)
    clean["name"] = "untouched"
    clean["plan"] = {"faults": []}
    still = copy.deepcopy(GOOD)
    still["name"] = "lost motion"
    still["motion"] = {"motions": []}
    for reply in (RuntimeError("503"), clean, still, {"shapes": []}):
        seen = _review_setup(monkeypatch, [reply], "B")
        assert _draw()["name"] == "live_bicycle_pump"
        assert seen["judged"] == 0


def test_no_review_without_time_or_without_a_renderer(monkeypatch):
    seen = _review_setup(monkeypatch, [], "B")
    assert _draw(timeout=20)["name"] == "live_bicycle_pump"            # under _REVIEW_NEEDS seconds left
    monkeypatch.setattr(live_glyph, "_proof", lambda spec: None)        # Pillow missing
    assert _draw()["name"] == "live_bicycle_pump"
    assert seen["review_prompts"] == []


def test_the_proof_renderer_draws_every_op():
    from backend.live_render import render_png

    spec, _ = check_live_spec(copy.deepcopy(GOOD), "pump")
    spec["shapes"] += [
        {"op": "blob", "points": [[30, 30], [60, 40], [50, 70], [25, 60]], "role": "biology", "fill": True},
        {"op": "curve", "points": [[30, 100], [50, 90], [70, 110]], "role": "ink"},
        {"op": "poly", "points": [[30, 130], [60, 130], [45, 160]], "role": "heat", "fill": True},
        {"op": "lobe", "at": [60, 200], "r": [20, 14, 18, 12], "role": "water", "fill": True},
        {"op": "ellipse", "at": [60, 250], "r": [20, 10], "role": "plant"},
        {"op": "dot", "at": [90, 250], "r": 4, "role": "energy"},
        {"op": "arc", "at": [240, 60], "r": 30, "deg": [20, 200], "role": "abstract"},
        {"op": "wedge", "at": [240, 140], "r": 30, "deg": [0, 90], "role": "muted", "fill": True},
        {"op": "zigzag", "from": 210, "to": 280, "y": 200, "amp": 8, "teeth": 4, "role": "highlight"},
    ]
    spec["motion"]["motions"].append({"part": "air", "type": "travel", "path": [[150, 240], [160, 260], [150, 275]]})
    png = render_png(spec, {"barrel": "Cylinder"})
    pytest.importorskip("PIL")
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 2000
    assert render_png({"width": "wide"}) is None                       # unreadable: no proof, no error
