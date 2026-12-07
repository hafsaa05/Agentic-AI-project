"""Working a formula out: the board does the arithmetic, one operation a line."""

import math

import pytest

from backend import live_trace, trace_formula, trace_tools

PENDULUM = {"result": "T", "expression": "2*pi*sqrt(L/g)", "values": {"L": "0.5 m", "g": "9.81 m/s^2"}, "unit": "s"}


def _run(args: dict) -> dict:
    raw = trace_tools.call("formula", args)
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None
    assert not any("on top of each other" in p for p in problems), problems
    return raw


def _said(raw: dict) -> list[str]:
    return [s["say"] for s in raw["steps"]]


def test_the_period_of_a_pendulum_is_worked_out_innermost_first():
    said = _said(_run(PENDULUM))
    assert said[0] == "The formula: T = 2 × π × √(L ÷ g)."
    assert said[1] == "What we know: L = 0.5 m and g = 9.81 m/s^2."
    assert "0.5 ÷ 9.81 = 0.05097" in said[3] and "√(0.05097) = 0.2258" in said[4]
    assert said[-1] == "So T = 1.419 s."
    assert abs(2 * math.pi * math.sqrt(0.5 / 9.81) - 1.419) < 0.001


@pytest.mark.parametrize("args, answer", [
    ({"result": "KE", "expression": "1/2 m v^2", "values": {"m": "2 kg", "v": "3 m/s"}, "unit": "J"}, "KE = 9 J"),
    ({"result": "I", "expression": "P × r × t ÷ 100", "values": {"P": 5000, "r": 8, "t": 3}, "unit": "Rs"}, "I = 1200 Rs"),
    ({"result": "A", "expression": "π r²", "values": {"r": "7 cm"}, "unit": "cm²"}, "A = 153.9 cm²"),
    ({"result": "pH", "expression": "-log(H)", "values": {"H": "1 x 10^-3 mol/L"}}, "pH = 3"),
    ({"result": "E", "expression": "E = m c^2", "values": {"m": "2 x 10^-3 kg", "c": "3 x 10^8 m/s"}, "unit": "J"},
     "E = 1.8 × 10¹⁴ J"),
    ({"result": "v", "expression": "u + a t", "values": {"u": "5 m/s", "a": "2 m/s^2", "t": "4 s"}, "unit": "m/s"},
     "v = 13 m/s"),
])
def test_formulas_as_a_textbook_writes_them_are_read_and_computed(args, answer):
    assert _said(_run(args))[-1] == f"So {answer}."


def test_four_long_values_and_powers_of_ten_still_fit_the_board():
    raw = _run({"result": "F", "expression": "G*m1*m2/r^2", "unit": "N",
                "values": {"G": "6.67 x 10^-11", "m1": "5.97 x 10^24", "m2": 70, "r": "6.37 x 10^6"}})
    texts = [it["text"] for it in raw["items"]]
    assert "(6.37 × 10⁶)² = 4.058 × 10¹³" in texts            # the whole number is squared
    assert all(len(t) <= 34 for t in texts)
    assert _said(raw)[-1].startswith("So F = 686.")


@pytest.mark.parametrize("args, why", [
    ({**PENDULUM, "values": {"L": 0.5}}, 'uses "g"'),
    ({**PENDULUM, "expression": "__import__('os').system('x')"}, "arithmetic"),
    ({**PENDULUM, "expression": "L.real"}, "arithmetic"),
    ({**PENDULUM, "values": {"L": 0.5, "g": 0}}, "divide by zero"),
    ({**PENDULUM, "values": {"L": -1, "g": 9.81}}, "cannot be worked out"),
    ({**PENDULUM, "values": {"L": "half a metre", "g": 9.81}}, "must start with a number"),
    ({**PENDULUM, "values": {"L": 0.5, "g": 9.81, "m": 2}}, "does not use"),
    ({**PENDULUM, "values": {}}, "values"),
])
def test_what_cannot_be_worked_is_refused_with_the_reason(args, why):
    with pytest.raises(trace_tools.ToolError) as refused:
        trace_tools.call("formula", args)
    assert why in str(refused.value)


def test_numbers_are_written_as_a_teacher_writes_them():
    assert trace_formula.fmt(1200.0) == "1200" and trace_formula.fmt(0.050968) == "0.05097"
    assert trace_formula.fmt(3e8) == "3 × 10⁸" and trace_formula.fmt(-3.0) == "−3"
    assert trace_formula.fmt(6.67e-11) == "6.67 × 10⁻¹¹"


def test_a_formula_with_the_numbers_already_in_it_is_still_worked_out():
    raw = _run({"result": "KE", "expression": "0.5*60*5^2", "values": {}, "unit": "J"})
    said = _said(raw)
    assert said[0] == "The formula: KE = 0.5 × 60 × 5²."
    assert said[1].startswith("First: 0.5 × 60 = 30") and said[-1] == "So KE = 750 J."
