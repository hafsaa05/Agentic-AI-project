/* The measurement the zoom crops against. Getting a box too LARGE only costs
   magnification; getting one too small cuts a word off the screen — so the
   cases that matter most here are the ones where the answer must be null. */

import { describe, expect, it } from 'vitest';
import { contentBounds } from './contentBounds';
import type { DrawCommand } from '../types/lesson';

/** Matches measure.ts's node fallback (no canvas). */
const w = (text: string, fs: number) => text.length * fs * 0.52;

describe('contentBounds', () => {
  it('is null for nothing to draw', () => {
    expect(contentBounds([])).toBeNull();
  });

  it('unions primitives', () => {
    const b = contentBounds([
      { type: 'circle', cx: 100, cy: 100, r: 20 },
      { type: 'rect', x: 300, y: 40, w: 100, h: 60 },
      { type: 'line', x1: 50, y1: 400, x2: 500, y2: 200 },
    ])!;
    expect(b).toEqual({ x0: 50, y0: 40, x1: 500, y1: 400 });
  });

  it('places text off its anchor', () => {
    const start = contentBounds([{ type: 'text', x: 60, y: 100, content: 'abc', fontSize: 20, anchor: 'start' }])!;
    expect(start.x0).toBeCloseTo(60, 5);
    expect(start.x1).toBeCloseTo(60 + w('abc', 20), 5);

    const middle = contentBounds([{ type: 'text', x: 390, y: 100, content: 'abc', fontSize: 20 }])!;
    expect(middle.x0).toBeCloseTo(390 - w('abc', 20) / 2, 5);

    const end = contentBounds([{ type: 'text', x: 700, y: 100, content: 'abc', fontSize: 20, anchor: 'end' }])!;
    expect(end.x1).toBeCloseTo(700, 5);
  });

  it('straddles the baseline, ascender to descender', () => {
    const b = contentBounds([{ type: 'text', x: 0, y: 100, content: 'x', fontSize: 20, anchor: 'start' }])!;
    expect(b.y0).toBeLessThan(100);
    expect(b.y1).toBeGreaterThan(100);
  });

  it('applies the layout engine transform', () => {
    const b = contentBounds([
      { type: 'rect', x: 0, y: 0, w: 100, h: 100, transform: 'translate(440 200) scale(0.5)' },
    ])!;
    expect(b).toEqual({ x0: 440, y0: 200, x1: 490, y1: 250 });
  });

  it('bounds absolute paths by their control points', () => {
    const b = contentBounds([{ type: 'path', d: 'M 10 20 C 30 5 60 90 100 40 Z' }])!;
    expect(b).toEqual({ x0: 10, y0: 5, x1: 100, y1: 90 });
  });

  it('reads only the endpoint of an arc segment', () => {
    const b = contentBounds([{ type: 'path', d: 'M 10 10 A 300 300 0 0 1 50 60' }])!;
    expect(b).toEqual({ x0: 10, y0: 10, x1: 50, y1: 60 });
  });

  it('gives up — never guesses — on geometry it cannot bound', () => {
    // Relative path: needs a running pen position this module does not track.
    expect(contentBounds([{ type: 'path', d: 'm 10 10 l 40 40' }])).toBeNull();
    // A transform that is not the layout engine's translate+scale.
    expect(contentBounds([{ type: 'rect', x: 0, y: 0, w: 10, h: 10, transform: 'rotate(30)' }])).toBeNull();
    // One unreadable command poisons the whole scene, on purpose.
    expect(
      contentBounds([
        { type: 'rect', x: 0, y: 0, w: 10, h: 10 },
        { type: 'path', d: 'm 0 0 l 5 5' },
      ]),
    ).toBeNull();
  });

  it('bounds every command type of a real mixed scene', () => {
    const scene: DrawCommand[] = [
      { type: 'text', x: 390, y: 100, content: 'Heading', fontSize: 24, font: 'display' },
      { type: 'line', x1: 300, y1: 110, x2: 480, y2: 110 },
      { type: 'circle', cx: 68, cy: 150, r: 3.5 },
      { type: 'text', x: 82, y: 156, content: 'a bullet', fontSize: 20, anchor: 'start' },
      { type: 'ellipse', cx: 500, cy: 300, rx: 40, ry: 20 },
      { type: 'arrow', x1: 100, y1: 400, x2: 200, y2: 460 },
      { type: 'annotation', x: 400, y: 500, content: 'note', fontSize: 18 },
      { type: 'brace', x: 600, y: 200, height: 120, side: 'right', label: 'group' },
    ];
    const b = contentBounds(scene)!;
    expect(b.x0).toBeGreaterThanOrEqual(0);
    expect(b.y0).toBeGreaterThan(70);
    expect(b.x1).toBeGreaterThan(600);
    expect(b.y1).toBeGreaterThan(500);
  });
});
