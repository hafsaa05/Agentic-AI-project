/* The stored motion gallery: every glyph, animated, in one standalone page.

   Run:  npm run glyphs:gallery     (writes frontend/rig-previews/index.html)

   Motion is computed here once and baked into the page as frames, so viewing
   it costs nothing: no dev server, no model, no regeneration. Open the file
   in a browser and click a card to pause it. Glyphs synthesised at runtime
   and still in drafts/ get their own section, so new art is reviewed the same
   way. */

import { describe, it } from 'vitest';
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { GLYPH_NAMES } from '../src/board/glyphs';
import { REGISTRY } from '../src/board/glyphs/registry';
import { specToGlyph, type GlyphSpec } from '../src/board/glyphs/spec';
import { PAGE_STYLE, PLAYER, rigCard } from './rigPreview';

const OUT = resolve(process.cwd(), 'rig-previews');
const DRAFTS = resolve(process.cwd(), 'src/board/glyphs/drafts');

describe('rig gallery', () => {
  it('bakes every glyph into a standalone animated page', () => {
    mkdirSync(OUT, { recursive: true });
    const moving = GLYPH_NAMES.filter((n) => REGISTRY[n].rig);
    const cards = GLYPH_NAMES.map((n) => rigCard(n, REGISTRY[n]));

    const drafts: string[] = [];
    if (existsSync(DRAFTS)) {
      for (const f of readdirSync(DRAFTS).filter((x) => x.endsWith('.json') && !x.startsWith('_'))) {
        try {
          const spec = JSON.parse(readFileSync(join(DRAFTS, f), 'utf8')) as GlyphSpec;
          drafts.push(rigCard(spec.name, specToGlyph(spec), 'synthesised draft'));
        } catch {
          /* a broken draft is the synthesiser's report to show, not this page's */
        }
      }
    }

    writeFileSync(join(OUT, 'index.html'), `<!doctype html><meta charset="utf-8">
<title>Sir Jee: animated glyphs</title>${PAGE_STYLE}
<h1>Animated glyphs: ${moving.length} of ${GLYPH_NAMES.length} move</h1>
<p class="note">Every stock glyph as the board animates it, baked from the rigs at build time.
Click a card to pause it. Stage names appear in orange while a staged rig is in that stage.
Regenerate with <code>npm run glyphs:gallery</code>.</p>
<div class="grid">${cards.join('\n')}</div>
${drafts.length ? `<h1 style="margin-top:32px">Synthesised drafts</h1><div class="grid">${drafts.join('\n')}</div>` : ''}
${PLAYER}`, 'utf8');
  });
});
