import { describe, expect, it } from 'vitest';
import type { DiagramBlock, DrawCommand } from '../../types/lesson';
import { boundsViolations, textOverlaps } from '../testGeometry';
import { compileFigure } from './compileFigure';

const FIG_ITEMS: DrawCommand[] = [
  { type: 'ellipse', cx: 150, cy: 120, rx: 90, ry: 100, stroke: 'heat', fill: 'heat', strokeWidth: 2 },
  { type: 'line', x1: 150, y1: 30, x2: 150, y2: 210, stroke: 'heat', strokeWidth: 1.5 },
];

const figure = (labels: unknown[]): DiagramBlock => ({
  block: 'diagram',
  placement: 'full',
  width: 300,
  height: 240,
  items: FIG_ITEMS,
  kind: 'figure',
  labels: labels as DiagramBlock['labels'],
});

describe('compileFigure', () => {
  it('moves labels into gutters with leader lines and anchor dots', () => {
    const c = compileFigure(figure([
      { text: 'Right atrium', x: 95, y: 80 },
      { text: 'Right ventricle', x: 100, y: 160 },
      { text: 'Left atrium', x: 205, y: 80, side: 'right' },
      { text: 'Left ventricle', x: 210, y: 160 },
    ]))!;
    expect(c).not.toBeNull();
    const texts = c.items.filter(
      (i): i is Extract<DrawCommand, { type: 'text' }> => i.type === 'text',
    );
    expect(texts).toHaveLength(4);
    for (const t of texts) {
      if (t.anchor === 'end') expect(t.x).toBeLessThan(0); // left gutter
      else expect(t.x).toBeGreaterThan(300); // right gutter
    }
    expect(c.items.filter((i) => i.type === 'circle')).toHaveLength(4); // anchor dots
    expect(c.originX).toBeGreaterThan(0);
    expect(c.width).toBeGreaterThan(300);
    expect(boundsViolations(c)).toEqual([]);
    expect(textOverlaps(c.items)).toEqual([]);
  });

  it('keeps 20px vertical spacing between same-side labels even when stacked', () => {
    const c = compileFigure(figure([
      { text: 'Alpha', x: 40, y: 100 },
      { text: 'Beta', x: 50, y: 100 },
      { text: 'Gamma', x: 60, y: 104 },
    ]))!;
    const ys = c.items
      .filter((i): i is Extract<DrawCommand, { type: 'text' }> => i.type === 'text')
      .map((t) => t.y)
      .sort((a, b) => a - b);
    for (let i = 1; i < ys.length; i++) {
      expect(ys[i] - ys[i - 1]).toBeGreaterThanOrEqual(19.5);
    }
  });

  it('does not sentence-case an acronym into a typo', () => {
    /* Default labels are the only text a bare {"glyph":"x"} puts on the board.
       "Trna", "Atp" and "Complex i" read as misspellings of the thing they
       name, in subjects where the casing IS part of the name. */
    const text = (glyph: string) => {
      const c = compileFigure({
        block: 'diagram', placement: 'full', width: 0, height: 0,
        items: [], kind: 'figure', glyph,
      } as DiagramBlock)!;
      return c.items.filter((i) => i.type === 'text').map((i) => (i as { content: string }).content);
    };
    expect(text('ribosome')).toContain('mRNA');
    expect(text('ribosome')).toContain('tRNA');
    expect(text('ribosome')).toContain('P site');
    expect(text('electron_transport_chain')).toContain('Complex III');
    expect(text('electron_transport_chain')).toContain('NADH');
    expect(text('electron_transport_chain')).toContain('ATP synthase');
    expect(text('dna_replication')).toContain('DNA polymerase');
    expect(text('sarcomere')).toContain('A band');
    // Ordinary words still read as ordinary words.
    expect(text('heart')).toContain('Left ventricle');
  });

  it('passes through untouched when there are no labels', () => {
    const c = compileFigure(figure([]))!;
    expect(c.items).toHaveLength(FIG_ITEMS.length);
    expect(c.originX).toBe(0);
    expect(c.width).toBe(300);
  });

  it('rejects a figure with no drawable items', () => {
    const block = figure([{ text: 'Lonely', x: 10, y: 10 }]);
    block.items = [];
    expect(compileFigure(block)).toBeNull();
  });

  it('is deterministic and stable', () => {
    const block = figure([
      { text: 'Aorta', x: 150, y: 30, side: 'right', role: 'heat' },
      { text: 'Septum', x: 150, y: 120 },
    ]);
    expect(compileFigure(block)).toEqual(compileFigure(block));
    expect(compileFigure(block)).toMatchSnapshot();
  });
});
