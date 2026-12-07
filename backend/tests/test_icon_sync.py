"""The prompt may only offer icons the board can draw, and `groups` normalizes."""

import re
from pathlib import Path

from backend.models.icons import ICON_ALIASES, ICON_NAMES, canonical_icon
from backend.models.lesson import parse_blocks

ICON_DIR = Path(__file__).resolve().parents[2] / "frontend" / "src" / "board" / "icons"


def _board_icons() -> set[str]:
    mui = (ICON_DIR / "muiIcons.ts").read_text(encoding="utf-8")
    names = set(re.findall(r"^\s{2}([a-z0-9_]+):", mui, re.M))
    index = (ICON_DIR / "index.ts").read_text(encoding="utf-8")
    hand = re.search(r"HAND_ICONS: Record<string, HandIcon> = \{(.*?)\n\};", index, re.S)
    assert hand, "could not find HAND_ICONS in icons/index.ts"
    names |= set(re.findall(r"^\s{2}([a-z0-9_]+): \{", hand.group(1), re.M))
    return names


def test_prompt_offers_exactly_what_the_board_can_draw():
    assert _board_icons() == set(ICON_NAMES)


def test_names_sorted_and_aliases_point_at_real_icons():
    assert list(ICON_NAMES) == sorted(ICON_NAMES)
    for alias, target in ICON_ALIASES.items():
        assert target in ICON_NAMES, (alias, target)
        assert alias not in ICON_NAMES, alias


def test_canonical_icon():
    assert canonical_icon("Elephant") == "elephant"
    assert canonical_icon("Democratic Party") == "donkey"
    assert canonical_icon("ballot-box") == "ballot_box"
    assert canonical_icon("unicorn") is None
    assert canonical_icon(None) is None


def test_groups_block_normalizes_icons_and_caps():
    (block,) = parse_blocks({
        "block": "diagram", "kind": "parties",
        "groups": [
            {"name": "Democrats", "points": ["a", "b", "c", "d"], "role": "water"},
            {"text": "Republicans", "icon": "GOP", "role": "heat"},
            {"text": "Libertarians", "icon": "unicorn"},
            {"text": "Greens"},
        ],
    })
    assert block.kind == "groups"
    g = block.groups
    assert [x["text"] for x in g] == ["Democrats", "Republicans", "Libertarians"]
    assert g[0]["icon"] == "donkey"  # inferred from the group's own name
    assert g[0]["points"] == ["a", "b", "c"]
    assert g[1]["icon"] == "elephant"
    assert g[1]["role"] == "heat"
    assert "icon" not in g[2]


def test_party_colours_are_facts():
    (block,) = parse_blocks({"block": "diagram", "kind": "groups", "groups": [
        {"text": "Democrats", "icon": "donkey", "role": "plant"},
        {"text": "Republicans", "icon": "elephant", "role": "water"},
    ]})
    assert [g["role"] for g in block.groups] == ["water", "heat"]


def test_groups_kind_inferred_from_payload():
    (block,) = parse_blocks({"block": "diagram", "groups": ["House", "Senate"]})
    assert block.kind == "groups" and len(block.groups) == 2


def test_single_group_is_not_a_diagram():
    blocks = parse_blocks({"block": "diagram", "kind": "groups", "groups": [{"text": "Only"}]})
    assert not any(b.block == "diagram" and b.kind == "groups" for b in blocks)
