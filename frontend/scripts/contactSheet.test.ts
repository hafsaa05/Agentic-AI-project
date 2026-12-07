/* Contact sheet — renders every diagram in the gallery to ONE html page so a
   change across twelve compilers can be eyeballed in five seconds instead of
   clicked through scene by scene.

   Run:  npm run gallery      (writes frontend/diagram-gallery.html)

   Caveat worth knowing: outside a browser there is no canvas, so
   measureTextWidth falls back to a per-character estimate. Structure, spacing
   and containment are faithful; exact text widths are within a few percent of
   what the board draws. For a pixel-true check, open the app and enter a topic
   containing "gallery".

   It lives as a test file so it runs through vitest's TS pipeline with no extra
   toolchain, but it asserts nothing beyond "every kind produced a picture" —
   the real enforcement is in audit.test.ts. */

import { describe, expect, it } from 'vitest';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import type { DiagramBlock, LessonBlock } from '../src/types/lesson';
import { auditDiagram } from '../src/board/diagrams/audit';
import { esc, toSvg } from './svgSerialize';
import { compileDiagram } from '../src/board/diagrams/index';

const OUT = resolve(process.cwd(), 'diagram-gallery.html');
describe('diagram contact sheet', () => {
  it('renders every gallery diagram to one page', async () => {
    const { buildDiagramGalleryLesson } = await import('../src/board/mockDiagrams');
    const lesson = buildDiagramGalleryLesson('Ayesha');
    const blocks = lesson.steps
      .flatMap((s: { blocks?: LessonBlock[] }) => s.blocks ?? [])
      .filter((b): b is DiagramBlock => b.block === 'diagram');

    const cards = blocks.map((block) => {
      const c = compileDiagram(block);
      if (!c) return `<figure class="bad"><h2>${esc(block.kind ?? '?')}</h2><p>did not compile</p></figure>`;
      const violations = auditDiagram(c);
      const pad = 8;
      // originX shifts the diagram right at layout time, so local x starts at
      // -originX (compileFigure's left-gutter labels live there).
      const x0 = -(c.originX ?? 0) - pad;
      const svg = `<svg viewBox="${x0} ${-pad} ${c.width + pad * 2} ${c.height + pad * 2}" width="${c.width + pad * 2}" xmlns="http://www.w3.org/2000/svg">`
        + `<rect x="${x0}" y="${-pad}" width="${c.width + pad * 2}" height="${c.height + pad * 2}" fill="none" stroke="#E1D9CC" stroke-dasharray="4 4"/>`
        + c.items.map(toSvg).join('')
        + '</svg>';
      return `<figure${violations.length ? ' class="bad"' : ''}>
  <h2>${esc(block.kind ?? '?')} <small>${c.width} × ${c.height}</small></h2>
  ${svg}
  <figcaption>${esc(block.caption ?? '')}</figcaption>
  ${violations.length ? `<p class="v">${violations.map((v) => esc(`${v.code}: ${v.detail}`)).join('<br>')}</p>` : ''}
</figure>`;
    });

    const clean = blocks.length - cards.filter((c) => c.includes('class="bad"')).length;
    const html = `<!doctype html><meta charset="utf-8"><title>Sir Jee — diagram gallery</title>
<style>
  body{margin:0;padding:28px;background:#F5F1E8;font:14px/1.5 system-ui,sans-serif;color:#2A2320}
  h1{font-size:20px;margin:0 0 4px}
  .note{color:#857A6B;margin:0 0 24px;max-width:70ch}
  .grid{display:flex;flex-wrap:wrap;gap:20px;align-items:flex-start}
  figure{margin:0;padding:14px;background:#FFFDF9;border:1px solid #E1D9CC;border-radius:10px}
  figure.bad{border-color:#C4362E;box-shadow:0 0 0 2px #F9E3E0}
  h2{font-size:13px;margin:0 0 8px;text-transform:uppercase;letter-spacing:.06em;color:#857A6B}
  h2 small{text-transform:none;letter-spacing:0;font-weight:400;opacity:.7}
  figcaption{margin-top:8px;color:#857A6B;font-size:12px}
  .v{color:#C4362E;font-size:12px;margin:8px 0 0}
  svg{display:block;max-width:100%;height:auto}
</style>
<h1>Diagram gallery — ${clean}/${blocks.length} clean</h1>
<p class="note">Every diagram kind, compiled and audited. Dashed outline = the box the compiler
declared; nothing may cross it. Text widths here use the no-canvas estimate, so they are within a
few percent of the board — for pixel-true output run the app and enter a topic containing "gallery".</p>
<div class="grid">
${cards.join('\n')}
</div>`;

    mkdirSync(dirname(OUT), { recursive: true });
    writeFileSync(OUT, html, 'utf8');
    expect(clean).toBe(blocks.length);
  });
});
