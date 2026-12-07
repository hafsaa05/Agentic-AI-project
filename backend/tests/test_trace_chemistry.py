"""Balancing chemical equations, computed by code (backend/trace_chemistry).

The run reaches the board without a model's review, so every frame is
replayed here: the numbers written in front of the formulas must give exactly
the atom counts in the table, the table's "=" must be true, and the run must
end on the smallest whole-number coefficients.
"""

import asyncio
import random
import re
import time
from fractions import Fraction

import pytest

from backend import live_glyph, live_trace, trace_chemistry as chem, trace_library

_COEF = re.compile(r"^(\d+(?:/\d+)?)\s?(.*)$")

# Balanced as found in textbooks; the tests strip the numbers and balance again.
KNOWN = [
    "2H2 + O2 -> 2H2O", "4Fe + 3O2 -> 2Fe2O3", "CH4 + 2O2 -> CO2 + 2H2O", "2C2H6 + 7O2 -> 4CO2 + 6H2O",
    "C3H8 + 5O2 -> 3CO2 + 4H2O", "C6H12O6 + 6O2 -> 6CO2 + 6H2O", "N2 + 3H2 -> 2NH3", "2KClO3 -> 2KCl + 3O2",
    "2Na + 2H2O -> 2NaOH + H2", "Pb(NO3)2 + 2KI -> PbI2 + 2KNO3", "2KMnO4 + 16HCl -> 2KCl + 2MnCl2 + 8H2O + 5Cl2",
    "3Cu + 8HNO3 -> 3Cu(NO3)2 + 2NO + 4H2O", "Fe2O3 + 3CO -> 2Fe + 3CO2", "3Ca(OH)2 + 2H3PO4 -> Ca3(PO4)2 + 6H2O",
    "CuSO4.5H2O -> CuSO4 + 5H2O", "4FeS2 + 11O2 -> 2Fe2O3 + 8SO2", "(NH4)2SO4 + 2NaOH -> Na2SO4 + 2NH3 + 2H2O",
    "K2Cr2O7 + 14HCl -> 2KCl + 2CrCl3 + 3Cl2 + 7H2O", "MnO4- + 5Fe2+ + 8H+ -> Mn2+ + 5Fe3+ + 4H2O",
    "Cr2O72- + 6Fe2+ + 14H+ -> 2Cr3+ + 6Fe3+ + 7H2O", "Cu + 2Ag+ -> Cu2+ + 2Ag", "Zn -> Zn2+ + 2e-",
    "2Ca3(PO4)2 + 6SiO2 + 10C -> 6CaSiO3 + 10CO + P4", "2C8H18 + 25O2 -> 16CO2 + 18H2O",
]


def _skeleton(balanced: str, rng: random.Random | None = None) -> tuple[str, list[Fraction]]:
    """The equation without its numbers (species shuffled within each side), and the numbers in that order."""
    sides = []
    want = []
    for part in balanced.split("->"):
        tokens = [t.strip() for t in part.split(" + ")]
        if rng:
            rng.shuffle(tokens)
        bare = []
        for t in tokens:
            found = re.match(r"(\d+)(?=[A-Z(\[e])", t)
            want.append(Fraction(found.group(1)) if found else Fraction(1))
            bare.append(t[found.end():] if found else t)
        sides.append(" + ".join(bare))
    return " -> ".join(sides), want


def _check_every_frame(skeleton: str) -> list[Fraction]:
    raw = chem.balance(skeleton)
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not [p for p in problems if "too thin" not in p], problems
    assert spec["cols"] <= 16 and spec["rows"] <= 10
    assert all(len(s["say"]) <= 118 and "…" not in s["say"] for s in spec["steps"])
    species = chem.parse_equation(skeleton)
    elements = chem._elements(species)
    coef: list[Fraction] = []
    for frame in live_trace.replay(spec):
        coef = []
        for s, sp in enumerate(species):
            text = frame["items"][f"s{s}"]["text"]
            found = _COEF.match(text) if text[0].isdigit() else None
            coef.append(Fraction(found.group(1)) if found else Fraction(1))
            assert (found.group(2) if found else text) == sp.formula
        if not frame["items"]["l0"]["on"]:
            continue
        for j, e in enumerate(elements):
            left = sum((coef[s] * sp.count(e) for s, sp in enumerate(species) if sp.side == 0), Fraction(0))
            right = sum((coef[s] * sp.count(e) for s, sp in enumerate(species) if sp.side == 1), Fraction(0))
            shown = chem._signed if e == chem.CHARGE else chem._n
            assert frame["items"][f"l{j}"]["text"] == shown(left)
            assert frame["items"][f"r{j}"]["text"] == shown(right)
            assert frame["items"][f"q{j}"]["text"] == ("=" if left == right else "≠")
            assert frame["items"][f"l{j}"]["mark"] == ("done" if left == right else "wrong")
    return coef


