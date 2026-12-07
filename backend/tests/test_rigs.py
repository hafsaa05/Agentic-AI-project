"""Animated glyphs: the ``animate`` directive and its sync with the board."""

import json
from pathlib import Path

from backend.lesson_generator import DSL_SYSTEM_PROMPT_V2, validate_and_flatten_v2
from backend.models.glyphs import GLYPH_NAMES
from backend.models.rigs import (
    RIG_STATE_ALIASES,
    RIG_STATES,
    canonical_state,
    clean_animate,
)

MANIFEST = (
    Path(__file__).resolve().parents[2] / "frontend" / "src" / "board" / "rigs" / "manifest.json"
)
BACKEND_MANIFEST = Path(__file__).resolve().parents[1] / "models" / "rig_manifest.json"

ENGINE = "four_stroke_engine"


# ── Sync with the board ───────────────────────────────────────────────


def test_backend_copy_of_the_manifest_matches_the_board():
    """Both copies are written by `npm run glyphs:manifest`; a hand edit to one
    (or forgetting to regenerate) is drift the prompt would ship."""
    assert json.loads(BACKEND_MANIFEST.read_text(encoding="utf-8")) == json.loads(
        MANIFEST.read_text(encoding="utf-8"))


def test_states_match_the_board_manifest():
    """The prompt may only offer states the board can show (the frontend test
    checks the manifest against the TypeScript rigs)."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert set(manifest) == set(RIG_STATES)
    for name, entry in manifest.items():
        assert tuple(entry["states"]) == RIG_STATES[name], name
        assert entry["aliases"] == RIG_STATE_ALIASES.get(name, {}), name


def test_every_rig_is_a_stock_glyph():
    for name in RIG_STATES:
        assert name in GLYPH_NAMES


def test_prompt_teaches_the_directive():
    assert "ANIMATED GLYPHS" in DSL_SYSTEM_PROMPT_V2
    assert "four_stroke_engine: states intake, compression, power, exhaust" in DSL_SYSTEM_PROMPT_V2
    assert '"animate":{"state":"power"}' in DSL_SYSTEM_PROMPT_V2


# ── Normalizing what the model writes ─────────────────────────────────


def test_canonical_state_accepts_real_phrasings():
    assert canonical_state(ENGINE, "power") == "power"
    assert canonical_state(ENGINE, "Power Stroke") == "power"
    assert canonical_state(ENGINE, "compression-stroke") == "compression"
    assert canonical_state(ENGINE, "ignition") == "power"
    assert canonical_state(ENGINE, "warp") is None
    assert canonical_state(ENGINE, "stroke") is None
    assert canonical_state("heart", "power") is None


def test_clean_animate_object_form():
    assert clean_animate({"state": "Power Stroke"}) == {"state": "power"}
    assert clean_animate({"state": "exhaust", "mode": "HOLD"}) == {"state": "exhaust", "mode": "hold"}
    assert clean_animate({"state": "intake", "glyph": "four stroke engine"}) == {
        "glyph": ENGINE, "state": "intake",
    }


def test_clean_animate_keeps_whole_cycle_and_shorthand():
    assert clean_animate({}) == {}
    assert clean_animate({"mode": "cycle"}) == {"mode": "cycle"}
    assert clean_animate("compression") == {"state": "compression"}


def test_clean_animate_drops_what_the_board_cannot_show():
    assert clean_animate({"state": "warp"}) is None
    assert clean_animate({"state": "power", "glyph": "heart"}) is None  # heart does not move
    assert clean_animate(42) is None
    assert clean_animate(None) is None
    # A junk mode is ignored, not fatal.
    assert clean_animate({"state": "power", "mode": "spin"}) == {"state": "power"}


# ── Through the validator ─────────────────────────────────────────────


def _engine_lesson(steps):
    return {"title": "Engines", "scenes": [{"scene_title": "The four strokes", "steps": steps}]}


FIGURE = {"block": "diagram", "kind": "figure", "glyph": ENGINE, "labels": [{"text": "Piston", "part": "piston"}]}


def test_step_directives_survive_flattening():
    data = _engine_lesson([
        {"narration": "Here is an engine.", "blocks": [{"block": "heading", "text": "Engine"}, FIGURE], "animate": {}},
        {"narration": "Intake first.", "blocks": [], "animate": {"state": "intake"}},
        {"narration": "Then the bang.", "blocks": [], "animate": {"state": "ignition", "mode": "hold"}},
        {"narration": "No directive here.", "blocks": []},
    ])
    steps = validate_and_flatten_v2(data)["steps"]
    assert steps[0]["animate"] == {}
    assert steps[1]["animate"] == {"state": "intake"}
    assert steps[2]["animate"] == {"state": "power", "mode": "hold"}
    assert "animate" not in steps[3]
    assert steps[0]["blocks"][1]["glyph"] == ENGINE


def test_directive_on_the_figure_block_is_hoisted_to_the_step():
    figure = {**FIGURE, "animate": {"state": "compression"}}
    data = _engine_lesson([{"narration": "Look.", "blocks": [{"block": "heading", "text": "Engine"}, figure]}])
    step = validate_and_flatten_v2(data)["steps"][0]
    assert step["animate"] == {"glyph": ENGINE, "state": "compression"}
    assert "animate" not in step["blocks"][1]


def test_bad_directive_is_dropped_without_hurting_the_step():
    data = _engine_lesson([
        {"narration": "Look.", "blocks": [{"block": "heading", "text": "Engine"}, FIGURE], "animate": {"state": "warp"}},
    ])
    step = validate_and_flatten_v2(data)["steps"][0]
    assert "animate" not in step
    assert len(step["blocks"]) == 2
