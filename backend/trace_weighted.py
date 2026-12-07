"""Weighted graphs as dry runs computed by code: Dijkstra's shortest paths
and minimum spanning trees by Prim and by Kruskal.

These are where a model's dry run falls apart: a distance table carried
through a dozen relaxations, a priority choice that must be the true minimum
every time, a cycle check that must be right. Here the algorithm runs on the
learner's own graph and the board shows what a teacher shows: the weight on
every edge, the edge being looked at (amber), edges taken so far (blue while
tentative, green once final), edges that would close a cycle (red, then
faded), and a distance table or running total that changes as it goes.
Same trace format as ``backend/live_trace``, using its edge tints.
"""

from __future__ import annotations

import itertools
import math
import re

from backend.trace_graphs import _START, _order
from backend.trace_library import _Run


def _listing(words: list) -> str:
    words = [str(w) for w in words]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]

_WEDGE = re.compile(r"(?<![\w.])([A-Za-z]|\d{1,2})\s*(?:-|–|—|->|→)\s*([A-Za-z]|\d{1,2})"
                    r"\s*(?:[:=]\s*|\(\s*|\s+|,\s*w\s*=\s*)(\d{1,3})\)?(?![\w.])")
DEFAULT = [("A", "B", 4), ("A", "C", 2), ("B", "C", 1), ("B", "D", 5), ("C", "D", 8), ("C", "E", 10),
           ("D", "E", 2), ("D", "F", 6), ("E", "F", 2)]
_MAX_VERTICES = 7
_MAX_EDGES = 12
_INF = "∞"


def _say(text: str) -> str:
    return text if len(text) <= 118 else text[:117].rsplit(" ", 1)[0].rstrip(",;:") + "."


def parse_edges(text: str) -> list[tuple[str, str, int]]:
    """"A-B 4, A-C 2" -> [("A", "B", 4), ("A", "C", 2)]."""
    return [(a.upper() if a.isalpha() else a, b.upper() if b.isalpha() else b, int(w))
            for a, b, w in _WEDGE.findall(text or "")]


def _clean(edges: list[tuple[str, str, int]]) -> list[tuple[str, str, int]]:
    """One edge per pair (the first given), no loops."""
    out: list[tuple[str, str, int]] = []
    seen: set[frozenset] = set()
    for a, b, w in edges:
        key = frozenset((a, b))
        if a == b or key in seen:
            continue
        seen.add(key)
        out.append((a, b, int(w)))
    return out


def _crossings(ring: list[str], edges: list[tuple[str, str, int]]) -> int:
    """How many pairs of edges cross when the vertices stand round a circle in this order."""
    at = {v: i for i, v in enumerate(ring)}
    chords = [tuple(sorted((at[a], at[b]))) for a, b, _w in edges]
    count = 0
    for i, (a, b) in enumerate(chords):
        for c, d in chords[i + 1:]:
            if len({a, b, c, d}) == 4 and ((a < c < b) != (a < d < b)):
                count += 1
    return count


def _ring(vertices: list[str], start: str, edges: list[tuple[str, str, int]]) -> list[str]:
    """The order round the circle with the fewest crossing edges, start on top."""
    rest = [v for v in vertices if v != start]
    best = [start] + rest
    if len(rest) <= 6:
        best = min(([start, *p] for p in itertools.permutations(rest)),
                   key=lambda ring: (_crossings(ring, edges), ring))
    return best


