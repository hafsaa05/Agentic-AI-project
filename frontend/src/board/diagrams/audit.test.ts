import { describe, expect, it } from 'vitest';
import type { DiagramBlock, DiagramKind, LessonBlock, RoleName } from '../../types/lesson';
import { buildDiagramGalleryLesson } from '../mockDiagrams';
import { auditDiagram, itemBBox, pathBBox } from './audit';
import { compileDiagram } from './index';

/* The Board Contract, enforced. Two halves:
   1. the audit really does catch the defects it was written for, and
   2. nothing the typed compilers produce ever trips it — including at the
      extremes of every documented cap. */

const base = {
  block: 'diagram',
  placement: 'full',
  width: 300,
  height: 220,
  items: [],
} as const;

const diagram = (kind: DiagramKind, fields: Partial<DiagramBlock>): DiagramBlock =>
  ({ ...base, kind, ...fields }) as DiagramBlock;

/** The longest string each cap allows, so every label is at its documented max. */
const long = (n: number) => 'Wm'.repeat(Math.ceil(n / 2)).slice(0, n);
const ROLES: RoleName[] = ['water', 'heat', 'plant', 'energy', 'abstract', 'structure'];

describe('pathBBox', () => {
  it('measures absolute commands', () => {
    expect(pathBBox('M10 20 L110 220')).toEqual({ x0: 10, y0: 20, x1: 110, y1: 220 });
  });

  it('follows the cursor through relative commands', () => {
    // A purely relative path that ends far outside a 300x220 box.
    const box = pathBBox('m10 10 c 40 -10 80 10 900 0');
    expect(box?.x1).toBeGreaterThan(900);
  });

  it('bounds the control points of a curve, not just its endpoints', () => {
    const box = pathBBox('M0 100 C0 -300 200 -300 200 100');
    expect(box?.y0).toBe(-300);
  });

  it('returns null for junk', () => {
    expect(pathBBox('not a path')).toBeNull();
    expect(pathBBox('')).toBeNull();
  });
});

describe('auditDiagram catches what it was written for', () => {
  const boxOf = (items: DiagramBlock['items']) => ({ width: 200, height: 100, items, rightEligible: false });

  it('flags a primitive that escapes the diagram box', () => {
    const v = auditDiagram(boxOf([{ type: 'path', d: 'M10 10 C 400 -300 900 400 50 50', stroke: 'ink' }]));
    expect(v.map((x) => x.code)).toContain('containment');
  });

  it('flags a centered label whose half-width hangs off the left edge', () => {
    const v = auditDiagram(boxOf([{ type: 'text', x: 0, y: 50, content: 'a long centered label', fontSize: 14 }]));
    expect(v.map((x) => x.code)).toContain('containment');
  });

  it('flags two labels stamped on the same spot', () => {
    const v = auditDiagram(boxOf([
      { type: 'text', x: 100, y: 50, content: 'Label A', fontSize: 12 },
      { type: 'text', x: 100, y: 52, content: 'Label B', fontSize: 12 },
    ]));
    expect(v.map((x) => x.code)).toContain('text-overlap');
  });

  it('flags text wider than the shape it sits in', () => {
    const v = auditDiagram(boxOf([
      { type: 'rect', x: 20, y: 30, w: 60, h: 40, stroke: 'ink' },
      { type: 'text', x: 50, y: 55, content: 'far too wide for this box', fontSize: 14 },
    ]));
    expect(v.map((x) => x.code)).toContain('text-in-shape');
  });

  it('flags an illegibly small font', () => {
    const v = auditDiagram(boxOf([{ type: 'text', x: 100, y: 50, content: 'tiny', fontSize: 7 }]));
    expect(v.map((x) => x.code)).toContain('legibility');
  });

  it('flags a zero-length stroke', () => {
    const v = auditDiagram(boxOf([{ type: 'line', x1: 40, y1: 40, x2: 40, y2: 40, stroke: 'ink' }]));
    expect(v.map((x) => x.code)).toContain('degenerate');
  });

  it('passes a clean diagram', () => {
    expect(auditDiagram(boxOf([
      { type: 'rect', x: 20, y: 30, w: 120, h: 40, stroke: 'ink' },
      { type: 'text', x: 80, y: 55, content: 'fits', fontSize: 12 },
    ]))).toEqual([]);
  });
});

/* ── Every kind, at its documented extremes ────────────────────────────── */

const maxRole = (i: number) => ROLES[i % ROLES.length];

