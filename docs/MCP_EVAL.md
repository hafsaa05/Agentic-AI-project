# Does Sir Jee make Claude better? A/B evaluation (2026-11-30)

## Setup

- **Questions**: 20 procedural questions, one or more per tracer family (sorting, binary search, BST, BFS, Dijkstra, Kruskal, recursion, three DP problems, long multiplication and division, LCM, fractions, a quadratic, two equation balances, molar mass, moles, a physics formula). File: `scripts/mcp_eval/questions.jsonl`. Every expected fact was computed by Sir Jee's tracers **and** checked by hand.
- **Modes**, same model and prompt, run headless with `claude -p` (`scripts/mcp_eval/run_eval.py`):
  - **plain**: the model alone. All built-in tools are off (`--tools ""`), so it cannot run code to check itself.
  - **sirjee**: the same, plus Sir Jee as its only MCP server (stdio).
  - Both use `--setting-sources ""` so local hooks and settings don't colour the answers.
- **Grading**: a separate Claude Haiku grader checked every expected fact and every visible step of working against ground truth (Python checks for arithmetic and DP tables). Score per question: 1 = all facts right and no working errors, 0.5 = facts right but a slip in the working, 0 = a fact wrong. Transcripts, `results.json` and `grades.json` are in `scripts/mcp_eval/runs/` (gitignored).

## Results

| Model | Mode | Score /20 | Sir Jee tool used | Total cost (20 q) | Avg time | Avg output tokens |
|---|---|---|---|---|---|---|
| Opus 5.5 | plain | **20** | - | $0.78 | 8.3 s | 775 |
| Opus 5.5 | sirjee | **20** (grader said 19.5; see note) | 20/20 | $1.03 | 11.3 s | 870 |
| Haiku 5.5 | plain | 19.5 | - | $0.02 | 6.8 s | 1053 |
| Haiku 5.5 | sirjee | 19.0 | 20/20 | $0.03 | 9.6 s | 998 |

Note: the Opus sirjee deduction (q20, "√0.2039 = 0.4515") was a grader mistake: √(2/9.81) = 0.451524, so 0.4515 is correct.

**Every final answer in all 80 runs was correct.** The deductions were slips in the shown working:
- Haiku plain, q16 (redox balance): a wrong chlorine bookkeeping line ("6 Cl⁻ pair with 2 K⁺ to give 2 KCl").
- Haiku sirjee, q19 (moles): "64 g O₂ is 4 mol" (it is 2 mol).
- Haiku sirjee, q20 (pendulum): a by-hand check "2.8371 s" (it is 2.8370).

Both sirjee slips came from the model's **own extra checks written outside the tool output**. Sir Jee's computed steps were right every time (checked against the tracer output for those questions).

## What this says

1. **Accuracy on textbook-sized problems**: Opus 5.5 and Haiku 5.5 already get these right on their own. Sir Jee did not raise the final-answer score here, because there was no room to raise it.
2. **Reliability of the steps**: with Sir Jee, every step the model copied from the tool was exact, while the plain runs have to be taken on trust. The remaining errors came from models re-deriving things the tool had already given them.
3. **Cost and speed**: Sir Jee adds one tool round-trip, about **+3 s and +30-40 % cost per answer** on Opus.
4. **Tool use is reliable**: with the server attached, both models picked the right tracer with valid arguments on **20/20** questions, with no retries needed.

## Where Sir Jee is likely to matter more (next experiments)

- **Harder or larger inputs**: longer arrays, bigger DP tables, 5-6 digit arithmetic, multi-step stoichiometry. These are where a model's own working drifts; the tracer limits (6 values, 4×3-digit multiply) cap this today.
- **Weaker / cheaper models** (small open models, older Gemini or GPT models) through the same MCP server.
- **The board**: the dry run is also a drawable lesson (`include_board`, `/lesson/<id>`), which a text-only answer can't give.
- **Stop models re-checking by hand**: both sirjee slips came from extra by-hand checks. Making the tool text stronger ("the steps are verified; do not add your own arithmetic") is a cheap fix to test.
- **Quiz correctness**: in the real `make_quiz` smoke run, the existing quiz generator wrote a question whose marked answer contradicts its own explanation (it marks "4 swaps" in the first pass of bubble sort on [5,1,4,2,8], then explains that there are 3). Checking numeric quiz answers with the tracers before serving them would catch this.

## Re-run

```
.venv/Scripts/python scripts/mcp_eval/run_eval.py --out scripts/mcp_eval/runs/<tag> [--model claude-haiku-5-5] [--ids q01 q16]
```
Then grade `results.json` against `questions.jsonl` (the grading prompt used is in the session notes; any careful grader works since every fact is explicit).
