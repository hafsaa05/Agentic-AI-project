"""Tree and graph dry runs the board runs itself.

Breadth-first and depth-first search, the four tree traversals and binary
search tree insertion are on every syllabus, and a model asked to carry a
queue, a visited set and a drawing through fifteen steps loses one of them.
These tracers execute the procedure on the learner's own graph or numbers
and record it in the trace format of ``backend/live_trace``.
"""

from __future__ import annotations

import re

from backend.trace_library import _NUMBER, _Run, _listing

_DEFAULT_EDGES = [("A", "B"), ("A", "C"), ("B", "D"), ("B", "E"), ("C", "F"), ("E", "F")]
_DEFAULT_TREE = [50, 30, 70, 20, 40, 60, 80]
_MAX_VERTICES = 8
_MAX_ROWS = 10

_EDGE = re.compile(r"(?<![\w.])([A-Za-z]|\d{1,2})\s*(?:-|–|—|->|→)\s*([A-Za-z]|\d{1,2})(?![\w.])")
_START = re.compile(r"\b(?:from|start(?:ing)?(?:\s+(?:at|from))?|source(?:\s+(?:is|=))?|root)\s+"
                    r"(?:(?:vertex|node)\s+)?([A-Za-z]|\d{1,2})\b", re.I)


def _say(text: str) -> str:
    return text if len(text) <= 118 else text[:115].rstrip(" ,;") + "…"


# ── Graphs ────────────────────────────────────────────────────────────────

def _graph(edges: list[tuple[str, str]], directed: bool) -> dict[str, list[str]]:
    adj: dict[str, list[str]] = {}
    for a, b in edges:
        adj.setdefault(a, [])
        adj.setdefault(b, [])
        if b not in adj[a]:
            adj[a].append(b)
        if not directed and a not in adj[b]:
            adj[b].append(a)
    for k in adj:
        adj[k].sort(key=_order)
    return adj


def _order(label: str) -> tuple:
    return (0, int(label), "") if label.isdigit() else (1, 0, label)


def _layout(adj: dict[str, list[str]], start: str, spread: float) -> tuple[dict[str, list[float]], int]:
    """Vertices in rows by distance from the start, each row ordered under its parents."""
    both: dict[str, set[str]] = {k: set(v) for k, v in adj.items()}
    for k, vs in adj.items():
        for v in vs:
            both[v].add(k)
    level = {start: 0}
    rows = [[start]]
    while True:
        nxt = sorted({v for u in rows[-1] for v in both[u] if v not in level}, key=_order)
        if not nxt:
            break
        for v in nxt:
            level[v] = len(rows)
        rows.append(nxt)
    rest = sorted((k for k in adj if k not in level), key=_order)
    if rest:
        rows.append(rest)
    x: dict[str, float] = {}
    widest = max(len(r) for r in rows)
    step = min(2.0, (spread - 1) / max(widest - 1, 1)) if widest > 1 else 2.0
    centre = (spread - 1) / 2
    for depth, row in enumerate(rows):
        if depth:
            # Under the mean position of the parents above: fewer crossing edges.
            def under(v: str) -> float:
                ups = [x[u] for u in both[v] if u in x]
                return sum(ups) / len(ups) if ups else centre
            row.sort(key=lambda v: (under(v), _order(v)))
        for i, v in enumerate(row):
            x[v] = round(centre + (i - (len(row) - 1) / 2) * step, 2)
    return {v: [x[v], float(r)] for r, row in enumerate(rows) for v in row}, len(rows)


