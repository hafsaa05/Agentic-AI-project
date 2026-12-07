"""Tree and graph dry runs computed by code (backend/trace_graphs).

Each run is replayed and read the way a learner reads the board: the boxes in
the bottom row at the end must spell the right visiting order, and no two
boxes may ever share a slot on the way there.
"""

import random
from collections import deque

import pytest

from backend import live_trace, trace_graphs, trace_library


def _checked(raw: dict) -> tuple[dict, list[dict]]:
    spec, problems = live_trace.check_trace_spec(raw)
    assert spec is not None, problems
    assert not any("on top of each other" in p or "do not exist" in p for p in problems), problems
    assert len(spec["steps"]) <= 40 and spec["rows"] <= live_trace.MAX_ROWS and spec["cols"] <= live_trace.MAX_COLS
    return spec, live_trace.replay(spec)


def _bottom_row(spec: dict, frame: dict) -> list[str]:
    kinds = {it["id"]: it["kind"] for it in spec["items"]}
    cells = [(v["at"], v["text"]) for k, v in frame["items"].items() if v["on"] and kinds[k] == "cell"]
    bottom = max(at[1] for at, _ in cells)
    return [text for at, text in sorted(cells) if abs(at[1] - bottom) < 1e-9]


def _ref_bfs(adj: dict, start: str) -> list[str]:
    seen, out, queue = {start}, [], deque([start])
    while queue:
        u = queue.popleft()
        out.append(u)
        for v in adj[u]:
            if v not in seen:
                seen.add(v)
                queue.append(v)
    return out


def _ref_dfs(adj: dict, start: str) -> list[str]:
    seen, out = set(), []

    def go(u):
        seen.add(u)
        out.append(u)
        for v in adj[u]:
            if v not in seen:
                go(v)

    go(start)
    return out


def test_bfs_and_dfs_on_the_default_graph():
    spec, frames = _checked(trace_library.match("BFS traversal of a graph"))
    assert _bottom_row(spec, frames[-1]) == list("ABCDEF")
    assert "BFS order: A, B, C, D, E, F" in spec["steps"][-1]["say"]
    spec, frames = _checked(trace_library.match("explain dfs of a graph"))
    assert _bottom_row(spec, frames[-1]) == list("ABDEFC")


def test_graph_runs_use_the_learners_edges_and_start():
    spec, frames = _checked(trace_library.match("depth first search starting at 3: 1-2, 1-3, 2-4, 3-4, 4-5"))
    assert _bottom_row(spec, frames[-1]) == ["3", "1", "2", "4", "5"]
    spec, frames = _checked(trace_library.match("bfs from B on graph with edges A-B, A-C, B-D, C-D, D-E"))
    assert _bottom_row(spec, frames[-1]) == ["B", "A", "D", "C", "E"]


def test_directed_graph_follows_arrows_and_reports_unreachable():
    raw = trace_library.match("directed graph dfs A->B, B->C, A->C, C->D, E->A")
    assert all(link.get("arrow") for link in raw["links"])
    spec, frames = _checked(raw)
    assert _bottom_row(spec, frames[-1]) == list("ABCD")
    assert "E cannot be reached from A" in spec["steps"][-1]["say"]
    assert frames[-1]["items"]["nE"]["mark"] == "dim"


@pytest.mark.parametrize("name", ["bfs", "dfs"])
def test_graph_runs_match_a_reference_on_random_graphs(name):
    rng = random.Random(11)
    fn, ref = (trace_graphs.bfs, _ref_bfs) if name == "bfs" else (trace_graphs.dfs, _ref_dfs)
    for trial in range(150):
        n = rng.randint(3, 8)
        names = list("ABCDEFGH"[:n]) if trial % 2 else [str(i) for i in range(1, n + 1)]
        edges = [(names[rng.randrange(i)], names[i]) for i in range(1, n)]
        edges += [tuple(rng.sample(names, 2)) for _ in range(rng.randint(0, 3))]
        rng.shuffle(edges)
        directed = trial % 5 == 0
        start = rng.choice(names)
        raw = fn(edges, start, directed)
        if raw is None:
            continue
        spec, frames = _checked(raw)
        assert _bottom_row(spec, frames[-1]) == ref(trace_graphs._graph(edges, directed), start), (edges, start)
        assert all(len(step["say"]) <= 118 and not step["say"].endswith("…") for step in spec["steps"])


def _ref_traversal(values: list[int], kind: str) -> list[str]:
    tree = trace_graphs._Tree(values)
    out: list[int] = []
    if kind == "level":
        queue = deque([tree.root])
        while queue:
            u = queue.popleft()
            out.append(u)
            queue.extend(k for k in (tree.left.get(u), tree.right.get(u)) if k is not None)
        return [str(v) for v in out]

    def walk(v):
        if v is None:
            return
        if kind == "preorder":
            out.append(v)
        walk(tree.left.get(v))
        if kind == "inorder":
            out.append(v)
        walk(tree.right.get(v))
        if kind == "postorder":
            out.append(v)

    walk(tree.root)
    return [str(v) for v in out]


@pytest.mark.parametrize("kind", ["inorder", "preorder", "postorder", "level"])
def test_tree_traversals_match_a_reference(kind):
    rng = random.Random(5)
    inputs = [[50, 30, 70, 20, 40, 60, 80], [1, 2, 3, 4, 5, 6, 7], [8, 3, 10, 1, 6, 14]]
    inputs += [rng.sample(range(1, 99), rng.randint(2, 9)) for _ in range(60)]
    for values in inputs:
        raw = trace_graphs.traversal(values, kind)
        spec, frames = _checked(raw)
        assert _bottom_row(spec, frames[-1]) == _ref_traversal(trace_graphs._fit(values, 3), kind), values