class _Board:
    """The graph drawn with a weight beside every edge, on a board run.

    The vertices stand round a circle: no edge can then run through a vertex
    it does not join, and the order round the circle is chosen so that as few
    edges as possible cross."""

    def __init__(self, run: _Run, edges: list[tuple[str, str, int]], start: str, directed: bool = False):
        self.run = run
        self.edges = edges
        self.vertices = sorted({v for a, b, _w in edges for v in (a, b)}, key=_order)
        ring = _ring(self.vertices, start, edges)
        n = len(ring)
        radius = 1.6 if n <= 3 else 2.2 if n <= 4 else 2.6 if n <= 6 else 3.0
        self.pos = {}
        for k, v in enumerate(ring):
            angle = -math.pi / 2 + 2 * math.pi * k / n
            self.pos[v] = [round((radius + radius * math.cos(angle)) * 20) / 20,
                           round((radius + radius * math.sin(angle)) * 20) / 20]
        top = min(p[1] for p in self.pos.values())
        for p in self.pos.values():
            p[1] = round((p[1] - top) * 20) / 20
        self.centre = (radius, radius - top)
        self.bottom = max(p[1] for p in self.pos.values())
        self.width = max(p[0] for p in self.pos.values())
        for v in self.vertices:
            run.item(f"n{v}", v, self.pos[v], "node")
        run.raw["links"] = [{"from": f"n{a}", "to": f"n{b}", **({"arrow": True} if directed else {})}
                            for a, b, _w in edges]
        placed: list[list[float]] = []
        for i, (a, b, w) in enumerate(edges):
            at = self._weight_at(i, placed)
            placed.append(at)
            run.item(f"w{i}", str(w), at, "note")

    def _weight_at(self, i: int, placed: list[list[float]]) -> list[float]:
        """Beside its edge, near the middle, clear of every vertex, every other
        weight and every other edge's line."""
        a, b, w = self.edges[i]
        pa, pb = self.pos[a], self.pos[b]
        dx, dy = pb[0] - pa[0], pb[1] - pa[1]
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length, dx / length
        half = 0.5 + len(str(w)) / 16 + 0.15        # the checker's reach for a note, and a margin

        def off_line(x: float, y: float, j: int) -> float:
            p, q = self.pos[self.edges[j][0]], self.pos[self.edges[j][1]]
            ex, ey = q[0] - p[0], q[1] - p[1]
            t = max(0.0, min(1.0, ((x - p[0]) * ex + (y - p[1]) * ey) / (ex * ex + ey * ey or 1)))
            return math.hypot(x - p[0] - t * ex, y - p[1] - t * ey)

        best: tuple[float, list[float]] | None = None
        for t in (0.5, 0.4, 0.6, 0.32, 0.68, 0.25, 0.75):
            for side in (0.34, -0.34, 0.5, -0.5, 0.0):
                x = round((pa[0] + dx * t + nx * side) * 20) / 20
                y = round((pa[1] + dy * t + ny * side) * 20) / 20
                if not all(abs(x - p[0]) >= half or abs(y - p[1]) >= 0.65 for p in self.pos.values()):
                    continue
                if not all(abs(x - q[0]) >= 0.6 or abs(y - q[1]) >= 0.4 for q in placed):
                    continue
                crowd = min((off_line(x, y, j) for j in range(len(self.edges)) if j != i), default=9.0)
                # Beside its own line (not on it), near the middle, off every other line,
                # and outside the ring rather than in the busy middle.
                mid = (pa[0] + dx / 2, pa[1] + dy / 2)
                inward = math.dist((x, y), self.centre) < math.dist(mid, self.centre) - 0.05
                score = abs(t - 0.5) + abs(abs(side) - 0.34) * 0.8 + (1.5 if side == 0 else 0.0) \
                    + (0.0 if crowd >= 0.3 else 2.0 - crowd) + (0.3 if inward else 0.0)
                if best is None or score < best[0]:
                    best = (score, [x, y])
        return best[1] if best else [round((pa[0] + dx / 2) * 20) / 20, round((pa[1] + dy / 2) * 20) / 20]

    def edge(self, a: str, b: str, mark: str) -> list[str]:
        return [f"n{a}", f"n{b}", mark]

    def weight_id(self, a: str, b: str) -> str:
        return f"w{next(i for i, (p, q, _w) in enumerate(self.edges) if {p, q} == {a, b})}"


class _Marks:
    """Marks and tints that stay, and glances that last one step."""

    def __init__(self, run: _Run):
        self.run = run
        self.base: dict[str, str] = {}
        self.tint_base: dict[tuple[str, str], str] = {}
        self.lit: set[str] = set()
        self.lit_edges: set[tuple[str, str]] = set()

    def step(self, say: str, *, mark: dict | None = None, glance: dict | None = None,
             tint: dict | None = None, tint_glance: dict | None = None, **changes: object) -> None:
        marks = {k: self.base.get(k, "plain") for k in self.lit}
        tints = {e: self.tint_base.get(e, "plain") for e in self.lit_edges}
        self.lit, self.lit_edges = set(), set()
        for k, v in (mark or {}).items():
            self.base[k] = marks[k] = v
        for k, v in (glance or {}).items():
            self.lit.add(k)
            marks[k] = v
        for e, v in (tint or {}).items():
            self.tint_base[e] = tints[e] = v
        for e, v in (tint_glance or {}).items():
            self.lit_edges.add(e)
            tints[e] = v
        self.run.step(_say(say), mark=marks, tint=[[f"n{a}", f"n{b}", m] for (a, b), m in tints.items()], **changes)


