"""On-demand glyphs: the name resolves, the geometry travels, the miss is heard.

A synthesised glyph is not in the frontend bundle — it is drawn after the build,
stored in Mongo and sent to the board inside the lesson. That makes three things
load-bearing, and all three are silent when they break:

1. the name has to resolve, or the lesson falls back to model primitives forever
   even though the art exists;
2. the SPEC has to be attached to the block, or the board resolves a name it has
   no geometry for and the figure renders empty;
3. a miss has to be recorded, or nothing ever gets drawn and the library stays
   exactly as big as the day it shipped.

No Mongo here: this is the pure half. The store and the worker are integration
surface, deliberately kept to thin best-effort wrappers around these.
"""

import pytest

from backend.models.glyphs import (
    GLYPH_NAMES,
    canonical_glyph,
    clear_runtime_glyphs,
    collect_glyph_misses,
    forget_runtime_glyph,
    note_glyph_miss,
    register_runtime_glyph,
    runtime_glyph_aliases,
    runtime_glyph_names,
    runtime_spec,
)
from backend.models.lesson import parse_blocks

SPEC = {
    "name": "cvt",
    "width": 240,
    "height": 180,
    "defaults": ["drive_pulley"],
    "anchors": {"drive_pulley": [70, 90]},
    "shapes": [{"op": "circle", "at": [70, 90], "r": 46, "role": "structure"}],
}

ALIASED = {**SPEC, "aliases": ["variable speed drive", "pulley transmission"]}


@pytest.fixture(autouse=True)
def _clean_registry():
    """The runtime registry is process-global, like the shipped one it extends."""
    clear_runtime_glyphs()
    yield
    clear_runtime_glyphs()


def _figure(**over):
    return {"block": "diagram", "kind": "figure", **over}


# ── the name resolves ─────────────────────────────────────────────

def test_a_registered_glyph_becomes_resolvable():
    assert canonical_glyph("cvt") is None
    assert register_runtime_glyph("cvt", SPEC) == "cvt"
    assert canonical_glyph("cvt") == "cvt"
    assert runtime_spec("CVT") == SPEC
    assert runtime_glyph_names() == ("cvt",)


def test_it_normalizes_the_name_the_way_a_model_writes_it():
    register_runtime_glyph("CVT Transmission", SPEC)
    assert canonical_glyph("cvt transmission") == "cvt_transmission"
    assert canonical_glyph("CVT-Transmission") == "cvt_transmission"


def test_a_runtime_glyph_may_never_shadow_shipped_art():
    # Hand-authored glyphs are reviewed by a person. A generated one taking the
    # name `heart` would swap a known-good picture for an unvetted one, and
    # nothing on screen would say it happened.
    assert register_runtime_glyph("heart", SPEC) is None
    assert runtime_spec("heart") is None
    assert canonical_glyph("heart") == "heart"
    assert "heart" in GLYPH_NAMES


def test_rejecting_one_stops_it_resolving_immediately():
    register_runtime_glyph("cvt", SPEC)
    forget_runtime_glyph("cvt")
    assert canonical_glyph("cvt") is None


def test_junk_is_refused_rather_than_stored():
    assert register_runtime_glyph("cvt", "not a spec") is None
    assert register_runtime_glyph("", SPEC) is None
    assert register_runtime_glyph(None, SPEC) is None


# ── the same object under another name ────────────────────────────
#
# The one that costs money if it is wrong. A miss triggers the most expensive
# pipeline in the app; a library that only answers to the exact phrasing that
# missed first would draw the same object again for every synonym.

def test_an_alias_resolves_to_the_canonical_glyph():
    register_runtime_glyph("continuously_variable_transmission", ALIASED)
    assert canonical_glyph("variable speed drive") == "continuously_variable_transmission"
    assert canonical_glyph("Pulley-Transmission") == "continuously_variable_transmission"
    assert runtime_spec("variable speed drive") == ALIASED


def test_asking_by_alias_is_not_recorded_as_demand():
    """Otherwise every synonym queues its own run of the same drawing."""
    register_runtime_glyph("continuously_variable_transmission", ALIASED)
    with collect_glyph_misses() as misses:
        parse_blocks(_figure(glyph="variable speed drive",
                             labels=[{"text": "Drive", "part": "drive_pulley"}]))
    assert misses == []


def test_a_lesson_asking_by_alias_is_filed_under_the_real_name():
    # Both spellings must reach the board as ONE glyph, or the cache, the admin
    # listing and the demand counts all split in two.
    register_runtime_glyph("continuously_variable_transmission", ALIASED)
    blocks = parse_blocks(_figure(glyph="variable speed drive",
                                  labels=[{"text": "Drive", "part": "drive_pulley"}]))
    assert blocks[0].glyph == "continuously_variable_transmission"
    assert blocks[0].glyph_spec == ALIASED


