"""The prompt may only offer glyphs the board can actually draw.

GLYPH_NAMES lives in Python because it goes into the prompt; the art lives in
TypeScript because that is where the renderer is. Nothing at runtime can catch a
drift between them: a name the prompt offers but the board lacks makes the model
pick it, the figure resolve to no glyph and no items, and the diagram vanish
from the lesson with no error anywhere. So it is caught here instead.
"""

import re
from pathlib import Path

from backend.models.glyphs import (
    GLYPH_CATALOGUE,
    GLYPH_GROUPS,
    GLYPH_NAMES,
    canonical_glyph,
    canonical_part,
)

GLYPH_DIR = Path(__file__).resolve().parents[2] / "frontend" / "src" / "board" / "glyphs"
REGISTRY_TS = GLYPH_DIR / "registry.ts"


def _registry_names() -> set[str]:
    """Both halves of the registry: hand-authored modules and accepted specs."""
    body = REGISTRY_TS.read_text(encoding="utf-8")
    block = re.search(r"CODE_GLYPHS:\s*Record<string,\s*Glyph>\s*=\s*\{(.*?)\n\};", body, re.S)
    assert block, "could not find the CODE_GLYPHS object literal in registry.ts"
    # Entries come in both forms: shorthand `atom,` and renamed `animal_cell:
    # animalCell,`. Matching only the first silently under-reports the registry.
    code = set(re.findall(r"^\s*([a-z0-9_]+)\s*[,:]", block.group(1), re.M))
    # Synthesised specs register by filename, so dropping one into specs/ is all
    # it takes — the sync check has to see those too.
    specs = {p.stem for p in (GLYPH_DIR / "specs").glob("*.json")}
    return code | specs


def test_prompt_offers_exactly_what_the_board_can_draw():
    assert _registry_names() == set(GLYPH_NAMES)


def test_glyph_names_are_snake_case_and_sorted():
    assert list(GLYPH_NAMES) == sorted(GLYPH_NAMES)
    for name in GLYPH_NAMES:
        assert re.fullmatch(r"[a-z][a-z0-9_]*", name), name


def test_the_grouped_catalogue_lists_every_glyph_exactly_once():
    """The prompt shows the grouped catalogue, not the flat tuple.

    So a glyph missing from a group is art the model is never told exists, and a
    glyph in two groups wastes prompt budget saying the same thing twice.
    Neither shows up anywhere else: the board still draws both fine.
    """
    listed = [name for _label, names in GLYPH_GROUPS for name in names]
    assert sorted(listed) == sorted(GLYPH_NAMES)
    assert len(listed) == len(set(listed))
    # And what actually reaches the prompt has to contain them too — the
    # catalogue is a rendering of the groups, and a rendering can drop things.
    for name in GLYPH_NAMES:
        assert name in GLYPH_CATALOGUE, name


def test_canonical_glyph_normalizes_how_a_model_writes_it():
    assert canonical_glyph(" Heart ") == "heart"
    assert canonical_glyph("HEART") == "heart"


def test_canonical_glyph_rejects_art_we_do_not_have():
    # Must be None, not a guess — a wrong picture is worse than no picture.
    assert canonical_glyph("flux_capacitor") is None
    assert canonical_glyph("") is None
    assert canonical_glyph(None) is None


def test_canonical_part_normalizes_separators():
    assert canonical_part("Left Ventricle") == "left_ventricle"
    assert canonical_part("superior-vena-cava") == "superior_vena_cava"
    assert canonical_part("  ") is None