def _key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if _order(a) <= _order(b) else (b, a)


def _named(a: str, b: str, w: int) -> str:
    return f"{a}–{b} {w}"


def _ready(edges: list[tuple[str, str, int]] | None, start: str | None, directed: bool = False
           ) -> tuple[list[tuple[str, str, int]], str] | None:
    edges = _clean(edges or DEFAULT)
    vertices = sorted({v for a, b, _w in edges for v in (a, b)}, key=_order)
    if not 2 <= len(vertices) <= _MAX_VERTICES or len(edges) > _MAX_EDGES:
        return None
    start = start if start in vertices else vertices[0]
    return edges, start


# ── Dijkstra ──────────────────────────────────────────────────────────────

def dijkstra(edges: list[tuple[str, str, int]] | None, start: str | None = None, directed: bool = False) -> dict | None:
    ready = _ready(edges, start, directed)
    if ready is None:
        return None
    edges, start = ready
    run = _Run("dijkstra", "Dijkstra's shortest paths", f"Dijkstra's shortest paths from {start}"
               + (" (directed)" if directed else ""))
    run.raw["fine"] = True
    board = _Board(run, edges, start, directed)
    out: dict[str, list[tuple[str, int]]] = {v: [] for v in board.vertices}
    for a, b, w in edges:
        out[a].append((b, w))
        if not directed:
            out[b].append((a, w))
    for v in out:
        out[v].sort(key=lambda t: _order(t[0]))
    # The distance table under the graph.
    n = len(board.vertices)
    step_x = max(1.25, min(2.0, (board.width + 1) / n))
    first = (board.width - step_x * (n - 1)) / 2
    title_row, cell_row = board.bottom + 1.35, board.bottom + 2.3
    run.item("dt", "distance", [first - 1.6, cell_row], "note")
    for k, v in enumerate(board.vertices):
        x = round((first + k * step_x) * 20) / 20
        run.item(f"t{v}", v, [x, title_row], "note")
        run.item(f"d{v}", "0" if v == start else _INF, [x, cell_row], "cell")
    if cell_row + 1 > 10:
        return None

    dist: dict[str, float] = {v: math.inf for v in board.vertices}
    dist[start] = 0
    prev: dict[str, str] = {}
    done: set[str] = set()
    m = _Marks(run)
    m.step(f"Start at {start}: its distance is 0. Every other distance is ∞ until a path to it is found.",
           glance={f"n{start}": "active", f"d{start}": "active"})
    while True:
        open_ = [v for v in board.vertices if v not in done and dist[v] < math.inf]
        if not open_:
            break
        u = min(open_, key=lambda v: (dist[v], _order(v)))
        done.add(u)
        why = (f"{start} is the start" if u == start
               else f"{u} = {int(dist[u])} is the smallest distance not yet final, so no shorter path to {u} can appear")
        tint = {_key(prev[u], u): "done"} if u in prev else {}
        m.step(f"{why}. {u} is final." if u != start else f"{start} is the start: final at distance 0.",
               mark={f"n{u}": "done", f"d{u}": "done"}, tint=tint)
        for v, w in out[u]:
            if v in done:
                continue
            alt = dist[u] + w
            old = dist[v]
            shown_old = _INF if old == math.inf else str(int(old))
            if alt < old:
                tint = {_key(u, v): "active"}
                if v in prev:
                    tint[_key(prev[v], v)] = "plain"
                prev[v] = u
                dist[v] = alt
                m.step(f"{u}–{v}: {int(dist[u])} + {w} = {int(alt)}, less than {shown_old}, so the distance to {v} "
                       f"becomes {int(alt)}.", set={f"d{v}": str(int(alt))}, tint=tint,
                       glance={f"d{v}": "active", f"n{v}": "compare", board.weight_id(u, v): "compare"})
            else:
                m.step(f"{u}–{v}: {int(dist[u])} + {w} = {int(alt)}, not less than {shown_old}: keep {shown_old}.",
                       tint_glance={_key(u, v): "compare"},
                       glance={f"n{v}": "compare", board.weight_id(u, v): "compare"})
    lost = [v for v in board.vertices if dist[v] == math.inf]
    summary = ", ".join(f"{v} {int(dist[v])}" for v in board.vertices if v != start and v not in lost)
    end = f"All distances are final. From {start}: {summary}."
    if lost:
        end = f"Distances from {start}: {summary}. {_listing(lost)} cannot be reached."
    m.step(end, mark={f"n{v}": "dim" for v in lost} | {f"d{v}": "dim" for v in lost},
           tint={_key(p, v): "done" for v, p in prev.items()})
    return run.raw