def bfs(edges: list[tuple[str, str]], start: str | None = None, directed: bool = False) -> dict | None:
    adj = _graph(edges, directed)
    if not 2 <= len(adj) <= _MAX_VERTICES:
        return None
    start = start if start in adj else min(adj, key=_order)
    n = len(adj)
    width = max(n, 5)
    pos, depth = _layout(adj, start, width)
    queue_row, order_row = depth + 0.3, depth + 1.3
    if order_row + 1 > _MAX_ROWS:
        return None
    run = _Run("bfs", "breadth-first search", f"BFS from {start}" + (" (directed)" if directed else ""))
    for v in adj:
        run.item(f"n{v}", v, pos[v], "node")
    run.raw["links"] = [{"from": f"n{a}", "to": f"n{b}", **({"arrow": True} if directed else {})}
                        for a, b in _unique(edges, directed)]
    run.item("lq", "queue", [-1.2, queue_row], "note")
    run.item("lo", "order", [-1.2, order_row], "note")
    for v in adj:
        run.item(f"q{v}", v, pos[v], hidden=True)
    queue: list[str] = [start]
    seen = {start}
    order: list[str] = []
    run.step(f"Start at {start}: mark it visited and enqueue it.", show=[f"q{start}"],
             move={f"q{start}": [0, queue_row]}, mark={f"n{start}": "compare"})
    current: str | None = None
    while queue:
        u = queue.pop(0)
        fresh = [v for v in adj[u] if v not in seen]
        old = [v for v in adj[u] if v in seen]
        move = {f"q{u}": [len(order), order_row]} | {f"q{v}": [i, queue_row] for i, v in enumerate(queue)}
        mark = {f"n{u}": "active", f"q{u}": "done"} | ({f"n{current}": "done"} if current else {})
        if fresh:
            tail = f"Unvisited neighbour{'s' if len(fresh) > 1 else ''}: {_listing(fresh)}."
        elif len(old) == 1:
            tail = f"Neighbour {old[0]} is already visited."
        elif adj[u]:
            tail = f"Neighbours {_listing(old)} are already visited."
        else:
            tail = "It has no neighbours."
        run.step(_say(f"Dequeue {u} and add it to the order. {tail}"),
                 move=move, mark=mark)
        order.append(u)
        current = u
        for v in fresh:
            seen.add(v)
            queue.append(v)
            run.step(_say(f"{v} is not visited yet: mark it and enqueue it."),
                     show=[f"q{v}"], move={f"q{v}": [len(queue) - 1, queue_row]}, mark={f"n{v}": "compare"})
    unreached = [v for v in adj if v not in seen]
    end = f"Queue empty. BFS order: {_listing(order)}."
    if unreached:
        end += f" {_listing(unreached)} cannot be reached from {start}."
    run.step(_say(end), mark={f"n{current}": "done"} | {f"n{v}": "dim" for v in unreached})
    return run.raw


def dfs(edges: list[tuple[str, str]], start: str | None = None, directed: bool = False) -> dict | None:
    adj = _graph(edges, directed)
    if not 2 <= len(adj) <= _MAX_VERTICES:
        return None
    start = start if start in adj else min(adj, key=_order)
    n = len(adj)
    width = max(n, 5)
    pos, depth = _layout(adj, start, width)
    stack_row, order_row = depth + 0.3, depth + 1.3
    if order_row + 1 > _MAX_ROWS:
        return None
    run = _Run("dfs", "depth-first search", f"DFS from {start}" + (" (directed)" if directed else ""))
    for v in adj:
        run.item(f"n{v}", v, pos[v], "node")
    run.raw["links"] = [{"from": f"n{a}", "to": f"n{b}", **({"arrow": True} if directed else {})}
                        for a, b in _unique(edges, directed)]
    run.item("ls", "stack", [-1.2, stack_row], "note")
    run.item("lo", "order", [-1.2, order_row], "note")
    for v in adj:
        run.item(f"s{v}", v, pos[v], hidden=True)
        run.item(f"o{v}", v, pos[v], hidden=True)
    order: list[str] = []
    stack: list[str] = []
    seen: set[str] = set()

    def visit(u: str, came_from: str | None) -> None:
        seen.add(u)
        stack.append(u)
        how = (f"Start at {start}" if came_from is None
               else f"First unvisited neighbour of {came_from}: {u}")
        run.step(_say(f"{how}. Add {u} to the order and push it."),
                 show=[f"s{u}", f"o{u}"],
                 move={f"s{u}": [len(stack) - 1, stack_row], f"o{u}": [len(order), order_row]},
                 mark={f"n{u}": "active", f"o{u}": "done"} | ({f"n{came_from}": "compare"} if came_from else {}))
        order.append(u)
        for v in adj[u]:
            if v not in seen:
                visit(v, u)
                run.raw["steps"][-1].setdefault("mark", {})[f"n{u}"] = "active"
        stack.pop()
        back = f"back to {stack[-1]}" if stack else "the stack is empty"
        done = "has no unvisited neighbours" if adj[u] else "has no neighbours"
        run.step(_say(f"{u} {done}: pop it, {back}."), hide=[f"s{u}"],
                 mark={f"n{u}": "done"} | ({f"n{stack[-1]}": "active"} if stack else {}))

    visit(start, None)
    unreached = [v for v in adj if v not in seen]
    end = f"All reachable vertices visited. DFS order: {_listing(order)}."
    if unreached:
        end = f"DFS order: {_listing(order)}. {_listing(unreached)} cannot be reached from {start}."
    run.step(_say(end), mark={f"n{start}": "done"} | {f"n{v}": "dim" for v in unreached})
    return run.raw


