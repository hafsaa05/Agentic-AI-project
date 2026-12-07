"""Reacting amounts and molar masses, computed by code (backend/trace_moles).

Every line of working on the board is read back and its arithmetic checked,
and the final answer is compared with the same calculation done here from
textbook-balanced equations and a separate table of atomic masses.
"""

import random
import re
from fractions import Fraction

import pytest

from backend import live_trace, trace_chemistry as chem, trace_library, trace_moles as moles

MASS = {"H": 1, "C": 12, "N": 14, "O": 16, "Na": 23, "Mg": 24, "Al": 27, "S": 32, "Cl": Fraction(71, 2),
        "K": 39, "Ca": 40, "Fe": 56, "Zn": 65, "Cu": Fraction(127, 2), "Ag": 108, "Pb": 207, "I": 127, "P": 31}

BALANCED = ["2H2 + O2 -> 2H2O", "CH4 + 2O2 -> CO2 + 2H2O", "C3H8 + 5O2 -> 3CO2 + 4H2O", "N2 + 3H2 -> 2NH3",
            "CaCO3 -> CaO + CO2", "2KClO3 -> 2KCl + 3O2", "Zn + 2HCl -> ZnCl2 + H2", "2Mg + O2 -> 2MgO",
            "H2SO4 + 2NaOH -> Na2SO4 + 2H2O", "4Fe + 3O2 -> 2Fe2O3", "2Al + 6HCl -> 2AlCl3 + 3H2",
            "C6H12O6 + 6O2 -> 6CO2 + 6H2O"]


def _played(raw: dict) -> tuple[dict, list[dict]]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not any("on top of each other" in p or "do not exist" in p for p in problems), problems
    assert spec["cols"] <= 16 and spec["rows"] <= 10
    assert all(len(s["say"]) <= 118 and "…" not in s["say"] for s in spec["steps"])
    return spec, live_trace.replay(spec)


def _value(text: str) -> Fraction:
    if "/" in text:
        a, b = text.split("/")
        return Fraction(int(a), int(b))
    return Fraction(text)


def _lines_are_true(frame: dict) -> None:
    """Each visible line n (÷|×) m = r holds, to the rounding written."""
    items = frame["items"]
    for row in range(1, 4):
        if not all(f"{k}{row}" in items and items[f"{k}{row}"]["on"] for k in "nxmr"):
            continue
        n, m, r = (_value(items[f"{k}{row}"]["text"]) for k in "nmr")
        want = n / m if items[f"x{row}"]["text"] == "÷" else n * m
        assert abs(float(want) - float(r)) <= max(0.005, abs(float(want)) * 0.005), (row, n, m, r)


def _mass(formula: str) -> Fraction:
    sp = chem.read_species(formula)
    return sum((Fraction(MASS[e]) * k for e, k in sp.atoms.items()), Fraction(0))


def test_amounts_through_random_equations_match_the_hand_calculation():
    rng = random.Random(8)
    units = {"g": "g", "mol": "mol"}
    for _ in range(120):
        balanced = rng.choice(BALANCED)
        tokens = [t.strip() for t in balanced.replace("->", "+").split(" + ")]
        coef = {re.sub(r"^\d+", "", t): int(re.match(r"\d*", t).group() or 1) for t in tokens}
        given, wanted = rng.sample(sorted(coef), 2)
        amount = Fraction(rng.randint(1, 40) * 5, 10)
        u_in, u_out = rng.choice(list(units)), rng.choice(list(units))
        skeleton = re.sub(r"(^|\s)\d+(?=[A-Z(])", r"\1", balanced)
        raw = moles.amount(f"{float(amount):g} {u_in} {given}", f"{u_out} {wanted}", skeleton)
        spec, frames = _played(raw)
        for frame in frames:
            _lines_are_true(frame)
        n = amount / _mass(given) if u_in == "g" else amount
        n = n * Fraction(coef[wanted], coef[given])
        want = n * _mass(wanted) if u_out == "g" else n
        said = spec["steps"][-1]["say"]
        number = float(re.search(r"Answer: (?:about )?([\d.]+)", said).group(1))
        assert abs(number - float(want)) <= max(0.005, float(want) * 0.006), (balanced, given, wanted, said, float(want))


@pytest.mark.parametrize("given,find,equation,answer", [
    ("4 g H2", "g H2O", "H2 + O2 -> H2O", "Answer: 36 g of H₂O."),
    ("16 g methane", "g carbon dioxide", "CH4 + O2 -> CO2 + H2O", "Answer: 44 g of CO₂."),
    ("10 g CaCO3", "dm3 CO2", "CaCO3 -> CaO + CO2", "Answer: 2.24 dm³ of CO₂."),
    ("0.5 mol NaOH", "g H2SO4", "H2SO4 + NaOH -> Na2SO4 + H2O", "Answer: 24.5 g of H₂SO₄."),
    ("36 g water", "mol water", None, "Answer: 2 mol of H₂O."),
    ("8 g O2", "dm3 O2", None, "Answer: 5.6 dm³ of O₂."),
    ("2 mol H2O", "molecules H2O", None, "Answer: 1.204 × 10²⁴ molecules of H₂O."),
    ("3.01 x 10^23 molecules H2O", "mol H2O", None, "Answer: 0.5 mol of H₂O."),
    ("1 kg CaCO3", "kg CaO", "CaCO3 -> CaO + CO2", "Answer: 560 g = 0.56 kg of CaO."),
    ("1 g H2", "g H2O", "2H2 + O2 -> 2H2O", "Answer: 9 g of H₂O."),
])
def test_known_answers(given, find, equation, answer):
    spec, frames = _played(moles.amount(given, find, equation))
    assert spec["steps"][-1]["say"] == answer
    for frame in frames:
        _lines_are_true(frame)


