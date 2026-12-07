/* Layout-engine invariants. Runs in a node environment, where measureTextWidth
   falls back to the same character-width estimate the engine wraps with, so
   every assertion is deterministic.

   These invariants are the whole point of the v2 DSL: no matter what content
   the LLM produces, the board can NOT render overlapping text, bullets on top
   of sentences, or diagrams outside their region. */

import { describe, expect, it } from 'vitest';
import { layoutLesson } from './layoutEngine';
import { type Box, overlap, parseTransform, textBox } from './testGeometry';
import type { DrawCommand, Lesson, LessonBlock } from '../types/lesson';

function lesson(stepsBlocks: LessonBlock[][], scene = 0): Lesson {
  return {
    title: 'T',
    scene_count: 1,
    dsl_version: 2,
    steps: stepsBlocks.map((blocks) => ({
      narration: 'n',
      draws: [],
      blocks,
      scene,
      scene_title: 'S',
    })),
  };
}

const DIAGRAM: LessonBlock = {
  block: 'diagram',
  placement: 'right',
  width: 300,
  height: 200,
  caption: 'The cycle',
  items: [
    { type: 'circle', cx: 60, cy: 50, r: 28, stroke: '#f5c842', fill: '#f5c842' },
    { type: 'rect', x: 120, y: 140, w: 170, h: 50, stroke: '#5ba3e6' },
    { type: 'arrow', x1: 180, y1: 135, x2: 150, y2: 60, stroke: '#5ba3e6' },
    { type: 'text', x: 60, y: 100, content: 'Sun', fontSize: 14 },
  ],
};

const RICH_LESSON = lesson([
  [
    { block: 'heading', text: 'What is a Token?' },
    { block: 'para', text: 'Tokens are the fundamental language unit of an LLM.', emphasis: 'underline' },
  ],
  [DIAGRAM],
  [
    { block: 'para', text: 'Myth: one token equals exactly one word', emphasis: 'strike', color: '#e07050' },
    { block: 'bullet', text: 'Reality: often subwords, characters or punctuation' },
    { block: 'bullet', text: 'unbelievable becomes un / believ / able', indent: 1 },
    { block: 'bullet', text: 'More tokens means higher cost and slower answers' },
  ],
]);

function flatten(perStep: DrawCommand[][]): DrawCommand[] {
  return perStep.flat();
}