const CASES: { name: string; block: DiagramBlock }[] = [
  {
    name: 'flow · 6 stages, max text, notes and links',
    block: diagram('flow', {
      stages: Array.from({ length: 6 }, (_, i) => ({ text: long(28), note: long(26), role: maxRole(i) })),
      links: Array.from({ length: 5 }, () => long(18)),
    }),
  },
  { name: 'flow · minimum 2 stages', block: diagram('flow', { stages: [{ text: 'A' }, { text: 'B' }] }) },
  {
    name: 'cycle · 6 nodes, max text, all links, hub title',
    block: diagram('cycle', {
      nodes: Array.from({ length: 6 }, (_, i) => ({ text: long(26), role: maxRole(i) })),
      links: Array.from({ length: 6 }, () => long(18)),
      title: long(24),
    }),
  },
  { name: 'cycle · minimum 3 nodes', block: diagram('cycle', { nodes: [{ text: 'A' }, { text: 'B' }, { text: 'C' }] }) },
  {
    name: 'axes · 3 curves, max labels, 2 marks',
    block: diagram('axes', {
      x: long(24), y: long(24),
      curves: [
        { label: long(20), shape: 's-curve', role: 'water' },
        { label: long(20), shape: 'exp-down', role: 'heat' },
        { label: long(20), shape: 'flat', role: 'plant' },
      ],
      marks: [{ x: 0.2, label: long(14) }, { x: 0.8, label: long(14) }],
    }),
  },
  {
    name: 'compare · 3 columns, 4 max rows',
    block: diagram('compare', {
      columns: Array.from({ length: 3 }, (_, i) => ({
        header: long(16), rows: Array.from({ length: 4 }, () => long(34)), role: maxRole(i),
      })),
    }),
  },
  {
    name: 'stack · pyramid, 6 layers, max text and notes',
    block: diagram('stack', {
      shape: 'pyramid',
      layers: Array.from({ length: 6 }, (_, i) => ({ text: long(26), note: long(20), role: maxRole(i) })),
    }),
  },
  {
    name: 'stack · funnel, minimum 2 layers',
    block: diagram('stack', { shape: 'funnel', layers: [{ text: 'Wide' }, { text: 'Narrow' }] }),
  },
  { name: 'stack · plain layers', block: diagram('stack', { layers: [{ text: long(26) }, { text: 'B' }, { text: 'C' }] }) },
  {
    name: 'timeline · horizontal, short labels',
    block: diagram('timeline', {
      events: [
        { at: '1789', text: 'Revolution', role: 'heat' },
        { at: '1804', text: 'Empire', role: 'water' },
        { at: '1815', text: 'Waterloo', role: 'plant' },
      ],
    }),
  },
  {
    name: 'timeline · 6 max-length events (forced vertical)',
    block: diagram('timeline', {
      events: Array.from({ length: 6 }, (_, i) => ({ at: long(10), text: long(30), role: maxRole(i) })),
    }),
  },
  { name: 'timeline · minimum 2, no `at`', block: diagram('timeline', { events: [{ text: 'Before' }, { text: 'After' }] }) },
  {
    name: 'tree · 4 branches, 3 children each, max text',
    block: diagram('tree', {
      root: { text: long(22), role: 'biology' },
      branches: Array.from({ length: 4 }, (_, i) => ({
        text: long(20), role: maxRole(i), children: Array.from({ length: 3 }, () => long(18)),
      })),
    }),
  },
  {
    name: 'tree · wide root over one narrow branch',
    block: diagram('tree', { root: { text: long(22) }, branches: [{ text: 'x' }] }),
  },
  {
    name: 'matrix · 4 quadrants with max notes and axis names',
    block: diagram('matrix', {
      x: long(18), y: long(18),
      quadrants: Array.from({ length: 4 }, (_, i) => ({ text: long(20), note: long(26), role: maxRole(i) })),
    }),
  },
  {
    name: 'matrix · no axis names, no notes',
    block: diagram('matrix', { quadrants: [{ text: 'A' }, { text: 'B' }, { text: 'C' }, { text: 'D' }] }),
  },
  {
    name: 'venn · 2 sets, 3 items each, 3 shared',
    block: diagram('venn', {
      sets: [
        { text: long(18), role: 'water', items: [long(20), long(20), long(20)] },
        { text: long(18), role: 'heat', items: [long(20), long(20), long(20)] },
      ],
      overlap: [long(20), long(20), long(20)],
    }),
  },
  {
    name: 'venn · 3 sets, 2 items each',
    block: diagram('venn', {
      sets: Array.from({ length: 3 }, (_, i) => ({ text: long(18), role: maxRole(i), items: [long(20), long(20)] })),
      overlap: [long(20), long(20)],
    }),
  },
  {
    name: 'bars · grouped, 6 bars, max labels',
    block: diagram('bars', {
      unit: '%',
      bars: Array.from({ length: 6 }, (_, i) => ({ text: long(18), value: (i + 1) * 12, role: maxRole(i) })),
    }),
  },
  {
    name: 'bars · stacked with a sliver segment',
    block: diagram('bars', {
      shape: 'stacked', unit: '%',
      bars: [
        { text: 'Nitrogen', value: 78, role: 'water' },
        { text: 'Oxygen', value: 21, role: 'plant' },
        { text: 'Argon', value: 0.9, role: 'energy' },
        { text: 'CO₂', value: 0.04, role: 'heat' },
      ],
    }),
  },
  {
    name: 'equation · 5 terms, max expression',
    block: diagram('equation', {
      expr: 'A = P (1 + r/n)^(nt)',
      terms: [
        { sym: 'A', text: long(24), role: 'water' },
        { sym: 'P', text: long(24), role: 'plant' },
        { sym: 'r', text: long(24), role: 'energy' },
        { sym: 'n', text: long(24), role: 'heat' },
        { sym: 't', text: long(24), role: 'abstract' },
      ],
    }),
  },
  { name: 'equation · no terms', block: diagram('equation', { expr: 'E = mc²' }) },
  {
    name: 'equation · a symbol that is not in the expression',
    block: diagram('equation', { expr: 'F = m a', terms: [{ sym: 'Q', text: 'not present' }, { sym: 'm', text: 'mass' }] }),
  },
  {
    name: 'unicode · Urdu labels',
    block: diagram('flow', { stages: [{ text: 'پانی' }, { text: 'بھاپ' }, { text: 'بادل' }] }),
  },
];