def _unique(edges: list[tuple[str, str]], directed: bool) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for a, b in edges:
        if a == b or (a, b) in out or (not directed and (b, a) in out):
            continue
        out.append((a, b))
    return out


# ── Binary trees ──────────────────────────────────────────────────────────

class _Tree:
    """A binary search tree built by inserting values in the given order."""

    def __init__(self, values: list[int]):
        self.left: dict[int, int] = {}
        self.right: dict[int, int] = {}
        self.parent: dict[int, int] = {}
        self.depth: dict[int, int] = {}
        self.order: list[int] = []
        for v in values:
            if v in self.depth:
                continue
            if not self.order:
                self.depth[v] = 0
            else:
                at = self.order[0]
                while True:
                    side = self.left if v < at else self.right
                    if at in side:
                        at = side[at]
                        continue
                    side[at] = v
                    self.parent[v] = at
                    self.depth[v] = self.depth[at] + 1
                    break
            self.order.append(v)
        self.root = self.order[0]
        ranked = sorted(self.order)
        self.pos = {v: [float(ranked.index(v)), float(self.depth[v])] for v in self.order}

    def path(self, v: int) -> list[int]:
        """Nodes compared on the way down to where v is (or would be)."""
        out, at = [], self.root
        while at is not None:
            out.append(at)
            if v == at:
                break
            at = (self.left if v < at else self.right).get(at)
        return out

    def height(self) -> int:
        return max(self.depth.values())


def _fit(values: list[int], extra_rows: int) -> list[int]:
    """Drop values until the tree is at most 7 nodes and fits the board."""
    values = list(dict.fromkeys(values))[:7]
    while len(values) > 1 and _Tree(values).height() + 1 + extra_rows > _MAX_ROWS:
        values.pop()
    return values


def _tree_run(name: str, subject: str, caption: str, tree: _Tree) -> _Run:
    run = _Run(name, subject, caption)
    for v in tree.order:
        run.item(f"t{v}", v, tree.pos[v], "node")
    run.raw["links"] = [{"from": f"t{tree.parent[v]}", "to": f"t{v}"} for v in tree.order if v in tree.parent]
    return run


