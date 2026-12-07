import { describe, expect, it } from 'vitest';
import type { DiagramBlock } from '../../types/lesson';
import { boundsViolations, overlap, textBox, textOverlaps } from '../testGeometry';
import { compileAxes } from './compileAxes';

const axes = (curves: unknown[], extra: Partial<DiagramBlock> = {}): DiagramBlock => ({
  block: 'diagram',
  placement: 'full',
  width: 300,
  height: 220,
  items: [],
  kind: 'axes',
  x: 'time (s)',
  y: 'velocity (m/s)',
  curves: curves as DiagramBlock['curves'],
  ...extra,
});

describe('compileAxes', () => {
  it('draws axes arrows plus one path per curve, all in bounds', () => {
    const c = compileAxes(axes([
      { label: 'a > 0', shape: 'linear-up', role: 'water' },
      { label: 'a = 0', shape: 'flat', role: 'heat' },
    ]))!;
    expect(c).not.toBeNull();
    expect(c.items.filter((i) => i.type === 'arrow')).toHaveLength(2);
    expect(c.items.filter((i) => i.type === 'path')).toHaveLength(2);
    expect(boundsViolations(c, 3)).toEqual([]); // small bezier-control tolerance
    expect(textOverlaps(c.items)).toEqual([]);
  });

  it('nudges colliding curve labels apart', () => {
    // Two flat curves at nearly the same height → labels would collide.
    const c = compileAxes(axes([
      { label: 'first line', points: [[0, 0.5], [1, 0.5]] },
      { label: 'second line', points: [[0, 0.52], [1, 0.52]] },
    ]))!;
    const labels = c.items.filter(
      (i): i is Extract<typeof i, { type: 'text' }> => i.type === 'text' && /line$/.test(i.content),
    );
    expect(labels).toHaveLength(2);
    expect(overlap(textBox(labels[0]), textBox(labels[1]))).toBe(false);
  });

  it('accepts shape synonyms and drops unknown shapes', () => {
    const c = compileAxes(axes([
      { label: 'growth', shape: 'exponential' },
      { label: 'junk', shape: 'squiggle' },
    ]))!;
    expect(c).not.toBeNull();
    expect(c.items.filter((i) => i.type === 'path')).toHaveLength(1);
    expect(compileAxes(axes([{ shape: 'squiggle' }]))).toBeNull();
  });

  it('prefers explicit points over shape and clamps them', () => {
    const c = compileAxes(axes([
      { label: 'ball', shape: 'flat', points: [[0, 0], [0.5, 1.4], [1, 0]] },
    ]))!;
    const path = c.items.find((i) => i.type === 'path');
    expect(path).toBeDefined();
    // y=1.4 clamps to 1 → top of plot (local y = margin top 16).
    const ys = path!.type === 'path' ? path!.d.match(/-?\d+(?:\.\d+)?/g)!.map(Number).filter((_, i) => i % 2 === 1) : [];
    expect(Math.min(...ys)).toBeGreaterThanOrEqual(13);
  });

  it('emits dashed mark lines with labels', () => {
    const c = compileAxes(axes(
      [{ shape: 'linear-up' }],
      { marks: [{ x: 0.6, label: 'lift-off' }] },
    ))!;
    expect(c.items.some((i) => i.type === 'line' && i.dash)).toBe(true);
    expect(c.items.some((i) => i.type === 'text' && i.content === 'lift-off')).toBe(true);
  });

  it('drops the axis name below a mark label parked at the same end', () => {
    /* Real lesson: an atmosphere temperature profile marked at x=0.85. Both
       captions used to share one band under the axis, so "Thermosphere" and
       "Altitude" ran into each other — 2px of clear air, which slips under the
       audit's grazing tolerance and reads as a collision on the board. */
    const c = compileAxes(axes(
      [{ label: 'Actual profile', shape: 'sine' }],
      { x: 'Altitude', y: 'Temperature', marks: [{ x: 0.15, label: 'Tropopause' }, { x: 0.85, label: 'Thermosphere' }] },
    ))!;
    const texts = c.items.filter((i) => i.type === 'text');
    const xName = textBox(texts.find((i) => i.content === 'Altitude')!);
    const mark = textBox(texts.find((i) => i.content === 'Thermosphere')!);
    expect(overlap(xName, mark)).toBe(false);
    expect(xName.y0 - mark.y1).toBeGreaterThan(6);   // a clear line apart, not grazing
    expect(boundsViolations(c)).toEqual([]);
    expect(textOverlaps(c.items)).toEqual([]);
  });

  it('parks a descending curve label past the plot, never back across it', () => {
    /* A falling curve ends at the bottom-right, and the label used to flip to
       anchor "end" once it ran out of room — writing "Air temperature" back
       along the line it names, over the x-axis arrowhead. The box widens
       instead. */
    const c = compileAxes(axes(
      [{ label: 'Air temperature', shape: 'linear-down' }],
      { x: 'Altitude (rising air)', y: 'Temperature' },
    ))!;
    const label = c.items.find((i) => i.type === 'text' && i.content === 'Air temperature')!;
    const box = textBox(label as Extract<typeof label, { type: 'text' }>);
    const curveEnd = 46 + 300;                 // MARGIN.l + FULL_PLOT.w
    expect(box.x0).toBeGreaterThanOrEqual(curveEnd);
    expect(box.x1).toBeLessThanOrEqual(c.width);
    expect(box.y1).toBeLessThan(16 + 190);     // clear of the x-axis at MARGIN.t + plot.h
    expect(boundsViolations(c)).toEqual([]);
    expect(textOverlaps(c.items)).toEqual([]);
  });

  it('keeps its old height when no mark carries a label', () => {
    const plain = compileAxes(axes([{ shape: 'linear-up' }], { x: 'Time' }))!;
    const marked = compileAxes(axes([{ shape: 'linear-up' }], { x: 'Time', marks: [{ x: 0.5 }] }))!;
    expect(marked.height).toBe(plain.height);
  });

  it('compact right variant stays under the right-column width', () => {
    const c = compileAxes(axes([{ shape: 'exp-down' }], { placement: 'right' }))!;
    expect(c.width).toBeLessThanOrEqual(300);
    expect(c.rightEligible).toBe(true);
  });

  it('is deterministic and stable', () => {
    const block = axes([{ label: 'decay', shape: 'exp-down', role: 'abstract' }]);
    expect(compileAxes(block)).toEqual(compileAxes(block));
    expect(compileAxes(block)).toMatchSnapshot();
  });
});
