/* Compile, audit and render every draft glyph spec.

   Run:  npm run glyphs:draft

   This is the bridge the synthesis pipeline calls. It exists so a synthesised
   spec is judged by exactly the SAME auditor the board runs, rather than a
   reimplementation of it in Python that could drift and bless a broken glyph.

   Reads   src/board/glyphs/drafts/*.json
   Writes  drafts/<name>.svg     — for eyeballing
           drafts/<name>.html    — the same drawing in a page, for rasterizing
           drafts/_report.json   — machine-readable verdict per draft

   It asserts nothing. Drafts are expected to be broken on the way in; the
   report is the product, and the pipeline decides what to do about it. */

import { describe, it } from 'vitest';
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { auditDiagram } from '../src/board/diagrams/audit';
import { specToGlyph, validateSpec, type GlyphSpec } from '../src/board/glyphs/spec';
import { fitMotion, motionEscapes, partsFromShapes, repairMotion } from '../src/board/rigs/motionSpec';
import { esc, toSvg } from './svgSerialize';
import { indexedPage } from './motionCatalog.test';
import { stripPage } from './motionCheck.test';

const DRAFTS = resolve(process.cwd(), 'src/board/glyphs/drafts');

interface Report {
  name: string;
  ok: boolean;
  problems: string[];
  violations: string[];
  itemCount: number;
  svg?: string;
}

/** Standalone SVG on the board's own cream ground, so a rasterized draft looks
    the way the lesson will rather than sitting on transparent black. */
function page(spec: GlyphSpec, items: string): string {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-12 -12 ${spec.width + 24} ${spec.height + 24}" width="${(spec.width + 24) * 2}">`
    + `<rect x="-12" y="-12" width="${spec.width + 24}" height="${spec.height + 24}" fill="#FBF8F1"/>`
    + items
    + '</svg>';
}

describe('draft glyphs', () => {
  it('compiles, audits and renders every draft', () => {
    if (!existsSync(DRAFTS)) mkdirSync(DRAFTS, { recursive: true });
    const files = readdirSync(DRAFTS).filter((f) => f.endsWith('.json') && !f.startsWith('_'));
    const reports: Report[] = [];

    for (const file of files) {
      const name = file.replace(/\.json$/, '');
      let spec: GlyphSpec;
      try {
        spec = JSON.parse(readFileSync(join(DRAFTS, file), 'utf8')) as GlyphSpec;
      } catch (err) {
        reports.push({ name, ok: false, problems: [`unparseable JSON: ${String(err)}`], violations: [], itemCount: 0 });
        continue;
      }

      const problems = validateSpec(spec);
      if (problems.length) {
        reports.push({ name, ok: false, problems, violations: [], itemCount: 0 });
        continue;
      }

      // Inline motion gets the same mechanical repair and fit as an overlay,
      // written back so the published spec is the repaired one.
      if (spec.motion) {
        try {
          const art = specToGlyph({ ...spec, motion: undefined }).build();
          const repaired = repairMotion(spec.motion, art, partsFromShapes(spec.shapes));
          const fitted = fitMotion(spec.name, art, repaired.spec, spec);
          const shapes: GlyphSpec['shapes'] = spec.shapes.map((sh) => ({ ...sh, part: undefined as string | undefined }));
          for (const [part, idx] of Object.entries(fitted.spec.parts ?? {})) for (const i of idx) shapes[i].part = part;
          const { parts: _parts, ...motion } = fitted.spec;
          void _parts;
          spec = { ...spec, shapes, motion: motion.motions.length ? motion : undefined };
          writeFileSync(join(DRAFTS, file), JSON.stringify(spec, null, 2), 'utf8');
        } catch {
          /* the art itself is broken; specToGlyph below reports it */
        }
      }

      try {
        const glyph = specToGlyph(spec);
        const items = glyph.build();
        // Audited PRE-repair, like the hand-authored glyphs: repair DROPS what
        // escapes the box, so a draft that leans on it would render with parts
        // missing and still look clean afterwards.
        const violations = auditDiagram({
          width: glyph.width, height: glyph.height, items, rightEligible: false,
        }).map((v) => `${v.code}: ${v.detail}`);
        // Motion is audited at every phase: the static audit only sees rest.
        violations.push(...motionEscapes(glyph).map((m) => `motion: ${m}`));
        // The motion author names shapes by index, so it is shown them numbered.
        writeFileSync(join(DRAFTS, `${name}.indexed.html`), indexedPage(name, glyph.width, glyph.height, items), 'utf8');
        if (glyph.rig) {
          writeFileSync(join(DRAFTS, `${name}.strip.html`), stripPage(glyph.width, glyph.height, items, glyph.rig), 'utf8');
        }

        const svg = page(spec, items.map(toSvg).join(''));
        writeFileSync(join(DRAFTS, `${name}.svg`), svg, 'utf8');
        // Also an HTML wrapper: a bare .svg loaded as the document root has no
        // layout box, and screenshotting one hangs the rasteriser until it
        // times out. Inside a <body> it is an ordinary element.
        writeFileSync(
          join(DRAFTS, `${name}.html`),
          `<!doctype html><meta charset="utf-8"><title>${esc(name)}</title>`
          + '<style>html,body{margin:0;padding:0;background:#FBF8F1}svg{display:block}</style>'
          + svg,
          'utf8',
        );
        reports.push({ name, ok: violations.length === 0, problems: [], violations, itemCount: items.length, svg: `${name}.svg` });
      } catch (err) {
        reports.push({ name, ok: false, problems: [String(err)], violations: [], itemCount: 0 });
      }
    }

    writeFileSync(join(DRAFTS, '_report.json'), JSON.stringify(reports, null, 2), 'utf8');
  });
});