def traversal(values: list[int], kind: str) -> dict | None:
    """Inorder, preorder, postorder or level order on a BST built from values."""
    values = _fit(values or _DEFAULT_TREE, 3)
    if len(values) < 2:
        return None
    tree = _Tree(values)
    out_row = tree.height() + 1.4
    title = {"inorder": "Inorder", "preorder": "Preorder", "postorder": "Postorder", "level": "Level-order"}[kind]
    rule = {"inorder": "left, node, right", "preorder": "node, left, right",
            "postorder": "left, right, node", "level": "level by level, left to right"}[kind]
    run = _tree_run(f"{kind}_traversal", f"{title.lower()} traversal",
                    f"{title} traversal ({rule}) of the BST from {_listing(values)}", tree)
    written: list[int] = []

    if kind == "level":
        # The queue's own box travels down into the output when it is taken.
        queue_row, out_row = out_row, out_row + 1
        run.item("lq", "queue", [-1.2, queue_row], "note")
        run.item("lo", "output", [-1.2, out_row], "note")
        for v in tree.order:
            run.item(f"q{v}", v, tree.pos[v], hidden=True)
        queue = [tree.root]
        run.step(f"Level order uses a queue. Start with the root, {tree.root}.", show=[f"q{tree.root}"],
                 move={f"q{tree.root}": [0, queue_row]}, mark={f"t{tree.root}": "compare"})
        while queue:
            u = queue.pop(0)
            kids = [k for k in (tree.left.get(u), tree.right.get(u)) if k is not None]
            tail = (f"Add its children {_listing(kids)} to the queue." if len(kids) > 1
                    else f"Add its child {kids[0]} to the queue." if kids else "It has no children.")
            shift = {f"q{v}": [i, queue_row] for i, v in enumerate(queue)}
            run.step(_say(f"Take {u} from the front of the queue and write it. {tail}"),
                     move={f"q{u}": [len(written), out_row]} | shift,
                     mark={f"t{u}": "done", f"q{u}": "done"})
            written.append(u)
            for k in kids:
                queue.append(k)
                run.raw["steps"].append({"say": _say(f"{k} joins the back of the queue."), "show": [f"q{k}"],
                                         "move": {f"q{k}": [len(queue) - 1, queue_row]},
                                         "mark": {f"t{k}": "compare"}})
        last = run.raw["steps"][-1]
        last["say"] = _say(f"Take {written[-1]}, the last one, and write it: the queue is empty. "
                           f"Level order: {_listing(written)}.")
        return run.raw

    run.item("lo", "output", [-1.2, out_row], "note")
    for v in tree.order:
        run.item(f"o{v}", v, tree.pos[v], hidden=True)

    def write(v: int, say: str) -> None:
        run.step(_say(say), show=[f"o{v}"], move={f"o{v}": [len(written), out_row]},
                 mark={f"t{v}": "done", f"o{v}": "done"})
        written.append(v)

    def walk(v: int | None) -> None:
        if v is None:
            return
        left, right = tree.left.get(v), tree.right.get(v)
        if left is None and right is None:
            write(v, f"{v} is a leaf: write {v}.")
            return
        if kind == "preorder":
            nxt = "go left" if left is not None else "no left child, so go right"
            write(v, f"At {v}: write the node first, {v}. Then {nxt}.")
            walk(left)
            if left is not None and right is not None:
                run.step(_say(f"Left subtree of {v} done: now go right, to {right}."), mark={f"t{right}": "compare"})
            walk(right)
        elif kind == "inorder":
            if left is not None:
                run.step(_say(f"At {v}: go to the left subtree first."), mark={f"t{v}": "compare"})
                walk(left)
                then = f", then go right to {right}" if right is not None else ""
                write(v, f"Left of {v} is done: write {v}{then}.")
            else:
                write(v, f"{v} has no left child: write {v}, then go right to {right}.")
            walk(right)
        else:
            run.step(_say(f"At {v}: both subtrees come before the node."), mark={f"t{v}": "compare"})
            walk(left)
            walk(right)
            write(v, f"Both subtrees of {v} are done: write {v}.")

    walk(tree.root)
    last = run.raw["steps"][-1]
    last["say"] = _say(last["say"].rstrip(".") + f". {title}: {_listing(written)}.")
    return run.raw


