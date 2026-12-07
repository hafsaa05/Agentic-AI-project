"""Dynamic programming tables computed by code (backend/trace_dp).

Every cell on the board is compared with the same table computed here, the
cells lit as sources are the ones the rule really uses, and the traced-back
answer (items taken, common letters, coins) is checked to be a real answer.
"""

import itertools
import random
import re

import pytest

from backend import live_trace, trace_dp as dp, trace_library


def _played(raw: dict) -> tuple[dict, list[dict]]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not [p for p in problems if "too thin" not in p], problems
    assert spec["cols"] <= 16 and spec["rows"] <= 10
    assert all(len(s["say"]) <= 118 and "…" not in s["say"] for s in spec["steps"])
    return spec, live_trace.replay(spec)


def _best_knapsack(items, cap):
    best = 0
    for r in range(len(items) + 1):
        for pick in itertools.combinations(items, r):
            if sum(w for w, _ in pick) <= cap:
                best = max(best, sum(v for _, v in pick))
    return best


def _lcs_length(a, b):
    best = 0
    for r in range(1, len(a) + 1):
        for idx in itertools.combinations(range(len(a)), r):
            sub = "".join(a[i] for i in idx)
            it = iter(b)
            if all(ch in it for ch in sub):
                best = max(best, r)
    return best


def _is_subsequence(word, of):
    it = iter(of)
    return all(ch in it for ch in word)


def test_knapsack_matches_brute_force_and_traces_back_a_real_choice():
    rng = random.Random(31)
    for _ in range(80):
        items = [(rng.randint(1, 5), rng.randint(1, 9)) for _ in range(rng.randint(1, 4))]
        cap = rng.randint(1, 7)
        spec, frames = _played(dp.knapsack(items, cap))
        n = len(items)
        final = frames[-1]["items"]
        assert int(final[f"t{n}_{cap}"]["text"]) == _best_knapsack(items, cap)
        said = spec["steps"][-1]["say"]
        taken = [int(i) for i in re.findall(r"item (\d)", said)]
        assert sum(items[i - 1][0] for i in taken) <= cap
        assert sum(items[i - 1][1] for i in taken) == _best_knapsack(items, cap)
        assert all(final[f"t{i}_{c}"]["on"] for i in range(n + 1) for c in range(cap + 1))


def test_lcs_matches_brute_force_and_the_word_is_common():
    rng = random.Random(32)
    for _ in range(80):
        a = "".join(rng.choice("ABCD") for _ in range(rng.randint(1, 6)))
        b = "".join(rng.choice("ABCD") for _ in range(rng.randint(1, 7)))
        spec, frames = _played(dp.lcs(a, b))
        assert int(frames[-1]["items"][f"t{len(a)}_{len(b)}"]["text"]) == _lcs_length(a, b)
        word = re.search(r"LCS = (\S+?),", spec["steps"][-1]["say"]).group(1)
        word = "" if word == "(none)" else word
        assert len(word) == _lcs_length(a, b) and _is_subsequence(word, a) and _is_subsequence(word, b)


def test_coin_change_matches_brute_force():
    rng = random.Random(33)
    for _ in range(80):
        coins = sorted(rng.sample(range(1, 8), rng.randint(1, 3)))
        amount = rng.randint(1, 12)
        spec, frames = _played(dp.coin_change(coins, amount))
        best = None
        for count in range(1, amount + 1):
            if any(sum(p) == amount for p in itertools.combinations_with_replacement(coins, count)):
                best = count
                break
        said = spec["steps"][-1]["say"]
        if best is None:
            assert "cannot be made" in said
        else:
            assert said.startswith(f"Fewest coins: {best} (")
            parts = [int(x) for x in re.search(r"\((.*) =", said).group(1).split(" + ")]
            assert sum(parts) == amount and len(parts) == best and set(parts) <= set(coins)


def test_the_cells_a_value_comes_from_are_lit_with_it():
    spec, frames = _played(dp.knapsack([(2, 3), (3, 4)], 5))
    step = next(s for s in spec["steps"] if s.get("mark", {}).get("t2_5") == "active")     # item 2 (w3) at capacity 5
    lit = sorted(k for k, v in step["mark"].items() if v == "compare")
    assert lit == ["t1_2", "t1_5"]                    # above, and above-left by the weight 3


def test_fibonacci_table():
    spec, frames = _played(dp.fibonacci_table(7))
    assert frames[-1]["items"]["t0_7"]["text"] == "13"


@pytest.mark.parametrize("topic,name,ending", [
    ("0/1 knapsack", "knapsack", "Best value 9: take item 2 (w3, v4) and item 3 (w4, v5)."),
    ("knapsack capacity 5 items (2,3) (3,4) (4,5) (5,6)", "knapsack", "Best value 7: take item 1 (w2, v3) and item 2 (w3, v4)."),
    ("longest common subsequence of ABCB and BDCAB", "lcs", "LCS = BCB, length 3."),
    ("lcs of AGGTAB and GXTXAYB", "lcs", "LCS = GTAB, length 4."),
    ("coin change for amount 6 with coins 1 3 4", "coin_change", "Fewest coins: 2 (3 + 3 = 6)."),
    ("fibonacci using dynamic programming for 7", "fibonacci_dp", "F(7) = 13, from 6 additions: each value is worked out once."),
])
def test_questions_find_their_table(topic, name, ending):
    raw = trace_library.match(topic)
    assert raw["name"] == name and raw["steps"][-1]["say"] == ending


@pytest.mark.parametrize("topic", ["fractional knapsack", "longest common substring", "coin change number of ways",
                                   "greedy vs dynamic programming", "edit distance",
                                   # The learner's own data in words the board cannot pick out: never a default instead.
                                   "knapsack with capacity 6, items weigh 2, 3, 4 and are worth 3, 5, 6",
                                   "lcs of stone and longest"])
def test_other_questions_are_left_alone(topic):
    assert dp.match(topic) is None


def test_quoted_words_are_the_learners_words():
    raw = dp.match("longest common subsequence between 'stone' and 'longest'")
    assert raw["caption"] == "Longest common subsequence of STONE and LONGEST"
    assert raw["steps"][-1]["say"] == "LCS = ONE, length 3."


def test_coin_change_step_labels_add_one_coin_not_the_coin_value():
    # Each option is one coin plus the fewest for the rest, so the label must
    # read "1+dp[...]" and its value must equal 1 + dp[rest].
    import re

    from backend import trace_tools

    run = trace_tools.call("dp_table", {"problem": "coin_change", "coins": [1, 3, 4], "amount": 6})
    says = [s["say"] for s in run["steps"]]
    assert "3: try each coin (coin 1: 1+dp[2], coin 3: 1+dp[0]): 3, 1. Fewest 1." in says
    dp = {0: 0}
    for say in says:
        found = re.match(r"(\d+): try each coin \((.*)\): ([\d, ]+)\. Fewest (\d+)\.", say)
        if not found:
            continue
        rests = [int(r) for r in re.findall(r"1\+dp\[(\d+)\]", found.group(2))]
        values = [int(v) for v in found.group(3).split(", ")]
        assert values == [1 + dp[r] for r in rests], say
        dp[int(found.group(1))] = int(found.group(4))
    assert dp[6] == 2
