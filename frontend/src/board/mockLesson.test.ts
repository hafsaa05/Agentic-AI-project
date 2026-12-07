/* The PREVIEW-mode fixture must be a fully renderable lesson: it lays out into
   in-bounds draws, ships previewable quizzes, and a self-consistent score. */

import { describe, expect, it } from 'vitest';
import { buildMockLesson, buildMockServerResults } from './mockLesson';
import { layoutLesson } from './layoutEngine';
import type { DrawCommand } from '../types/lesson';

const SAFE = { x0: 56, x1: 724, y0: 78, y1: 636 };
const CHAR = 0.52; // matches measure.ts fallback

function textBox(d: Extract<DrawCommand, { type: 'text' }>): { x0: number; x1: number } {
  const fs = d.fontSize || 20;
  const w = d.content.length * fs * CHAR;
  const x0 = d.anchor === 'start' ? d.x : d.x - w / 2;
  return { x0, x1: x0 + w };
}

describe('mock preview lesson', () => {
  it('lays out into renderable, in-bounds draws', () => {
    const lesson = buildMockLesson('Photosynthesis', 'Ali');
    expect(lesson.scene_count).toBe(3);
    expect(lesson.dsl_version).toBe(2);

    const draws = layoutLesson(lesson).flat();
    expect(draws.length).toBeGreaterThan(10);

    for (const d of draws) {
      if (d.type === 'text' && !d.transform) {
        const b = textBox(d);
        expect(b.x0).toBeGreaterThanOrEqual(SAFE.x0);
        expect(b.x1).toBeLessThanOrEqual(SAFE.x1);
        expect(d.y).toBeGreaterThanOrEqual(SAFE.y0);
        expect(d.y).toBeLessThanOrEqual(SAFE.y1);
      }
    }

    // headings render in the display (Sora) font, diagrams carry a transform
    expect(draws.some((d) => d.type === 'text' && d.font === 'display')).toBe(true);
    expect(draws.some((d) => !!d.transform)).toBe(true);
  });

  it('ships previewable quizzes', () => {
    const lesson = buildMockLesson('X');
    expect(lesson.quizzes?.length).toBe(2);
    for (const q of lesson.quizzes ?? []) {
      expect(q.questions.length).toBe(3);
      for (const qq of q.questions) {
        expect(qq.options.length).toBe(4);
        expect(qq.options.map((o) => o.label)).toContain(qq.correct);
      }
    }
  });

  it('has a self-consistent mock score', () => {
    const r = buildMockServerResults();
    expect(r.answers.length).toBe(r.total_questions);
    expect(r.answers.filter((a) => a.is_correct).length).toBe(r.correct_count);
    expect(r.per_scene.reduce((n, s) => n + s.total, 0)).toBe(r.total_questions);
  });
});