def bst_insert(values: list[int]) -> dict | None:
    values = _fit(values or _DEFAULT_TREE, 2)
    if len(values) < 2:
        return None
    tree = _Tree(values)
    run = _tree_run("bst_insert", "binary search tree insertion",
                    f"Insert {_listing(values)} into an empty binary search tree", tree)
    # The values wait in a row on top, in the order given, and each one flies
    # down to its place when its turn comes. The tree grows below them.
    place = {v: [p[0], p[1] + 1.3] for v, p in tree.pos.items()}
    for n, item in enumerate(run.raw["items"]):
        item["at"] = [float(n), 0.0]
    run.item("lw", "insert", [-1.3, 0], "note")
    for link in run.raw["links"]:
        link["hidden"] = True
    for v in tree.order:
        key = f"t{v}"
        if v == tree.root:
            run.step(f"The tree is empty, so the first value, {v}, becomes the root.", move={key: place[v]},
                     mark={key: "done"})
            continue
        path = tree.path(v)[:-1]
        for n, at in enumerate(path):
            side = "left" if v < at else "right"
            sign = "<" if v < at else ">"
            child = (tree.left if v < at else tree.right).get(at)
            start = f"Insert {v}. At the root: " if n == 0 else ""
            if child is not None and child != v:
                run.step(_say(f"{start}{v} {sign} {at}, go {side}."),
                         mark={f"t{at}": "compare", key: "active"})
            else:
                run.step(_say(f"{start}{v} {sign} {at} and its {side} is empty: {v} goes there."),
                         move={key: place[v]}, link=[[f"t{at}", key]],
                         mark={key: "done"} | {f"t{p}": "done" for p in path})
    run.step(_say(f"All values are in. Read left to right, the tree is in sorted order: "
                  f"{_listing(sorted(tree.order))}."), mark={f"t{v}": "done" for v in tree.order})
    return run.raw


def bst_search(values: list[int], target: int) -> dict | None:
    values = _fit(values or _DEFAULT_TREE, 1)
    if len(values) < 2:
        return None
    tree = _Tree(values)
    run = _tree_run("bst_search", "binary search tree search", f"Search for {target} in the BST from "
                    f"{_listing(values)}", tree)
    run.item("key", f"find {target}", [len(values) + 0.5, 0], "note")
    run.step(f"Look for {target}: start at the root, {tree.root}.", mark={f"t{tree.root}": "compare"})
    path = tree.path(target)
    for i, at in enumerate(path):
        if at == target:
            run.step(_say(f"{target} = {at}: found after {i + 1} comparison{'s' if i else ''}."),
                     mark={f"t{at}": "done"})
            return run.raw
        side, sign = ("left", "<") if target < at else ("right", ">")
        nxt = (tree.left if target < at else tree.right).get(at)
        if nxt is None:
            run.step(_say(f"{target} {sign} {at}, but {at} has no {side} child: {target} is not in the tree."),
                     mark={f"t{at}": "wrong", "key": "wrong"})
            return run.raw
        run.step(_say(f"{target} {sign} {at}: go {side}, to {nxt}."), mark={f"t{at}": "dim", f"t{nxt}": "compare"})
    return None


# ── Heaps ─────────────────────────────────────────────────────────────────

# Left-to-right place of each heap slot in a drawn complete tree.
_HEAP_X = {3: [1, 0, 2], 7: [3, 1, 5, 0, 2, 4, 6]}