def test_an_alias_may_never_take_a_name_that_already_draws():
    # The brief writes these, so they are a guess. A CVT brief listing
    # "gear train" would otherwise repoint shipped art at generated art.
    register_runtime_glyph("cvt", {**SPEC, "aliases": ["gear_train", "heart"]})
    assert canonical_glyph("gear_train") == "gear_train"
    assert runtime_spec("gear_train") is None
    assert runtime_spec("heart") is None


def test_an_alias_never_steals_another_runtime_glyphs_name():
    register_runtime_glyph("flywheel", SPEC)
    register_runtime_glyph("cvt", {**SPEC, "aliases": ["flywheel"]})
    assert canonical_glyph("flywheel") == "flywheel"
    assert runtime_glyph_aliases() == {}


def test_rejecting_a_glyph_takes_its_aliases_with_it():
    # A pulled picture that is still reachable by a synonym is the worst case:
    # it looks removed everywhere an admin can see, and still renders.
    register_runtime_glyph("cvt", ALIASED)
    forget_runtime_glyph("cvt")
    assert canonical_glyph("variable speed drive") is None
    assert runtime_glyph_aliases() == {}


# ── the geometry travels ──────────────────────────────────────────

def test_a_runtime_glyph_carries_its_spec_into_the_block():
    """Without this the board resolves the name, finds no geometry, draws nothing."""
    register_runtime_glyph("cvt", SPEC)
    blocks = parse_blocks(_figure(glyph="cvt", labels=[{"text": "Drive", "part": "drive_pulley"}]))
    assert len(blocks) == 1
    assert blocks[0].glyph == "cvt"
    assert blocks[0].glyph_spec == SPEC
    assert blocks[0].items == []


def test_shipped_art_sends_no_spec():
    # The board already has it compiled in. Inlining would put a few KB of
    # geometry into every cached lesson to say something the client knows.
    blocks = parse_blocks(_figure(glyph="heart", labels=[{"text": "Aorta", "part": "aorta"}]))
    assert blocks[0].glyph == "heart"
    assert blocks[0].glyph_spec is None


# ── the miss is heard ─────────────────────────────────────────────

def test_an_unknown_glyph_is_recorded_as_demand():
    with collect_glyph_misses() as misses:
        parse_blocks(_figure(
            glyph="cvt",
            width=200, height=150,
            items=[{"type": "circle", "cx": 100, "cy": 75, "r": 30, "stroke": "ink"}],
        ))
    assert misses == ["cvt"]


def test_the_fallback_drawing_still_renders_while_the_glyph_is_missing():
    """The lesson that pays for the miss still gets a picture — the model's own."""
    with collect_glyph_misses():
        blocks = parse_blocks(_figure(
            glyph="cvt",
            width=200, height=150,
            items=[{"type": "circle", "cx": 100, "cy": 75, "r": 30, "stroke": "ink"}],
        ))
    assert blocks[0].glyph is None
    assert len(blocks[0].items) == 1


def test_a_glyph_we_can_draw_is_never_recorded_as_demand():
    with collect_glyph_misses() as misses:
        parse_blocks(_figure(glyph="heart", labels=[{"text": "Aorta", "part": "aorta"}]))
        register_runtime_glyph("cvt", SPEC)
        parse_blocks(_figure(glyph="cvt", labels=[{"text": "Drive", "part": "drive_pulley"}]))
    assert misses == []


def test_the_same_name_twice_is_one_entry():
    # One lesson can ask for the same picture in several scenes. That is one
    # thing to draw, not three runs of the most expensive pipeline in the app.
    with collect_glyph_misses() as misses:
        for _ in range(3):
            parse_blocks(_figure(
                glyph="cvt", width=200, height=150,
                items=[{"type": "circle", "cx": 100, "cy": 75, "r": 30, "stroke": "ink"}],
            ))
    assert misses == ["cvt"]


def test_recording_outside_a_scope_is_a_no_op():
    # Normalization runs from tests, scripts and the fallback path too. A miss
    # with nowhere to go must not raise, and must not leak into the next scope.
    note_glyph_miss("cvt")
    with collect_glyph_misses() as misses:
        pass
    assert misses == []


def test_scopes_nest_without_leaking():
    with collect_glyph_misses() as outer:
        note_glyph_miss("outer_thing")
        with collect_glyph_misses() as inner:
            note_glyph_miss("inner_thing")
        note_glyph_miss("after_inner")
    assert inner == ["inner_thing"]
    assert outer == ["outer_thing", "after_inner"]