# ── Minimum spanning trees ────────────────────────────────────────────────

def _total_items(run: _Run, board: _Board) -> tuple[str, str]:
    y = board.bottom + 1.4
    run.item("tl", "tree weight", [-0.4, y], "note")
    run.item("tv", "0", [1.6, y], "cell")
    return "tl", "tv"


def prim(edges: list[tuple[str, str, int]] | None, start: str | None = None) -> dict | None:
    ready = _ready(edges, start)
    if ready is None:
        return None
    edges, start = ready
    run = _Run("prim_mst", "Prim's minimum spanning tree", f"Prim's minimum spanning tree from {start}")
    run.raw["fine"] = True
    board = _Board(run, edges, start)
    _total_items(run, board)
    tree = {start}
    total = 0
    taken: list[tuple[str, str, int]] = []
    m = _Marks(run)
    m.step(f"Start the tree at {start}. Each step adds the lightest edge from the tree to a new vertex.",
           mark={f"n{start}": "done"})
    retired: set[tuple[str, str]] = set()
    while len(tree) < len(board.vertices):
        crossing = sorted(((w, a, b) for a, b, w in edges if (a in tree) != (b in tree)),
                          key=lambda t: (t[0], _order(t[1]), _order(t[2])))
        if not crossing:
            break
        w, a, b = crossing[0]
        new = b if a in tree else a
        listed = ", ".join(_named(p, q, x) for x, p, q in crossing[:5])
        more = f" and {len(crossing) - 5} more" if len(crossing) > 5 else ""
        m.step(f"Edges leaving the tree: {listed}{more}. The lightest is {a}–{b} ({w}).",
               tint_glance={_key(p, q): "compare" for _x, p, q in crossing} | {_key(a, b): "active"},
               glance={board.weight_id(a, b): "active"})
        tree.add(new)
        total += w
        taken.append((a, b, w))
        inside = {_key(p, q) for p, q, _x in edges if p in tree and q in tree} - {_key(x, y) for x, y, _w in taken}
        dims = inside - retired
        retired |= dims
        named = _listing([f"{p}–{q}" for p, q in sorted(dims, key=lambda e: (_order(e[0]), _order(e[1])))]) if dims else ""
        why = ("" if not dims else f" {named} now links two tree vertices: it would make a cycle." if len(dims) == 1
               else f" {named} now link tree vertices: they would make cycles.")
        m.step(_say(f"Take {a}–{b}: {new} joins the tree. Weight {total - w} + {w} = {total}.{why}"),
               mark={f"n{new}": "done", board.weight_id(a, b): "done"}, set={"tv": str(total)},
               tint={_key(a, b): "done"} | {e: "dim" for e in dims}, glance={"tv": "active"})
    names = ", ".join(f"{a}–{b}" for a, b, _w in taken)
    if len(tree) < len(board.vertices):
        cut = [v for v in board.vertices if v not in tree]
        end = f"No edge reaches {_listing(cut)}: the graph is not connected. Tree so far: {names}, weight {total}."
    else:
        end = f"All {len(tree)} vertices are joined by {len(taken)} edges: {names}. Minimum weight {total}."
    m.step(end, mark={"tv": "done"})
    return run.raw