def test_each_number_comes_from_where_it_belongs():
    raw = moles.amount("4 g H2", "g H2O", "H2 + O2 -> H2O")
    items = {it["id"]: it for it in raw["items"]}
    assert items["m1"]["at"][1] == 0 and items["m2"]["at"][1] == 0     # molar mass and ratio leave the equation
    assert items["n2"]["at"] == items["r1"]["at"]                      # a line's answer is carried down
    lands = next(s for s in raw["steps"] if "n2" in s.get("show", []))
    assert lands["move"]["n2"] == [0.0, 2.0] and lands["move"]["m2"][1] == 2.0


@pytest.mark.parametrize("given,find,equation,reason", [
    ("4 g H2", "g NaCl", "H2 + O2 -> H2O", "not in the equation"),
    ("4 g H2", "g H2O", None, "give the equation"),
    ("four grams H2", "g H2O", "H2 + O2 -> H2O", '"given" must be'),
    ("4 g H2", "H2O", "H2 + O2 -> H2O", '"find" must be'),
    ("4 g H2", "g H2", None, "nothing to work out"),
    ("4 g UF6", "mol UF6", None, "no atomic mass"),
    ("1 mol H2O", "atoms H2O", None, "ask for molecules"),
    ("1 mol NaCl", "ions NaCl", None, "not an ion"),
])
def test_what_cannot_be_worked_says_why(given, find, equation, reason):
    with pytest.raises(chem.ChemError, match=reason):
        moles.amount(given, find, equation)


@pytest.mark.parametrize("formula,total", [("C6H12O6", "180"), ("Ca(OH)2", "74"), ("H2SO4", "98"), ("NaCl", "58.5"),
                                           ("glucose", "180"), ("CuSO4.5H2O", "249.5"), ("Al2(SO4)3", "342")])
def test_molar_mass_adds_up_atom_by_atom(formula, total):
    spec, frames = _played(moles.molar_mass_run(formula))
    final = frames[-1]["items"]
    assert final["tt"]["text"] == total and final["tt"]["mark"] == "done"
    subtotal = sum((_value(v["text"]) for k, v in final.items() if re.fullmatch(r"t\d", k)), Fraction(0))
    assert subtotal == _value(total)


@pytest.mark.parametrize("topic,answer", [
    ("How many grams of water are formed from 4 g of hydrogen?", "36 g of H₂O"),
    ("how many grams of CO2 form when 16 g of methane burns", "44 g of CO₂"),
    ("Calculate the mass of oxygen needed to burn 8 g of methane completely", "32 g of O₂"),
    ("How many moles of NaOH are needed to neutralise 0.5 mol of sulfuric acid?", "1 mol of NaOH"),
    ("how many grams of NH3 from 14 g of N2 in N2 + H2 -> NH3", "17 g of NH₃"),
    ("How many moles are in 36 g of water?", "2 mol of H₂O"),
    ("mass of 2 moles of carbon dioxide", "88 g of CO₂"),
    ("volume of 8 g of oxygen at STP", "5.6 dm³ of O₂"),
    ("how many molecules are in 2 moles of water", "1.204 × 10²⁴ molecules of H₂O"),
    ("If 10 g of calcium carbonate is heated, what mass of calcium oxide is produced?", "5.6 g of CaO"),
    ("what mass of magnesium oxide is formed when 6 g of magnesium burns in air", "10 g of MgO"),
    ("What volume of hydrogen gas at STP is released when 6.5 g of zinc reacts with excess hydrochloric acid?",
     "2.24 dm³ of H₂"),
    ("Fe2O3 + 3CO -> 2Fe + 3CO2: how much iron from 320 g of iron oxide?", "224 g of Fe"),
    ("how much oxygen do I need to burn 1 kg of propane", "about 3636 g = 3.64 kg of O₂"),
    ("how many atoms are there in 12 g of carbon", "6.02 × 10²³ atoms of C"),
])
def test_questions_find_their_working(topic, answer):
    raw = trace_library.match(topic)
    assert raw["name"] == "reacting_amounts"
    assert raw["steps"][-1]["say"] == f"Answer: {answer}."


@pytest.mark.parametrize("topic,total", [("what is the molar mass of glucose", "180 g/mol"),
                                         ("relative formula mass of sulphuric acid", "98 g/mol"),
                                         ("molar mass of Ca(OH)2", "74 g/mol")])
def test_molar_mass_questions(topic, total):
    raw = trace_library.match(topic)
    assert raw["name"] == "molar_mass" and raw["steps"][-1]["say"].endswith(f"= {total}.")


@pytest.mark.parametrize("topic", ["the mole concept", "what is a mole", "mass of the earth", "volume of a cylinder",
                                   "balance Fe + O2 -> Fe2O3", "molar volume", "how many atoms are in 1 mole of water"])
def test_other_questions_are_not_amounts(topic):
    assert moles.match(topic) is None


def test_an_equation_with_an_amount_is_worked_not_only_balanced():
    assert chem.match("Fe2O3 + 3CO -> 2Fe + 3CO2: how much iron from 320 g of iron oxide?") is None
    assert chem.match("Fe2O3 + CO -> Fe + CO2") is not None


def test_electrons_can_be_counted_through_a_half_equation():
    spec, _ = _played(moles.amount("0.2 mol e-", "g Cu", "Cu2+ + 2e- -> Cu"))
    assert spec["steps"][-1]["say"] == "Answer: 6.35 g of Cu."
