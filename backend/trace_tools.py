"""Tools: the dry runs the board computes, offered to a model by name.

The word router in ``backend/trace_library`` catches the usual phrasings
("bubble sort 5 3 8", "Fe + O2 -> Fe2O3"). It cannot read "how would you put
9, 4 and 7 in order by swapping neighbours" or "what happens when sodium is
dropped in water, balanced". A model can, and reading a question is the one
thing even a small model does reliably. Writing a thirty-step run with
coordinates is what it does badly.

So the work is split. One short call shows the model the question and the
menu below, and it answers with ONE line: a tool and its arguments. The tool
runs the procedure (exact, laid out, checked) and the board plays it: the
model never computes a number or places a box. When no tool fits, the same
answer says what kind of drawing the topic needs and which skill card
(``backend/trace_skills``) the full drawing prompt should carry.

Adding a procedure = writing its tracer, then one ``Tool`` entry here with a
line of help and one example. Arguments are read leniently ("5, 3, 8" or
[5, 3, 8]; "bubble sort" or "bubble") because a small model will write both,
and a wrong argument comes back as a ToolError whose message says what to
fix, so the model can try once more.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Callable

from backend import trace_skills


class ToolError(ValueError):
    """A call that cannot run, with a reason the model can act on."""


@dataclass(frozen=True)
class Tool:
    name: str
    args: str                        # the arguments as the model must write them
    does: str                        # when to use it, one line
    example: tuple[str, dict]        # a question and the arguments it maps to
    run: Callable[[dict], dict | None]


# ── Reading arguments a small model wrote ─────────────────────────────────

def _ints(value: object, what: str, least: int, most: int) -> list[int]:
    if isinstance(value, str):
        if re.search(r"\d[.]\d", value):
            raise ToolError(f'"{what}" must be whole numbers, not {value!r}')
        found = [int(v) for v in re.findall(r"-?\d+", value)]
    elif isinstance(value, (list, tuple)):
        found = []
        for v in value:
            if isinstance(v, bool):
                raise ToolError(f'"{what}" must be whole numbers, not {v!r}')
            if isinstance(v, (int, float)) and float(v).is_integer():
                found.append(int(v))
            elif isinstance(v, str) and re.fullmatch(r"\s*-?\d+\s*", v):
                found.append(int(v))
            else:
                raise ToolError(f'"{what}" must be whole numbers, not {v!r}')
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        found = [int(value)]
    else:
        raise ToolError(f'"{what}" is missing: give it as a list of whole numbers')
    if len(found) < least:
        raise ToolError(f'"{what}" needs at least {least} numbers')
    if len(found) > most:
        raise ToolError(f'the board fits at most {most} numbers in "{what}": choose {most} of them')
    if any(abs(v) > 9999 for v in found):
        raise ToolError(f'keep "{what}" to numbers below 10000')
    return found


def _int(value: object, what: str) -> int:
    if isinstance(value, bool) or value is None:
        raise ToolError(f'"{what}" is missing: give one whole number')
    if isinstance(value, (int, float)) and float(value).is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"\s*-?\d+\s*", value):
        return int(value)
    raise ToolError(f'"{what}" must be one whole number, not {value!r}')


def _optional_int(args: dict, what: str) -> int | None:
    return None if args.get(what) in (None, "", "null") else _int(args.get(what), what)


_SYNONYMS = {
    "bubble": "bubble", "selection": "selection", "insertion": "insertion", "merge": "merge", "quick": "quick",
    "heap": "heap", "linear": "linear", "sequential": "linear", "binary": "binary", "stack": "stack",
    "queue": "queue", "insert": "insert", "add": "add", "addition": "add", "plus": "add", "sum": "add",
    "delete": "delete", "remove": "delete", "search": "search", "find": "search", "traverse": "traverse",
    "traversal": "traverse", "print": "traverse", "display": "traverse", "bfs": "bfs", "breadthfirst": "bfs",
    "dfs": "dfs", "depthfirst": "dfs", "subtract": "subtract", "subtraction": "subtract", "minus": "subtract",
    "multiply": "multiply", "multiplication": "multiply", "times": "multiply", "product": "multiply",
    "divide": "divide", "division": "divide", "longdivision": "divide", "simplify": "simplify",
    "reduce": "simplify", "mixednumber": "simplify", "hcf": "hcf", "gcd": "hcf", "gcf": "hcf", "lcm": "lcm",
    "primefactors": "prime_factors", "primefactorisation": "prime_factors", "primefactorization": "prime_factors",
    "factorise": "prime_factors", "factorize": "prime_factors", "tobinary": "to_binary", "binaryconversion": "to_binary",
    "decimaltobinary": "to_binary", "bstinsert": "bst_insert", "insertbst": "bst_insert", "bstsearch": "bst_search",
    "searchbst": "bst_search", "inorder": "inorder", "preorder": "preorder", "postorder": "postorder",
    "levelorder": "level_order", "level": "level_order", "buildmaxheap": "build_max_heap", "maxheap": "build_max_heap",
    "heapify": "build_max_heap", "buildheap": "build_max_heap", "dijkstra": "dijkstra", "dijkstras": "dijkstra",
    "shortestpath": "dijkstra", "shortestpaths": "dijkstra", "prim": "prim", "prims": "prim", "kruskal": "kruskal",
    "kruskals": "kruskal", "mst": "prim", "minimumspanningtree": "prim", "factorial": "factorial",
    "fibonacci": "fibonacci", "fib": "fibonacci", "power": "power", "exponent": "power", "pow": "power",
    "sumofdigits": "sum_of_digits", "digitsum": "sum_of_digits", "digits": "sum_of_digits",
    "knapsack": "knapsack", "knapsack01": "knapsack", "lcs": "lcs", "longestcommonsubsequence": "lcs",
    "coinchange": "coin_change", "coins": "coin_change", "fewestcoins": "coin_change", "mincoins": "coin_change",
    "fibonaccidp": "fibonacci",
}


def _choice(value: object, what: str, allowed: tuple[str, ...]) -> str:
    key = re.sub(r"[^a-z]", "", str(value or "").lower())
    keys = [key] + [key[: -len(tail)] for tail in ("sort", "search", "traversal", "method", "algorithm")
                    if key.endswith(tail) and len(key) > len(tail)]
    # An exact name wins over a synonym: "gcd" is a synonym of the fractions
    # tool's "hcf", but the recursion tool offers "gcd" itself.
    for k in keys:
        if k in allowed:
            return k
    for k in keys:
        picked = _SYNONYMS.get(k, k)
        if picked in allowed:
            return picked
    raise ToolError(f'"{what}" must be one of {", ".join(allowed)}, not {value!r}')


def _fraction(value: object, what: str) -> tuple[int, int]:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and float(value).is_integer():
        return int(value), 1
    found = re.fullmatch(r"\s*(-?\d{1,3})\s*/\s*(\d{1,3})\s*", str(value or ""))
    if not found:
        raise ToolError(f'"{what}" must be a fraction written like "3/4", not {value!r}')
    num, den = int(found.group(1)), int(found.group(2))
    if den == 0:
        raise ToolError(f'"{what}" has a zero denominator')
    return num, den


def _need(raw: dict | None, why: str) -> dict:
    if raw is None:
        raise ToolError(why)
    return raw


# ── The tools ─────────────────────────────────────────────────────────────

def _sort(args: dict) -> dict | None:
    from backend import trace_library
    from backend.trace_graphs import heap_sort

    algorithm = _choice(args.get("algorithm"), "algorithm", ("bubble", "selection", "insertion", "merge", "quick", "heap"))
    values = _ints(args.get("values"), "values", 3, 7 if algorithm == "heap" else 6)
    if algorithm == "heap":
        return _need(heap_sort(values), "heap sort needs 2 to 7 values")
    return getattr(trace_library, f"{algorithm}_sort")(values)


def _target(args: dict) -> object:
    """The number to look for: "target", or "value" as the list tools call it."""
    return args.get("target") if args.get("target") is not None else args.get("value")


def _search(args: dict) -> dict | None:
    from backend import trace_library

    algorithm = _choice(args.get("algorithm"), "algorithm", ("linear", "binary"))
    values = _ints(args.get("values"), "values", 3, 10 if algorithm == "binary" else 8)
    target = _int(_target(args), "target")
    if algorithm == "binary" and values != sorted(values):
        # Sorting it quietly would report an index into a list the caller never gave.
        raise ToolError(f"binary search needs the values in order; {values} is not sorted "
                        f"(sorted it is {sorted(values)})")
    return (trace_library.binary_search if algorithm == "binary" else trace_library.linear_search)(values, target)


def _stack_queue(args: dict) -> dict | None:
    from backend import trace_library

    structure = _choice(args.get("structure"), "structure", ("stack", "queue"))
    # The run pushes (or enqueues) exactly 4 values; fewer were padded with
    # invented ones, so ask for 4 (or none, for the board's own example).
    values = _ints(args.get("values"), "values", 4, 4) if args.get("values") not in (None, "", []) else []
    return (trace_library.stack if structure == "stack" else trace_library.queue)(values)


def _linked_list(args: dict) -> dict | None:
    from backend import trace_lists

    operation = _choice(args.get("operation"), "operation", ("insert", "delete", "search", "traverse"))
    values = _ints(args.get("values"), "values", 2, 6)
    value, position = _optional_int(args, "value"), _optional_int(args, "position")
    if position is not None:
        last = len(values) + (1 if operation == "insert" else 0)
        if not 1 <= position <= last:
            raise ToolError(f'"position" must be 1 to {last} for this list (1 = the first node), not {position}')
    if operation == "insert":
        if value is None:
            raise ToolError('insert needs "value", the number to put in')
        return _need(trace_lists.insert(values, value, len(values) + 1 if position is None else position),
                     "insert needs a list of values")
    if operation == "delete":
        if value is None and position is None:
            raise ToolError('delete needs "value" (the number to remove) or "position" (1 = the first node)')
        return _need(trace_lists.delete(values, value=value, position=position), "delete needs at least 2 values")
    if operation == "search":
        if value is None:
            raise ToolError('search needs "value", the number to look for')
        return _need(trace_lists.search(values, value), "search needs at least 2 values")
    return _need(trace_lists.traverse(values), "traverse needs at least 2 values")


def _tree(args: dict) -> dict | None:
    from backend import trace_graphs

    operation = _choice(args.get("operation"), "operation",
                        ("bst_insert", "bst_search", "inorder", "preorder", "postorder", "level_order", "build_max_heap"))
    values = _ints(args.get("values"), "values", 2, 7)
    repeated = sorted({v for v in values if values.count(v) > 1})
    if repeated and operation != "build_max_heap":
        raise ToolError(f"a binary search tree holds each value once, but {', '.join(map(str, repeated))} "
                        "is given twice: use different values")
    if operation == "bst_insert":
        return _need(trace_graphs.bst_insert(values), "give 2 to 7 different values")
    if operation == "bst_search":
        return _need(trace_graphs.bst_search(values, _int(_target(args), "target")), "give 2 to 7 different values")
    if operation == "build_max_heap":
        return _need(trace_graphs.heap_sort(values, build_only=True), "give 2 to 7 values")
    kind = "level" if operation == "level_order" else operation
    return _need(trace_graphs.traversal(values, kind), "give 2 to 7 different values")


def _unparsed_edges(text: str, pattern: re.Pattern) -> list[str]:
    """The comma-separated pieces of an edge list that are not an edge."""
    pieces = re.split(r"[,;\n](?!\s*w\s*=)", text)
    return [p.strip() for p in pieces if p.strip() and not pattern.search(p)]


def _checked_start(start: str | None, edges: list[tuple], *, fold: bool) -> str | None:
    """The start vertex as the graph spells it; a vertex not in the graph is an error, not a silent swap."""
    if start is None:
        return None
    vertices = list(dict.fromkeys(v for edge in edges for v in edge[:2]))
    for v in vertices:
        if v == start or (fold and v.lower() == start.lower()):
            return v
    raise ToolError(f'"start" {start!r} is not a vertex of this graph; its vertices are {", ".join(vertices)}')


def _graph(args: dict) -> dict | None:
    from backend import trace_graphs

    algorithm = _choice(args.get("algorithm"), "algorithm", ("bfs", "dfs"))
    raw = args.get("edges")
    if isinstance(raw, (list, tuple)) and all(isinstance(e, (list, tuple)) and len(e) == 2 for e in raw):
        edges = [(str(a).strip(), str(b).strip()) for a, b in raw]
    else:
        bad = _unparsed_edges(str(raw or ""), trace_graphs._EDGE)
        if bad:
            raise ToolError(f'these are not edges: {", ".join(repr(b) for b in bad[:4])}; write each like "A-B"')
        edges = [(a, b) for a, b in trace_graphs._EDGE.findall(str(raw or ""))]
    edges = [(a, b) for a, b in edges if a and b and a != b]
    if not edges:
        raise ToolError('"edges" is missing: write them like "A-B, A-C, B-D"')
    start = _checked_start(str(args.get("start") or "").strip() or None, edges, fold=True)
    directed = args.get("directed") is True or str(args.get("directed")).lower() == "true"
    run = (trace_graphs.bfs if algorithm == "bfs" else trace_graphs.dfs)(edges, start, directed)
    return _need(run, "use 2 to 8 vertices joined by edges")


def _weighted(args: dict) -> dict | None:
    from backend import trace_weighted

    algorithm = _choice(args.get("algorithm"), "algorithm", ("dijkstra", "prim", "kruskal"))
    raw = args.get("edges")
    if isinstance(raw, (list, tuple)) and all(isinstance(e, (list, tuple)) and len(e) == 3 for e in raw):
        edges = [(str(a).strip(), str(b).strip(), _int(w, "weight")) for a, b, w in raw]
    else:
        text = str(raw or "")
        if re.search(r"(?:^|[\s:=(])-\s*\d", re.sub(r"[A-Za-z0-9]\s*-\s*[A-Za-z0-9]", "", text)):
            raise ToolError("negative weights are not drawn here (Dijkstra needs weights of 0 or more)")
        bad = _unparsed_edges(text, trace_weighted._WEDGE)
        if bad:
            raise ToolError(f'these are not weighted edges: {", ".join(repr(b) for b in bad[:4])}; '
                            'write each like "A-B 4"')
        edges = trace_weighted.parse_edges(text)
    if not edges and raw:
        raise ToolError('write "edges" with a weight on each, like "A-B 4, A-C 2, B-C 1"')
    if any(w < 0 for _a, _b, w in edges):
        raise ToolError("negative weights are not drawn here (Dijkstra needs weights of 0 or more)")
    directed = args.get("directed") is True or str(args.get("directed")).lower() == "true"
    seen: dict[tuple, int] = {}
    for a, b, w in edges:
        pair = (a.upper(), b.upper()) if directed else tuple(sorted((a.upper(), b.upper())))
        if pair in seen:
            # The tracers keep one weight per pair; which one would be a silent guess.
            raise ToolError(f"{a}-{b} is given twice (weights {seen[pair]} and {w}): give each pair once")
        seen[pair] = w
    start = _checked_start(str(args.get("start") or "").strip().upper() or None, edges, fold=True)
    if algorithm == "dijkstra":
        run = trace_weighted.dijkstra(edges or None, start, directed)
    elif algorithm == "prim":
        run = trace_weighted.prim(edges or None, start)
    else:
        run = trace_weighted.kruskal(edges or None)
    return _need(run, "use 2 to 7 vertices and at most 12 edges")


def _recursion(args: dict) -> dict | None:
    from backend import trace_recursion

    function = _choice(args.get("function"), "function", ("factorial", "fibonacci", "power", "sum_of_digits", "gcd"))
    if function in ("power", "gcd"):
        a, b = _ints(args.get("numbers"), "numbers", 2, 2)
        run = trace_recursion.power(a, b) if function == "power" else trace_recursion.gcd(a, b)
    else:
        n = _ints(args.get("numbers"), "numbers", 1, 1)[0]
        run = {"factorial": trace_recursion.factorial, "fibonacci": trace_recursion.fibonacci,
               "sum_of_digits": trace_recursion.sum_of_digits}[function](n)
    limits = {"factorial": "n from 1 to 7", "fibonacci": "n from 2 to 5", "power": "a power from 1 to 6",
              "sum_of_digits": "a number from 10 to 999999",
              "gcd": "a positive first number and a second of 0 or more"}
    return _need(run, f"use {limits[function]}")


def _dp(args: dict) -> dict | None:
    from backend import trace_dp

    problem = _choice(args.get("problem"), "problem", ("knapsack", "lcs", "coin_change", "fibonacci"))
    if problem == "knapsack":
        raw = args.get("items")
        items = []
        for entry in raw if isinstance(raw, list) else []:
            if isinstance(entry, dict):
                entry = [entry.get("weight"), entry.get("value")]
            if not (isinstance(entry, (list, tuple)) and len(entry) == 2):
                raise ToolError(f'each item must be [weight, value], not {entry!r}')
            weight, value = _int(entry[0], "weight"), _int(entry[1], "value")
            if weight < 1 or value < 0:
                raise ToolError(f"item [{weight}, {value}]: weights must be 1 or more and values 0 or more")
            items.append((weight, value))
        if not items:
            raise ToolError('"items" must be [[weight, value], ...], like [[1, 1], [3, 4], [4, 5]]')
        return _need(trace_dp.knapsack(items, _int(args.get("capacity"), "capacity")),
                     "use 1 to 4 items and a capacity from 1 to 7")
    if problem == "lcs":
        a, b = str(args.get("a") or ""), str(args.get("b") or "")
        return _need(trace_dp.lcs(a, b), '"a" and "b" must be two words of 1 to 7 letters')
    if problem == "coin_change":
        coins = _ints(args.get("coins"), "coins", 1, 4)
        if any(c < 1 for c in coins) or len(set(coins)) < len(coins):
            raise ToolError('"coins" must be different values of 1 or more')
        return _need(trace_dp.coin_change(coins, _int(args.get("amount"), "amount")),
                     "use 1 to 4 coins and an amount from 1 to 12")
    return _need(trace_dp.fibonacci_table(_int(args.get("n"), "n")), "use n from 2 to 12")


def _written(args: dict) -> dict | None:
    from backend import trace_columns, trace_maths

    operation = _choice(args.get("operation"), "operation", ("add", "subtract", "multiply", "divide"))
    a, b = _int(args.get("a"), "a"), _int(args.get("b"), "b")
    base = _int(args.get("base") or 10, "base")
    if base not in (2, 10):
        raise ToolError('"base" must be 10 (ordinary numbers) or 2 (binary)')
    if a < 0 or b < 0:
        raise ToolError("use positive whole numbers")
    if base == 2:
        if operation != "add":
            raise ToolError("only binary addition is drawn in base 2")
        # Base 2 takes the numbers as written in binary: 1011 is eleven. Reading
        # 12 as twelve instead would silently change what was asked.
        bad = [str(n) for n in (a, b) if not set(str(n)) <= {"0", "1"}]
        if bad:
            raise ToolError(f"in base 2 write each number in binary digits (0 and 1), not {', '.join(bad)}")
        a, b = int(str(a), 2), int(str(b), 2)
        return _need(trace_columns.column_add(a, b, base=2), "binary numbers up to 8 digits")
    if operation == "add":
        return _need(trace_columns.column_add(a, b), "numbers up to 7 digits")
    if operation == "subtract":
        return _need(trace_columns.column_subtract(a, b), "numbers up to 7 digits")
    if operation == "multiply":
        small, big = sorted((a, b))
        if small < 2:
            raise ToolError(f"{a} × {b} = {a * b}: multiplying by {small} has no working to draw")
        if big < 10:
            raise ToolError(f"{a} × {b} = {a * b} is a times-table fact: long multiplication needs a 2-digit number")
        return _need(trace_columns.long_multiply(a, b),
                     "that is too many digits for one board: keep it to 4 digits times 3 (or 6 times 2)")
    if b == 0:
        raise ToolError("cannot divide by zero")
    if b == 1:
        raise ToolError(f"{a} ÷ 1 = {a}: dividing by 1 has no working to draw")
    if a < b:
        raise ToolError(f"{a} ÷ {b} = 0 remainder {a}: {b} does not go into {a}, so there is no working")
    if b > 999:
        raise ToolError("divide by a number of at most 3 digits")
    return _need(trace_maths.long_division(a, b),
                 "the working is too long for one board (at most 4 bring-down rounds): use a dividend "
                 "with fewer digits, or a 2- or 3-digit divisor")


def _number(args: dict) -> dict | None:
    from backend import trace_maths

    operation = _choice(args.get("operation"), "operation", ("hcf", "lcm", "prime_factors", "to_binary"))
    if operation in ("hcf", "lcm"):
        a, b = _ints(args.get("numbers"), "numbers", 2, 2)
        if a <= 0 or b <= 0:
            raise ToolError("use positive whole numbers")
        return _need(trace_maths.hcf(a, b, want_lcm=operation == "lcm"), "use two different numbers below 1000")
    n = _ints(args.get("numbers"), "numbers", 1, 1)[0]
    if operation == "prime_factors":
        if not 4 <= n <= 99_999:
            raise ToolError("use a number from 4 to 99999")
        factors, rest, p = [], n, 2
        while p * p <= rest:
            while rest % p == 0:
                factors.append(p)
                rest //= p
            p += 1
        factors += [rest] if rest > 1 else []
        if len(factors) == 1:
            raise ToolError(f"{n} is prime: it has no smaller prime factors")
        if len(factors) > 7:
            raise ToolError(f"{n} = {' × '.join(map(str, factors))}: {len(factors)} prime factors, but the "
                            "division ladder fits at most 7 rungs; use a number with fewer factors")
        return _need(trace_maths.prime_factors(n), "use a number from 4 to 99999 that is not prime")
    return _need(trace_maths.to_binary(n), "use a number from 2 to 255")


def _fraction_tool(args: dict) -> dict | None:
    from backend import trace_fractions

    operation = _choice(args.get("operation"), "operation", ("add", "subtract", "multiply", "divide", "simplify"))
    n1, d1 = _fraction(args.get("a"), "a")
    if operation == "simplify":
        g = math.gcd(n1, d1)
        lowest = f"{n1 // g}/{d1 // g}" if d1 // g != 1 else str(n1 // g)
        if n1 == 0:
            raise ToolError(f"{n1}/{d1} is 0: there is nothing to simplify")
        if n1 < 0:
            # The board draws positive fractions; say the answer instead of a wrong refusal.
            raise ToolError(f"{n1}/{d1} = {lowest}, but the board simplifies positive fractions only: "
                            f"trace {-n1}/{d1} and keep the minus sign")
        if d1 == 1:
            raise ToolError(f"{n1}/{d1} is the whole number {n1}: there is nothing to simplify")
        return _need(trace_fractions.simplify(n1, d1), f"{n1}/{d1} is already in lowest terms")
    n2, d2 = _fraction(args.get("b"), "b")
    if operation == "divide" and n2 == 0:
        raise ToolError(f'cannot divide by {n2}/{d2}: dividing by zero is undefined')
    if operation in ("add", "subtract"):
        return _need(trace_fractions.add_sub(n1, d1, n2, d2, minus=operation == "subtract"), "use small fractions")
    return _need(trace_fractions.multiply(n1, d1, n2, d2, divide=operation == "divide"), "use small fractions")


def _equation(args: dict) -> dict | None:
    from backend.trace_equation import linear_equation
    from backend.trace_maths import quadratic

    text = " ".join(str(args.get("equation") or "").split())
    if "=" not in text:
        raise ToolError('"equation" must contain "=", like "2x + 3 = 11"')
    run = linear_equation(text) or quadratic(text)
    if run is None:
        raise ToolError(_why_not_solved(text))
    return run


def _why_not_solved(text: str) -> str:
    """Why the board refused an equation, instead of one message for every case."""
    from backend.trace_equation import _side

    left, _, right = text.partition("=")
    letters = set(re.findall(r"(?<![A-Za-z])[a-z](?![A-Za-z])", text))
    if re.fullmatch(r"\s*[a-z]\s*", left) and re.fullmatch(r"\s*[-−]?\d+(?:\.\d+)?\s*", right) or \
            re.fullmatch(r"\s*[a-z]\s*", right) and re.fullmatch(r"\s*[-−]?\d+(?:\.\d+)?\s*", left):
        return f"{text} is already solved: there is no working to show"
    if "(" in text:
        return ("expand the brackets first, then trace that: 3(x - 2) = 9 becomes 3x - 6 = 9 "
                "(the board solves ax + b = cx + d)")
    if re.search(r"\d\.\d|/", text):
        return ("the board solves equations with whole-number coefficients: clear the fraction or decimal "
                "first (x/2 = 4 becomes x = 8 by multiplying both sides by 2; 0.5x = 3 becomes x = 6)")
    if len(letters) == 1 and not re.search(r"[\^²³]", text):
        a, b, _ = _side(left)
        c, d, _ = _side(right)
        if a == c:
            return (f"the {next(iter(letters))} terms cancel, leaving {b} = {d}: "
                    + ("true for every value, so there is no single answer" if b == d else "so there is no solution"))
    return "only linear equations (2x + 3 = 11) and quadratics (x^2 - 5x + 6 = 0) are solved here"


def _balance(args: dict) -> dict | None:
    from backend import trace_chemistry as chem

    text = " ".join(str(args.get("equation") or "").split())
    if not text:
        raise ToolError('"equation" is missing: write it like "Fe + O2 -> Fe2O3"')
    try:
        return chem.balance(text)
    except chem.ChemError as exc:
        words = chem._word_equation_in(text)          # "hydrogen + oxygen -> water"
        if words is None:
            raise ToolError(str(exc)) from None
    try:
        return chem.balance(words[0], names=words[1])
    except chem.ChemError as exc:
        raise ToolError(str(exc)) from None


def _moles(args: dict) -> dict | None:
    from backend import trace_chemistry as chem
    from backend import trace_moles

    equation = " ".join(str(args.get("equation") or "").split()) or None
    try:
        return trace_moles.amount(str(args.get("given") or ""), str(args.get("find") or ""), equation)
    except chem.ChemError as exc:
        raise ToolError(str(exc)) from None


def _molar_mass(args: dict) -> dict | None:
    from backend import trace_chemistry as chem
    from backend import trace_moles

    text = " ".join(str(args.get("formula") or "").split())
    if not text:
        raise ToolError('"formula" is missing: write one substance, like "C6H12O6" or "Ca(OH)2"')
    if len(text) > _FORMULA_MAX:
        raise ToolError(f'"formula" is {len(text)} characters; write one substance of at most {_FORMULA_MAX}, '
                        f'like "C6H12O6" (it began {text[:20]!r})')
    if text.lower().strip(" .?") not in chem._NAMES:
        # Exactly one formula. The parser forgives a lot inside equations, which
        # here meant "2H2O" read as 18 g/mol and "H2O 2" ignoring the 2.
        coefficient = re.match(r"(\d+)\s*(?=[A-Z(\[])", text)
        if coefficient:
            raise ToolError(f'molar mass is for one formula, without a number in front: use '
                            f'{text[coefficient.end():]!r} ({coefficient.group(1)} moles weigh '
                            f'{coefficient.group(1)} times as much)')
        if not _FORMULA.fullmatch(text):
            raise ToolError(f'{text!r} is not one chemical formula; write it like "C6H12O6", "Ca(OH)2" or '
                            '"CuSO4.5H2O" (no spaces, no charge)')
        if _ZERO_COUNT.search(text):
            raise ToolError(f'{text!r} has a count of 0; leave the element out instead')
    try:
        return trace_moles.molar_mass_run(text)
    except chem.ChemError as exc:
        raise ToolError(str(exc)) from None


_FORMULA_MAX = 40
# Element symbols, counts, brackets and hydrate dots; nothing else.
_FORMULA = re.compile(r"(?:[A-Z][a-z]?|\d+|[()\[\]]|[·•∙*.])+")
# A count that is zero, or starts with 0 ("H0", "Ca(OH)0", "O02").
_ZERO_COUNT = re.compile(r"(?<=[A-Za-z)\]])0")


def _formula(args: dict) -> dict | None:
    from backend import trace_formula

    try:
        return trace_formula.formula_run(args.get("result"), args.get("expression") or args.get("formula"),
                                         args.get("values"), args.get("unit"))
    except trace_formula.FormulaError as exc:
        raise ToolError(str(exc)) from None


def _concept(args: dict) -> dict | None:
    from backend import trace_concept

    try:
        return trace_concept.explain(args)
    except trace_concept.ConceptError as exc:
        raise ToolError(str(exc)) from None


TOOLS: list[Tool] = [
    Tool("sort", '{"algorithm": "bubble|selection|insertion|merge|quick|heap", "values": [3-6 numbers]}',
         "sorting a list with a named algorithm",
         ("show selection sort on 29, 10, 14, 37, 13", {"algorithm": "selection", "values": [29, 10, 14, 37, 13]}),
         _sort),
    Tool("search", '{"algorithm": "linear|binary", "values": [numbers], "target": number}',
         "looking for a value in a list",
         ("binary search for 23 in 2 5 8 12 16 23 38", {"algorithm": "binary", "values": [2, 5, 8, 12, 16, 23, 38], "target": 23}),
         _search),
    Tool("stack_queue", '{"structure": "stack|queue", "values": [4 numbers] (omit for an example)}',
         "push/pop on a stack or enqueue/dequeue on a queue",
         ("how does a queue work", {"structure": "queue", "values": [4, 9, 2, 6]}), _stack_queue),
    Tool("linked_list", '{"operation": "insert|delete|search|traverse", "values": [2-6 numbers], "value": number, '
                        '"position": number (1 = first node)}',
         "a singly linked list operation",
         ("delete 30 from the linked list 10 20 30 40", {"operation": "delete", "values": [10, 20, 30, 40], "value": 30}),
         _linked_list),
    Tool("tree", '{"operation": "bst_insert|bst_search|inorder|preorder|postorder|level_order|build_max_heap", '
                 '"values": [2-7 numbers], "target": number (bst_search only)}',
         "binary search trees, tree traversals, building a max heap",
         ("preorder traversal of the BST built from 50 30 70 20 40", {"operation": "preorder", "values": [50, 30, 70, 20, 40]}),
         _tree),
    Tool("graph", '{"algorithm": "bfs|dfs", "edges": "A-B, A-C, B-D", "start": "A", "directed": false}',
         "breadth-first or depth-first search on a graph",
         ("dfs from 1 on edges 1-2, 1-3, 2-4, 3-4", {"algorithm": "dfs", "edges": "1-2, 1-3, 2-4, 3-4", "start": "1"}),
         _graph),
    Tool("weighted_graph", '{"algorithm": "dijkstra|prim|kruskal", "edges": "A-B 4, A-C 2, B-C 1", "start": "A"}',
         "shortest paths (Dijkstra) or a minimum spanning tree (Prim, Kruskal) on a graph with weights",
         ("find the shortest path from A in A-B 4, A-C 2, B-C 1, B-D 5, C-D 8",
          {"algorithm": "dijkstra", "edges": "A-B 4, A-C 2, B-C 1, B-D 5, C-D 8", "start": "A"}), _weighted),
    Tool("recursion", '{"function": "factorial|fibonacci|power|sum_of_digits|gcd", "numbers": [n] (power: [base, n]; '
                      'gcd: [a, b])}',
         "a recursive function as its tree of calls, with the call stack",
         ("how does recursion work for fibonacci of 4", {"function": "fibonacci", "numbers": [4]}), _recursion),
    Tool("dp_table", '{"problem": "knapsack|lcs|coin_change|fibonacci", "items": [[weight, value]], "capacity": n, '
                     '"a": "ABCB", "b": "BDCAB", "coins": [1, 3, 4], "amount": n, "n": n} (only what the problem needs)',
         "dynamic programming filled as a table: 0/1 knapsack, longest common subsequence, fewest coins, Fibonacci",
         ("0/1 knapsack with capacity 5 and items (2,3), (3,4), (4,5)",
          {"problem": "knapsack", "items": [[2, 3], [3, 4], [4, 5]], "capacity": 5}), _dp),
    Tool("written", '{"operation": "add|subtract|multiply|divide", "a": number, "b": number, "base": 10|2}',
         "column addition/subtraction with carries and borrows, long multiplication, long division, binary addition",
         ("work out 5003 minus 1786 in columns", {"operation": "subtract", "a": 5003, "b": 1786}), _written),
    Tool("number", '{"operation": "hcf|lcm|prime_factors|to_binary", "numbers": [1 or 2 numbers]}',
         "HCF/LCM by division, prime factorisation, decimal to binary",
         ("find the LCM of 12 and 18", {"operation": "lcm", "numbers": [12, 18]}), _number),
    Tool("fraction", '{"operation": "add|subtract|multiply|divide|simplify", "a": "3/4", "b": "1/2"}',
         "working with two fractions, or simplifying one",
         ("what is 2/3 divided by 4/9", {"operation": "divide", "a": "2/3", "b": "4/9"}), _fraction_tool),
    Tool("equation", '{"equation": "2x + 3 = 11"}', "solving a linear or quadratic equation step by step",
         ("solve x squared minus 5x plus 6 equals 0", {"equation": "x^2 - 5x + 6 = 0"}), _equation),
    Tool("balance", '{"equation": "Fe + O2 -> Fe2O3"}',
         "balancing a chemical equation (write formulas; ions like Fe3+ and e- are fine)",
         ("balance the reaction of methane burning in oxygen", {"equation": "CH4 + O2 -> CO2 + H2O"}), _balance),
    Tool("moles", '{"given": "4 g H2", "find": "g H2O", "equation": "H2 + O2 -> H2O" (leave "" for one substance)}',
         "mole calculations: grams, moles, gas volume at STP, molecules/atoms, and how much reacts or forms",
         ("how many grams of water form from 4 g of hydrogen", {"given": "4 g H2", "find": "g H2O",
                                                                "equation": "H2 + O2 -> H2O"}), _moles),
    Tool("molar_mass", '{"formula": "C6H12O6"}', "the molar (formula) mass of one substance, atom by atom",
         ("what is the molar mass of glucose", {"formula": "C6H12O6"}), _molar_mass),
    Tool("formula", '{"result": "T", "expression": "2*pi*sqrt(L/g)", "values": {"L": "0.5 m", "g": "9.81 m/s^2"}, '
                    '"unit": "s"} (expression in plain arithmetic: + - * / ^ sqrt sin cos tan log ln exp pi; '
                    'at most 4 values)',
         "putting numbers into ANY formula and working it out step by step: physics, chemistry, geometry, "
         "finance, statistics (the board does the arithmetic itself)",
         ("find the time period of a pendulum 0.5 m long",
          {"result": "T", "expression": "2*pi*sqrt(L/g)", "values": {"L": "0.5 m", "g": "9.81 m/s^2"}, "unit": "s"}),
         _formula),
    Tool("concept", '{"title": "...", "definition": "2-3 short plain sentences", "actors": [2-5 short names, main one '
                    'first], "flows": ["A -> B: what passes (2-4 words) | one sentence"], "cycle": ["Stage: one '
                    'sentence", ... 3-6], "loop": true if the stages come round again, false for a chain that ends, "compare": {"columns": [it, 1-2 things it is mixed up with], "rows": '
                    '["Aspect: short | short | short"]}, "points": ["2-4 words | one sentence", ... 2-5], '
                    '"summary": "one sentence"} (leave out any part that does not fit; labels under 25 letters; every sentence under 100 letters)',
         "explaining an idea, role, job, organisation, system, method or social/economic process in words: "
         "the board draws who works with whom, the loop the work goes round, a comparison and key points",
         ("what does a product manager do",
          {"title": "Product manager", "definition": "A product manager decides what a product should do and why.",
           "actors": ["Product manager", "Users", "Engineers"],
           "flows": ["Users -> Product manager: needs and complaints | Users tell the PM what hurts.",
                     "Product manager -> Engineers: priorities | The PM decides what gets built first."],
           "cycle": ["Listen: talk to users", "Decide: pick the most important problem",
                     "Ship: build it with engineers", "Measure: check it helped"],
           "points": ["Owns the why | The PM explains why each feature matters."],
           "summary": "A PM turns what users need into what engineers build."}), _concept),
]
_BY_NAME = {t.name: t for t in TOOLS}


def call(name: object, args: object) -> dict:
    """Run one tool. Returns the raw trace; raises ToolError with what to fix."""
    tool = _BY_NAME.get(str(name or "").strip().lower())
    if tool is None:
        raise ToolError(f"there is no tool called {name!r}")
    if not isinstance(args, dict):
        raise ToolError('"args" must be an object, like {"algorithm": "bubble", "values": [5, 1, 4]}')
    try:
        raw = tool.run(args)
    except ToolError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, ZeroDivisionError) as exc:
        raise ToolError(f"the arguments could not be used ({type(exc).__name__}): check each one") from None
    if not isinstance(raw, dict):
        raise ToolError("those arguments give a run too big for the board: use a smaller example")
    return raw


# ── The choosing call ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class Choice:
    tool: str | None = None
    args: dict | None = None
    draw: str | None = None          # "trace" | "figure"
    skill: str | None = None
    step: int | None = None          # the lesson step this animation follows
    fallback: dict | None = None     # with draw: a tool call to run if the drawing cannot be made


MOST_ANIMATIONS = 3


def read_choice(raw: object) -> Choice:
    """What the choosing call answered; an empty Choice when it said nothing usable."""
    if not isinstance(raw, dict):
        return Choice()
    step = raw.get("step")
    step = step if isinstance(step, int) and not isinstance(step, bool) and step >= 0 else None
    tool = str(raw.get("tool") or "").strip().lower()
    if tool in _BY_NAME:
        return Choice(tool=tool, args=raw.get("args") if isinstance(raw.get("args"), dict) else {}, step=step)
    draw = str(raw.get("draw") or "").strip().lower()
    if draw in ("trace", "figure"):
        skill = trace_skills.find(raw.get("skill")) if draw == "trace" else None
        other = raw.get("else")
        fallback = other if isinstance(other, dict) and str(other.get("tool") or "").strip().lower() in _BY_NAME else None
        return Choice(draw=draw, skill=skill.name if skill else None, step=step, fallback=fallback)
    return Choice()


def read_choices(raw: object) -> list[Choice]:
    """Every usable answer of a choosing call that was allowed several
    (``{"animations": [...]}``), tool calls first. A single answer is a list
    of one; nothing usable is an empty list. The same call twice counts once."""
    listed = raw.get("animations") if isinstance(raw, dict) else None
    answers = listed if isinstance(listed, list) and listed else [raw]
    out: list[Choice] = []
    seen: set[str] = set()
    for answer in answers:
        choice = read_choice(answer)
        if choice.tool is None and choice.draw is None:
            continue
        key = json.dumps([choice.tool, choice.args, choice.draw, choice.skill], sort_keys=True, default=str)
        if key not in seen:
            seen.add(key)
            out.append(choice)
    tools = [c for c in out if c.tool]
    return tools[:MOST_ANIMATIONS] if tools else out[:1]


def _lesson_part(outline: str) -> tuple[str, str]:
    """What the choosing prompt adds when the animation goes into a lesson."""
    if not outline:
        return "", ""
    lesson = f"""
