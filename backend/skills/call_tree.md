---
name: call_tree
when: recursion the recursion tool does not run: tower of Hanoi, recursive binary search, permutations, backtracking (N-queens, subsets)
words: tower of hanoi|\bhanoi\b|backtrack|n[\s-]?queens|permutations of|subsets of|recursive binary search
---
SKILL CARD: RECURSION AS A TREE OF CALLS
Layout
- Every call is a "node" whose text is the call, short: "f(3)", "fib(2)", "h(2)" (at most 8
  characters). The first call sits at the top centre of row 0; the calls it makes sit one row
  lower, spread left to right (halves allowed: a parent is centred over its children).
- Leave 2 rows between levels only if you need room; otherwise one row per level.
- A link joins each call to the calls it makes. Every link has "hidden": true and is shown
  with "link" in the step where that call is made. Every node except the first starts
  "hidden": true.
- At most 4 levels and 9 calls: choose a small argument (fib(4), 4!).
Steps, in the exact order the computer runs them:
- a call is made: "show" its node, "link" it to its caller, mark it "active" (the caller goes
  back to "plain") and say why: "fib(4) needs fib(3) first".
- a base case: "set" its text to its value ("f(1)=1"), mark it "done", say the base rule.
- a call returns: "set" its text to "call=value" ("f(3)=6"), mark it "done", mark its caller
  "active" again, and say the arithmetic: "3 × f(2) = 3 × 2 = 6, back to f(4)".
- The last step is the first call returning the answer, marked "done".
Tiny example of one step:
step {"say":"f(3) needs f(2) first: 3 × f(2).","show":["c2"],"link":[["c3","c2"]],
      "mark":{"c3":"plain","c2":"active"}}
