/* The zoom's one hard promise: it may eat empty board, never a word.

   Every case below is a way that promise could quietly break — a wide screen,
   a portrait one, content pinned to a corner, a scene that already fills the
   frame — plus a fuzz sweep, because the caller is a UI control a user can
   hold down. */

import { describe, expect, it } from 'vitest';
import { BOARD_H, BOARD_W, boardViewBox, viewBoxAttr } from './boardViewBox';
import type { Bounds } from './contentBounds';

const WIDE = 1876 / 700; // full-bleed 1080p board area
const PORTRAIT = 0.7;

function contains(v: { x: number; y: number; w: number; h: number }, b: Bounds): boolean {
  // A hair of slack for the 2dp rounding of the returned box.
  return v.x <= b.x0 + 0.02 && v.y <= b.y0 + 0.02 && v.x + v.w >= b.x1 - 0.02 && v.y + v.h >= b.y1 - 0.02;
}

describe('boardViewBox', () => {
  it('zoom 1 is the classic framing, content or not', () => {
    const sparse: Bounds = { x0: 60, y0: 84, x1: 720, y1: 300 };
    const empty = boardViewBox(null, WIDE, 1);
    const withContent = boardViewBox(sparse, WIDE, 1);
    expect(withContent).toEqual(empty);
    // ...and that framing fits 0 0 780 680 exactly as `meet` would.
    expect(empty.h).toBeCloseTo(BOARD_H, 5);
    expect(empty.w).toBeCloseTo(BOARD_H * WIDE, 1);
    expect(empty.x + empty.w / 2).toBeCloseTo(BOARD_W / 2, 5);
    expect(empty.y + empty.h / 2).toBeCloseTo(BOARD_H / 2, 5);
  });

  it('always matches the screen shape, so nothing is letterboxed away', () => {
    for (const aspect of [WIDE, 1.6, 1, PORTRAIT]) {
      for (const zoom of [0.7, 1, 1.3, 1.6]) {
        const v = boardViewBox({ x0: 60, y0: 84, x1: 700, y1: 420 }, aspect, zoom);
        expect(v.w / v.h).toBeCloseTo(aspect, 2);
      }
    }
  });

  it('zooming in on a roomy scene really does enlarge it', () => {
    const sparse: Bounds = { x0: 60, y0: 84, x1: 700, y1: 300 };
    const one = boardViewBox(sparse, WIDE, 1);
    const more = boardViewBox(sparse, WIDE, 1.3);
    expect(more.w).toBeLessThan(one.w);
    expect(contains(more, sparse)).toBe(true);
  });

  it('stops at the content instead of cropping a dense scene', () => {
    const dense: Bounds = { x0: 60, y0: 84, x1: 720, y1: 620 };
    for (const zoom of [1.15, 1.3, 1.45, 1.6, 4]) {
      const v = boardViewBox(dense, WIDE, zoom);
      expect(contains(v, dense)).toBe(true);
    }
  });

  it('keeps corner-hugging content on screen', () => {
    const corner: Bounds = { x0: 600, y0: 520, x1: 760, y1: 660 };
    const v = boardViewBox(corner, WIDE, 1.6);
    expect(contains(v, corner)).toBe(true);
  });

  it('zooming out shrinks the content and stays centred on the board', () => {
    const b: Bounds = { x0: 60, y0: 84, x1: 700, y1: 400 };
    const out = boardViewBox(b, WIDE, 0.7);
    const one = boardViewBox(b, WIDE, 1);
    expect(out.w).toBeGreaterThan(one.w);
    // Loose to 2dp: the returned box is rounded for a stable attribute string.
    expect(out.x + out.w / 2).toBeCloseTo(BOARD_W / 2, 1);
    expect(out.y + out.h / 2).toBeCloseTo(BOARD_H / 2, 1);
  });

  it('never clips, for any content, screen or zoom', () => {
    let seed = 7;
    const rnd = () => {
      seed = (seed * 1103515245 + 12345) % 2147483648;
      return seed / 2147483648;
    };
    for (let i = 0; i < 4000; i++) {
      const x0 = rnd() * BOARD_W;
      const y0 = rnd() * BOARD_H;
      const b: Bounds = {
        x0,
        y0,
        x1: x0 + rnd() * (BOARD_W - x0),
        y1: y0 + rnd() * (BOARD_H - y0),
      };
      const aspect = 0.5 + rnd() * 3;
      const zoom = 0.5 + rnd() * 1.5;
      const v = boardViewBox(b, aspect, zoom);
      expect(v.w).toBeGreaterThan(0);
      expect(v.h).toBeGreaterThan(0);
      if (!contains(v, b)) {
        throw new Error(`clipped: box ${JSON.stringify(b)} aspect ${aspect} zoom ${zoom} → ${viewBoxAttr(v)}`);
      }
    }
  });

  it('survives a nonsense aspect or zoom', () => {
    for (const v of [
      boardViewBox(null, 0, 1),
      boardViewBox(null, NaN, NaN),
      boardViewBox({ x0: 0, y0: 0, x1: 780, y1: 680 }, -2, 0),
    ]) {
      expect(Number.isFinite(v.w)).toBe(true);
      expect(v.w).toBeGreaterThan(0);
      expect(v.h).toBeGreaterThan(0);
    }
  });
});
