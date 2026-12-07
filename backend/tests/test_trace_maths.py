"""Arithmetic dry runs computed by code (backend/trace_maths).

They reach the board without a model's review, so each is replayed here and
the final board is compared with the answer worked out independently.
"""

import math
import random
import re
from fractions import Fraction

import pytest

from backend import live_trace, trace_library, trace_maths


def _played(raw: dict) -> tuple[dict, dict]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not any("on top of each other" in p or "do not exist" in p for p in problems), problems
    final = live_trace.replay(spec)[-1]["items"]
    assert any(v["on"] and v["mark"] == "done" for v in final.values())
    assert all(len(s["say"]) <= 120 and "…" not in s["say"] for s in spec["steps"]), [s["say"] for s in spec["steps"]]
    return spec, final


def _shown(final: dict) -> list[str]:
    return [v["text"] for v in final.values() if v["on"]]


def test_hcf_matches_euclid_on_many_pairs():
    rng = random.Random(3)
    pairs = [(48, 18), (18, 48), (17, 5), (100, 75), (1071, 462)] + [(rng.randint(2, 400), rng.randint(2, 400)) for _ in range(60)]
    for a, b in pairs:
        raw = trace_maths.hcf(a, b)
        if raw is None:
            continue                    # equal numbers or too long a run: the model's
        _, final = _played(raw)
        assert f"HCF = {math.gcd(a, b)}" in _shown(final), (a, b)


def test_every_line_of_the_hcf_working_is_true():
    spec, final = _played(trace_maths.hcf(1071, 462))
    rows: dict[float, dict[float, str]] = {}
    for v in final.values():
        if v["on"] and v["text"].isdigit():
            rows.setdefault(v["at"][1], {})[v["at"][0]] = v["text"]
    assert len(rows) == 3
    for row in rows.values():           # dividend = divisor × times + remainder
        assert int(row[0.0]) == int(row[2.0]) * int(row[4.0]) + int(row[6.0])


def test_lcm_is_the_product_over_the_hcf():
    _, final = _played(trace_maths.hcf(12, 18, want_lcm=True))
    assert "LCM = 18 × 12 ÷ 6 = 36" in _shown(final)


def test_prime_factors_multiply_back():
    for n in [84, 60, 12, 360, 221, 98, 1001, 64, 9999, 15]:
        raw = trace_maths.prime_factors(n)
        if raw is None:
            continue
        spec, final = _played(raw)
        primes = [int(v["text"]) for k, v in final.items() if k.startswith("d")]
        assert math.prod(primes) == n and primes == sorted(primes), (n, primes)
        assert all(all(p % d for d in range(2, p)) for p in primes)
    assert trace_maths.prime_factors(97) is None      # a prime has no ladder


def test_binary_matches_bin():
    for n in list(range(2, 40)) + [100, 128, 200, 255]:
        spec, final = _played(trace_maths.to_binary(n))
        bits = [(v["at"][0], v["text"]) for k, v in final.items() if re.fullmatch(r"b\d+", k)]
        assert "".join(t for _, t in sorted(bits)) == bin(n)[2:], n
    assert trace_maths.to_binary(256) is None


@pytest.mark.parametrize("text,roots", [
    ("solve x^2 - 5x + 6 = 0", [2, 3]), ("2x² + 7x + 3 = 0", [-3, Fraction(-1, 2)]),
    ("6x^2 - x - 2 = 0", [Fraction(-1, 2), Fraction(2, 3)]), ("x^2 = 5x - 6", [2, 3]),
    ("x^2 - 9 = 0", [-3, 3]), ("3x^2 - 12x = 0", [0, 4]), ("x^2 - 6x + 9 = 0", [3]),
    ("-x^2 + 4 = 0", [-2, 2]), ("2x^2 - 8 = 0", [-2, 2]), ("y^2 + 7y + 12 = 0", [-4, -3]),
])
def test_quadratics_end_on_the_right_roots(text, roots):
    spec, final = _played(trace_maths.quadratic(text))
    x = "y" if "y" in text else "x"
    def written(r):
        r = Fraction(r)
        return (str(r.numerator) if r.denominator == 1 else f"{r.numerator}/{r.denominator}").replace("-", "−")
    answer = "  or  ".join(f"{x} = {written(r)}" for r in roots)
    done = [v["text"] for v in final.values() if v["on"] and v["mark"] == "done"]
    assert " ".join(answer.split()) in [" ".join(t.split()) for t in done], (text, done)


