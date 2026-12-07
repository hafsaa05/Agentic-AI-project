---
name: weighted_graph
when: graph procedures the weighted_graph tool does not run: Bellman-Ford, Floyd-Warshall, A*, topological sort, max flow
words: bellman|floyd|warshall|a\*|a-star|topological|max(imum)? flow|ford[\s-]fulkerson|weighted graph
---
SKILL CARD: A WEIGHTED GRAPH
Layout
- 4 to 6 vertices, each a "node" with one letter, at least 2 columns or 2 rows from any other
  vertex, e.g. A [0,1], B [2,0], C [2,2], D [4,0], E [4,2], F [6,1].
- Every edge is a link (visible from the start). Its weight is a "note" exactly halfway between
  its two vertices (halves allowed), e.g. the A-B weight at [1,0.5]. Never put a weight on a node.
- A distance table under the graph: one note per vertex in row 4 as a title ("A", "B", ...) and
  one "cell" under each in row 5 with the current value ("∞" or a number).
Steps
- Dijkstra: pick the unfinished vertex with the smallest distance and say why; mark it "done".
  For each of its neighbours: mark the neighbour "compare", say "dist[C] = min(∞, 2 + 3) = 5",
  "set" its distance cell and mark the cell "active" if it improved.
- Prim / Kruskal: look at one edge per step: mark its two vertices "compare", say why it is
  taken or skipped ("C-D, weight 1, the smallest left: it joins two different trees"); a taken
  edge's vertices become "done", a skipped edge's weight note is marked "wrong".
- Topological sort: the vertex with no incoming edges left is marked "done" and moves into an
  output row of cells at the bottom, one per step.
- The last step says the result (the shortest distance, the tree's total weight, the order)
  and marks it "done".
