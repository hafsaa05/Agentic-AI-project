"""Weighted graphs computed by code (backend/trace_weighted): Dijkstra, Prim,
Kruskal. Every run is replayed and compared with a separate implementation;
the coloured edges at the end must be exactly the tree the algorithm found."""

import heapq
import itertools
import random

import pytest

from backend import live_trace, trace_library, trace_weighted as tw


def _played(raw: dict) -> tuple[dict, list[dict]]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not [p for p in problems if "too thin" not in p], problems
    assert spec["cols"] <= 16 and spec["rows"] <= 10
    assert all(len(s["say"]) <= 118 and "…" not in s["say"] for s in spec["steps"])
    return spec, live_trace.replay(spec)


def _graph(rng: random.Random) -> list[tuple[str, str, int]]:
    n = rng.randint(3, 7)
    names = [chr(65 + i) for i in range(n)]
    edges = [(names[i], names[rng.randrange(i)], rng.randint(1, 15)) for i in range(1, n)]
    pairs = [p for p in itertools.combinations(names, 2) if not any({p[0], p[1]} == {a, b} for a, b, _ in edges)]
    edges += [(a, b, rng.randint(1, 15)) for a, b in rng.sample(pairs, min(rng.randint(0, 5), len(pairs)))]
    return edges


def _shortest(edges, start):
    adj = {}
    for a, b, w in edges:
        adj.setdefault(a, []).append((b, w))
        adj.setdefault(b, []).append((a, w))
    dist, pq = {start: 0}, [(0, start)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist[u]:
            continue
        for v, w in adj[u]:
            if d + w < dist.get(v, 10 ** 9):
                dist[v] = d + w
                heapq.heappush(pq, (d + w, v))
    return dist


def _mst_weight(edges):
    parent = {v: v for a, b, _ in edges for v in (a, b)}

    def find(v):
        while parent[v] != v:
            v = parent[v]
        return v
    total = 0
    for a, b, w in sorted(edges, key=lambda e: e[2]):
        if find(a) != find(b):
            parent[find(a)] = find(b)
            total += w
    return total


def test_dijkstra_matches_a_separate_implementation_and_ends_on_its_tree():
    rng = random.Random(21)
    for _ in range(120):
        edges = _graph(rng)
        start = rng.choice(sorted({v for a, b, _ in edges for v in (a, b)}))
        spec, frames = _played(tw.dijkstra(edges, start))
        want = _shortest(edges, start)
        final = frames[-1]["items"]
        assert {v: int(final[f"d{v}"]["text"]) for v in want} == want
        weight = {frozenset((a, b)): w for a, b, w in edges}
        tree = [l for l, t in zip(spec["links"], frames[-1]["tints"]) if t == "done"]
        assert len(tree) == len(want) - 1
        for link in tree:                       # every green edge is on a shortest path
            u, v = link["from"][1:], link["to"][1:]
            assert abs(want[u] - want[v]) == weight[frozenset((u, v))]


def test_spanning_trees_have_the_minimum_weight():
    rng = random.Random(22)
    for _ in range(120):
        edges = _graph(rng)
        for raw in (tw.prim(edges), tw.kruskal(edges)):
            spec, frames = _played(raw)
            assert int(frames[-1]["items"]["tv"]["text"]) == _mst_weight(edges)
            vertices = {v for a, b, _ in edges for v in (a, b)}
            assert sum(1 for t in frames[-1]["tints"] if t == "done") == len(vertices) - 1


def test_edges_looked_at_are_amber_for_one_step_only():
    spec, frames = _played(tw.prim(None, "A"))
    looked = [n for n, f in enumerate(frames) if "compare" in f["tints"]]
    assert looked                                   # the edges leaving the tree
    for n in looked:
        assert "compare" not in frames[n + 1]["tints"]
        assert frames[n + 1]["tints"].count("done") == frames[n]["tints"].count("done") + 1


def test_weights_sit_beside_their_edges_and_clear_of_the_vertices():
    for raw in (tw.dijkstra(None, "A"), tw.prim(None), tw.kruskal(None)):
        spec, _ = _played(raw)
        nodes = [it["at"] for it in spec["items"] if it["kind"] == "node"]
        weights = [it for it in spec["items"] if it["id"].startswith("w")]
        assert len(weights) == len(tw.DEFAULT)
        for w in weights:
            assert all(abs(w["at"][0] - x) >= 0.6 or abs(w["at"][1] - y) >= 0.6 for x, y in nodes)


@pytest.mark.parametrize("text,edges", [
    ("A-B 4, A-C 2", [("A", "B", 4), ("A", "C", 2)]),
    ("a-b:7, b-c=3", [("A", "B", 7), ("B", "C", 3)]),
    ("1-2 (5), 2-3 (1)", [("1", "2", 5), ("2", "3", 1)]),
])
def test_edges_are_read_with_their_weights(text, edges):
    assert tw.parse_edges(text) == edges


@pytest.mark.parametrize("topic,name,ending", [
    ("dijkstra", "dijkstra", "All distances are final. From A: B 3, C 2, D 8, E 10, F 12."),
    ("shortest path from B in A-B 3, B-C 1, A-C 5", "dijkstra", "From B: A 3, C 1."),
    ("prim's algorithm", "prim_mst", "Minimum weight 12."),
    ("minimum spanning tree of 1-2 3, 1-3 1, 2-3 7, 2-4 5, 3-4 2, 4-5 7, 3-5 8", "prim_mst", "Minimum weight 13."),
    ("kruskal's algorithm", "kruskal_mst", "Minimum weight 12."),
])
def test_questions_find_their_run(topic, name, ending):
    raw = trace_library.match(topic)
    assert raw["name"] == name and raw["steps"][-1]["say"].endswith(ending)


@pytest.mark.parametrize("topic", ["bellman ford", "floyd warshall", "dijkstra vs bellman ford",
                                   "time complexity of dijkstra", "prime numbers",
                                   "prim on A-B, B-C, A-C"])        # no weights given: not a graph to guess at
def test_other_questions_are_left_alone(topic):
    assert tw.match(topic) is None


def test_a_graph_that_falls_apart_says_so():
    edges = [("A", "B", 2), ("B", "C", 3), ("D", "E", 1)]
    said = tw.dijkstra(edges, "A")["steps"][-1]["say"]
    assert "D and E cannot be reached" in said
    assert "not connected" in tw.kruskal(edges)["steps"][-1]["say"]