@pytest.mark.parametrize("balanced", KNOWN)
def test_every_frame_is_true_and_the_run_ends_balanced(balanced):
    skeleton, want = _skeleton(balanced)
    assert _check_every_frame(skeleton) == want


def test_the_order_of_the_formulas_does_not_matter():
    rng = random.Random(4)
    for balanced in KNOWN:
        for _ in range(2):
            skeleton, want = _skeleton(balanced, rng)
            assert _check_every_frame(skeleton) == want, skeleton


@pytest.mark.parametrize("token,formula,atoms,charge", [
    ("H2O", "H₂O", {"H": 2, "O": 1}, 0), ("Ca(OH)2", "Ca(OH)₂", {"Ca": 1, "O": 2, "H": 2}, 0),
    ("Al2(SO4)3", "Al₂(SO₄)₃", {"Al": 2, "S": 3, "O": 12}, 0), ("CuSO4.5H2O", "CuSO₄·5H₂O", {"Cu": 1, "S": 1, "O": 9, "H": 10}, 0),
    ("Fe3+", "Fe³⁺", {"Fe": 1}, 3), ("Fe^3+", "Fe³⁺", {"Fe": 1}, 3), ("Fe³⁺", "Fe³⁺", {"Fe": 1}, 3),
    ("SO42-", "SO₄²⁻", {"S": 1, "O": 4}, -2), ("SO4^2-", "SO₄²⁻", {"S": 1, "O": 4}, -2), ("NH4+", "NH₄⁺", {"N": 1, "H": 4}, 1),
    ("MnO4-", "MnO₄⁻", {"Mn": 1, "O": 4}, -1), ("e-", "e⁻", {}, -1), ("NaCl(aq)", "NaCl", {"Na": 1, "Cl": 1}, 0),
    ("C₆H₁₂O₆", "C₆H₁₂O₆", {"C": 6, "H": 12, "O": 6}, 0), ("[Cu(NH3)4]2+", "[Cu(NH₃)₄]²⁺", {"Cu": 1, "N": 4, "H": 12}, 2),
])
def test_formulas_are_read_as_written(token, formula, atoms, charge):
    sp = chem.read_species(token)
    assert (sp.formula, sp.atoms, sp.charge) == (formula, atoms, charge)


@pytest.mark.parametrize("equation,reason", [
    ("H2 + O2 -> H2O2 + N2", "N appears only on the right"),
    ("MnO4- + H2O2 + H+ -> Mn2+ + O2 + H2O", "more than one way"),
    ("H2O -> H2O", "on both sides"),
    ("Fe + O2", "one arrow"),
    ("Xx + O2 -> XxO", "not an element"),
])
def test_what_cannot_be_balanced_says_why(equation, reason):
    with pytest.raises(chem.ChemError, match=reason):
        chem.balance(equation)


def test_fractions_are_cleared_at_the_end():
    says = [s["say"] for s in chem.balance("C2H6 + O2 -> CO2 + H2O")["steps"]]
    assert any("7/2 O₂" in s for s in says)
    assert any("multiply every one by 2" in s for s in says)
    assert says[-1].startswith("Balanced: 2C₂H₆ + 7O₂ → 4CO₂ + 6H₂O.")


def test_an_lcm_start_avoids_the_fraction_when_it_can():
    says = [s["say"] for s in chem.balance("Fe + O2 -> Fe2O3")["steps"]]
    assert says[1] == "Start with O: 2 in O₂, 3 in Fe₂O₃. Their LCM is 6, so write 3O₂ and 2Fe₂O₃."
    assert not any("/" in s for s in says)


def test_inspection_that_gets_stuck_says_so_and_uses_a_trial():
    says = [s["say"] for s in chem.balance("Cu + HNO3 -> Cu(NO3)2 + NO + H2O")["steps"]]
    assert any(s.startswith("Inspection is stuck") and "By trial" in s for s in says)


def test_every_new_number_flies_up_from_the_table_and_lands_in_front_of_its_formula():
    raw = chem.balance("H2 + O2 -> H2O")
    items = {it["id"]: it for it in raw["items"]}
    chips = [k for k in items if k.startswith("c")]
    assert chips
    for k in chips:
        rises = next(s for s in raw["steps"] if k in s.get("show", []))
        lands = next(s for s in raw["steps"] if k in s.get("hide", []))
        assert items[k]["at"][1] >= 3                    # starts on a row of the table
        assert rises["move"][k][1] == 0                  # rises above the equation
        assert lands["move"][k][1] == 1 and lands.get("set")    # drops into it as it is written


