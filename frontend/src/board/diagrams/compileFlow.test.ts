import { describe, expect, it } from 'vitest';
import type { DiagramBlock } from '../../types/lesson';
import type { DrawCommand } from '../../types/lesson';
import { boundsViolations, itemBox, textBox, textOverlaps } from '../testGeometry';
import { compileFlow } from './compileFlow';

const flow = (stages: unknown[], links?: string[]): DiagramBlock => ({
  block: 'diagram',
  placement: 'full',
  width: 300,
  height: 220,
  items: [],
  kind: 'flow',
  stages: stages as DiagramBlock['stages'],
  links,
});

describe('compileFlow', () => {
  it('lays 3 short stages out horizontally with labeled arrows', () => {
    const c = compileFlow(flow(
      [{ text: 'Glucose', role: 'plant' }, { text: 'G6P' }, { text: 'Pyruvate', role: 'energy' }],
      ['hexokinase', ''],
    ))!;
    expect(c).not.toBeNull();
    expect(c.items.filter((i) => i.type === 'rect')).toHaveLength(3);
    const arrows = c.items.filter((i) => i.type === 'arrow');
    expect(arrows).toHaveLength(2);
    // Horizontal: arrows run left→right on one line.
    for (const a of arrows) {
      if (a.type === 'arrow') expect(a.y1).toBe(a.y2);
    }
    expect(c.items.some((i) => i.type === 'text' && i.content === 'hexokinase')).toBe(true);
    expect(boundsViolations(c)).toEqual([]);
    expect(textOverlaps(c.items)).toEqual([]);
  });

  it('falls to a vertical stack when 6 long stages exceed the band', () => {
    const c = compileFlow(flow(
      Array.from({ length: 6 }, (_, i) => ({ text: `A rather long stage ${i + 1}` })),
    ))!;
    expect(c).not.toBeNull();
    const arrows = c.items.filter((i) => i.type === 'arrow');
    for (const a of arrows) {
      if (a.type === 'arrow') expect(a.x1).toBe(a.x2); // vertical
    }
    expect(c.rightEligible).toBe(c.width <= 300);
    expect(boundsViolations(c)).toEqual([]);
    expect(textOverlaps(c.items)).toEqual([]);
  });

  it('coerces plain-string stages and renders notes', () => {
    const c = compileFlow(flow(['Glucose', { text: 'Pyruvate', note: 'net 2 ATP' }]))!;
    expect(c).not.toBeNull();
    expect(c.items.some((i) => i.type === 'text' && i.content === 'Glucose')).toBe(true);
    expect(c.items.some((i) => i.type === 'text' && i.content === 'net 2 ATP')).toBe(true);
    expect(boundsViolations(c)).toEqual([]);
  });

  it('widens the box for a note longer than its own title', () => {
    /* From a real max lesson on meiosis. The box was sized from the title only,
       so "sister chromatids separate" — 50% wider than "Meiosis II" above it —
       was drawn straight through both walls of its own box. */
    const c = compileFlow(flow([
      { text: 'Diploid cell (2n)' },
      { text: 'Meiosis I', note: 'homologs separate' },
      { text: 'Meiosis II', note: 'sister chromatids separate' },
      { text: '4 haploid cells (n)' },
    ], ['replicate once', 'crossing over', 'no replication']))!;
    expect(c).not.toBeNull();
    const note = c.items.find((i) => i.type === 'text' && i.content === 'sister chromatids separate')!;
    const box = textBox(note as Extract<DrawCommand, { type: 'text' }>);
    const holder = c.items
      .filter((i) => i.type === 'rect')
      .map((r) => itemBox(r)!)
      .find((r) => r.x0 <= (box.x0 + box.x1) / 2 && (box.x0 + box.x1) / 2 <= r.x1
        && r.y0 <= (box.y0 + box.y1) / 2 && (box.y0 + box.y1) / 2 <= r.y1)!;
    expect(holder).toBeDefined();
    expect(box.x0).toBeGreaterThanOrEqual(holder.x0);
    expect(box.x1).toBeLessThanOrEqual(holder.x1);
    expect(boundsViolations(c)).toEqual([]);
  });

  it('rejects fewer than 2 usable stages', () => {
    expect(compileFlow(flow([{ text: 'Only one' }]))).toBeNull();
    expect(compileFlow(flow([{ text: '  ' }, { note: 'no text' }]))).toBeNull();
  });

  it('is deterministic and stable', () => {
    const block = flow([{ text: 'Stimulus' }, { text: 'Receptor' }, { text: 'Response' }], ['nerve', 'muscle']);
    expect(compileFlow(block)).toEqual(compileFlow(block));
    expect(compileFlow(block)).toMatchSnapshot();
  });
});
