/* Standalone animated previews of rigs — no React, no dev server, no tokens.

   A preview is the glyph's own SVG with every moving primitive wrapped in a
   <g data-p="part">, plus the rig's poses sampled into frames and a tiny
   player that steps through them. Open the file, it moves. That is the whole
   point: the motion is computed once, here, and anyone can look at it as many
   times as they like without anything being regenerated.

   Also renders single POSED frames as static SVG, which is what the motion
   critic is shown (a strip of four phases side by side). */

import type { DrawCommand } from '../src/types/lesson';
import { poseTransform, stateAt } from '../src/board/rigs/motion';
import type { PartPose, Rig } from '../src/board/rigs/types';
import { esc, toSvg } from './svgSerialize';

export const FRAMES = 72;

const r2 = (n: number) => Math.round(n * 100) / 100;

/** A compact, JSON-friendly pose for one part in one frame. */
interface FramePose {
  t?: string;
  o?: number;
  d?: string;
  do?: number;
  f?: string;
  s?: string;
  x?: string;
}

function compact(p: PartPose): FramePose {
  const out: FramePose = {};
  const t = poseTransform(p);
  if (t) out.t = t;
  if (p.opacity !== undefined) out.o = r2(p.opacity);
  if (p.dash !== undefined) { out.d = p.dash; out.do = r2(p.dashOffset ?? 0); }
  if (p.fill !== undefined) out.f = p.fill;
  if (p.stroke !== undefined) out.s = p.stroke;
  if (p.text !== undefined) out.x = p.text;
  return out;
}

/** The glyph's primitives as SVG, moving ones wrapped for the player. */
export function rigBody(items: DrawCommand[]): string {
  return items.map((item) => {
    const svg = toSvg(item);
    return item.anim && !item.anim.follow ? `<g data-p="${esc(item.anim.part)}">${svg}</g>` : svg;
  }).join('');
}

/** Sampled poses, one entry per frame: { part: FramePose }. */
export function rigFrames(rig: Rig, frames = FRAMES): { poses: Record<string, FramePose>[]; states: (string | null)[] } {
  const poses: Record<string, FramePose>[] = [];
  const states: (string | null)[] = [];
  for (let i = 0; i < frames; i++) {
    const phase = i / frames;
    const pose = rig.pose(phase);
    poses.push(Object.fromEntries(Object.entries(pose).map(([k, v]) => [k, compact(v)])));
    states.push(stateAt(rig, phase));
  }
  return { poses, states };
}

/** The same glyph frozen at one phase — static SVG markup, no script. */
export function posedSvg(items: DrawCommand[], rig: Rig | undefined, phase: number): string {
  const pose = rig?.pose(phase) ?? {};
  return items.map((item) => {
    const svg = toSvg(item);
    const p = item.anim && !item.anim.follow ? pose[item.anim.part] : undefined;
    if (!p) return svg;
    const attrs: string[] = [];
    const t = poseTransform(p);
    if (t) attrs.push(`transform="${t}"`);
    if (p.opacity !== undefined) attrs.push(`opacity="${r2(p.opacity)}"`);
    let body = svg;
    if (p.fill !== undefined) body = body.replace(/fill="(?!none)[^"]*"/g, `fill="${p.fill}"`);
    if (p.stroke !== undefined) body = body.replace(/stroke="[^"]*"/g, `stroke="${p.stroke}"`);
    if (p.dash !== undefined) {
      // First shape only, like the board: a dashed arrowhead stops reading as one.
      body = body.replace(/\/>/, ` stroke-dasharray="${p.dash}" stroke-dashoffset="${r2(p.dashOffset ?? 0)}"/>`);
    }
    if (p.text !== undefined) body = body.replace(/>[^<]*<\/text>/, `>${esc(p.text)}</text>`);
    if (p.line) {
      const [x1, y1, x2, y2] = p.line;
      body = body.replace(/\b(x1|y1|x2|y2)="[^"]*"/g, (_m, k: string) => `${k}="${{ x1, y1, x2, y2 }[k as 'x1']}"`);
    }
    return `<g ${attrs.join(' ')}>${body}</g>`;
  }).join('');
}

