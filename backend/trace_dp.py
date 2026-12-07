"""Dynamic programming as dry runs computed by code: a table filled one cell
at a time.

0/1 knapsack, longest common subsequence, coin change (fewest coins) and
Fibonacci bottom up. A model's DP table goes wrong in a single cell and every
cell after it inherits the mistake, so the table is computed here. The board
shows what a teacher shows: the cells a new cell is worked out FROM light up,
the rule is said with the real numbers, the new value appears, and at the end
the answer is traced back through the table to the choices that made it.
Same trace format as ``backend/live_trace``.
"""

from __future__ import annotations

import re

from backend.trace_library import _Run

_MAX_CELL_STEPS = 30


def _say(text: str) -> str:
    return text if len(text) <= 118 else text[:117].rsplit(" ", 1)[0].rstrip(",;:") + "."


class _Table:
    """Headers, cells that appear as they are worked out, and glances."""

    def __init__(self, name: str, subject: str, caption: str):
        self.run = _Run(name, subject, caption[:80])
        self.lit: dict[str, str] = {}
        self.base: dict[str, str] = {}

    def item(self, key: str, text: object, at: list[float], kind: str = "cell", hidden: bool = False) -> str:
        return self.run.item(key, text, at, kind, hidden)

    def step(self, say: str, *, glance: dict | None = None, mark: dict | None = None, **changes: object) -> None:
        marks = {k: self.base.get(k, "plain") for k in self.lit}
        self.lit = {}
        for k, v in (mark or {}).items():
            self.base[k] = marks[k] = v
        for k, v in (glance or {}).items():
            self.lit[k] = v
            marks[k] = v
        self.run.step(_say(say), mark=marks, **changes)


def _cell(r: int, c: int) -> str:
    return f"t{r}_{c}"


# ── 0/1 knapsack ──────────────────────────────────────────────────────────

