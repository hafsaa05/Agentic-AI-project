"""Tests for diagram color roles, freeform label nudging, and typed diagram
kinds (flow / cycle / axes / figure / compare) with their degradation ladder."""

from backend.lesson_generator import validate_and_flatten_v2
from backend.models.lesson import (
    DiagramBlock,
    TextBlock,
    _nudge_diagram_labels,
    parse_block,
    parse_blocks,
)


def _diagram(items, **overrides):
    raw = {"block": "diagram", "placement": "full", "width": 300, "height": 200, "items": items}
    raw.update(overrides)
    return raw


# ── Color roles on freeform items ─────────────────────────────────────


def test_role_names_kept_on_item_colors():
    block = parse_block(_diagram([
        {"type": "circle", "cx": 50, "cy": 50, "r": 20, "stroke": "water", "fill": "water"},
        {"type": "text", "x": 50, "y": 90, "content": "Sea", "color": "Water"},
    ]))
    assert isinstance(block, DiagramBlock)
    circle, text = block.items
    assert circle["stroke"] == "water"
    assert circle["fill"] == "water"
    assert text["color"] == "water"  # lowercased


def test_junk_colors_dropped_from_items():
    block = parse_block(_diagram([
        {"type": "rect", "x": 10, "y": 10, "w": 60, "h": 30, "stroke": "chartreuse", "fill": 42},
    ]))
    assert isinstance(block, DiagramBlock)
    rect = block.items[0]
    assert "stroke" not in rect
    assert "fill" not in rect


def test_hex_and_none_fill_kept_on_items():
    block = parse_block(_diagram([
        {"type": "circle", "cx": 50, "cy": 50, "r": 20, "stroke": "#5ba3e6", "fill": "none"},
    ]))
    assert isinstance(block, DiagramBlock)
    circle = block.items[0]
    assert circle["stroke"] == "#5ba3e6"
    assert circle["fill"] == "none"


def test_text_block_accepts_role_color():
    block = parse_block({"block": "para", "text": "Water rises.", "color": "water"})
    assert isinstance(block, TextBlock)
    assert block.color == "water"


def test_text_block_rejects_junk_color():
    block = parse_block({"block": "para", "text": "Water rises.", "color": "banana"})
    assert isinstance(block, TextBlock)
    assert block.color is None


# ── Freeform label nudging ────────────────────────────────────────────


def test_nudge_unstacks_coincident_labels():
    items = [
        {"type": "text", "x": 150.0, "y": 100.0, "content": "Aorta", "fontSize": 14.0},
        {"type": "text", "x": 150.0, "y": 100.0, "content": "Atrium", "fontSize": 14.0},
    ]
    _nudge_diagram_labels(items, 300.0, 200.0)
    assert items[0]["y"] == 100.0
    assert items[1]["y"] > items[0]["y"] + 10  # pushed clear of the first


def test_nudge_leaves_separated_labels_alone():
    items = [
        {"type": "text", "x": 60.0, "y": 40.0, "content": "Sun", "fontSize": 14.0},
        {"type": "text", "x": 220.0, "y": 160.0, "content": "Sea", "fontSize": 14.0},
    ]
    _nudge_diagram_labels(items, 300.0, 200.0)
    assert items[0]["y"] == 40.0
    assert items[1]["y"] == 160.0


def test_nudge_applied_during_parse():
    block = parse_block(_diagram([
        {"type": "text", "x": 150, "y": 100, "content": "First label"},
        {"type": "text", "x": 150, "y": 100, "content": "Second label"},
    ]))
    assert isinstance(block, DiagramBlock)
    ys = [item["y"] for item in block.items]
    assert ys[1] > ys[0]


# ── Typed kinds: happy paths ──────────────────────────────────────────


def test_flow_happy_path_with_coercions():
    block = parse_block({
        "block": "diagram",
        "kind": "Flowchart",  # alias + case
        "stages": [
            "Glucose",  # bare string coerced
            {"text": "G6P", "color": "energy"},  # role arrives in `color`
            {"text": "Pyruvate " * 10, "note": "net 2 ATP for the whole cell"},
        ],
        "links": ["hexokinase", "a very long enzyme name that keeps going"],
    })
    assert isinstance(block, DiagramBlock)
    assert block.kind == "flow"
    assert [s["text"] for s in block.stages][:2] == ["Glucose", "G6P"]
    assert block.stages[1]["role"] == "energy"
    assert len(block.stages[2]["text"]) <= 28
    assert len(block.stages[2]["note"]) <= 26
    assert len(block.links) == 2
    assert all(len(link) <= 18 for link in block.links)