def test_ions_balance_their_charge_too():
    raw = chem.balance("Cu + Ag+ -> Cu2+ + Ag")
    assert any(it["text"] == "charge" for it in raw["items"])
    assert raw["steps"][-1]["say"].startswith("Balanced: Cu + 2Ag⁺ → Cu²⁺ + 2Ag.")


def test_numbers_the_learner_wrote_are_checked_first():
    right = [s["say"] for s in chem.balance("2H2 + O2 -> 2H2O")["steps"]]
    assert right[-1].startswith("It is balanced: 2H₂ + O₂ → 2H₂O.")
    doubled = [s["say"] for s in chem.balance("4H2 + 2O2 -> 4H2O")["steps"]]
    assert any("divides by 2" in s for s in doubled)
    wrong = [s["say"] for s in chem.balance("H2 + O2 -> 2H2O")["steps"]]
    assert any("do not balance it" in s for s in wrong)
    assert wrong[-1].startswith("Balanced: 2H₂ + O₂ → 2H₂O.")


@pytest.mark.parametrize("topic,caption,final", [
    ("Fe + O2 -> Fe2O3", "Balance Fe + O₂ → Fe₂O₃", "4Fe + 3O₂ → 2Fe₂O₃"),
    ("balance this: H2+O2=H2O", "Balance H₂ + O₂ → H₂O", "2H₂ + O₂ → 2H₂O"),
    ("Balance Fe + O₂ → Fe₂O₃ please.", "Balance Fe + O₂ → Fe₂O₃", "4Fe + 3O₂ → 2Fe₂O₃"),
    ("balance hydrogen + oxygen -> water", "hydrogen + oxygen → water", "2H₂ + O₂ → 2H₂O"),
    ("magnesium + hydrochloric acid -> magnesium chloride + hydrogen",
     "magnesium + hydrochloric acid → magnesium chloride + hydrogen", "Mg + 2HCl → MgCl₂ + H₂"),
    ("balance the equation for photosynthesis", "Photosynthesis: CO₂ + H₂O → C₆H₁₂O₆ + O₂", "6CO₂ + 6H₂O → C₆H₁₂O₆ + 6O₂"),
    ("chemical equation for rusting of iron", "Rusting: Fe + O₂ → Fe₂O₃", "4Fe + 3O₂ → 2Fe₂O₃"),
    ("how to balance chemical equations", "Burning methane: CH₄ + O₂ → CO₂ + H₂O", "CH₄ + 2O₂ → CO₂ + 2H₂O"),
    ("balance Fe3+ + e- -> Fe2+", "Balance Fe³⁺ + e⁻ → Fe²⁺", "Fe³⁺ + e⁻ → Fe²⁺"),
    ("aluminium reacts with oxygen to form aluminium oxide, balance it", "aluminium + oxygen → aluminium oxide",
     "4Al + 3O₂ → 2Al₂O₃"),
    ("magnesium burns in oxygen to form magnesium oxide", "magnesium + oxygen → magnesium oxide", "2Mg + O₂ → 2MgO"),
    ("sodium and chlorine form sodium chloride", "sodium + chlorine → sodium chloride", "2Na + Cl₂ → 2NaCl"),
    ("zinc reacts with hydrochloric acid to give zinc chloride and hydrogen",
     "zinc + hydrochloric acid → zinc chloride + hydrogen", "Zn + 2HCl → ZnCl₂ + H₂"),
])
def test_questions_find_their_equation(topic, caption, final):
    raw = chem.match(topic)
    assert raw["caption"] == caption
    assert final in raw["steps"][-1]["say"]
    assert trace_library.match(topic)["name"] == "balance_equation"


@pytest.mark.parametrize("topic", [
    "photosynthesis", "solve 2x + 3 = 11", "x^2 - 5x + 6 = 0", "1/2 + 1/3", "345 + 278", "bfs from A on A-B, B-C",
    "how many moles of water from 4 g of hydrogen", "oxidation number of Mn in KMnO4", "ionic bonding in NaCl",
    "the heart", "balance sheet of a company", "A + B -> C", "how water forms clouds", "iron and sulfur form a mixture",
    "the heart and lungs make blood", "what forms when methane burns",
])
def test_other_questions_are_left_alone(topic):
    assert chem.match(topic) is None


def test_a_chemistry_question_costs_no_model_call(monkeypatch):
    async def never(*_a, **_k):
        raise AssertionError("the model was asked")

    monkeypatch.setattr(live_glyph, "_ask", never)
    spec = asyncio.run(live_glyph.draw_live(None, "balance KMnO4 + HCl -> KCl + MnCl2 + H2O + Cl2", [],
                                            deadline=time.monotonic() + 30))
    assert spec["kind"] == "trace" and spec["name"] == "live_balance_equation"