def knapsack(items: list[tuple[int, int]], capacity: int) -> dict | None:
    """items: (weight, value). Rows: first i items; columns: capacity 0..W."""
    items = [(int(w), int(v)) for w, v in items if int(w) > 0 and int(v) >= 0]
    n, cap = len(items), int(capacity)
    if not 1 <= n <= 4 or not 1 <= cap <= 7:
        return None
    dp = [[0] * (cap + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        wt, val = items[i - 1]
        for w in range(cap + 1):
            dp[i][w] = dp[i - 1][w] if wt > w else max(dp[i - 1][w], val + dp[i - 1][w - wt])
    listing = ", ".join(f"(w{w}, v{v})" for w, v in items)
    t = _Table("knapsack", "0/1 knapsack", f"0/1 knapsack, capacity {cap}: items {listing}")
    t.item("corner", "cap →", [-0.5, 0], "note")
    for w in range(cap + 1):
        t.item(f"h{w}", str(w), [w + 1, 0], "note")
    t.item("r0", "none", [-0.5, 1], "note")
    for i, (wt, val) in enumerate(items, 1):
        t.item(f"r{i}", f"w{wt} v{val}", [-0.5, i + 1], "note")
    for i in range(n + 1):
        for w in range(cap + 1):
            t.item(_cell(i, w), dp[i][w], [w + 1, i + 1], hidden=i > 0)
    t.step("dp[i][c] = best value using the first i items with capacity c. With no items it is 0 for every c.",
           glance={_cell(0, w): "active" for w in range(cap + 1)} | {"r0": "active"})
    whole_rows = n * (cap + 1) > _MAX_CELL_STEPS
    for i in range(1, n + 1):
        wt, val = items[i - 1]
        if whole_rows and i > 2:
            t.step(f"Row {i} (w{wt}, v{val}) the same way: {', '.join(str(x) for x in dp[i])}.",
                   show=[_cell(i, w) for w in range(cap + 1)],
                   glance={_cell(i, w): "active" for w in range(cap + 1)} | {f"r{i}": "active"})
            continue
        for w in range(cap + 1):
            up = dp[i - 1][w]
            if wt > w:
                t.step(f"Capacity {w}: this item weighs {wt}, too heavy, so keep {up} from above.",
                       show=[_cell(i, w)], glance={_cell(i - 1, w): "compare", _cell(i, w): "active", f"r{i}": "active"})
            else:
                take = val + dp[i - 1][w - wt]
                t.step(f"Capacity {w}: leave it = {up}, or take it = {val} + {dp[i - 1][w - wt]} = {take}. "
                       f"Best {dp[i][w]}.", show=[_cell(i, w)],
                       glance={_cell(i - 1, w): "compare", _cell(i - 1, w - wt): "compare", _cell(i, w): "active",
                               f"r{i}": "active"})
    # Trace back which items were taken.
    taken: list[int] = []
    w = cap
    path = []
    for i in range(n, 0, -1):
        path.append(_cell(i, w))
        if dp[i][w] != dp[i - 1][w]:
            taken.append(i)
            w -= items[i - 1][0]
    taken.reverse()
    names = " and ".join(f"item {i} (w{items[i - 1][0]}, v{items[i - 1][1]})" for i in taken) or "nothing"
    t.step("Trace back from the corner: a value that differs from the one above means that item was taken.",
           glance={k: "compare" for k in path})
    t.step(f"Best value {dp[n][cap]}: take {names}.",
           mark={_cell(n, cap): "done"} | {f"r{i}": "done" for i in taken})
    return t.run.raw


# ── Longest common subsequence ────────────────────────────────────────────

def lcs(a: str, b: str) -> dict | None:
    a, b = a.strip().upper(), b.strip().upper()
    if not (1 <= len(a) <= 7 and 1 <= len(b) <= 7) or not (a.isalnum() and b.isalnum()):
        return None
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            dp[i][j] = dp[i - 1][j - 1] + 1 if a[i - 1] == b[j - 1] else max(dp[i - 1][j], dp[i][j - 1])
    t = _Table("lcs", "longest common subsequence", f"Longest common subsequence of {a} and {b}")
    for j, ch in enumerate(b, 1):
        t.item(f"h{j}", ch, [j + 1, 0], "note")
    for i, ch in enumerate(a, 1):
        t.item(f"r{i}", ch, [0, i + 1], "note")
    for i in range(n + 1):
        for j in range(m + 1):
            t.item(_cell(i, j), dp[i][j], [j + 1, i + 1], hidden=i > 0 and j > 0)
    t.step("dp[i][j] = length of the LCS of the first i letters and the first j letters. "
           "Against an empty string it is 0.",
           glance={_cell(0, j): "active" for j in range(m + 1)} | {_cell(i, 0): "active" for i in range(n + 1)})
    whole_rows = n * m > _MAX_CELL_STEPS
    for i in range(1, n + 1):
        if whole_rows and i > 2:
            t.step(f"Row {a[i - 1]} the same way: {', '.join(str(x) for x in dp[i][1:])}.",
                   show=[_cell(i, j) for j in range(1, m + 1)], glance={f"r{i}": "active"})
            continue
        for j in range(1, m + 1):
            heads = {f"r{i}": "active", f"h{j}": "active"}
            if a[i - 1] == b[j - 1]:
                t.step(f"{a[i - 1]} = {b[j - 1]}: one more than the diagonal, {dp[i - 1][j - 1]} + 1 = {dp[i][j]}.",
                       show=[_cell(i, j)], glance={_cell(i - 1, j - 1): "compare", _cell(i, j): "active"} | heads)
            else:
                t.step(f"{a[i - 1]} ≠ {b[j - 1]}: the bigger of above ({dp[i - 1][j]}) and left ({dp[i][j - 1]}) "
                       f"= {dp[i][j]}.", show=[_cell(i, j)],
                       glance={_cell(i - 1, j): "compare", _cell(i, j - 1): "compare", _cell(i, j): "active"} | heads)
    # Trace back the common letters.
    i, j = n, m
    path: list[str] = []
    letters: list[str] = []
    while i > 0 and j > 0:
        if a[i - 1] == b[j - 1]:
            path.append(_cell(i, j))
            letters.append(a[i - 1])
            i, j = i - 1, j - 1
        elif dp[i - 1][j] >= dp[i][j - 1]:
            i -= 1
        else:
            j -= 1
    word = "".join(reversed(letters))
    t.step("Trace back from the corner: a diagonal step on matching letters keeps that letter.",
           glance={k: "compare" for k in path})
    t.step(f"LCS = {word or '(none)'}, length {dp[n][m]}.", mark={k: "done" for k in path} | {_cell(n, m): "done"})
    return t.run.raw


# ── Coin change (fewest coins) and Fibonacci bottom up ────────────────────

def coin_change(coins: list[int], amount: int) -> dict | None:
    coins = sorted({int(c) for c in coins if int(c) > 0})
    amount = int(amount)
    if not 1 <= len(coins) <= 4 or not 1 <= amount <= 12:
        return None
    inf = 10 ** 9
    dp = [0] + [inf] * amount
    used = [0] * (amount + 1)
    for x in range(1, amount + 1):
        for c in coins:
            if c <= x and dp[x - c] + 1 < dp[x]:
                dp[x], used[x] = dp[x - c] + 1, c
    shown = ["∞" if v >= inf else str(v) for v in dp]
    t = _Table("coin_change", "coin change (fewest coins)",
               f"Fewest coins for {amount} using {', '.join(str(c) for c in coins)}")
    t.item("lh", "amount", [-0.9, 0], "note")
    t.item("lv", "coins", [-0.9, 1], "note")
    for x in range(amount + 1):
        t.item(f"h{x}", str(x), [x, 0], "note")
        t.item(_cell(0, x), shown[x], [x, 1], hidden=x > 0)
    t.step("dp[a] = fewest coins that make a. Making 0 takes no coins.", glance={_cell(0, 0): "active"})
    for x in range(1, amount + 1):
        options = [(c, dp[x - c]) for c in coins if c <= x]
        if not options:
            t.step(f"{x}: every coin is bigger than {x}, so it cannot be made: ∞.", show=[_cell(0, x)],
                   glance={_cell(0, x): "active", f"h{x}": "active"})
            continue
        # One coin (the 1) plus the fewest for what is left: "coin 3: 1+dp[0]".
        # Writing the coin's value there ("3+dp[0]") read as a sum that did not
        # match the number printed after it.
        tried = ", ".join(f"coin {c}: 1+dp[{x - c}]" for c, _ in options)
        best = shown[x]
        values = ", ".join("∞" if v >= inf else str(v + 1) for _c, v in options)
        t.step(f"{x}: try each coin ({tried}): {values}. Fewest {best}.", show=[_cell(0, x)],
               glance={_cell(0, x - c): "compare" for c, _ in options} | {_cell(0, x): "active", f"h{x}": "active"})
    if dp[amount] >= inf:
        t.step(f"{amount} cannot be made from these coins: the answer stays ∞.", mark={_cell(0, amount): "done"})
        return t.run.raw
    picked: list[int] = []
    x = amount
    path = []
    while x > 0:
        path.append(_cell(0, x))
        picked.append(used[x])
        x -= used[x]
    t.step(f"Trace back: {amount} used a {picked[0]}, leaving {amount - picked[0]}, and so on.",
           glance={k: "compare" for k in path})
    t.step(f"Fewest coins: {dp[amount]} ({' + '.join(str(c) for c in picked)} = {amount}).",
           mark={_cell(0, amount): "done"})
    return t.run.raw


def fibonacci_table(n: int) -> dict | None:
    if not 2 <= n <= 12:
        return None
    fib = [0, 1]
    for _ in range(2, n + 1):
        fib.append(fib[-1] + fib[-2])
    t = _Table("fibonacci_dp", "Fibonacci bottom up", f"F({n}) bottom up: each value from the two before it")
    t.item("lh", "n", [-0.8, 0], "note")
    t.item("lv", "F(n)", [-0.8, 1], "note")
    for i in range(n + 1):
        t.item(f"h{i}", str(i), [i, 0], "note")
        t.item(_cell(0, i), fib[i], [i, 1], hidden=i > 1)
    t.step("Start from F(0) = 0 and F(1) = 1.", glance={_cell(0, 0): "active", _cell(0, 1): "active"})
    for i in range(2, n + 1):
        t.step(f"F({i}) = F({i - 1}) + F({i - 2}) = {fib[i - 1]} + {fib[i - 2]} = {fib[i]}.", show=[_cell(0, i)],
               glance={_cell(0, i - 1): "compare", _cell(0, i - 2): "compare", _cell(0, i): "active"})
    t.step(f"F({n}) = {fib[n]}, from {n - 1} additions: each value is worked out once.", mark={_cell(0, n): "done"})
    return t.run.raw


# ── Which question asks for one ───────────────────────────────────────────

_KNAP = re.compile(r"\bknap\s?sack\b", re.I)
_LCS = re.compile(r"\blongest common subsequence\b|\blcs\b", re.I)
_COINS = re.compile(r"\bcoin[\s-]+change\b|\bfewest coins\b|\bminimum (?:number of )?coins\b", re.I)
_FIB_DP = re.compile(r"\bfibonacci\b.*\b(?:dp|dynamic programming|bottom[\s-]up|tabulation|memoi[sz]ation|table)\b|"
                     r"\b(?:dp|dynamic programming|bottom[\s-]up|tabulation)\b.*\bfibonacci\b", re.I)
_NOT_THIS = re.compile(r"\b(fractional|unbounded|greedy|vs\.?|versus|difference|complexity|substring|ways)\b", re.I)


def match(topic: str | None) -> dict | None:
    """The DP-table run a question asks for, or None. Never raises."""
    if not topic or _NOT_THIS.search(topic):
        return None
    numbers = [int(x) for x in re.findall(r"(?<![\w.])\d{1,3}(?![\w.])", topic)]
    try:
        if _KNAP.search(topic):
            pairs = [(int(w), int(v)) for w, v in re.findall(r"\(\s*(\d{1,2})\s*,\s*(\d{1,3})\s*\)", topic)]
            found = re.search(r"\bcapacity\s*(?:of\s*|=\s*|is\s*)?(\d{1,2})\b|\bW\s*=\s*(\d{1,2})\b", topic)
            cap = int(found.group(1) or found.group(2)) if found else None
            if not pairs:
                if [x for x in numbers if x not in (0, 1, cap)]:
                    return None             # items told in words: the model reads them (the dp_table tool)
                pairs, cap = [(1, 1), (3, 4), (4, 5), (5, 7)], cap or 7
            return knapsack(pairs, cap or 7)
        if _LCS.search(topic):
            words = re.findall(r"['\"“‘]([A-Za-z0-9]{1,7})['\"”’]", topic) or \
                [w for w in re.findall(r"\b[A-Z]{2,7}\b", topic) if w not in ("LCS", "DP")]
            if len(words) == 1 or (not words and re.search(r"\b(?:of|between)\s+\w+\s+and\s+\w+", topic, re.I)):
                return None                 # words the board could not pick out: the model reads them
            a, b = (words[0], words[1]) if len(words) >= 2 else ("ABCB", "BDCAB")
            return lcs(a, b)
        if _COINS.search(topic):
            found = re.search(r"\b(?:amount|make|total|sum)\s*(?:of\s*|=\s*|is\s*)?(\d{1,2})\b", topic, re.I)
            amount = int(found.group(1)) if found else None
            coins = [x for x in numbers if x != amount] if numbers else []
            if not coins or amount is None:
                coins, amount = [1, 3, 4], amount or 6
            return coin_change(coins, amount)
        if _FIB_DP.search(topic):
            return fibonacci_table(numbers[0] if numbers else 6)
    except (ValueError, IndexError):
        return None
    return None
