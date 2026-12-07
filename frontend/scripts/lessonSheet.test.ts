/* Lesson sheet — renders REAL generated lessons through the real layout engine,
   one board per scene, to a single html page.

   Run:  LESSON_SHEET_FILES=a.json,b.json npm run lesson    (writes frontend/lesson-sheet.html)
   Save a lesson to inspect with the backend's own output, e.g.
     curl -s localhost:8000/api/lesson -d '{"topic":"...","length":"max"}' > /tmp/max.json
   With the variable unset it renders nothing and passes, so `npm test` stays quiet.

   The gallery sheet next door draws one diagram at a time from hand-written
   mock blocks. This one takes a lesson exactly as backend/lesson_generator.py
   returns it and lays out the whole board, so it catches what a per-diagram
   sheet cannot: a scene whose blocks together overflow, a diagram that collides
   with the text beside it, and the board a demo actually records.

   Same canvas caveat as the gallery: outside a browser measureTextWidth falls
   back to an estimate, so open the written page in a browser for true widths. */

import { describe, expect, it } from 'vitest';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { layoutLesson } from '../src/board/layoutEngine';
import { contentBounds } from '../src/board/contentBounds';
import { BOARD_H, BOARD_W } from '../src/board/boardViewBox';
import type { Lesson } from '../src/types/lesson';
import { esc, toSvg } from './svgSerialize';

const OUT = resolve(process.cwd(), 'lesson-sheet.html');

function filesFromEnv(): string[] {
  const raw = process.env.LESSON_SHEET_FILES ?? '';
  return raw.split(',').map((f) => f.trim()).filter(Boolean);
}

describe('lesson sheet', () => {
  it('lays out every scene of every named lesson', () => {
    const files = filesFromEnv();
    if (!files.length) {
      // Nothing to render is not a failure — the sheet is a dev tool, and the
      // suite runs it with no argument on every `npm test`.
      return;
    }

    const sections = files.map((file) => {
      const lesson = JSON.parse(readFileSync(file, 'utf8')) as Lesson;
      const perStep = layoutLesson(lesson);

      /* ChalkboardCanvas keeps every step of the CURRENT scene on the board and
         wipes only when the scene changes, so the fullest state a learner sees
         is the union of the scene's steps — not its last step. Reading the last
         step alone showed a blank board for any scene ending in a
         narration-only step, which is most of them now. */
      const scenes = new Map<number, number[]>();
      lesson.steps.forEach((s, i) => {
        const key = s.scene ?? 0;
        const list = scenes.get(key);
        if (list) list.push(i);
        else scenes.set(key, [i]);
      });

      const boards = [...scenes.entries()].map(([scene, stepIndexes]) => {
        const items = stepIndexes.flatMap((i) => perStep[i] ?? []);
        const stepIndex = stepIndexes[stepIndexes.length - 1];
        const b = contentBounds(items);
        const overflow = b ? b.x0 < 0 || b.y0 < 0 || b.x1 > BOARD_W || b.y1 > BOARD_H : false;
        const narrations = lesson.steps
          .filter((s) => (s.scene ?? 0) === scene)
          .map((s) => `<li>${esc(s.narration)}</li>`)
          .join('');
        return `<figure${overflow ? ' class="bad"' : ''}>
  <h2>scene ${scene} <small>${esc(lesson.steps[stepIndex].scene_title ?? '')}</small></h2>
  <svg viewBox="0 0 ${BOARD_W} ${BOARD_H}" width="${BOARD_W}" xmlns="http://www.w3.org/2000/svg">
    <rect x="0" y="0" width="${BOARD_W}" height="${BOARD_H}" fill="#F5F1E8" stroke="#E1D9CC"/>
    ${items.map(toSvg).join('')}
  </svg>
  ${overflow ? '<p class="v">content crosses the board edge</p>' : ''}
  <ol class="narr">${narrations}</ol>
</figure>`;
      });

      return `<h1>${esc(lesson.title)} <small>${lesson.steps.length} steps</small></h1>
<div class="grid">${boards.join('\n')}</div>`;
    });

    const html = `<!doctype html><meta charset="utf-8"><title>Sir Jee — lesson sheet</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&family=Sora:wght@600;700&display=swap" rel="stylesheet">
<style>
  body{margin:0;padding:28px;background:#EFEAE0;font:14px/1.5 'Plus Jakarta Sans',system-ui,sans-serif;color:#2A2320}
  h1{font-size:20px;margin:28px 0 12px;font-family:Sora,system-ui,sans-serif}
  h1 small{font-weight:400;color:#857A6B;font-size:14px}
  .grid{display:flex;flex-wrap:wrap;gap:20px;align-items:flex-start}
  figure{margin:0;padding:14px;background:#FFFDF9;border:1px solid #E1D9CC;border-radius:10px;width:${BOARD_W + 30}px}
  figure.bad{border-color:#C4362E;box-shadow:0 0 0 2px #F9E3E0}
  h2{font-size:13px;margin:0 0 8px;text-transform:uppercase;letter-spacing:.06em;color:#857A6B}
  h2 small{text-transform:none;letter-spacing:0;font-weight:400;opacity:.7}
  .v{color:#C4362E;font-size:12px;margin:8px 0 0}
  .narr{margin:10px 0 0;padding-left:18px;color:#5C5348;font-size:12px}
  svg{display:block;max-width:100%;height:auto}
</style>
${sections.join('\n')}`;

    writeFileSync(OUT, html, 'utf8');
    expect(sections.length).toBe(files.length);
  });
});
