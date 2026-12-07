/* Frame extraction and text pagination for the notes PDF.

   Runs in node, so nothing here touches a canvas: the page painting is browser
   work, but which frames exist, what lands on each page and where a scene spills
   onto a second one are pure decisions — and the ones that go wrong silently. */

import { describe, expect, it } from 'vitest';
import type { DrawCommand, Lesson, LessonStep } from '../types/lesson';
import {
  narrationLines,
  paginateLines,
  pdfFileName,
  sceneFrames,
  scenePageBudget,
  wrapText,
} from './lessonPdf';

const dot = (x: number): DrawCommand => ({ type: 'circle', cx: x, cy: 0, r: 1 });

function step(scene: number, title: string, narration: string, draws: DrawCommand[]): LessonStep {
  return { scene, scene_title: title, narration, draws };
}

function lesson(steps: LessonStep[]): Lesson {
  return { title: 'Photosynthesis', scene_count: 2, dsl_version: 1, steps };
}

/** Character-count stand-in for canvas measureText — 1 unit per character. */
const measure = (s: string) => s.length;

describe('sceneFrames', () => {
  it('collapses a scene into the one frame the board held before it was wiped', () => {
    const frames = sceneFrames(
      lesson([
        step(1, 'Light reaction', 'First we absorb light.', [dot(1)]),
        step(1, 'Light reaction', 'Then we split water.', [dot(2), dot(3)]),
        step(2, 'Calvin cycle', 'Now carbon is fixed.', [dot(4)]),
      ]),
    );

    expect(frames.map((f) => f.title)).toEqual(['Light reaction', 'Calvin cycle']);
    expect(frames[0].draws).toHaveLength(3);
    expect(frames[0].narration).toEqual(['First we absorb light.', 'Then we split water.']);
    expect(frames[1].draws).toHaveLength(1);
  });

  it('keeps every step of a scene, even one the board revisits later', () => {
    // ChalkboardCanvas filters by scene equality rather than by contiguous run,
    // so a scene that reappears shows its earlier draws again — one frame.
    const frames = sceneFrames(
      lesson([
        step(1, 'A', 'a', [dot(1)]),
        step(2, 'B', 'b', [dot(2)]),
        step(1, 'A', 'c', [dot(3)]),
      ]),
    );
    expect(frames).toHaveLength(2);
    expect(frames[0].draws).toHaveLength(2);
    expect(frames[0].narration).toEqual(['a', 'c']);
  });

  it('drops scenes that never drew anything, so the PDF has no blank pages', () => {
    const frames = sceneFrames(
      lesson([step(1, 'Spoken only', 'Just talking.', []), step(2, 'Drawn', 'Look.', [dot(1)])]),
    );
    expect(frames.map((f) => f.title)).toEqual(['Drawn']);
  });

  it('returns nothing for a lesson with no steps', () => {
    expect(sceneFrames(lesson([]))).toEqual([]);
  });
});

describe('wrapText', () => {
  it('breaks on words, never mid-word when a word fits', () => {
    expect(wrapText('one two three four', 9, measure)).toEqual(['one two', 'three', 'four']);
  });

  it('hard-breaks a single token wider than the column', () => {
    expect(wrapText('aaaaaaaaaaaa', 5, measure)).toEqual(['aaaaa', 'aaaaa', 'aa']);
  });

  it('is empty for blank text', () => {
    expect(wrapText('   ', 10, measure)).toEqual([]);
  });
});

describe('narrationLines', () => {
  it('separates paragraphs with one blank line and skips empty ones', () => {
    expect(narrationLines(['ab cd', '', 'ef'], 5, measure)).toEqual(['ab cd', '', 'ef']);
  });

  it('does not open with a blank line', () => {
    expect(narrationLines(['ab'], 5, measure)[0]).toBe('ab');
  });
});

describe('paginateLines', () => {
  it('always yields one page, so a silent scene still gets its board', () => {
    expect(paginateLines([], 5, 10)).toEqual([[]]);
  });

  it('fits everything on the board page when it can', () => {
    expect(paginateLines(['a', 'b'], 5, 10)).toEqual([['a', 'b']]);
  });

  it('spills the overflow onto continuation pages', () => {
    const pages = paginateLines(['a', 'b', 'c', 'd', 'e'], 2, 2);
    expect(pages).toEqual([['a', 'b'], ['c', 'd'], ['e']]);
  });

  it('never starts a page on a paragraph separator', () => {
    const pages = paginateLines(['a', 'b', '', 'c'], 2, 2);
    expect(pages).toEqual([['a', 'b'], ['c']]);
  });

  it('survives a page budget of zero rather than looping forever', () => {
    expect(paginateLines(['a', 'b'], 0, 0)).toEqual([['a'], ['b']]);
  });
});

describe('pdfFileName', () => {
  it('slugs the lesson title and stamps the date', () => {
    expect(pdfFileName('Photosynthesis: Light & Dark', 'plants', new Date('2026-08-27T10:00:00Z')))
      .toBe('photosynthesis-light-dark-notes-2026-08-27.pdf');
  });

  it('falls back to the topic, then to a generic name', () => {
    const d = new Date('2026-08-27T10:00:00Z');
    expect(pdfFileName('', 'Cell division', d)).toBe('cell-division-notes-2026-08-27.pdf');
    expect(pdfFileName('اردو', '', d)).toBe('lesson-notes-2026-08-27.pdf');
  });
});

describe('scenePageBudget', () => {
  // Where a 19pt title ends after wrapping to one line and to two.
  const ONE_LINE = 44 + 20 + 19 * 1.26;
  const TWO_LINES = 44 + 20 + 19 * 1.26 * 2;

  it('keeps the board frame clear of the footer, even under a two-line title', () => {
    for (const headEnd of [ONE_LINE, TWO_LINES]) {
      expect(scenePageBudget(headEnd).boardBottom).toBeLessThan(scenePageBudget(headEnd).footerTop);
    }
  });

  it('leaves room for a readable paragraph under the board', () => {
    expect(scenePageBudget(ONE_LINE).firstMax).toBeGreaterThanOrEqual(8);
    expect(scenePageBudget(TWO_LINES).firstMax).toBeGreaterThanOrEqual(8);
  });

  it('gives a continuation page far more room than the board page', () => {
    const b = scenePageBudget(ONE_LINE);
    expect(b.restMax).toBeGreaterThan(b.firstMax * 3);
  });
});