describe('every typed diagram honors the Board Contract', () => {
  it.each(CASES)('$name', ({ block }) => {
    const compiled = compileDiagram(block);
    expect(compiled, 'compiles').not.toBeNull();
    expect(compiled!.width).toBeGreaterThan(0);
    expect(compiled!.height).toBeGreaterThan(0);
    expect(compiled!.items.length).toBeGreaterThan(0);
    const violations = auditDiagram(compiled!);
    expect(violations.map((v) => `${v.code}: ${v.detail}`)).toEqual([]);
  });

  it.each(CASES)('$name fits a full-width board band', ({ block }) => {
    // MARGIN_R - MARGIN_L in layoutEngine.ts. Anything wider gets scaled down,
    // which is legal but shrinks the labels — worth knowing about.
    expect(compileDiagram(block)!.width).toBeLessThanOrEqual(660);
  });
});

describe('the diagram gallery honors the Board Contract', () => {
  const lesson = buildDiagramGalleryLesson('Ayesha');
  const blocks = lesson.steps
    .flatMap((s: { blocks?: LessonBlock[] }) => s.blocks ?? [])
    .filter((b): b is DiagramBlock => b.block === 'diagram');

  it('covers every registered kind', () => {
    const kinds = new Set(blocks.map((b) => b.kind));
    expect([...kinds].sort()).toEqual([
      'axes', 'bars', 'compare', 'cycle', 'equation', 'figure',
      'flow', 'matrix', 'stack', 'timeline', 'tree', 'venn',
    ]);
  });

  it.each(blocks.map((b) => ({ kind: b.kind, block: b })))('$kind is clean', ({ block }) => {
    const compiled = compileDiagram(block);
    expect(compiled).not.toBeNull();
    expect(auditDiagram(compiled!).map((v) => `${v.code}: ${v.detail}`)).toEqual([]);
  });
});