def kruskal(edges: list[tuple[str, str, int]] | None) -> dict | None:
    ready = _ready(edges, None)
    if ready is None:
        return None
    edges, start = ready
    run = _Run("kruskal_mst", "Kruskal's minimum spanning tree", "Kruskal's minimum spanning tree")
    run.raw["fine"] = True
    board = _Board(run, edges, start)
    order = sorted(range(len(edges)), key=lambda i: (edges[i][2], _order(edges[i][0]), _order(edges[i][1])))
    # The sorted edges in a row (two rows when many) under the graph; the
    # running weight to the right of the graph.
    per_row = 6
    spread = max(board.width, 7.0)
    for k, i in enumerate(order):
        a, b, w = edges[i]
        r, c = divmod(k, per_row)
        count = min(per_row, len(order) - r * per_row)
        x = round((spread / 2 + (c - (count - 1) / 2) * 1.5) * 20) / 20
        run.item(f"k{i}", _named(a, b, w), [x, board.bottom + 1.2 + r * 0.7], "note", hidden=True)
    run.item("tl", "tree weight", [board.width + 2.2, 0], "note")
    run.item("tv", "0", [board.width + 2.2, 1], "cell")
    if board.bottom + 2.6 > 10:
        return None

    parent = {v: v for v in board.vertices}

    def find(v: str) -> str:
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    m = _Marks(run)
    m.step("Sort every edge by weight, lightest first. Then take each one unless it would close a cycle.",
           show=[f"k{i}" for i in order])
    total = 0
    taken: list[tuple[str, str, int]] = []
    need = len(board.vertices) - 1
    for i in order:
        if len(taken) == need:
            break
        a, b, w = edges[i]
        if find(a) != find(b):
            parent[find(a)] = find(b)
            total += w
            taken.append((a, b, w))
            m.step(f"{a}–{b} ({w}): {a} and {b} are not joined yet, so take it. Weight = {total}.",
                   mark={f"k{i}": "done", f"n{a}": "done", f"n{b}": "done", f"w{i}": "done"},
                   tint={_key(a, b): "done"}, set={"tv": str(total)}, glance={"tv": "active"})
        else:
            m.step(f"{a}–{b} ({w}): {a} and {b} are already joined by the tree, so it would close a cycle. Skip it.",
                   mark={f"k{i}": "wrong", f"w{i}": "dim"}, tint={_key(a, b): "dim"},
                   tint_glance={_key(a, b): "wrong"})
    names = ", ".join(f"{a}–{b}" for a, b, _w in taken)
    if len(taken) == need:
        end = f"{need} edges join all {need + 1} vertices: the tree is complete. Minimum weight {total}."
    else:
        end = f"The graph is not connected: a forest of {names}, weight {total}."
    m.step(end, mark={"tv": "done"} | {f"k{i}": "dim" for i in order if edges[i] not in taken
                                         and m.base.get(f"k{i}") != "wrong"})
    return run.raw


# ── Which question asks for one ───────────────────────────────────────────

_DIJKSTRA = re.compile(r"\bdijkstra|\bshortest[\s-]+paths?\b|\bshortest distances?\b", re.I)
_PRIM = re.compile(r"\bprim'?s?\b(?!e|ar)", re.I)
_KRUSKAL = re.compile(r"\bkruskal", re.I)
_MST = re.compile(r"\bminimum[\s-]+(?:cost\s+)?spanning[\s-]+trees?\b|\bmst\b", re.I)
_NOT_THIS = re.compile(r"\b(bellman|floyd|warshall|a\*|a-star|heuristic|negative|unweighted|bfs|breadth|"
                       r"complexity|vs\.?|versus|difference|compare|proof|why does|applications?)\b", re.I)


def match(topic: str | None) -> dict | None:
    """The weighted-graph run a question asks for, or None. Never raises."""
    if not topic or _NOT_THIS.search(topic):
        return None
    try:
        edges = parse_edges(topic) or None
        if edges is None and re.search(r"(?<![\w.])(?:[A-Za-z]|\d{1,2})\s*[-–—]\s*(?:[A-Za-z]|\d{1,2})(?![\w.])", topic):
            return None                     # edges without weights: not this graph to guess at
        found = _START.search(topic)
        start = found.group(1).upper() if found and found.group(1).isalpha() else (found.group(1) if found else None)
        directed = bool(re.search(r"\bdirected\b", topic, re.I)) and not re.search(r"\bundirected\b", topic, re.I)
        if _DIJKSTRA.search(topic):
            return dijkstra(edges, start, directed)
        if _KRUSKAL.search(topic):
            return kruskal(edges)
        if _PRIM.search(topic) or _MST.search(topic):
            return prim(edges, start)
    except (ValueError, KeyError, ZeroDivisionError):
        return None
    return None
