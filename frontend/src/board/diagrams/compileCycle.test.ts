import { describe, expect, it } from 'vitest';
import type { DiagramBlock } from '../../types/lesson';
import { boundsViolations, itemBox, overlap, textOverlaps } from '../testGeometry';
import { compileCycle } from './compileCycle';

const cycle = (nodes: unknown[], links?: string[], title?: string): DiagramBlock => ({
  block: 'diagram',
  placement: 'full',
  width: 300,
  height: 220,
  items: [],
  kind: 'cycle',
  nodes: nodes as DiagramBlock['nodes'],
  links,
  title,
});

describe('compileCycle', () => {
  it('places N pills on a circle without overlap', () => {
    const c = compileCycle(cycle(
      [{ text: 'Evaporation', role: 'water' }, { text: 'Condensation' }, { text: 'Precipitation' }, { text: 'Collection' }],
    ))!;
    expect(c).not.toBeNull();
    const pills = c.items.filter((i) => i.type === 'rect');
    expect(pills).toHaveLength(4);
    for (let a = 0; a < pills.length; a++) {
      for (let b = a + 1; b < pills.length; b++) {
        expect(overlap(itemBox(pills[a])!, itemBox(pills[b])!), `pills ${a}/${b}`).toBe(false);
      }
    }
    expect(c.items.filter((i) => i.type === 'path')).toHaveLength(4); // one arc per hop
    expect(boundsViolations(c)).toEqual([]);
  });

  it('keeps arc endpoints clear of every pill', () => {
    const c = compileCycle(cycle([{ text: 'A-phase' }, { text: 'B-phase' }, { text: 'C-phase' }]))!;
    const pills = c.items.filter((i) => i.type === 'rect').map((p) => itemBox(p)!);
    for (const item of c.items) {
      if (item.type !== 'path') continue;
      const m = /^M([-\d.]+) ([-\d.]+) A.* ([-\d.]+) ([-\d.]+)$/.exec(item.d);
      expect(m, `arc path parse: ${item.d}`).not.toBeNull();
      const ends = [
        { x: Number(m![1]), y: Number(m![2]) },
        { x: Number(m![3]), y: Number(m![4]) },
      ];
      for (const e of ends) {
        for (const pill of pills) {
          const inside = e.x > pill.x0 && e.x < pill.x1 && e.y > pill.y0 && e.y < pill.y1;
          expect(inside, `arc end (${e.x},${e.y}) inside a pill`).toBe(false);
        }
      }
    }
  });

  it('renders hub title and outer link labels in bounds', () => {
    const c = compileCycle(cycle(
      [{ text: 'Atrial systole' }, { text: 'Ventricular systole' }, { text: 'Diastole' }],
      ['0.1 s', '0.3 s', '0.4 s'],
      'Cardiac Cycle',
    ))!;
    expect(c.items.some((i) => i.type === 'text' && i.content === 'Cardiac Cycle')).toBe(true);
    expect(c.items.filter((i) => i.type === 'text' && /s$/.test(i.content))).toHaveLength(3);
    expect(boundsViolations(c)).toEqual([]);
  });

  it('keeps link labels clear of the pills they run between', () => {
    /* From a real max lesson on mitosis. Link labels ride just outside the
       circle at the arc midpoint; measured a weight lighter than the board
       draws them, three of them landed on top of the phase pills. */
    const c = compileCycle(cycle(
      [{ text: 'Prophase' }, { text: 'Metaphase' }, { text: 'Anaphase', role: 'highlight' }, { text: 'Telophase' }],
      ['chromosomes condense', 'align at equator', 'sister chromatids', 'nuclei reform'],
      'Mitosis',
    ))!;
    expect(c).not.toBeNull();
    expect(textOverlaps(c.items)).toEqual([]);
    expect(boundsViolations(c)).toEqual([]);
  });

  const LONG = ['Right atrium', 'Right ventricle', 'Lungs (gas exchange)', 'Left atrium', 'Left ventricle', 'Body tissues'];

  it.each([3, 4, 5, 6])('draws one connector arc per node, whatever the count (%i)', (n) => {
    /* A cycle with no arrows is not a cycle, and no contract rule can see a
       missing one. Five and six nodes used to lose ALL of them: the radius was
       set from the chord between pill centres, and the two arc insets ate more
       angle than that gap gave back. */
    for (const labels of [Array.from({ length: 6 }, (_, i) => `N${i}`), LONG]) {
      const c = compileCycle(cycle(
        labels.slice(0, n).map((text) => ({ text })),
        labels.slice(0, n).map(() => ''),
      ))!;
      expect(c, labels[0]).not.toBeNull();
      expect(c.items.filter((i) => i.type === 'path'), `${labels[0]} n=${n}`).toHaveLength(n);
      /* Pills sit centred ON the circle, so their corners bound it only in the
         directions a pill happens to face. Between them the arc bulges out to
         the full radius — 0.5R below the lowest pill on a three-node cycle —
         which is why the box is measured from the arcs too, not the pills. */
      expect(boundsViolations(c), `${labels[0]} n=${n}`).toEqual([]);
      const pills = c.items.filter((i) => i.type === 'rect').map((r) => itemBox(r)!);
      for (let a = 0; a < pills.length; a += 1) {
        for (let b = a + 1; b < pills.length; b += 1) {
          expect(overlap(pills[a], pills[b]), `pills ${a}/${b} n=${n}`).toBe(false);
        }
      }
    }
  });

  it('rejects fewer than 3 nodes', () => {
    expect(compileCycle(cycle([{ text: 'One' }, { text: 'Two' }]))).toBeNull();
  });

  it('is deterministic and stable', () => {
    const block = cycle([{ text: 'G1' }, { text: 'S' }, { text: 'G2' }, { text: 'Mitosis', role: 'biology' }]);
    expect(compileCycle(block)).toEqual(compileCycle(block));
    expect(compileCycle(block)).toMatchSnapshot();
  });
});