describe('degradation', () => {
  it.each([
    ['flow with one stage', diagram('flow', { stages: [{ text: 'only' }] })],
    ['cycle with two nodes', diagram('cycle', { nodes: [{ text: 'a' }, { text: 'b' }] })],
    ['matrix with three quadrants', diagram('matrix', { quadrants: [{ text: 'a' }, { text: 'b' }, { text: 'c' }] })],
    ['venn with one set', diagram('venn', { sets: [{ text: 'only' }] })],
    ['bars with no numbers', diagram('bars', { bars: [] })],
    ['equation with no expression', diagram('equation', { expr: '' })],
    ['stack with one layer', diagram('stack', { layers: [{ text: 'only' }] })],
    ['tree with no root', diagram('tree', { branches: [{ text: 'orphan' }] })],
    ['timeline with one event', diagram('timeline', { events: [{ text: 'only' }] })],
  ])('returns null rather than a broken picture: %s', (_name, block) => {
    expect(compileDiagram(block as DiagramBlock)).toBeNull();
  });

  it('keeps left-gutter figure labels, which legitimately use negative x', () => {
    // Regression: the audit once read originX-shifted labels as escapes and the
    // repair pass deleted them, silently losing half a figure's labels.
    const compiled = compileDiagram(diagram('figure', {
      width: 300,
      height: 240,
      items: [{ type: 'ellipse', cx: 150, cy: 120, rx: 90, ry: 100, stroke: 'heat', fill: 'heat', strokeWidth: 2 }],
      labels: [
        { text: 'Right atrium', x: 100, y: 75 },
        { text: 'Right ventricle', x: 100, y: 170 },
        { text: 'Left atrium', x: 200, y: 75, side: 'right' },
        { text: 'Left ventricle', x: 200, y: 170, side: 'right' },
      ],
    }));
    const drawn = compiled!.items.filter((i) => i.type === 'text').map((i) => (i as { content: string }).content);
    expect(drawn).toEqual(['Right atrium', 'Right ventricle', 'Left atrium', 'Left ventricle']);
    expect(compiled!.originX).toBeGreaterThan(0);
    expect(auditDiagram(compiled!)).toEqual([]);
  });

  it('drops a figure primitive that escapes its box but keeps the rest', () => {
    const compiled = compileDiagram(diagram('figure', {
      width: 200,
      height: 120,
      items: [
        { type: 'ellipse', cx: 100, cy: 60, rx: 60, ry: 40, stroke: 'heat', fill: 'heat', strokeWidth: 2 },
        { type: 'path', d: 'M10 10 C 500 -400 900 500 40 40', stroke: 'ink', fill: 'none', strokeWidth: 2 },
      ],
      labels: [{ text: 'Body', x: 100, y: 60 }],
    }));
    expect(compiled).not.toBeNull();
    expect(compiled!.items.some((i) => i.type === 'ellipse')).toBe(true);
    expect(compiled!.items.some((i) => i.type === 'path')).toBe(false);
  });
});

describe('itemBBox', () => {
  it('respects the text anchor', () => {
    const mid = itemBBox({ type: 'text', x: 100, y: 50, content: 'abc', fontSize: 10 })!;
    const start = itemBBox({ type: 'text', x: 100, y: 50, content: 'abc', fontSize: 10, anchor: 'start' })!;
    const end = itemBBox({ type: 'text', x: 100, y: 50, content: 'abc', fontSize: 10, anchor: 'end' })!;
    expect(start.x0).toBe(100);
    expect(end.x1).toBe(100);
    expect(mid.x0).toBeLessThan(100);
    expect(mid.x1).toBeGreaterThan(100);
  });
});

/* Arc bounds. Before these, pathBBox recorded only an arc's ENDPOINT, so every
   bulge in the glyph library — Golgi stacks, the retina, mantle convection —
   was invisible to the containment check. */
describe('pathBBox on arcs', () => {
  it('includes the bulge, not just the endpoints', () => {
    // Semicircle from (0,-10) to (0,10) sweeping through (10,0).
    const box = pathBBox('M 0 -10 A 10 10 0 0 1 0 10')!;
    expect(box.x1).toBeCloseTo(10, 1);
    expect(box.y0).toBeCloseTo(-10, 1);
    expect(box.y1).toBeCloseTo(10, 1);
  });

  it('does not inflate a shallow arc to its full radius', () => {
    // A short arc near 12 o'clock on a big circle barely moves in y, so a
    // lazy endpoint±radius bound would over-report by ~100px and fail glyphs
    // that are perfectly inside their box.
    // Endpoints ON a circle of radius 100 centred at the origin: at x = +/-20
    // the circle is at y = -sqrt(100^2 - 20^2) = -97.98.
    const box = pathBBox('M -20 -97.98 A 100 100 0 0 1 20 -97.98')!;
    expect(box.y0).toBeCloseTo(-100, 1);
    expect(box.y1).toBeLessThan(-97);
    expect(box.x1).toBeCloseTo(20, 1);
  });

  it('measures the long way round for a large-arc sweep', () => {
    // Two circles fit this chord; large-arc + sweep picks the one centred at
    // (10,-10), so the 270-degree sweep bulges out to (20,-10) and (10,-20).
    const box = pathBBox('M 0 -10 A 10 10 0 1 1 10 0')!;
    expect(box.x1).toBeCloseTo(20, 1);
    expect(box.y0).toBeCloseTo(-20, 1);
    // ...and a small-arc sweep over the same chord must stay tight.
    const small = pathBBox('M 0 -10 A 10 10 0 0 1 10 0')!;
    expect(small.x1).toBeCloseTo(10, 1);
    expect(small.y0).toBeCloseTo(-10, 1);
  });
});