def heap_sort(values: list[int], build_only: bool = False) -> dict | None:
    """Max-heap sort: the array on top, the same heap drawn as a tree below.

    A swap moves the two boxes in the array AND the two circles in the tree,
    and the tree's edges are re-drawn between whichever values now stand in
    parent and child slots, so the picture is always the heap the array holds.
    """
    values = list(values[:7])
    n = len(values)
    if n < 2:
        return None
    width = 3 if n <= 3 else 7
    off = (width - n) / 2
    tree_top = 2.4
    name = "build_max_heap" if build_only else "heap_sort"
    caption = (f"Build a max heap from {_listing(values)}" if build_only
               else f"Heap sort on {_listing(values)} (max heap)")
    run = _Run(name, "building a max heap" if build_only else "heap sort", caption)

    def tree_at(slot: int) -> list[float]:
        return [float(_HEAP_X[width][slot]), tree_top + (slot + 1).bit_length() - 1]

    for k in range(n):
        run.item(f"i{k}", str(k), [off + k, 0], "note")
    for k, v in enumerate(values):
        run.item(f"c{k}", v, [off + k, 1])
    for k, v in enumerate(values):
        run.item(f"n{k}", v, tree_at(k), "node")
    at = list(range(n))                       # at[slot] = which value (by first index) stands there
    value = dict(enumerate(values))

    def edges(size: int) -> set[frozenset]:
        return {frozenset((f"n{at[(c - 1) // 2]}", f"n{at[c]}")) for c in range(1, size)}

    start = edges(n)
    run.raw["links"] = [{"from": f"n{a}", "to": f"n{b}", **({} if frozenset((f"n{a}", f"n{b}")) in start
                                                             else {"hidden": True})}
                        for a in range(n) for b in range(a + 1, n)]
    looked: set[int] = set()                  # values marked "compare" by the last step
    done: set[int] = set()

    def marks(now: dict[int, str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for k in looked - set(now) - done:
            out[f"c{k}"] = out[f"n{k}"] = "plain"
        for k, m in now.items():
            out[f"c{k}"] = out[f"n{k}"] = m
        looked.clear()
        looked.update(k for k, m in now.items() if m == "compare")
        return out

    def swap(a: int, b: int, say: str, size_after: int, now: dict[int, str]) -> None:
        before = edges(size_now[0])
        x, y = at[a], at[b]
        at[a], at[b] = y, x
        size_now[0] = size_after
        after = edges(size_after)
        run.step(_say(say), move={f"c{x}": [off + b, 1], f"c{y}": [off + a, 1],
                                  f"n{x}": tree_at(b), f"n{y}": tree_at(a)},
                 mark=marks(now),
                 link=[sorted(e) for e in after - before], unlink=[sorted(e) for e in before - after])

    size_now = [n]

    def sift(i: int, size: int) -> None:
        while True:
            kids = [c for c in (2 * i + 1, 2 * i + 2) if c < size]
            if not kids:
                return
            big = max(kids, key=lambda c: value[at[c]])
            v, kv = value[at[i]], [value[at[c]] for c in kids]
            named = _listing(kv)
            if value[at[big]] > v:
                child = "child" if len(kids) == 1 else "children"
                swap(i, big, f"At {v}: {child} {named}. {value[at[big]]} is bigger, so swap it with {v}.",
                     size, {at[i]: "compare", at[big]: "compare"})
                i = big
            else:
                child = "Its child" if len(kids) == 1 else "Its children"
                verb = "is" if len(kids) == 1 else "are"
                run.step(_say(f"At {v}: {child.lower()} {named} {verb} not bigger, so {v} stays."),
                         mark=marks({at[i]: "compare", **{at[c]: "compare" for c in kids}}))
                return

    last_parent = n // 2 - 1
    run.step(_say(f"Build the max heap: fix each parent from index {last_parent} back to the root, "
                  "so every parent beats its children."), mark=marks({at[last_parent]: "active"}))
    for i in range(last_parent, -1, -1):
        sift(i, n)
    top = value[at[0]]
    if build_only:
        run.step(_say(f"Max heap built: {_listing(value[k] for k in at)}. The largest, {top}, is at the root."),
                 mark=marks({k: "done" for k in at}))
        return run.raw
    run.step(_say(f"Max heap built. The largest value, {top}, is at the root."), mark=marks({at[0]: "active"}))
    for end in range(n - 1, 0, -1):
        big, last = at[0], at[end]
        done.add(big)
        swap(0, end, f"Swap the root {value[big]} with the last heap value {value[last]}: "
                     f"{value[big]} is now in its final place.", end, {big: "done", last: "active"})
        sift(0, end)
    done.add(at[0])
    run.step(_say(f"Only {value[at[0]]} is left in the heap, so it is in place. "
                  f"Sorted: {_listing(value[k] for k in at)}."), mark=marks({at[0]: "done"}))
    return run.raw


# ── Which one a topic asks for ────────────────────────────────────────────

_GRAPH_TOPICS = [
    (re.compile(r"\b(bfs|breadth[\s-]?first)\b", re.I), "bfs"),
    (re.compile(r"\b(dfs|depth[\s-]?first)\b", re.I), "dfs"),
]
_TREE_TOPICS = [
    (re.compile(r"\bin[\s-]?order\b", re.I), "inorder"),
    (re.compile(r"\bpre[\s-]?order\b", re.I), "preorder"),
    (re.compile(r"\bpost[\s-]?order\b", re.I), "postorder"),
    (re.compile(r"\blevel[\s-]?order\b", re.I), "level"),
]
# "Put in order" or "post order" is ordinary English: only the one-word
# spelling, or a tree in the question, makes it a traversal.
_TREE_WORD = re.compile(r"\b(inorder|preorder|postorder|traversal|traverse|tree|bst)\b", re.I)
_BST = re.compile(r"\b(bst|binary\s+search\s+tree)\b", re.I)
_HEAP_SORT = re.compile(r"\bheap[\s-]?sort", re.I)
_BUILD_HEAP = re.compile(r"\b(build|construct|create|make)\w*\s+(a\s+)?max[\s-]?heap\b|\bheapify\b", re.I)
_SEARCH = re.compile(r"\b(?:search(?:ing)?|find|look(?:ing)?\s+up|locate)\b(?:\s+for)?\s+(-?\d{1,4})\b", re.I)
# Questions about the method rather than a run of it.
_NOT_A_RUN = re.compile(r"\b(vs\.?|versus|difference|differences|compare|comparison|complexity|"
                        r"applications?|advantages?|disadvantages?|uses of|real[\s-]life|"
                        r"spanning|dijkstra|topological|shortest)\b", re.I)


def match(topic: str) -> dict | None:
    if _NOT_A_RUN.search(topic):
        return None
    numbers = [int(m) for m in _NUMBER.findall(topic)]
    if _HEAP_SORT.search(topic) or _BUILD_HEAP.search(topic):
        if re.search(r"\bmin[\s-]?heap\b", topic, re.I):
            return None                       # only the max-heap version is run here
        given = numbers if len(numbers) >= 3 else [4, 10, 3, 5, 1, 8]
        return heap_sort(given, build_only=not _HEAP_SORT.search(topic))
    for pattern, kind in _TREE_TOPICS:
        if pattern.search(topic) and _TREE_WORD.search(topic):
            return traversal(numbers if len(numbers) >= 3 else [], kind)
    for pattern, name in _GRAPH_TOPICS:
        if pattern.search(topic):
            written = _EDGE.findall(topic)
            edges = [(a.upper(), b.upper()) for a, b in written]
            if len(edges) < 2:
                written, edges = [], list(_DEFAULT_EDGES)
            vertices = {v for pair in edges for v in pair}
            # "from B" names a start; "from a graph" does not, unless the
            # learner wrote the vertices in small letters themselves.
            small = any(ch.islower() for pair in written for ch in pair)
            start = next((m.group(1).upper() for m in _START.finditer(topic)
                          if m.group(1).upper() in vertices
                          and (m.group(1).isdigit() or m.group(1).isupper() or small)), None)
            directed = bool(re.search(r"\bdirected\b|->|→", topic, re.I)) and not re.search(r"\bundirected\b", topic, re.I)
            return (bfs if name == "bfs" else dfs)(edges, start, directed)
    if _BST.search(topic):
        found = _SEARCH.search(topic)
        if found:
            target = int(found.group(1))
            rest = [v for v in numbers if v != target] if numbers.count(target) == 1 else numbers
            return bst_search(rest if len(rest) >= 3 else [], target)
        return bst_insert(numbers if len(numbers) >= 3 else [])
    return None
