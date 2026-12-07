"""Every lesson draws at least one PICTURE (icons, not boxes of words), and any
Material icon the model names in real time reaches the board."""

from backend.lesson_generator import validate_lesson
from backend.models.icons import ICON_SET, ICON_SYNONYMS, mui_icon_paths, resolve_icon
from backend.models.lesson import parse_blocks


def _scene(title: str, *steps: list[dict]) -> dict:
    return {"scene_title": title, "steps": [{"narration": "Talk.", "blocks": list(b)} for b in steps]}


def _diagrams(lesson: dict) -> list[dict]:
    return [b for s in lesson["steps"] for b in s["blocks"] if b["block"] == "diagram"]


def test_synonyms_point_at_real_icons():
    table = mui_icon_paths()
    assert len(table) > 2000
    assert [v for v in ICON_SYNONYMS.values() if v not in table and v not in ICON_SET] == []


def test_resolver_open_vocabulary_and_strictness():
    assert resolve_icon("volcano") == "volcano"
    assert resolve_icon("vaccine") == "vaccines"
    assert resolve_icon("Rocket launch") == "rocket_launch"
    assert resolve_icon("Supreme Court") == "government_building"
    # UI-chrome Material names never match a lesson word.
    assert resolve_icon("Power") is None
    # Compound Material names only when the model meant an icon.
    assert resolve_icon("cell tower") == "cell_tower"
    assert resolve_icon("Cell tower", strict=True) is None


def test_picture_block_ships_paths_only_for_unbundled_icons():
    (block,) = parse_blocks({"block": "diagram", "kind": "pictogram", "linked": True, "tiles": [
        {"text": "Weakened virus", "icon": "virus"},
        {"text": "Vaccine", "icon": "vaccine"},
        {"text": "Protected", "icon": "heart"},
        {"text": "Mystery", "icon": "zzqx"},
    ]})
    assert block.kind == "picture" and block.linked is True
    assert [t.get("icon") for t in block.tiles] == ["coronavirus", "vaccines", "heart", None]
    # heart is bundled in the frontend; the other two travel with the lesson.
    assert sorted(block.icon_paths) == ["coronavirus", "vaccines"]
    assert all(isinstance(p, str) and p.startswith("M") for p in block.icon_paths["vaccines"])


def test_picture_needs_two_real_icons():
    assert not [b for b in parse_blocks({"block": "diagram", "kind": "picture", "tiles": [
        {"text": "Zork"}, {"text": "Blorp"}, {"text": "Factory"}]}) if b.block == "diagram"]


def test_flow_with_picturable_stages_is_redrawn_as_a_picture():
    data = {"title": "How a bill becomes law", "scenes": [
        _scene("The Path", [{"block": "heading", "text": "From idea to law"},
                            {"block": "diagram", "kind": "flow", "caption": "A bill's journey", "stages": [
                                {"text": "Bill written"}, {"text": "Congress votes"},
                                {"text": "President signs", "note": "or vetoes"}]}]),
        _scene("Branches", [{"block": "heading", "text": "Who does what"},
                            {"block": "diagram", "kind": "cycle", "nodes": [
                                {"text": "Alpha"}, {"text": "Beta"}, {"text": "Gamma"}]}]),
    ]}
    pics = [d for d in _diagrams(validate_lesson(data)) if d["kind"] == "picture"]
    assert len(pics) == 1
    pic = pics[0]
    assert pic["linked"] is True and pic["caption"] == "A bill's journey"
    assert [(t["text"], t["icon"], t.get("note")) for t in pic["tiles"]] == [
        ("Bill written", "document", None), ("Congress votes", "government_building", None),
        ("President signs", "flag", "or vetoes")]


def test_lesson_that_already_has_a_picture_is_left_alone():
    data = {"title": "Parties", "scenes": [
        _scene("Two sides", [{"block": "heading", "text": "Two parties"},
                             {"block": "diagram", "kind": "groups", "groups": ["Democrats", "Republicans"]},
                             {"block": "diagram", "kind": "flow", "stages": [{"text": "Bill"}, {"text": "Congress"}]}]),
    ]}
    kinds = [d["kind"] for d in _diagrams(validate_lesson(data))]
    assert kinds == ["groups", "flow"]


