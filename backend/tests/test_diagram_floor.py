"""Every scene (slide) must ship with at least one diagram."""

from backend.lesson_generator import validate_lesson


def _scene(title: str, *steps: list[dict]) -> dict:
    return {"scene_title": title, "steps": [{"narration": "Talk.", "blocks": list(b)} for b in steps]}


def _diagrams(lesson: dict, scene: int) -> list[dict]:
    return [b for s in lesson["steps"] if s["scene"] == scene for b in s["blocks"] if b["block"] == "diagram"]


def test_text_only_scene_gets_a_tree_of_its_bullet_terms():
    data = {"title": "American Government", "scenes": [
        _scene(
            "How Power Is Split",
            [{"block": "heading", "text": "Three Branches"}],
            [{"block": "bullet", "text": "Legislative — Congress writes the laws"},
             {"block": "bullet", "text": "Executive: the President enforces them"},
             {"block": "bullet", "text": "Judicial (the courts) interpret them"}],
        ),
        _scene("Checks", [{"block": "heading", "text": "Checks"},
                          {"block": "diagram", "kind": "cycle", "nodes": [{"text": "A"}, {"text": "B"}, {"text": "C"}]}]),
    ]}
    lesson = validate_lesson(data)
    diagrams = _diagrams(lesson, 0)
    assert len(diagrams) == 1
    # The backfilled tree of bullet terms is also the lesson's most picturable
    # diagram, so the picture floor redraws it with an icon per branch.
    pic = diagrams[0]
    assert pic["kind"] == "picture"
    assert pic["caption"] == "Three Branches"
    assert [(t["text"], t["icon"]) for t in pic["tiles"]] == [
        ("Legislative", "government_building"), ("Executive", "flag"), ("Judicial", "gavel")]
    # Placed right after the heading, in the scene's first step.
    first = lesson["steps"][0]["blocks"]
    assert [b["block"] for b in first] == ["heading", "diagram"]
    # A scene that already had a diagram is left alone.
    assert len(_diagrams(lesson, 1)) == 1


def test_scene_without_bullets_gets_the_lesson_roadmap():
    data = {"title": "American Government", "scenes": [
        _scene("Big Picture", [{"block": "heading", "text": "What Is Government?"},
                               {"block": "para", "text": "A government makes and enforces rules for a country."}]),
        _scene("The Constitution", [{"block": "para", "text": "The supreme law of the land since 1789."}]),
    ]}
    lesson = validate_lesson(data)
    for scene in (0, 1):
        (tree,) = _diagrams(lesson, scene)
        assert tree["kind"] == "tree"
        assert tree["root"]["text"] == "American Government"
        highlighted = [b["text"] for b in tree["branches"] if b.get("role") == "highlight"]
        assert highlighted == [["Big Picture", "The Constitution"][scene]]


def test_scene_naming_a_stock_object_gets_its_glyph():
    data = {"title": "Circulation", "scenes": [
        _scene("Inside the Heart", [{"block": "heading", "text": "Four chambers"},
                                    {"block": "para", "text": "Blood enters the atria first."}]),
    ]}
    (fig,) = _diagrams(validate_lesson(data), 0)
    assert fig["kind"] == "figure" and fig["glyph"] == "heart"


def test_ambiguous_words_do_not_pull_a_glyph():
    data = {"title": "Politics", "scenes": [
        _scene("A Wave of Reform", [{"block": "heading", "text": "Spring elections"},
                                    {"block": "bullet", "text": "Voters — choose leaders"},
                                    {"block": "bullet", "text": "Parties — organise them"}]),
    ]}
    kinds = [d["kind"] for d in _diagrams(validate_lesson(data), 0)]
    # "Wave" must not pull the wave glyph; the scene gets its bullet tree (and,
    # from the picture floor, a picture of the lesson's terms).
    assert "figure" not in kinds and "tree" in kinds


def test_roadmap_keeps_the_current_scene_on_the_tree_and_fits_whole_words():
    titles = ["Big Picture Overview", "Legislative Branch Details", "Executive Branch Mechanics",
              "Judicial Branch Role", "Summary & Key Takeaways"]
    data = {"title": "How the American Government Works",
            "scenes": [_scene(t, [{"block": "para", "text": "Words."}]) for t in titles]}
    lesson = validate_lesson(data)
    last = _diagrams(lesson, 4)[0]
    assert last["root"]["text"] == "American Government"
    texts = [b["text"] for b in last["branches"]]
    assert len(texts) == 4 and "…" not in "".join(texts)
    assert [b["text"] for b in last["branches"] if b.get("role") == "highlight"] == ["Summary & Key"]
    assert "Legislative Branch" in [b["text"] for b in _diagrams(lesson, 1)[0]["branches"]]
