/* Check motion drafts with the board's own code, and render them.

   Run:  npm run glyphs:motion

   The motion pipeline (backend/glyph_animate.py) writes candidate overlays to
   src/board/glyphs/motions/_work/drafts/<name>.json. This compiles each one
   against the glyph's BASE art exactly as the registry would, and reports:
   - schema problems (validateMotion: the same sentences the board throws);
   - motion escapes (a part that swings or slides out of the box at any phase).

   For drafts that compile it also writes
     _work/drafts/<name>.strip.html    four phases side by side, for the critic
     _work/drafts/<name>.preview.html  the glyph actually moving, for a person
   and the verdicts to _work/drafts/_report.json. Asserts nothing. */

import { describe, it } from 'vitest';
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { BASE_REGISTRY } from '../src/board/glyphs/registry';
import { compileMotion, fitMotion, motionEscapes, repairMotion, type MotionSpec } from '../src/board/rigs/motionSpec';
import type { Rig } from '../src/board/rigs/types';
import type { DrawCommand } from '../src/types/lesson';
import { esc } from './svgSerialize';
import { PAGE_STYLE, PLAYER, posedSvg, rigCard } from './rigPreview';

const DRAFTS = resolve(process.cwd(), 'src/board/glyphs/motions/_work/drafts');
const PHASES = [0, 0.25, 0.5, 0.75];

/** Four phases of one rig side by side, as a page a rasteriser can shoot. */
export function stripPage(width: number, height: number, items: DrawCommand[], rig: Rig, phases: number[] = PHASES): string {
  const pad = 12;
  const vb = `${-pad} ${-pad} ${width + pad * 2} ${height + pad * 2}`;
  const frames = phases.map((ph) => {
    const state = Object.entries(rig.states).find(([, s]) => ph >= s.from && ph < s.to)?.[0];
    return `<figure><figcaption>phase ${Math.round(ph * 1000) / 1000}${state ? ` · ${esc(state)}` : ''}</figcaption>`
      + `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${vb}" width="${Math.round((width + pad * 2) * 1.4)}">`
      + `<rect x="${-pad}" y="${-pad}" width="${width + pad * 2}" height="${height + pad * 2}" fill="#FBF8F1"/>`
      + posedSvg(items, rig, ph) + '</svg></figure>';
  }).join('');
  return '<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#fff;font:600 15px system-ui}'
    + 'body{display:flex;flex-wrap:wrap;gap:8px;padding:8px;width:max-content;max-width:2400px}'
    + 'figure{margin:0}figcaption{padding:2px 4px;color:#C4362E}svg{display:block}</style>' + frames;
}

describe('motion drafts', () => {
  it('compiles, checks and renders every draft', () => {
    if (!existsSync(DRAFTS)) mkdirSync(DRAFTS, { recursive: true });
    const reports: { name: string; ok: boolean; problems: string[]; motions: number; repairs?: string[] }[] = [];

    for (const file of readdirSync(DRAFTS).filter((f) => f.endsWith('.json') && !f.startsWith('_'))) {
      const name = file.replace(/\.json$/, '');
      const base = BASE_REGISTRY[name];
      if (!base) { reports.push({ name, ok: false, problems: [`no glyph named ${name}`], motions: 0 }); continue; }
      let spec: MotionSpec;
      try {
        spec = JSON.parse(readFileSync(join(DRAFTS, file), 'utf8')) as MotionSpec;
      } catch (err) {
        reports.push({ name, ok: false, problems: [`unparseable JSON: ${String(err)}`], motions: 0 });
        continue;
      }
      // Mechanical slips are fixed here rather than costing a model call, and
      // the repaired spec is written back: it is what gets published.
      const art = base.build();
      const repaired = repairMotion(spec, art);
      const fitted = fitMotion(name, art, repaired.spec, base);
      spec = fitted.spec;
      const repairs = [...repaired.notes, ...fitted.notes];
      writeFileSync(join(DRAFTS, file), JSON.stringify(spec, null, 2), 'utf8');
      if (!spec.motions.length) {
        reports.push({ name, ok: false, problems: ['no usable motion survived repair: every motion named a missing part or left the box'], motions: 0, repairs });
        continue;
      }
      try {
        const { items, rig } = compileMotion(name, art, spec, base);
        const glyph = { ...base, rig, build: () => items.slice() };
        const problems = motionEscapes(glyph);
        writeFileSync(join(DRAFTS, `${name}.strip.html`), stripPage(base.width, base.height, items, rig), 'utf8');
        writeFileSync(join(DRAFTS, `${name}.preview.html`),
          `<!doctype html><meta charset="utf-8"><title>${esc(name)}: motion draft</title>${PAGE_STYLE}`
          + `<div class="grid">${rigCard(name, glyph)}</div>${PLAYER}`, 'utf8');
        reports.push({ name, ok: problems.length === 0, problems, motions: spec.motions.length, repairs });
      } catch (err) {
        reports.push({ name, ok: false, problems: [String((err as Error).message ?? err)], motions: 0, repairs });
      }
    }
    writeFileSync(join(DRAFTS, '_report.json'), JSON.stringify(reports, null, 2), 'utf8');
  });
});
