/* P2's gate: does the 3D heart actually beat the flat one?

   Run:  npm run heart      (writes frontend/heart-gate.html)

   The plan says this is a hard stop — if `heart_3d` does not read better than
   `heart` side by side, on the real board, at the size a lesson actually draws
   it, then the aesthetic thesis behind the whole 3D kit is wrong and nothing
   after P2 is worth building. So the comparison has to be honest:

   - SAME box, SAME scale, SAME labels, SAME cream ground. The 3D one does not
     get to be bigger or more zoomed than the flat one.
   - Rendered through compileFigure, not by calling build() directly, so what
     is on screen is what a lesson gets: gutter labels, leader lines, the lot.
   - Also shown at the size the layout engine gives a diagram sharing a scene
     with text, because "looks good at 2.2x" is not the question.

   It fails the run on a board-contract violation found BEFORE repair, like
   every other piece of code-owned art. */

import { describe, expect, it } from 'vitest';
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type { DiagramBlock, DrawCommand } from '../src/types/lesson';
import { auditDiagram } from '../src/board/diagrams/audit';
import { compileFigure } from '../src/board/diagrams/compileFigure';
import { REGISTRY } from '../src/board/glyphs/registry';
import { esc, toSvg } from './svgSerialize';

const OUT = resolve(process.cwd(), 'heart-gate.html');

/** The parts a real "how the heart works" lesson asks for. */
const LABELS = [
  { part: 'superior_vena_cava', text: 'Superior vena cava', role: 'water' as const },
  { part: 'aorta', text: 'Aorta', role: 'heat' as const },
  { part: 'pulmonary_artery', text: 'Pulmonary artery', role: 'water' as const },
  { part: 'pulmonary_veins', text: 'Pulmonary veins', role: 'heat' as const },
  { part: 'right_atrium', text: 'Right atrium', role: 'water' as const },
  { part: 'left_atrium', text: 'Left atrium', role: 'heat' as const },
  { part: 'right_ventricle', text: 'Right ventricle', role: 'water' as const },
  { part: 'left_ventricle', text: 'Left ventricle', role: 'heat' as const },
  { part: 'inferior_vena_cava', text: 'Inferior vena cava', role: 'water' as const },
];

/* `heart_3d` is a DRAFT — it renders but is not offered to the model (see
   registry.ts). It still has to be comparable here, which is the point of the
   gate, so the draft tier must stay resolvable by the compiler. */
function compiled(glyph: string, labels: typeof LABELS | []) {
  const block = { kind: 'figure', glyph, labels, width: 300, height: 320, items: [] } as unknown as DiagramBlock;
  const out = compileFigure(block);
  if (!out) throw new Error(`compileFigure returned null for ${glyph} — is it in REGISTRY?`);
  return out;
}

function frame(items: DrawCommand[], w: number, h: number, originX: number, px: number): string {
  return `<svg viewBox="${-originX} 0 ${w} ${h}" width="${px}" xmlns="http://www.w3.org/2000/svg">`
    + `<rect x="${-originX}" y="0" width="${w}" height="${h}" fill="#FFFDF9"/>`
    + items.map(toSvg).join('')
    + '</svg>';
}

describe('heart gate', () => {
  it('renders flat and 3D side by side and holds both to the board contract', () => {
    const broken: string[] = [];
    const cards: string[] = [];

    // Two sizes: the authoring size, and the ~0.62 the layout engine hands a
    // diagram that shares a scene with a full column of text.
    for (const [sizeName, px] of [['authoring size', 300], ['as a lesson draws it', 186]] as Array<[string, number]>) {
      const pair: string[] = [];
      for (const [name, title] of [['heart', 'flat — today'], ['heart_3d', '3D — kit3']] as Array<[string, string]>) {
        const c = compiled(name, LABELS);
        const violations = auditDiagram(c);
        if (violations.length) {
          broken.push(`${name}: ${violations.map((v) => `${v.code} ${v.detail}`).join('; ')}`);
        }
        const glyph = REGISTRY[name];
        pair.push(`<figure${violations.length ? ' class="bad"' : ''}>
  ${frame(c.items, c.width, c.height, c.originX ?? 0, px)}
  <figcaption>${esc(title)}<br><b>${glyph.build().length}</b> primitives &middot; ${c.items.length} drawn</figcaption>
  ${violations.length ? `<p class="v">${violations.map((v) => esc(`${v.code}: ${v.detail}`)).join('<br>')}</p>` : ''}
</figure>`);
      }
      cards.push(`<section><h2>${esc(sizeName)}</h2><div class="row">${pair.join('')}</div></section>`);
    }

    // Bare, unlabelled: the picture alone has to carry it.
    const bare = ['heart', 'heart_3d'].map((name) => {
      const c = compiled(name, []);
      return `<figure>${frame(c.items, c.width, c.height, c.originX ?? 0, 300)}
        <figcaption>${esc(name)} &mdash; no labels</figcaption></figure>`;
    }).join('');
    cards.push(`<section><h2>the drawing on its own</h2><div class="row">${bare}</div></section>`);

    writeFileSync(OUT, `<!doctype html><meta charset="utf-8"><title>Sir Jee — heart gate</title>
<style>
  body{margin:0;padding:26px;background:#F5F1E8;font:14px/1.55 system-ui,sans-serif;color:#2A2320}
  h1{font-size:21px;margin:0 0 4px}
  .lede{color:#857A6B;margin:0 0 24px;max-width:82ch}
  section{margin:0 0 28px;padding:0 0 20px;border-bottom:1px solid #E1D9CC}
  section:last-of-type{border-bottom:0}
  h2{font-size:12px;margin:0 0 12px;text-transform:uppercase;letter-spacing:.08em;color:#857A6B;
     font-family:ui-monospace,Menlo,monospace}
  .row{display:flex;gap:22px;flex-wrap:wrap;align-items:flex-start}
  figure{margin:0;padding:12px;background:#FFFDF9;border:1px solid #E1D9CC;border-radius:10px}
  figure.bad{border-color:#C4362E;box-shadow:0 0 0 2px #F9E3E0}
  figcaption{font-size:11px;color:#A99C88;margin-top:8px;text-align:center;line-height:1.5}
  figcaption b{color:#857A6B}
  .v{color:#C4362E;font-size:11px;margin:8px 0 0;max-width:300px}
  svg{display:block;max-width:100%;height:auto}
</style>
<h1>Heart gate &mdash; flat vs 3D</h1>
<p class="lede">Same box, same scale, same labels, both through <code>compileFigure</code> so this is
exactly what a lesson renders. If the right-hand column does not read better than the left, the 3D
kit is not worth carrying and P2 is where this stops.</p>
${cards.join('\n')}`, 'utf8');

    expect(broken).toEqual([]);
  });
});
