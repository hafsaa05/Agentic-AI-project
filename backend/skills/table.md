---
name: table
when: a grid filled one cell at a time that the dp_table tool does not run: edit distance, matrix chain, number of ways, truth tables, matrix multiplication, Pascal's triangle
words: edit distance|levenshtein|matrix chain|number of ways|dynamic programming|\bdp\b|tabulation|truth table|matri(x|ces)|pascal'?s triangle|multiplication table
---
SKILL CARD: A TABLE FILLED ONE CELL AT A TIME
Layout
- Column labels are notes in row 0 (from column 1 on); row labels are notes in column 0 (from
  row 1 on). Every cell of the table is a "cell" item at [column, row], starting at [1, 1].
- What the problem gives (a matrix, the base cases, the inputs of a truth table) is visible
  from the start. A cell that has to be worked out starts "hidden": true and appears with
  "show" in the step that computes it.
- At most 6 columns and 6 rows of cells: choose a smaller input when the table would be bigger.
- In the first step, say once what a cell means ("dp[i][w] = best value with the first i items
  and capacity w").
Steps, one cell at a time in the true order (row by row, left to right):
- mark the cells it is computed FROM "compare", "show" the new cell marked "active", and say the
  rule with the real numbers: "dp[2][3] = max(dp[1][3], 4 + dp[1][1]) = max(5, 7) = 7";
- in the next step the compared cells and the new cell go back to "plain".
- After the first two rows were done cell by cell, a later row may be filled in one step if
  the run would otherwise pass 26 steps; say so ("Row 4 the same way: 0, 3, 4, 7").
- The last step marks the answer cell "done" and says the answer.
Tiny example of one step (a Fibonacci table):
items [{"id":"t","text":"F(n)","at":[0,1],"kind":"note"},{"id":"f0","text":"0","at":[1,1]},
       {"id":"f1","text":"1","at":[2,1]},{"id":"f2","text":"1","at":[3,1],"hidden":true}]
step  {"say":"F(2) = F(1) + F(0) = 1 + 0 = 1.","show":["f2"],
       "mark":{"f0":"compare","f1":"compare","f2":"active"}}
