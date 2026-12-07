"""Live motion: a figure the model drew itself, moving in the same lesson."""

from backend.lesson_generator import DSL_SYSTEM_PROMPT_V2, validate_and_flatten_v2
from backend.models.rigs import LIVE_MOTION_TYPES, clean_live_motion, clean_part_name, live_states

ITEMS = [
    {"type": "rect", "x": 110, "y": 20, "w": 80, "h": 150, "stroke": "structure"},
    {"type": "rect", "x": 114, "y": 60, "w": 72, "h": 40, "stroke": "process", "part": "Piston"},
    {"type": "circle", "cx": 150, "cy": 200, "r": 5, "stroke": "highlight", "part": "crank"},
    {"type": "line", "x1": 150, "y1": 200, "x2": 150, "y2": 90, "stroke": "ink", "part": "rod"},
]
MOTION = {
    "period": 4,
    "states": [{"name": "Down Stroke", "aliases": ["power"]}, {"name": "up_stroke"}],
    "motions": [
        {"part": "crank", "type": "rotate", "pivot": [150, 230], "turns": 1},
        {"part": "piston", "type": "slide", "by": [0, 60], "states": ["down_stroke"]},
        {"part": "rod", "type": "link", "from": "crank", "to": "piston"},
    ],
}


def _figure(**over) -> dict:
    return {"block": "diagram", "kind": "figure", "glyph": "steam_piston_xyz", "width": 300, "height": 300,
            "items": [dict(i) for i in ITEMS], "labels": [{"text": "Piston", "x": 150, "y": 80}],
            "motion": MOTION, **over}


def _lesson(steps: list[dict]) -> dict:
    return {"title": "Pistons", "scenes": [{"scene_title": "How it moves", "steps": steps}]}


def _first_figure(data: dict) -> dict:
    steps = validate_and_flatten_v2(data)["steps"]
    return next(b for b in steps[0]["blocks"] if b["block"] == "diagram")


def test_prompt_teaches_every_motion_type_the_board_has():
    section = DSL_SYSTEM_PROMPT_V2.split("MOVING FIGURES —", 1)[1].split("COLOR ROLES", 1)[0]
    for kind in LIVE_MOTION_TYPES:
        if kind == "highlight":
            continue  # only meaningful with stages; not worth prompt tokens
        assert kind in section, kind
    # Every prompt token comes out of the lesson's own output room on a
    # rate-limited provider, so this section has a budget.
    assert len(section) < 1300


def test_motion_and_part_tags_reach_the_board():
    block = _first_figure(_lesson([
        {"narration": "Watch it.", "blocks": [{"block": "heading", "text": "Piston"}, _figure()]},
    ]))
    assert [i.get("part") for i in block["items"]] == [None, "piston", "crank", "rod"]
    motion = block["motion"]
    assert motion["period"] == 4
    assert [s["name"] for s in motion["states"]] == ["down_stroke", "up_stroke"]
    assert motion["states"][0]["aliases"] == ["power"]
    assert motion["motions"][1] == {"part": "piston", "type": "slide", "by": [0.0, 60.0], "states": ["down_stroke"]}
    assert motion["motions"][2] == {"part": "rod", "type": "link", "from": "crank", "to": "piston"}


def test_a_step_can_point_at_a_stage_of_a_live_figure():
    steps = validate_and_flatten_v2(_lesson([
        {"narration": "Watch it.", "blocks": [{"block": "heading", "text": "Piston"}, _figure()]},
        {"narration": "Down it goes.", "blocks": [], "animate": {"state": "Power"}},
        {"narration": "And nonsense.", "blocks": [], "animate": {"state": "warp"}},
    ]))["steps"]
    assert steps[1]["animate"] == {"state": "down_stroke"}
    assert "animate" not in steps[2]


def test_junk_motion_is_dropped_and_the_figure_survives_untagged():
    for junk in ("spin", [], {}, {"motions": "all"}, {"motions": [{"part": "ghost", "type": "rotate"}]},
                 {"motions": [{"part": "piston", "type": "explode"}]}):
        block = _first_figure(_lesson([
            {"narration": "Look.", "blocks": [{"block": "heading", "text": "Piston"}, _figure(motion=junk)]},
        ]))
        assert block.get("motion") is None, junk
        assert len(block["items"]) == 4
        assert all("part" not in i for i in block["items"]), junk


def test_only_plain_bounded_data_travels():
    motion = clean_live_motion({
        "period": 999, "evil": "<script>", "motions": [
            {"part": "piston", "type": "slide", "by": [0, float("inf")], "amp": "big", "onload": "x()"},
            {"part": "piston", "type": "travel", "path": [[0, 0], "x", [5, 5], [1, float("nan")]]},
        ] + [{"part": "piston", "type": "fade"}] * 40,
    }, {"piston"})
    assert motion["period"] == 12.0
    assert set(motion) == {"period", "motions"}
    assert motion["motions"][0] == {"part": "piston", "type": "slide"}
    assert motion["motions"][1]["path"] == [[0.0, 0.0], [5.0, 5.0]]
    assert len(motion["motions"]) == 16


def test_text_never_becomes_a_moving_part():
    items = [dict(i) for i in ITEMS] + [
        {"type": "text", "x": 150, "y": 280, "content": "TDC", "part": "piston"},
    ]
    block = _first_figure(_lesson([
        {"narration": "Look.", "blocks": [{"block": "heading", "text": "Piston"}, _figure(items=items)]},
    ]))
    assert all("part" not in i for i in block["items"] if i["type"] == "text")


def test_part_names_and_live_states():
    assert clean_part_name("Crank Pin") == "crank_pin"
    assert clean_part_name("9lives") is None
    assert clean_part_name(7) is None
    assert live_states([_figure()]) == {"down_stroke": "down_stroke", "power": "down_stroke", "up_stroke": "up_stroke"}
    assert live_states("nope") == {}