/** The player: steps every [data-rig] svg on the page through its frames. */
export const PLAYER = `
<script>
(() => {
  const rigs = [...document.querySelectorAll('svg[data-rig]')].map((svg) => {
    const data = JSON.parse(document.getElementById(svg.dataset.rig).textContent);
    const parts = {};
    svg.querySelectorAll('g[data-p]').forEach((g) => (parts[g.dataset.p] ??= []).push(g));
    const label = document.querySelector('[data-state="' + svg.dataset.rig + '"]');
    return { svg, data, parts, label, phase: 0 };
  });
  const apply = (r, i) => {
    const frame = r.data.poses[i];
    for (const [part, gs] of Object.entries(r.parts)) {
      const p = frame[part];
      if (!p) continue;
      for (const g of gs) {
        if (p.t) g.setAttribute('transform', p.t); else g.removeAttribute('transform');
        g.style.opacity = p.o === undefined ? '' : p.o;
        const shapes = g.querySelectorAll('path,line,circle,rect,ellipse,text');
        shapes.forEach((el, k) => {
          if (p.f) el.style.fill = p.f;
          if (p.s && el.tagName !== 'text') el.style.stroke = p.s;
          if (p.d && k === 0) { el.style.strokeDasharray = p.d; el.style.strokeDashoffset = p.do; }
          if (p.x !== undefined && el.tagName === 'text') el.textContent = p.x;
        });
      }
    }
    if (r.label) r.label.textContent = r.data.states[i] ? '● ' + r.data.states[i].replace(/_/g, ' ') : '';
  };
  let last = performance.now();
  const tick = (now) => {
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    for (const r of rigs) {
      if (r.svg.closest('.paused')) continue;
      r.phase = (r.phase + dt / r.data.period) % 1;
      apply(r, Math.floor(r.phase * r.data.poses.length));
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  document.addEventListener('click', (e) => {
    const card = e.target.closest('figure');
    if (card) card.classList.toggle('paused');
  });
})();
</script>`;

/** One preview card: the SVG, its frame data, and a state readout. */
export function rigCard(name: string, glyph: { width: number; height: number; build: () => DrawCommand[]; rig?: Rig }, note = ''): string {
  const items = glyph.build();
  const pad = 12;
  const svg = `<svg data-rig="rig-${esc(name)}" viewBox="${-pad} ${-pad} ${glyph.width + pad * 2} ${glyph.height + pad * 2}" xmlns="http://www.w3.org/2000/svg">${rigBody(items)}</svg>`;
  const data = glyph.rig
    ? { period: glyph.rig.period, ...rigFrames(glyph.rig) }
    : { period: 4, poses: [{}], states: [null] };
  const states = glyph.rig ? Object.keys(glyph.rig.states) : [];
  return `<figure>
  <h2>${esc(name)}${glyph.rig ? '' : ' <em>static</em>'}</h2>
  ${svg}
  <p class="state" data-state="rig-${esc(name)}"></p>
  <p class="meta">${states.length ? `stages: ${states.map(esc).join(' → ')}` : glyph.rig ? 'continuous loop' : 'no motion'}${note ? ` · ${esc(note)}` : ''}</p>
  <script type="application/json" id="rig-${esc(name)}">${JSON.stringify(data).replace(/</g, '\\u003c')}</script>
</figure>`;
}

export const PAGE_STYLE = `<style>
  body{margin:0;padding:24px;background:#F5F1E8;font:14px/1.5 system-ui,sans-serif;color:#2A2320}
  h1{font-size:20px;margin:0 0 4px}
  .note{color:#857A6B;margin:0 0 20px;max-width:80ch}
  .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px}
  figure{margin:0;padding:12px;background:#FFFDF9;border:1px solid #E1D9CC;border-radius:10px;cursor:pointer}
  figure.paused{border-color:#CC6A24;box-shadow:0 0 0 2px #FBEADC}
  h2{font-size:12px;margin:0 0 6px;text-transform:uppercase;letter-spacing:.06em;color:#857A6B}
  h2 em{color:#C4362E;font-style:normal}
  svg{display:block;width:100%;height:auto;background:#FBF8F1;border-radius:6px}
  .state{margin:6px 0 0;min-height:1.4em;color:#CC6A24;font-weight:600;font-size:13px}
  .meta{margin:0;color:#857A6B;font-size:12px}
</style>`;
