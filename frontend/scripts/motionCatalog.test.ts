/* Describe every glyph's primitives for a motion author.

   Run:  npm run glyphs:catalog

   A motion overlay names primitives BY INDEX, so whoever writes one (the
   motion pipeline, backend/glyph_animate.py) needs two views of the glyph:
   a table of what each index is (type, colour role, bounding box) and a
   picture with the index numbers printed on the shapes, so "the piston" can
   be matched to "shapes 14-16" by looking.

   Writes  src/board/glyphs/motions/_work/catalog/<name>.json
           src/board/glyphs/motions/_work/catalog/<name>.html  (indexed render)
           src/board/glyphs/motions/_work/catalog/_index.json  (names, and which already move)

   Asserts nothing: it is a bridge, and its files are the product. */

import { describe, it } from 'vitest';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { itemBBox } from '../src/board/diagrams/audit';
import { GLYPH_NAMES } from '../src/board/glyphs';
import { BASE_REGISTRY, REGISTRY } from '../src/board/glyphs/registry';
import { ROLES } from '../src/board/roles';
import type { DrawCommand } from '../src/types/lesson';
import { esc, toSvg } from './svgSerialize';

const OUT = resolve(process.cwd(), 'src/board/glyphs/motions/_work/catalog');

const ROLE_OF = new Map<string, string>();
for (const [role, c] of Object.entries(ROLES)) {
  ROLE_OF.set(c.stroke.toLowerCase(), role);
  ROLE_OF.set(c.fill.toLowerCase(), role);
}
const roleOf = (hex?: string) => (hex ? ROLE_OF.get(hex.toLowerCase()) ?? hex : undefined);
const r1 = (n: number) => Math.round(n * 10) / 10;

function describeItem(item: DrawCommand, i: number) {
  const b = itemBBox(item);
  const stroke = 'stroke' in item ? item.stroke : undefined;
  const fill = 'fill' in item ? item.fill : undefined;
  const out: Record<string, unknown> = {
    i,
    type: item.type,
    role: roleOf(stroke),
    filled: !!fill && fill !== 'none',
    bbox: b ? [r1(b.x0), r1(b.y0), r1(b.x1), r1(b.y1)] : null,
  };
  if (item.type === 'circle') Object.assign(out, { center: [item.cx, item.cy], r: item.r });
  if (item.type === 'line' || item.type === 'arrow') Object.assign(out, { from: [item.x1, item.y1], to: [item.x2, item.y2] });
  if (item.type === 'text') out.text = item.content;
  return out;
}

/** The glyph drawn large with each primitive's index printed at its centre. */
export function indexedPage(name: string, w: number, h: number, items: DrawCommand[]): string {
  const tags = items.map((item, i) => {
    const b = itemBBox(item);
    if (!b) return '';
    const x = (b.x0 + b.x1) / 2;
    const y = (b.y0 + b.y1) / 2;
    return `<text x="${r1(x)}" y="${r1(y + 3)}" text-anchor="middle" font-size="9" font-weight="700" `
      + `font-family="monospace" fill="#C4362E" stroke="#FFFDF9" stroke-width="2.5" paint-order="stroke">${i}</text>`;
  }).join('');
  const pad = 12;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${-pad} ${-pad} ${w + pad * 2} ${h + pad * 2}" width="${(w + pad * 2) * 2}">`
    + `<rect x="${-pad}" y="${-pad}" width="${w + pad * 2}" height="${h + pad * 2}" fill="#FBF8F1"/>`
    + items.map(toSvg).join('') + tags + '</svg>';
  return `<!doctype html><meta charset="utf-8"><title>${esc(name)}</title>`
    + '<style>html,body{margin:0;padding:0;background:#FBF8F1}svg{display:block}</style>' + svg;
}

describe('motion catalog', () => {
  it('describes every glyph for the motion author', () => {
    mkdirSync(OUT, { recursive: true });
    const index: { name: string; moving: boolean; hand: boolean }[] = [];
    for (const name of GLYPH_NAMES) {
      const base = BASE_REGISTRY[name];
      const items = base.build();
      writeFileSync(join(OUT, `${name}.json`), JSON.stringify({
        name, width: base.width, height: base.height, anchors: base.anchors,
        items: items.map(describeItem),
      }, null, 1), 'utf8');
      writeFileSync(join(OUT, `${name}.html`), indexedPage(name, base.width, base.height, items), 'utf8');
      // `hand`: a hand-written rig (the engine), never replaced by an overlay.
      index.push({ name, moving: !!REGISTRY[name].rig, hand: !!base.rig });
    }
    writeFileSync(join(OUT, '_index.json'), JSON.stringify(index, null, 1), 'utf8');
  });
});