THE LESSON these animations go into (step number: what the teacher says there)
{outline}

- Animate what THIS lesson teaches. When the teacher works an example, use the teacher's own
  numbers, list, equation or names, so the board shows the very example being told.
- Add "step": the number of the step the animation should follow (the step that introduces
  what it shows).
- When the lesson works through different things (two different calculations, an idea and
  then a procedure), answer with up to {MOST_ANIMATIONS} animations, each for a different step:
  {{"animations": [{{"tool": ..., "args": ..., "step": 4}}, {{"tool": ..., "args": ..., "step": 11}}]}}
  One good animation is better than three that repeat each other.
- A drawing takes time and may not be ready before the lesson starts. So when you answer
  {{"draw": "figure"}}, add "else": a "concept" call that explains the same thing in boxes, its
  stages in order as "cycle" with "loop": false unless they really repeat:
  {{"draw": "figure", "else": {{"tool": "concept", "args": {{...}}}}}}
"""
    return lesson, ', or {"animations": [...]} for several'


def choose_prompt(subject: str | None, topic: str, retry: str = "", outline: str = "") -> str:
    """The short prompt that maps a question to a tool, or to a kind of drawing.
    With `outline` (a lesson's steps) it may answer with several animations."""
    lesson, several = _lesson_part(outline)
    asked = f'"{subject}" (in a lesson on "{topic}")' if subject and subject != topic else f'"{topic}"'
    menu = "\n".join(f"  {t.name:<12}{t.args}\n  {'':<12}{t.does}" for t in TOOLS)
    examples = "\n".join(f'"{t.example[0]}" -> {json.dumps({"tool": t.name, "args": t.example[1]})}'
                         for t in TOOLS if t.name in ("sort", "linked_list", "written", "balance"))
    again = f"\nYOUR LAST ANSWER DID NOT WORK: {retry}\nFix it, or choose differently.\n" if retry else ""
    return f"""A learner asked the whiteboard to show: {asked}

The board has TOOLS that play a complete, correct, animated dry run of a procedure. You only
choose the tool and copy the inputs from the question; the tool does all the working.

TOOLS (name, then its arguments)
{menu}

When NO tool fits, answer what kind of drawing the topic needs instead:
  {{"draw": "trace", "skill": "<skill>"}}  a procedure or calculation done step by step that no tool
                                         covers. <skill> is one of:
{trace_skills.menu()}
  {{"draw": "figure"}}                     a thing to draw: an organ, a cell, a machine, a structure,
                                         a cycle, a natural process, a place

RULES
- Use a tool only when the question asks for exactly that procedure.
- Copy the learner's own numbers, list, formulas or graph. If none are given, choose a small,
  typical example yourself.
- Chemical formulas in plain letters and digits: H2O, Fe2O3, Ca(OH)2, Fe3+, e-; one arrow "->".
  Turn names into formulas yourself ("burning methane" -> "CH4 + O2 -> CO2 + H2O").
- A reaction told in words, with what reacts and what forms ("zinc displaces copper from
  copper sulfate", "X is reduced by Y to Z"), is a "balance" call: write its equation.
- A bare topic name for a physical thing or natural process ("photosynthesis", "the heart",
  "volcanoes", "a blast furnace") is a figure, unless the question asks for its equation, a
  calculation or a procedure.
- A calculation from a formula that no other tool covers (a period, a speed, a force, an
  energy, a pH, an interest, an area) is a "formula" call: write the formula as an expression and
  give each letter its number. Use the numbers the question or the lesson gives.
- An idea with no physical shape: a role or job, an organisation, a system, a method, an
  economic or social process ("what is a forward deployed engineer", "how does a central bank
  work", "what is agile", "explain democracy") is a "concept" call. Write its content yourself:
  the people or parts involved and what passes between them, the loop the work goes round, what
  it is often mixed up with, and the points to remember. Short labels, one plain sentence each.
{lesson}{again}
Output ONLY one JSON object: {{"tool": "<name>", "args": {{...}}}} or {{"draw": ...}}{several}.

EXAMPLES
{examples}
"Bellman-Ford on a small graph" -> {{"draw": "trace", "skill": "weighted_graph"}}
"how the heart pumps blood" -> {{"draw": "figure"}}
"what does a product manager do" -> {json.dumps({"tool": "concept", "args": _BY_NAME["concept"].example[1]})}
"""