def test_picture_built_from_lesson_terms_when_no_diagram_is_picturable():
    data = {"title": "Pakistan's economy", "scenes": [
        _scene("Big Picture", [{"block": "heading", "text": "Where the money comes from"},
                               {"block": "bullet", "text": "Farmers — a fifth of output"},
                               {"block": "bullet", "text": "Factories: textiles lead"},
                               {"block": "bullet", "text": "Exports — cotton and rice"}],
               [{"block": "diagram", "kind": "compare", "columns": [
                   {"header": "Old", "rows": ["a"]}, {"header": "New", "rows": ["b"]}]}]),
    ]}
    diagrams = _diagrams(validate_lesson(data))
    pic = next(d for d in diagrams if d["kind"] == "picture")
    assert {t["icon"] for t in pic["tiles"]} >= {"farm", "factory"}
    assert any(d["kind"] == "compare" for d in diagrams)  # nothing was lost


# ── A full lesson carries 3-4 MOVING pictures, not one ─────────────────


def _three_scene_lesson() -> dict:
    return {"title": "How a vaccine works", "scenes": [
        _scene("The Threat", [{"block": "heading", "text": "Germs"},
                              {"block": "diagram", "kind": "tree", "root": {"text": "Germs"}, "branches": [
                                  {"text": "Sun"}, {"text": "Rain"}, {"text": "Tree"}]}]),
        _scene("The Shot", [{"block": "heading", "text": "The shot"},
                            {"block": "diagram", "kind": "flow", "stages": [
                                {"text": "Vaccine"}, {"text": "Blood"}, {"text": "Shield"}]}]),
        _scene("Protection", [{"block": "heading", "text": "Protected"},
                              {"block": "diagram", "kind": "timeline", "events": [
                                  {"text": "Factory", "at": "1"}, {"text": "Hospital", "at": "2"},
                                  {"text": "Family", "at": "3"}]}]),
    ]}


def test_picture_floor_by_length():
    from backend.lesson_generator import picture_floor

    assert [picture_floor(n) for n in ("micro", "short", "detailed", "max")] == [1, 1, 3, 4]
    assert picture_floor(None) == 1


def test_a_full_lesson_is_redrawn_up_to_three_moving_pictures_one_per_scene():
    lesson = validate_lesson(_three_scene_lesson(), picture_floor=3)
    by_scene = {}
    for s in lesson["steps"]:
        for b in s["blocks"]:
            if b["block"] == "diagram":
                by_scene.setdefault(s["scene"], []).append(b["kind"])
    assert by_scene == {0: ["picture"], 1: ["picture"], 2: ["picture"]}


def test_the_default_floor_still_redraws_only_one():
    kinds = [d["kind"] for d in _diagrams(validate_lesson(_three_scene_lesson()))]
    assert kinds.count("picture") == 1
    # The tree of words gives way first; the mechanism's flow stays a flow.
    assert kinds[0] == "picture" and kinds[1] == "flow"


def test_existing_pictures_count_toward_the_floor():
    data = _three_scene_lesson()
    data["scenes"][1]["steps"][0]["blocks"][1] = {
        "block": "diagram", "kind": "figure", "glyph": "heart", "labels": []}
    kinds = [d["kind"] for d in _diagrams(validate_lesson(data, picture_floor=2))]
    assert kinds == ["picture", "figure", "timeline"]


def test_diagrams_that_cannot_be_pictured_are_left_alone():
    data = {"title": "Ledger", "scenes": [
        _scene("Rules", [{"block": "heading", "text": "Rules"},
                         {"block": "diagram", "kind": "flow", "stages": [{"text": "Alpha"}, {"text": "Beta"}]}]),
        _scene("Table", [{"block": "heading", "text": "Table"},
                         {"block": "diagram", "kind": "compare", "columns": [
                             {"header": "Old", "rows": ["a"]}, {"header": "New", "rows": ["b"]}]}]),
    ]}
    kinds = [d["kind"] for d in _diagrams(validate_lesson(data, picture_floor=4))]
    assert "compare" in kinds and "flow" in kinds