def test_factorised_brackets_expand_back_on_random_quadratics():
    """Whatever brackets the board ends on must multiply out to the equation."""
    rng = random.Random(11)
    for _ in range(150):
        m1, m2 = rng.randint(1, 4), rng.randint(1, 4)
        k1, k2 = rng.randint(-9, 9), rng.randint(-9, 9)
        a, b, c = m1 * m2, m1 * k2 + m2 * k1, k1 * k2
        raw = trace_maths.quadratic(f"{a}x^2 + {b}x + {c} = 0".replace("+ -", "- "))
        if raw is None:
            continue
        spec, final = _played(raw)
        want = sorted({Fraction(-k1, m1), Fraction(-k2, m2)})
        done = " ".join(v["text"] for v in final.values() if v["on"] and v["mark"] == "done")
        for r in want:
            shown = (str(r.numerator) if r.denominator == 1 else f"{r.numerator}/{r.denominator}").replace("-", "−")
            assert f"x = {shown}" in done, ((a, b, c), done)


@pytest.mark.parametrize("text,ending", [
    ("x^2 + 2x + 5 = 0", "No real roots"), ("x^2 + x - 1 = 0", "x ≈ 0.62  or  x ≈ −1.62"),
])
def test_quadratics_without_whole_brackets_use_the_formula(text, ending):
    _, final = _played(trace_maths.quadratic(text))
    assert " ".join(ending.split()) in [" ".join(t.split()) for t in _shown(final)]


@pytest.mark.parametrize("text", ["x^3 - 1 = 0", "y = x^2 + 2", "x^2 + 4x + 4 = 0 by completing the square",
                                  "2x + 3 = 11", "x^2 - 5x + 6", "(x - 2)(x - 3) = 0", "x^2 + 1.5x = 0"])
def test_what_is_not_a_plain_quadratic_is_left_alone(text):
    assert trace_maths.quadratic(text) is None


@pytest.mark.parametrize("topic,name", [
    ("find the HCF of 48 and 18", "hcf_by_division"), ("lcm of 4 and 6", "hcf_by_division"),
    ("prime factorization of 84", "prime_factorisation"), ("convert 13 to binary", "decimal_to_binary"),
    ("solve x^2 - 5x + 6 = 0", "quadratic_equation"), ("solve 2x + 3 = 11", "linear_equation"),
    ("binary search", "binary_search"),
])
def test_the_library_picks_the_run_the_question_names(topic, name):
    assert trace_library.match(topic)["name"] == name


@pytest.mark.parametrize("topic", ["LCM of 12, 18 and 24", "binary to decimal 1101",
                                   "what is a prime number", "quadratic formula", "prime factorisation of 97"])
def test_near_misses_still_go_to_the_model(topic):
    assert trace_library.match(topic) is None


def test_binary_addition_is_its_own_run_not_a_conversion():
    # Column addition in base 2 (backend/trace_columns), not decimal-to-binary.
    assert trace_library.match("binary addition 1011 + 110")["name"] == "binary_addition"


def test_long_division_writes_the_true_quotient_and_remainder():
    rng = random.Random(5)
    cases = [(847, 7), (156, 12), (816, 8), (1000, 8), (9, 4), (99999, 2)]
    cases += [(rng.randint(10, 9999), rng.randint(2, 30)) for _ in range(300)]
    for a, b in cases:
        raw = trace_maths.long_division(a, b)
        if raw is None:
            continue                    # more working than a board holds: the model's
        spec, final = _played(raw)
        on = [v for v in final.values() if v["on"] and v["text"].isdigit()]
        top = "".join(v["text"] for v in sorted((v for v in on if v["at"][1] == 0), key=lambda v: v["at"][0]))
        bottom = max(v["at"][1] for v in on)
        left = "".join(v["text"] for v in sorted((v for v in on if v["at"][1] == bottom), key=lambda v: v["at"][0]))
        assert (int(top), int(left)) == divmod(a, b), (a, b, top, left)
        # The dividend is still written where it started: digits come down as copies.
        assert "".join(final[f"n{i}"]["text"] for i in range(len(str(a)))) == str(a)
        assert all(final[f"n{i}"]["at"][1] == 1 for i in range(len(str(a))))


@pytest.mark.parametrize("topic,caption", [
    ("long division 156 divided by 12", "Long division: 156 ÷ 12"), ("divide 847 by 7", "Long division: 847 ÷ 7"),
    ("847 ÷ 7", "Long division: 847 ÷ 7"), ("long division", "Long division: 156 ÷ 12"),
])
def test_division_questions_use_their_own_numbers(topic, caption):
    assert trace_library.match(topic)["caption"] == caption


@pytest.mark.parametrize("topic", ["cell division", "polynomial long division", "divide 3.5 by 7", "division of labour",
                                   "divide x^2 by x", "binary division"])
def test_other_kinds_of_division_are_left_alone(topic):
    assert trace_library.match(topic) is None
