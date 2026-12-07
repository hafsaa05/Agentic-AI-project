/* See the figures of a real lesson move, without running the app.

   Run:  LIVE_LESSON=path/to/lesson.json npm run glyphs:live
         (several lessons: separate the paths with ';')

   Takes lesson JSON exactly as the backend returns it, compiles every figure
   block with the board's own compiler (so a live glyph spec, a model-drawn
   figure with motion and a stock glyph all take their real paths), and writes

     rig-previews/live/index.html   every figure, animated, click to pause
     rig-previews/live/strip.html   four phases of each, side by side

   It is how the live-figure path (backend/live_glyph.py, rigs/liveMotion.ts)
   gets looked at: paste a lesson in, open the page. Does nothing when
   LIVE_LESSON is unset, so it is inert in the normal test run. */

import { describe, it } from 'vitest';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, join, resolve } from 'node:path';
import { compileDiagram } from '../src/board/diagrams';
import { resolveFill, resolveStroke, resolveText } from '../src/board/roles';
import { lookupRig } from '../src/board/rigs/rigIndex';
import type { Rig } from '../src/board/rigs/types';
import type { DiagramBlock, DrawCommand } from '../src/types/lesson';
import { stripPage } from './motionCheck.test';
import { PAGE_STYLE, PLAYER, rigCard } from './rigPreview';

const OUT = resolve(process.cwd(), 'rig-previews/live');

/** Role names to real colours, as the board's renderer does at draw time. */
function paint(item: DrawCommand): DrawCommand {
  const out = { ...item } as DrawCommand & { stroke?: string; fill?: string; color?: string };
  if (typeof out.stroke === 'string') out.stroke = resolveStroke(out.stroke);
  if (typeof out.fill === 'string' && out.fill !== 'none') out.fill = resolveFill(out.fill);
  if (typeof out.color === 'string') out.color = resolveText(out.color);
  return out;
}

describe('live lesson figures', () => {
  it('renders the figures of the lessons named in LIVE_LESSON', () => {
    const paths = (process.env.LIVE_LESSON ?? '').split(';').map((p) => p.trim()).filter(Boolean);
    if (!paths.length) return;
    mkdirSync(OUT, { recursive: true });

    const cards: string[] = [];
    const strips: string[] = [];
    for (const path of paths) {
      const lesson = JSON.parse(readFileSync(path, 'utf8')) as { title?: string; steps: { blocks: DiagramBlock[] }[] };
      let n = 0;
      for (const step of lesson.steps) {
        for (const block of step.blocks) {
          if (block.block !== 'diagram' || block.kind !== 'figure') continue;
          const compiled = compileDiagram(block);
          if (!compiled) continue;
          n += 1;
          const items = compiled.items.map(paint);
          const rigName = items.find((it) => it.anim)?.anim?.rig;
          const rig: Rig | undefined = rigName ? lookupRig(rigName) : undefined;
          const source = rigName?.startsWith('trace_') ? 'dry run' : block.glyph ? `stock glyph ${block.glyph}`
            : rigName?.startsWith('live_') && block.glyph_spec ? 'live glyph spec'
              : rig ? 'model-drawn figure with motion' : 'model-drawn figure, still';
          const name = `${basename(path).replace(/\.json$/, '')}-${n}`;
          // Left-gutter labels sit at negative x, so the preview's viewBox has
          // to start there. Shifting the items instead would move them out
          // from under their own pivots.
          const dx = compiled.originX ?? 0;
          const reframe = (html: string) => html.replace(/viewBox="-12 /g, `viewBox="${-12 - dx} `)
            .replace(/<rect x="-12" /g, `<rect x="${-12 - dx}" `);
          const glyph = { width: compiled.width, height: compiled.height, build: () => items, rig };
          cards.push(reframe(rigCard(name, glyph, `${source} · ${block.caption ?? lesson.title ?? ''}`)));
          if (rig) {
            // A dry run is shot once per step, at the frame where the step has settled.
            const phases = rig.name.startsWith('trace_') ? Object.values(rig.states).map((s) => s.key) : undefined;
            strips.push(`<h3>${name} · ${source}</h3>`
              + reframe(stripPage(compiled.width, compiled.height, items, rig, phases)).replace(/^<!doctype html>.*?<\/style>/s, ''));
          }
        }
      }
    }

    writeFileSync(join(OUT, 'index.html'), `<!doctype html><meta charset="utf-8">
<title>Live lesson figures</title>${PAGE_STYLE}
<h1>Live lesson figures</h1>
<p class="note">Figures compiled from real lesson JSON by the board's own code. Click a card to pause it.</p>
<div class="grid">${cards.join('\n')}</div>${PLAYER}`, 'utf8');
    writeFileSync(join(OUT, 'strip.html'), '<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#fff;font:600 15px system-ui}'
      + 'body{padding:8px}h3{margin:14px 4px 4px}figure{margin:0 8px 0 0;display:inline-block}figcaption{padding:2px 4px;color:#C4362E}svg{display:block}</style>'
      + strips.join('\n'), 'utf8');
    console.log(`[live] ${cards.length} figures -> ${join(OUT, 'index.html')}`);
  });
});
