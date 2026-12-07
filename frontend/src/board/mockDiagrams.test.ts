import { describe, expect, it } from 'vitest';
import { layoutLesson } from './layoutEngine';
import { buildDiagramGalleryLesson } from './mockDiagrams';
import { itemBox, parseTransform } from './testGeometry';

describe('buildDiagramGalleryLesson', () => {
  const lesson = buildDiagramGalleryLesson('Ayesha');
  const perStep = layoutLesson(lesson);

  it('every scene produces compiled (transformed) diagram items', () => {
    for (let scene = 0; scene < lesson.scene_count; scene++) {
      const stepIdx = lesson.steps
        .map((s, i) => ({ s, i }))
        .filter(({ s }) => s.scene === scene)
        .map(({ i }) => i);
      const draws = stepIdx.flatMap((i) => perStep[i]);
      expect(draws.some((d) => d.transform), `scene ${scene} has diagram items`).toBe(true);
    }
  });

  it('all diagram items land inside the board at scale ≤ 1', () => {
    for (const draws of perStep) {
      for (const d of draws) {
        if (!d.transform) continue;
        const { tx, ty, s } = parseTransform(d.transform);
        expect(s).toBeLessThanOrEqual(1.001);
        const b = itemBox(d);
        if (!b) continue;
        expect(tx + b.x0 * s).toBeGreaterThanOrEqual(55);
        expect(tx + b.x1 * s).toBeLessThanOrEqual(725);
        expect(ty + b.y0 * s).toBeGreaterThanOrEqual(75);
        expect(ty + b.y1 * s).toBeLessThanOrEqual(645);
      }
    }
  });

  it('uses only role names for colors (no legacy dark-board hexes)', () => {
    for (const step of lesson.steps) {
      for (const block of step.blocks ?? []) {
        if (block.block !== 'diagram') continue;
        for (const item of block.items) {
          for (const field of ['stroke', 'fill', 'color'] as const) {
            const v = (item as unknown as Record<string, unknown>)[field];
            if (typeof v === 'string' && v !== 'none') {
              expect(v.startsWith('#'), `${field}=${v} should be a role`).toBe(false);
            }
          }
        }
      }
    }
  });
});