describe('layoutLesson', () => {
  it('no two flow-text boxes overlap', () => {
    const draws = flatten(layoutLesson(RICH_LESSON));
    const boxes = draws
      .filter((d): d is Extract<DrawCommand, { type: 'text' }> => d.type === 'text' && !d.transform)
      .map(textBox);
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        expect(overlap(boxes[i], boxes[j]), `text boxes ${i} and ${j} overlap`).toBe(false);
      }
    }
  });

  it('bullet markers sit before their text, never on it', () => {
    const perStep = layoutLesson(RICH_LESSON);
    for (const draws of perStep) {
      draws.forEach((d, i) => {
        if (d.type !== 'circle' || d.transform || d.r > 5) return;
        const text = draws[i + 1];
        expect(text?.type).toBe('text');
        if (text?.type === 'text') {
          expect(d.cx).toBeLessThan(text.x);
          const box = textBox(text);
          expect(d.cx + d.r).toBeLessThanOrEqual(box.x0);
        }
      });
    }
  });

  it('emphasis lines never cross their text glyphs', () => {
    const draws = flatten(layoutLesson(RICH_LESSON));
    draws.forEach((d, i) => {
      if (d.type !== 'line' || d.transform) return;
      const prev = draws[i - 1];
      if (prev?.type !== 'text') return;
      // underline below the baseline, or strike exactly at mid-x-height —
      // never within 2px of the baseline where glyph bodies sit.
      const dy = d.y1 - prev.y;
      expect(Math.abs(dy)).toBeGreaterThan(2);
    });
  });

  it('everything stays inside the board safe area', () => {
    const draws = flatten(layoutLesson(RICH_LESSON));
    for (const d of draws) {
      if (d.transform) continue; // diagram items checked separately
      if (d.type === 'text') {
        const box = textBox(d);
        expect(box.x0).toBeGreaterThanOrEqual(59);
        expect(box.x1).toBeLessThanOrEqual(721);
        expect(box.y0).toBeGreaterThanOrEqual(79);
        expect(box.y1).toBeLessThanOrEqual(632);
      } else if (d.type === 'line') {
        expect(Math.min(d.x1, d.x2)).toBeGreaterThanOrEqual(56);
        expect(Math.max(d.x1, d.x2)).toBeLessThanOrEqual(724);
      }
    }
  });

  it('diagram items land inside the right-column region', () => {
    const draws = flatten(layoutLesson(RICH_LESSON));
    const items = draws.filter((d) => d.transform);
    expect(items.length).toBe(DIAGRAM.block === 'diagram' ? DIAGRAM.items.length : 0);
    for (const d of items) {
      const { tx, ty, s } = parseTransform(d.transform!);
      expect(s).toBeGreaterThan(0.39);
      if (d.type === 'circle') {
        expect(tx + (d.cx - d.r) * s).toBeGreaterThanOrEqual(440);
        expect(tx + (d.cx + d.r) * s).toBeLessThanOrEqual(721);
        expect(ty + (d.cy + d.r) * s).toBeLessThanOrEqual(621);
      }
      if (d.type === 'rect') {
        expect(tx + d.x * s).toBeGreaterThanOrEqual(440);
        expect(tx + (d.x + d.w) * s).toBeLessThanOrEqual(721);
      }
    }
  });

  it('text beside a right diagram wraps into the narrowed column', () => {
    const draws = flatten(layoutLesson(RICH_LESSON));
    for (const d of draws) {
      if (d.type !== 'text' || d.transform || d.anchor !== 'start') continue;
      const box = textBox(d);
      // Any flow line is either above/below the diagram or ends before it.
      const diagramTexts = draws.filter((x) => x.transform);
      expect(diagramTexts.every((item) => {
        if (item.type !== 'text') return true;
        const { tx, ty, s } = parseTransform(item.transform!);
        const ib: Box = {
          x0: tx + (item.x - 50) * s, y0: ty, x1: tx + (item.x + 50) * s, y1: ty + 200 * s,
        };
        return !overlap(box, ib);
      })).toBe(true);
    }
  });

  it('compresses instead of overflowing when content is heavy', () => {
    const heavy = lesson([
      [
        { block: 'heading', text: 'A very full board indeed' },
        ...Array.from({ length: 8 }, (_, i) => ({
          block: 'bullet' as const,
          text: `Point number ${i} with a reasonably long sentence attached to it`,
        })),
      ],
    ]);
    const draws = flatten(layoutLesson(heavy));
    const texts = draws.filter((d): d is Extract<DrawCommand, { type: 'text' }> => d.type === 'text');
    const maxBottom = Math.max(...texts.map((t) => textBox(t).y1));
    expect(maxBottom).toBeLessThanOrEqual(632);
  });

  it('a full-width diagram after a right diagram starts below its reservation', () => {
    const fullMarker: LessonBlock = {
      block: 'diagram',
      placement: 'full',
      width: 600,
      height: 200,
      items: [{ type: 'ellipse', cx: 300, cy: 100, rx: 280, ry: 90, stroke: '#5cb85c' }],
    };
    const draws = flatten(layoutLesson(lesson([[DIAGRAM], [fullMarker]])));
    const ell = draws.find((d) => d.type === 'ellipse' && d.transform);
    expect(ell).toBeDefined();
    const { ty } = parseTransform(ell!.transform!);
    // Right diagram: top 84, h ≈186.7, caption 24 → reservation bottom ≈302.7.
    expect(ty).toBeGreaterThanOrEqual(310);
  });

  it('diagrams never scale above 1 (no stroke inflation)', () => {
    const small: LessonBlock = {
      block: 'diagram',
      placement: 'full',
      width: 200,
      height: 120,
      items: [{ type: 'rect', x: 0, y: 0, w: 200, h: 120, stroke: '#5ba3e6' }],
    };
    const draws = flatten(layoutLesson(lesson([[small], [DIAGRAM]])));
    for (const d of draws) {
      if (!d.transform) continue;
      expect(parseTransform(d.transform).s).toBeLessThanOrEqual(1.001);
    }
  });

  it('a too-tall diagram low on the board fits instead of floating past the bottom', () => {
    const tall: LessonBlock = {
      block: 'diagram',
      placement: 'full',
      width: 300,
      height: 400,
      items: [{ type: 'rect', x: 0, y: 0, w: 300, h: 400, stroke: '#5ba3e6' }],
    };
    const heavy = lesson([[
      { block: 'heading', text: 'A very full board indeed' },
      ...Array.from({ length: 7 }, (_, i) => ({
        block: 'bullet' as const,
        text: `Point number ${i} with a reasonably long sentence attached to it`,
      })),
      tall,
    ]]);
    const draws = flatten(layoutLesson(heavy));
    const rect = draws.find((d) => d.type === 'rect' && d.transform);
    expect(rect).toBeDefined();
    const { ty, s } = parseTransform(rect!.transform!);
    expect(ty + 400 * s).toBeLessThanOrEqual(680); // never past the viewBox
  });

  it('right placement wider than 320 falls back to a full band', () => {
    const wide: LessonBlock = {
      block: 'diagram',
      placement: 'right',
      width: 350,
      height: 150,
      items: [{ type: 'rect', x: 0, y: 0, w: 350, h: 150, stroke: '#5ba3e6' }],
    };
    const draws = flatten(layoutLesson(lesson([[wide]])));
    const rect = draws.find((d) => d.type === 'rect' && d.transform);
    expect(rect).toBeDefined();
    const { tx } = parseTransform(rect!.transform!);
    expect(tx).toBeLessThan(440); // centered full band, not the right column
  });

  it('legacy v1 lessons pass through untouched', () => {
    const v1: Lesson = {
      title: 'T',
      scene_count: 1,
      dsl_version: 1,
      steps: [{
        narration: 'n',
        draws: [{ type: 'text', x: 390, y: 100, content: 'Hi' }],
        scene: 0,
        scene_title: 'S',
      }],
    };
    const perStep = layoutLesson(v1);
    expect(perStep[0]).toEqual(v1.steps[0].draws);
  });
});
