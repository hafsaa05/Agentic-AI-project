/* equation — a formula with its terms explained (F = ma, PV = nRT, compound
   interest). The expression is drawn once, large; each term's `sym` is LOCATED
   inside that string by measuring the prefix, so a leader line always points at
   the real glyph. A `sym` that is not in `expr` is dropped rather than guessed:
   a leader pointing at the wrong symbol teaches the wrong thing. */

import type { DiagramBlock, DrawCommand, EquationTerm, RoleName } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import { type CompiledDiagram, fitText, INK_STROKE, MUTED_STROKE, r1, roleColors } from './contract';

const EXPR_FS = 26;
const CARD_FS = 11.5;
const CARD_H = 26;
const CARD_PAD = 14;
const ROW_GAP = 8;
const TOP_PAD = 6;
const STEM = 18;
const MAX_ROWS = 3;

interface Term {
  sym: string;
  text: string;
  role: RoleName | null;
  cx: number; // centre of the symbol within the expression
  w: number;
}

const DEFAULT_ROLES: RoleName[] = ['water', 'plant', 'energy', 'heat', 'abstract'];

export function compileEquation(block: DiagramBlock): CompiledDiagram | null {
  const expr = typeof block.expr === 'string' ? block.expr.trim() : '';
  if (!expr) return null;
  const exprW = measureTextWidth(expr, EXPR_FS, 600);

  const used: number[] = []; // start offsets already claimed by another term
  const terms: Term[] = [];
  for (const raw of (block.terms ?? []) as EquationTerm[]) {
    if (!raw || typeof raw.sym !== 'string' || typeof raw.text !== 'string') continue;
    const sym = raw.sym.trim();
    const text = raw.text.trim();
    if (!sym || !text) continue;

    // First occurrence not already claimed — repeated symbols each get their own.
    let at = -1;
    let from = 0;
    for (;;) {
      const found = expr.indexOf(sym, from);
      if (found === -1) break;
      if (!used.includes(found)) {
        at = found;
        break;
      }
      from = found + 1;
    }
    if (at === -1) continue; // not in the expression — drop, never guess
    used.push(at);

    const before = measureTextWidth(expr.slice(0, at), EXPR_FS, 600);
    const symW = measureTextWidth(sym, EXPR_FS, 600);
    terms.push({
      sym, text, role: raw.role ?? null,
      cx: before + symW / 2,
      w: Math.max(70, measureTextWidth(text, CARD_FS, 600) + CARD_PAD),
    });
    if (terms.length === 5) break;
  }

  const items: DrawCommand[] = [];
  const exprX = Math.max(0, ...terms.map((t) => t.w / 2 - t.cx)); // room for a card hanging left
  const exprBaseline = TOP_PAD + EXPR_FS * 0.8;

  if (!terms.length) {
    items.push({
      type: 'text', x: r1(exprW / 2), y: r1(exprBaseline),
      content: expr, color: INK_STROKE, fontSize: EXPR_FS, font: 'display',
    });
    return { width: r1(exprW), height: r1(exprBaseline + 10), items, rightEligible: exprW <= 300 };
  }

  // Pack cards into rows below the expression, left to right by symbol
  // position; a card that would overlap the previous one drops to the next row.
  const sorted = [...terms].sort((a, b) => a.cx - b.cx);
  const rowOf = new Map<Term, number>();
  const rowEnd: number[] = [];
  for (const term of sorted) {
    const left = exprX + term.cx - term.w / 2;
    let row = 0;
    while (row < MAX_ROWS - 1 && rowEnd[row] !== undefined && left < rowEnd[row] + 8) row += 1;
    rowOf.set(term, row);
    rowEnd[row] = Math.max(rowEnd[row] ?? -Infinity, left + term.w);
  }

  const rowY = (row: number) => exprBaseline + STEM + row * (CARD_H + ROW_GAP);

  sorted.forEach((term, i) => {
    const w0 = items.length;
    const row = rowOf.get(term) ?? 0;
    const colors = roleColors(term.role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    const cx = exprX + term.cx;
    const y = rowY(row);

    /* The leader drops from the symbol to a card two rows down, and cards on
       the rows between are in the way — F=m×a drew m's leader straight through
       "net force (Newtons, N)". Draw it only where it is clear, so it steps
       over the cards it passes, the way a hand would. */
    const blocked = sorted
      .filter((other) => other !== term && (rowOf.get(other) ?? 0) < row
        && Math.abs(exprX + other.cx - cx) < other.w / 2 + 2)
      .map((other) => {
        const oy = rowY(rowOf.get(other) ?? 0);
        return [oy - 3, oy + CARD_H + 3] as const;
      })
      .sort((p, q) => p[0] - q[0]);
    let from = exprBaseline + 6;
    for (const [b0, b1] of [...blocked, [y, y] as const]) {
      if (b0 > from + 1) {
        items.push({
          type: 'line',
          x1: r1(cx), y1: r1(from), x2: r1(cx), y2: r1(Math.min(b0, y)),
          stroke: MUTED_STROKE, strokeWidth: 1.25, dash: true,
        });
      }
      from = Math.max(from, b1);
    }
    items.push({
      type: 'rect', x: r1(cx - term.w / 2), y: r1(y), w: r1(term.w), h: CARD_H, rx: 6,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 1.5,
    });
    items.push({
      type: 'text', x: r1(cx), y: r1(y + CARD_H / 2 + 4),
      content: fitText(term.text, CARD_FS, term.w - CARD_PAD + 2),
      color: colors.onFill, fontSize: CARD_FS,
    });
    // The card lifts; its leader only lights with it.
    for (let k = w0; k < items.length; k++) items[k].walk = items[k].type === 'line' ? `c${i}` : `m${i}`;
  });

  items.unshift({
    type: 'text', x: r1(exprX + exprW / 2), y: r1(exprBaseline),
    content: expr, color: INK_STROKE, fontSize: EXPR_FS, font: 'display',
  });

  const rows = Math.max(...[...rowOf.values()]) + 1;
  const rightMost = Math.max(exprX + exprW, ...sorted.map((t) => exprX + t.cx + t.w / 2));
  return {
    width: r1(rightMost),
    height: r1(rowY(rows - 1) + CARD_H + 4),
    items,
    rightEligible: false,
    walk: sorted.map((t) => t.text),
  };
}
