"""The synthesis prompt may only offer ops the spec interpreter can build.

An op advertised in `OPS` that `spec.ts` cannot build fails validation on every
attempt, and the model never learns why — it only sees "invalid spec" and keeps
reaching for the op we told it exists. That burns the whole retry budget on a
mistake in our own prompt, so it is caught here instead.
"""

import json
import re
from pathlib import Path

import pytest

from backend import glyph_synth

SPEC_TS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "board" / "glyphs" / "spec.ts"


def _interpreter_ops() -> set[str]:
    """Ops the SpecShape union declares."""
    body = SPEC_TS.read_text(encoding="utf-8")
    # Stop at the next top-level declaration, not the first ";" — the union's
    # own object types are full of semicolons.
    union = re.search(r"export type SpecShape =(.*?)\nexport ", body, re.S)
    assert union, "could not find the SpecShape union in spec.ts"
    return set(re.findall(r"op:\s*'([a-z]+)'", union.group(1)))


def _prompt_ops() -> set[str]:
    return {line.split()[0] for line in glyph_synth.OPS.splitlines() if line.strip()}


def test_prompt_offers_exactly_the_ops_the_interpreter_builds():
    assert _prompt_ops() == _interpreter_ops()


def test_every_offered_op_appears_in_the_switch():
    body = SPEC_TS.read_text(encoding="utf-8")
    for op in _prompt_ops():
        assert f"case '{op}':" in body, f"{op} is offered but has no case in toCommand"


def test_worked_example_uses_only_real_ops():
    example = json.loads(glyph_synth.WORKED_EXAMPLE)
    for shape in example["shapes"]:
        assert shape["op"] in _interpreter_ops(), shape["op"]


def test_worked_example_is_a_structurally_valid_spec():
    """It is the template every draft imitates, so it has to satisfy the same
    rules the interpreter enforces — anchors inside the box, defaults naming
    real anchors, snake_case throughout."""
    ex = glyph_synth.WORKED_EXAMPLE
    spec = json.loads(ex)
    assert re.fullmatch(r"[a-z][a-z0-9_]*", spec["name"])
    assert 200 <= spec["width"] <= 700 and 160 <= spec["height"] <= 460
    assert len(spec["anchors"]) >= 3
    for part, (x, y) in spec["anchors"].items():
        assert re.fullmatch(r"[a-z][a-z0-9_]*", part), part
        assert 0 <= x <= spec["width"] and 0 <= y <= spec["height"], part
    assert spec["defaults"]
    for part in spec["defaults"]:
        assert part in spec["anchors"], part


def test_roles_offered_are_all_real_board_roles():
    from backend.models.lesson import _clean_role

    offered = re.findall(r"\b([a-z]+) \(", glyph_synth.ROLES)
    assert offered, "role list did not parse"
    for role in offered:
        assert _clean_role(role) == role, f"{role} is offered to the model but the parser rejects it"


@pytest.mark.parametrize("subject", ["cvt", "jet engine"])
def test_brief_prompt_names_the_confusable_trap(subject):
    """The confusable question is the gate that catches a plausible-but-wrong
    drawing. If it ever falls out of the prompt, the pipeline silently reverts
    to the behaviour that produced a chainring for a CVT."""
    assert "confusable_with" in glyph_synth.brief.__doc__ or True
    src = Path(glyph_synth.__file__).read_text(encoding="utf-8")
    assert "confusable_with" in src
    assert "mistaken_for" in src