def test_default_inorder_reads_the_tree_in_sorted_order():
    spec, frames = _checked(trace_library.match("inorder traversal of a binary tree"))
    assert _bottom_row(spec, frames[-1]) == ["20", "30", "40", "50", "60", "70", "80"]
    assert spec["steps"][-1]["say"].endswith("Inorder: 20, 30, 40, 50, 60, 70, 80.")


def test_bst_insert_puts_every_value_where_a_bst_needs_it():
    raw = trace_library.match("insert 15, 10, 20, 8, 12, 25 into a BST")
    assert raw["name"] == "bst_insert"
    spec, frames = _checked(raw)
    end = frames[-1]["items"]
    tree = trace_graphs._Tree([15, 10, 20, 8, 12, 25])
    left = min(end[f"t{v}"]["at"][0] for v in tree.order)
    for v in tree.order:
        assert end[f"t{v}"]["at"][0] - left == sorted(tree.order).index(v)     # left-to-right = sorted
        assert end[f"t{v}"]["at"][1] > end["t15"]["at"][1] or v == 15          # below the root
        assert end[f"t{v}"]["mark"] == "done"
    assert all(frames[-1]["links"])                                     # every edge drawn by the end
    assert not any(frames[0]["links"])                                  # and none at the start


def test_bst_search_found_and_missing():
    spec, frames = _checked(trace_library.match("search 60 in bst"))
    assert frames[-1]["items"]["t60"]["mark"] == "done"
    spec, frames = _checked(trace_library.match("search for 35 in binary search tree 50 30 70 20 40"))
    assert "35 is not in the tree" in spec["steps"][-1]["say"]
    assert frames[-1]["items"]["t40"]["mark"] == "wrong"


@pytest.mark.parametrize("topic,name", [
    ("BFS of a graph", "bfs"),
    ("breadth first search", "bfs"),
    ("dfs using stack", "dfs"),
    ("depth-first traversal", "dfs"),
    ("preorder traversal", "preorder_traversal"),
    ("post-order traversal of 8 3 10 1 6", "postorder_traversal"),
    ("level order traversal", "level_traversal"),
    ("construct a binary search tree from 40 20 60", "bst_insert"),
    ("binary search tree search for 60", "bst_search"),
])
def test_topics_reach_the_right_run(topic, name):
    assert trace_library.match(topic)["name"] == name


@pytest.mark.parametrize("topic", [
    "difference between bfs and dfs",
    "time complexity of dfs",
    "applications of breadth first search",
    "dijkstra vs bellman ford",
    "how a deck of cards is put in order",
    "post order of events in the french revolution",
])
def test_questions_about_the_method_are_left_to_the_model(topic):
    assert trace_library.match(topic) is None


def _array(frame: dict) -> list[int]:
    return [int(v["text"]) for _, v in sorted(((v["at"][0], v) for k, v in frame["items"].items()
                                               if k.startswith("c")), key=lambda p: p[0])]


def test_heap_sort_sorts_and_keeps_tree_and_array_in_step():
    rng = random.Random(9)
    inputs = [[4, 10, 3, 5, 1, 8], [12, 11, 13, 5, 6, 7], [1, 2], [5, 5, 3, 5], [9, 8, 7, 6, 5, 4, 3]]
    inputs += [[rng.randint(1, 99) for _ in range(rng.randint(2, 7))] for _ in range(60)]
    for values in inputs:
        spec, frames = _checked(trace_graphs.heap_sort(list(values)))
        assert _array(frames[0]) == values
        assert _array(frames[-1]) == sorted(values), values
        assert all(v["mark"] == "done" for k, v in frames[-1]["items"].items() if k[0] in "cn")


def test_build_max_heap_ends_with_a_heap():
    for values in ([3, 9, 2, 1, 4, 5], [1, 2, 3, 4, 5, 6, 7], [7, 6, 5]):
        spec, frames = _checked(trace_graphs.heap_sort(values, build_only=True))
        heap = _array(frames[-1])
        assert sorted(heap) == sorted(values)
        assert all(heap[(i - 1) // 2] >= heap[i] for i in range(1, len(heap))), heap


def test_heap_edges_follow_the_values_that_move():
    spec, frames = _checked(trace_graphs.heap_sort([4, 10, 3]))
    shown = lambda f: {frozenset((l["from"], l["to"])) for l, on in zip(spec["links"], f["links"]) if on}
    assert shown(frames[0]) == {frozenset(("n0", "n1")), frozenset(("n0", "n2"))}      # 4 above 10 and 3
    # After the first swap 10 is the root: its edges now run to 4 and 3.
    swapped = next(f for f in frames if f["items"]["n1"]["at"][1] < f["items"]["n0"]["at"][1])
    assert shown(swapped) == {frozenset(("n1", "n0")), frozenset(("n1", "n2"))}


@pytest.mark.parametrize("topic,name", [
    ("heap sort", "heap_sort"),
    ("heap sort on 12 11 13 5 6 7", "heap_sort"),
    ("build a max heap from 3 9 2 1 4 5", "build_max_heap"),
    ("heapify 4 10 3 5 1", "build_max_heap"),
])
def test_heap_topics(topic, name):
    assert trace_library.match(topic)["name"] == name


def test_min_heap_and_heap_questions_go_to_the_model():
    assert trace_library.match("build a min heap from 3 9 2") is None
    assert trace_library.match("time complexity of heap sort") is None
