---
name: machine
when: a machine stepping through states or time slots: finite automata (DFA, NFA), Turing machine, CPU scheduling (FCFS, SJF, round robin, Gantt chart), page replacement (FIFO, LRU), logic gates evaluated
words: automat|\bdfa\b|\bnfa\b|finite state|state machine|turing machine|round robin|\bfcfs\b|\bsjf\b|cpu scheduling|gantt|page replacement|\blru\b|logic gates?|and gate|or gate|nand|flip[\s-]?flop
---
SKILL CARD: A MACHINE STEPPING THROUGH STATES OR TIME
Layout
- States are "node" items on one or two rows, 2 columns apart; transitions are links with
  "arrow": true, and the symbol of each transition is a note halfway along it.
- The input is a row of "cell" items below the machine, with a "pointer" under the symbol being
  read; it moves one cell per step.
- Scheduling: a Gantt chart is a row of "cell" items, one per time slot (at most 12), each
  starting "hidden": true and shown in its step; the ready queue is a row of cells above it.
- Page replacement: the page frames are a column of cells that "set" their value; the reference
  string is a row of cells with a pointer.
Steps
- One symbol, one time slot or one reference per step: mark the current state or process
  "active", move the pointer, say "in q1 reading 0: go to q2" or "t = 3: P2 runs (shortest burst)".
- A hit is "done", a fault or rejected input "wrong"; an accepting state at the end "done".
- The last step says the result (accepted or not, average waiting time, number of faults).