def test_cycle_happy_path_and_two_node_retag():
    cycle = parse_block({
        "block": "diagram", "kind": "cycle", "title": "Cardiac Cycle",
        "nodes": [{"text": "Atrial systole", "role": "heat"},
                  {"text": "Ventricular systole"}, {"text": "Diastole", "role": "water"}],
        "links": ["0.1 s", "0.3 s", "0.4 s"],
    })
    assert isinstance(cycle, DiagramBlock)
    assert cycle.kind == "cycle"
    assert cycle.title == "Cardiac Cycle"
    assert len(cycle.nodes) == 3

    retagged = parse_block({
        "block": "diagram", "kind": "cycle",
        "nodes": [{"text": "Inhale"}, {"text": "Exhale"}],
    })
    assert isinstance(retagged, DiagramBlock)
    assert retagged.kind == "flow"
    assert [s["text"] for s in retagged.stages] == ["Inhale", "Exhale"]


def test_axes_synonyms_points_and_marks():
    block = parse_block({
        "block": "diagram", "kind": "graph",
        "x": "time (s)", "y": "velocity (m/s)",
        "curves": [
            {"label": "accelerating", "shape": "exponential", "role": "water"},
            {"label": "junk", "shape": "squiggle"},  # dropped
            {"label": "ball", "points": [[0, 0], [0.5, 1.7], [1.0, 0]]},
        ],
        "marks": [{"x": 1.4, "label": "impact"}],
    })
    assert isinstance(block, DiagramBlock)
    assert block.kind == "axes"
    assert len(block.curves) == 2
    assert block.curves[0]["shape"] == "exp-up"
    assert block.curves[1]["points"][1] == [0.5, 1.0]  # y clamped to 1
    assert block.marks[0]["x"] == 1.0  # clamped


def test_figure_labels_cleaned_and_clamped():
    block = parse_block({
        "block": "diagram", "kind": "anatomy", "width": 300, "height": 240,
        "items": [{"type": "ellipse", "cx": 150, "cy": 120, "rx": 90, "ry": 100, "stroke": "heat"}],
        "labels": [
            {"text": "Right atrium", "x": -40, "y": 80},
            {"text": "Left ventricle that has an extremely long name", "x": 210, "y": 900, "side": "right"},
            {"content": "via content key", "x": 10, "y": 10},
            {"x": 5, "y": 5},  # no text → dropped
        ],
    })
    assert isinstance(block, DiagramBlock)
    assert block.kind == "figure"
    assert len(block.labels) == 3
    assert block.labels[0]["x"] == 0.0  # clamped into the box
    assert block.labels[1]["y"] == 240.0
    assert len(block.labels[1]["text"]) <= 22
    assert block.labels[1]["side"] == "right"


def test_compare_happy_path_and_caps():
    block = parse_block({
        "block": "diagram", "kind": "comparison",
        "columns": [
            {"header": "Ionic bonds are great", "role": "water",
             "rows": ["r1", "r2", "r3", "r4", "r5", "r6"]},
            {"title": "Covalent", "rows": ["electron sharing between the atoms involved"]},
        ],
    })
    assert isinstance(block, DiagramBlock)
    assert block.kind == "compare"
    assert len(block.columns) == 2
    assert len(block.columns[0]["header"]) <= 26
    assert len(block.columns[0]["rows"]) == 4
    assert all(len(r) <= 40 for r in block.columns[1]["rows"])


def test_a_third_column_tightens_every_row_including_the_first_two():
    """The row budget is the COLUMN's share of one fixed band, so adding a third
    column narrows the two already there. Truncating as each column is read —
    the obvious loop — would cap them at the two-column width and let the board
    ellipsise them again in pixels, after the wording was already lost once."""
    row = "electron sharing between two atoms"  # 34 chars: fits 2 columns, not 3
    payload = {
        "block": "diagram", "kind": "compare",
        "columns": [
            {"header": "Ionic", "rows": [row]},
            {"header": "Covalent", "rows": [row]},
        ],
    }
    two = parse_block(payload)
    assert two.columns[0]["rows"] == [row]

    payload["columns"].append({"header": "Metallic", "rows": [row]})
    three = parse_block(payload)
    assert all(len(r) <= 28 for c in three.columns for r in c["rows"])
    assert three.columns[0]["rows"][0].endswith("…")


