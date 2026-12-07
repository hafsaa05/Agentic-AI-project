/* The equation compiler is the only one that draws a line from a symbol INSIDE
   a string to a card somewhere below it, so both halves can go wrong on their
   own: the wrong glyph gets pointed at, or the pointer crosses something. */

import { describe, expect, it } from 'vitest';
import type { DiagramBlock, DrawCommand } from '../../types/lesson';
import { boundsViolations, itemBox, overlap } from '../testGeometry';
import { compileEquation } from './compileEquation';

const equation = (expr: string, terms: unknown[]): DiagramBlock => ({
  block: 'diagram',
  placement: 'full',
  width: 300,
  height: 220,
  items: [],
  kind: 'equation',
  expr,
  terms: terms as DiagramBlock['terms'],
});

/** Does this dashed leader pass through the body of any card? */
function leadersCrossACard(items: DrawCommand[]): string[] {
  const cards = items.filter((i) => i.type === 'rect').map((r) => itemBox(r)!);
  const out: string[] = [];
  items.forEach((i, n) => {
    if (i.type !== 'line' || !i.dash) return;
    const seg = itemBox(i)!;
    // A vertical leader has no width, so give it one to test against.
    const box = { x0: seg.x0 - 0.5, x1: seg.x1 + 0.5, y0: seg.y0, y1: seg.y1 };
    cards.forEach((c, ci) => {
      if (overlap(box, c)) out.push(`leader ${n} crosses card ${ci}`);
    });
  });
  return out;
}

describe('compileEquation', () => {
  it('draws the expression once and one card per named term', () => {
    const c = compileEquation(equation('F = m × a', [
      { sym: 'F', text: 'net force (Newtons, N)', role: 'energy' },
      { sym: 'm', text: 'mass (kg)', role: 'structure' },
      { sym: 'a', text: 'acceleration (m/s²)', role: 'abstract' },
    ]))!;
    expect(c).not.toBeNull();
    expect(c.items.filter((i) => i.type === 'text' && i.content === 'F = m × a')).toHaveLength(1);
    expect(c.items.filter((i) => i.type === 'rect')).toHaveLength(3);
    expect(boundsViolations(c)).toEqual([]);
  });

  it('steps a leader over the cards it passes on the way down', () => {
    /* Real lesson: F = m × a, three long term texts, so the cards stack three
       rows deep. The leaders used to run the full drop in one stroke, and a
       dashed line ran straight through "net force (Newtons, N)". */
    const c = compileEquation(equation('F = m × a', [
      { sym: 'F', text: 'net force (Newtons, N)' },
      { sym: 'm', text: 'mass (kg) — resistance to acceleration' },
      { sym: 'a', text: 'acceleration (m/s²) produced' },
    ]))!;
    expect(leadersCrossACard(c.items)).toEqual([]);
    expect(boundsViolations(c)).toEqual([]);
  });

  it('drops a term whose symbol is not in the expression rather than guessing', () => {
    const c = compileEquation(equation('PV = nRT', [
      { sym: 'P', text: 'pressure' },
      { sym: 'Q', text: 'not in the formula' },
    ]))!;
    expect(c.items.filter((i) => i.type === 'rect')).toHaveLength(1);
    expect(c.items.some((i) => i.type === 'text' && i.content === 'not in the formula')).toBe(false);
  });

  it('renders the expression alone when no term names a symbol in it', () => {
    const c = compileEquation(equation('E = mc²', [{ sym: 'x', text: 'nope' }]))!;
    expect(c.items.filter((i) => i.type === 'rect')).toHaveLength(0);
    expect(c.items.some((i) => i.type === 'text' && i.content === 'E = mc²')).toBe(true);
  });

  it('rejects an empty expression', () => {
    expect(compileEquation(equation('  ', [{ sym: 'F', text: 'force' }]))).toBeNull();
  });

  it('is deterministic and stable', () => {
    const block = equation('PV = nRT', [
      { sym: 'P', text: 'pressure (Pa)', role: 'heat' },
      { sym: 'V', text: 'volume (m³)', role: 'water' },
      { sym: 'T', text: 'temperature (K)', role: 'energy' },
    ]);
    expect(compileEquation(block)).toEqual(compileEquation(block));
    expect(compileEquation(block)).toMatchSnapshot();
  });
});
