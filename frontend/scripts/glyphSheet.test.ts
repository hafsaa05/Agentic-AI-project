/* Glyph authoring sheet — renders every stock glyph large, on a coordinate
   grid, with its anchor points marked.

   Run:  npm run glyphs      (writes frontend/glyph-sheet.html)

   Authoring a glyph means typing coordinates, and typing coordinates blind
   costs an iteration per guess. With the grid you read the correction straight
   off the picture instead.

   It also fails the run if a glyph violates the board contract BEFORE the
   repair pass. That matters: repair silently DROPS an out-of-box primitive, so
   a glyph whose vessel ran past the box would render with the vessel missing
   and still audit clean afterwards. For model-authored figures dropping is the
   right safety net; for code-owned art it is a bug, and this is where it
   surfaces. */

import { describe, expect, it } from 'vitest';
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { auditDiagram } from '../src/board/diagrams/audit';
import { GLYPH_NAMES } from '../src/board/glyphs';
import { esc, toSvg } from './svgSerialize';

const OUT = resolve(process.cwd(), 'glyph-sheet.html');
const SCALE = 2.2;

function grid(w: number, h: number): string {
  const out: string[] = [];
  for (let x = 0; x <= w; x += 20) {
    const major = x % 100 === 0;
    out.push(`<line x1="${x}" y1="0" x2="${x}" y2="${h}" stroke="${major ? '#C9BFAE' : '#E8E1D4'}" stroke-width="${major ? 0.8 : 0.5}"/>`);
    if (major) out.push(`<text x="${x + 2}" y="10" font-size="8" fill="#A99C88">${x}</text>`);
  }
  for (let y = 0; y <= h; y += 20) {
    const major = y % 100 === 0;
    out.push(`<line x1="0" y1="${y}" x2="${w}" y2="${y}" stroke="${major ? '#C9BFAE' : '#E8E1D4'}" stroke-width="${major ? 0.8 : 0.5}"/>`);
    if (major && y) out.push(`<text x="2" y="${y - 2}" font-size="8" fill="#A99C88">${y}</text>`);
  }
  return out.join('');
}

describe('glyph sheet', () => {
  it('renders every glyph and holds it to the board contract', async () => {
    const { REGISTRY } = await import('../src/board/glyphs/registry');
    const cards: string[] = [];
    const broken: string[] = [];

    for (const name of GLYPH_NAMES) {
      const glyph = REGISTRY[name];
      const items = glyph.build();
      // Audited PRE-repair: a code-owned glyph must never rely on the net.
      const violations = auditDiagram({ width: glyph.width, height: glyph.height, items, rightEligible: false });
      if (violations.length) broken.push(`${name}: ${violations.map((v) => `${v.code} ${v.detail}`).join('; ')}`);

      const anchors = Object.entries(glyph.anchors)
        .map(([part, [x, y]]) =>
          `<circle cx="${x}" cy="${y}" r="2.4" fill="#CC6A24"/>`
          + `<text x="${x + 5}" y="${y + 3}" font-size="7.5" fill="#CC6A24">${esc(part)}</text>`)
        .join('');

      cards.push(`<figure${violations.length ? ' class="bad"' : ''}>
  <h2>${esc(name)} <small>${glyph.width} × ${glyph.height} · ${items.length} items</small></h2>
  <svg viewBox="0 0 ${glyph.width} ${glyph.height}" width="${glyph.width * SCALE}" xmlns="http://www.w3.org/2000/svg">
    ${grid(glyph.width, glyph.height)}
    ${items.map(toSvg).join('')}
    <g class="anchors">${anchors}</g>
  </svg>
  ${violations.length ? `<p class="v">${violations.map((v) => esc(`${v.code}: ${v.detail}`)).join('<br>')}</p>` : ''}
</figure>`);
    }

    writeFileSync(OUT, `<!doctype html><meta charset="utf-8"><title>Sir Jee — glyph sheet</title>
<style>
  body{margin:0;padding:24px;background:#F5F1E8;font:14px/1.5 system-ui,sans-serif;color:#2A2320}
  h1{font-size:20px;margin:0 0 4px}
  .note{color:#857A6B;margin:0 0 20px;max-width:70ch}
  .grid{display:flex;flex-wrap:wrap;gap:20px;align-items:flex-start}
  figure{margin:0;padding:14px;background:#FFFDF9;border:1px solid #E1D9CC;border-radius:10px}
  figure.bad{border-color:#C4362E;box-shadow:0 0 0 2px #F9E3E0}
  h2{font-size:13px;margin:0 0 8px;text-transform:uppercase;letter-spacing:.06em;color:#857A6B}
  h2 small{text-transform:none;letter-spacing:0;font-weight:400;opacity:.7}
  .v{color:#C4362E;font-size:12px;margin:8px 0 0}
  svg{display:block;max-width:100%;height:auto}
  body.clean .anchors,body.clean svg line[stroke^="#E"],body.clean svg line[stroke^="#C9"]{display:none}
</style>
<h1>Glyph sheet — ${GLYPH_NAMES.length} glyph${GLYPH_NAMES.length === 1 ? '' : 's'}</h1>
<p class="note">Code-owned art. Grid is 20px, labelled every 100. Orange dots are the anchor points a
label may attach to. Click anywhere to toggle the grid and anchors off and see the glyph as the board
draws it.</p>
<div class="grid">
${cards.join('\n')}
</div>
<script>document.body.onclick=()=>document.body.classList.toggle('clean')</script>`, 'utf8');

    expect(broken).toEqual([]);
  });
});