def test_kind_inferred_when_block_key_missing():
    blocks = parse_blocks({"stages": [{"text": "Egg"}, {"text": "Larva"}, {"text": "Adult"}]})
    assert len(blocks) == 1
    assert isinstance(blocks[0], DiagramBlock)
    assert blocks[0].kind == "flow"


# ── Degradation ladder ────────────────────────────────────────────────


def test_bad_typed_payload_falls_back_to_freeform_items():
    block = parse_block({
        "block": "diagram", "kind": "flow",
        "stages": "not a list",
        "items": [{"type": "circle", "cx": 50, "cy": 50, "r": 20, "stroke": "water"}],
    })
    assert isinstance(block, DiagramBlock)
    assert block.kind is None
    assert len(block.items) == 1


def test_bad_typed_payload_salvages_bullets():
    blocks = parse_blocks({
        "block": "diagram", "kind": "compare",
        "columns": [{"header": "Ionic"}, {"header": "Covalent"}],  # no rows → unusable
    })
    assert len(blocks) == 2
    assert all(isinstance(b, TextBlock) and b.block == "bullet" for b in blocks)
    assert [b.text for b in blocks] == ["Ionic", "Covalent"]


def test_bare_garbage_diagram_still_drops():
    assert parse_blocks({"block": "diagram", "items": "nope"}) == []
    assert parse_blocks({"block": "diagram", "items": [{"type": "alien"}]}) == []


def test_flatten_budgets_count_typed_diagrams_and_salvage_bullets():
    flow = {"block": "diagram", "kind": "flow",
            "stages": [{"text": "A"}, {"text": "B"}]}
    broken = {"block": "diagram", "kind": "compare",
              "columns": [{"header": "Only header"}]}
    data = {
        "title": "Budgets",
        "scenes": [{
            "scene_title": "S",
            "steps": [{"narration": "n", "blocks": [flow, dict(flow), dict(flow), broken]}],
        }],
    }
    result = validate_and_flatten_v2(data)
    blocks = result["steps"][0]["blocks"]
    diagrams = [b for b in blocks if b["block"] == "diagram"]
    bullets = [b for b in blocks if b["block"] == "bullet"]
    assert len(diagrams) == 2  # third flow dropped by diagram budget
    assert bullets and bullets[0]["text"] == "Only header"


def test_typed_dump_round_trips_through_flatten():
    data = {
        "title": "Round trip",
        "scenes": [{
            "scene_title": "S",
            "steps": [{"narration": "n", "blocks": [
                {"block": "heading", "text": "Graphs"},
                {"block": "diagram", "kind": "axes",
                 "x": "t", "y": "v", "curves": [{"shape": "linear-up", "label": "a>0"}]},
            ]}],
        }],
    }
    result = validate_and_flatten_v2(data)
    diagram = result["steps"][0]["blocks"][1]
    assert diagram["kind"] == "axes"
    assert diagram["curves"][0]["shape"] == "linear-up"
    assert diagram["items"] == []


def test_a_crowded_cycle_gets_shorter_node_names():
    """Five or six pills share one circle. At 26 characters each, the circle has
    to grow past the board's full-width band, and the arrows between the pills
    are what gets squeezed out — so the board caps them at 16 (NODE_CHARS in
    compileCycle.ts) and this trims to the same number, so the stored lesson
    says what the board will draw."""
    long_name = "Circular muscle contracts"  # 25 chars
    four = parse_block({
        "block": "diagram", "kind": "cycle",
        "nodes": [{"text": long_name} for _ in range(4)],
    })
    assert all(n["text"] == long_name for n in four.nodes)

    five = parse_block({
        "block": "diagram", "kind": "cycle",
        "nodes": [{"text": long_name} for _ in range(5)],
    })
    assert all(len(n["text"]) <= 16 for n in five.nodes)
    assert five.nodes[0]["text"].endswith("…")
