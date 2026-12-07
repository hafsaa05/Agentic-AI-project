/* 3D kit contact sheet — every primitive, from four camera angles.

   Run:  npm run kit3      (writes frontend/kit3-sheet.html)

   FOUR angles, not one, and that is the whole point of the harness. Depth is
   the one thing a single view cannot show: a shape that is subtly inside-out,
   a contour bulging away from the viewer, a part sorted to the wrong side — all
   of them look fine head-on and wrong the moment the camera moves. Reviewing 3D
   from one angle is how bad depth ships.

   Like the 2D glyph sheet, this fails the run on a board-contract violation
   found BEFORE the repair pass, because repair silently drops what escapes the
   box and a dropped part re-audits clean. */

import { describe, expect, it } from 'vitest';
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type { DrawCommand } from '../src/types/lesson';
import { auditDiagram } from '../src/board/diagrams/audit';
import { ROLES } from '../src/board/roles';
import {
  ball3, box3, camera, type Camera, lathe3, prism3, ring3, spline3, sweep3, taper,
} from '../src/board/glyphs/kit3';
import { paint3, scene3 } from '../src/board/glyphs/paint';
import { esc, toSvg } from './svgSerialize';

const OUT = resolve(process.cwd(), 'kit3-sheet.html');
const W = 260;
const H = 240;
const MID: [number, number] = [W / 2, H / 2];

/** The review rig: head-on, the working three-quarter, from above, from behind. */
const VIEWS: Array<[string, (s?: number) => Camera]> = [
  ['front', (s = 1) => camera(0, 0, s, MID)],
  ['three-quarter', (s = 1) => camera(35, 20, s, MID)],
  ['from above', (s = 1) => camera(20, 55, s, MID)],
  ['from behind', (s = 1) => camera(160, 15, s, MID)],
];

interface Subject {
  name: string;
  note: string;
  /** Camera scale. Authored per subject, never auto-fitted: auto-fitting would
      quietly rescale a shape that overflows its box instead of reporting it,
      and fitting the box is exactly what a glyph author has to get right. */
  scale?: number;
  build: (cam: Camera) => DrawCommand[];
}

const SUBJECTS: Subject[] = [
  {
    name: 'ball3 — sphere',
    note: 'Silhouette is an exact circle from every angle; the two form lines are great circles, so they turn as the camera does.',
    build: (cam) => paint3(ball3(cam, [0, 0, 0], 70, { contours: true }), ROLES.water,
      { lineRole: ROLES.muted }),
  },
  {
    name: 'ball3 — ellipsoid',
    note: 'Unequal radii. The outline is the eigen-decomposition of a 2x2, not a sampled hull — it stays exact when the camera tilts it.',
    build: (cam) => paint3(ball3(cam, [0, 0, 0], [80, 46, 58], { contours: true }), ROLES.biology,
      { lineRole: ROLES.muted }),
  },
  {
    name: 'sweep3 — tapered vessel',
    note: 'Identity 1: the silhouette is the 2D tube of the projected spine. Cross-contours are laid at equal arc length and dropped where they go edge-on.',
    build: (cam) => {
      const spine = spline3([[-95, 55, -30], [-20, -60, 45], [55, -25, -10], [95, 55, 30]], 26);
      return paint3(sweep3(cam, spine, taper(spine.length, 26, 11), { contours: 6 }),
        ROLES.heat, { lineWidth: 0.9 });
    },
  },
  {
    name: 'sweep3 — folding back',
    note: 'The spine dives away and returns, so it crosses itself on screen. Split at the turn, drawn back to front: the near half fills over the far one.',
    scale: 0.74,
    build: (cam) => {
      const spine = spline3([[-90, 30, 90], [-10, -60, -95], [80, 25, 85]], 30);
      return paint3(sweep3(cam, spine, 22, { contours: 4 }), ROLES.process, { lineWidth: 0.9 });
    },
  },
  {
    name: 'lathe3 — flask',
    note: 'A revolved profile. Same tube silhouette as a sweep, but the ends are the true elliptical openings — which vanish to a line exactly when seen edge-on.',
    build: (cam) => paint3(
      lathe3(cam, [0, 85, 0], [0, -85, 0],
        [[0, 20], [0.12, 52], [0.34, 60], [0.58, 40], [0.72, 17], [0.88, 15], [1, 21]],
        { contours: 3 }),
      ROLES.plant, { lineWidth: 0.9 },
    ),
  },
  {
    name: 'ring3 — torus',
    note: 'A closed sphere-sweep projects to an annulus. The hole is the inward offset, and it is dropped rather than drawn inside out once the ring goes edge-on.',
    build: (cam) => paint3(ring3(cam, [0, 0, 0], 68, 20, [0, 1, 0], { contours: 8 }),
      ROLES.structure, { lineWidth: 0.9 }),
  },
  {
    name: 'prism3 — box and wedge',
    note: 'Family P. Backface culling plus painter ordering on centroid depth: three of six faces for a box, and the set changes as the camera swings round.',
    build: (cam) => [
      ...paint3(box3(cam, [-85, -20, -40], [80, 80, 80]), ROLES.abstract),
      ...paint3(prism3(cam, [[0, 60], [55, 60], [55, -20]], [0, 0, 70], { at: [15, -20, -35] }),
        ROLES.energy),
    ],
  },
  {
    name: 'composite — vessel into chamber',
    note: 'The whole point: two solids, ordered against each other by camera depth, one drawing. This is the shape a real glyph takes.',
    build: (cam) => {
      const spine = spline3([[-95, -70, 20], [-30, -20, 60], [10, 35, 25]], 22);
      return scene3([
        { solid: ball3(cam, [30, 45, 0], [62, 50, 55], { contours: true }), role: ROLES.ink,
          lineRole: ROLES.muted },
        { solid: sweep3(cam, spine, taper(spine.length, 24, 15), { contours: 4 }),
          role: ROLES.heat, lineWidth: 0.9 },
      ]);
    },
  },
];

function card(subject: Subject): { html: string; bad: string[] } {
  const bad: string[] = [];
  const cells = VIEWS.map(([label, mk]) => {
    const items = subject.build(mk(subject.scale));
    // Pre-repair, exactly like the 2D glyph sheet.
    const violations = auditDiagram({ width: W, height: H, items, rightEligible: false });
    if (violations.length) {
      bad.push(`${subject.name} / ${label}: ${violations.map((v) => `${v.code} ${v.detail}`).join('; ')}`);
    }
    return `<figure${violations.length ? ' class="bad"' : ''}>
      <svg viewBox="0 0 ${W} ${H}" width="${W}" xmlns="http://www.w3.org/2000/svg">
        <rect width="${W}" height="${H}" fill="#FFFDF9"/>
        ${items.map(toSvg).join('')}
      </svg>
      <figcaption>${esc(label)} <b>${items.length}</b></figcaption>
      ${violations.length ? `<p class="v">${violations.map((v) => esc(`${v.code}: ${v.detail}`)).join('<br>')}</p>` : ''}
    </figure>`;
  }).join('');

  return {
    bad,
    html: `<section>
  <h2>${esc(subject.name)}</h2>
  <p class="note">${esc(subject.note)}</p>
  <div class="row">${cells}</div>
</section>`,
  };
}

describe('kit3 contact sheet', () => {
  it('renders every 3D primitive from four angles and holds the board contract', () => {
    const built = SUBJECTS.map(card);
    const broken = built.flatMap((b) => b.bad);

    writeFileSync(OUT, `<!doctype html><meta charset="utf-8"><title>Sir Jee — 3D kit sheet</title>
<style>
  body{margin:0;padding:26px;background:#F5F1E8;font:14px/1.55 system-ui,sans-serif;color:#2A2320}
  h1{font-size:21px;margin:0 0 4px}
  .lede{color:#857A6B;margin:0 0 26px;max-width:78ch}
  section{margin:0 0 30px;padding:0 0 22px;border-bottom:1px solid #E1D9CC}
  section:last-of-type{border-bottom:0}
  h2{font-size:13px;margin:0 0 3px;text-transform:uppercase;letter-spacing:.07em;color:#2A2320;
     font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
  .note{color:#857A6B;margin:0 0 12px;max-width:86ch;font-size:13px}
  .row{display:flex;flex-wrap:wrap;gap:14px;align-items:flex-start}
  figure{margin:0;padding:10px;background:#FFFDF9;border:1px solid #E1D9CC;border-radius:9px}
  figure.bad{border-color:#C4362E;box-shadow:0 0 0 2px #F9E3E0}
  figcaption{font-size:11px;color:#A99C88;margin-top:6px;text-align:center;
             text-transform:uppercase;letter-spacing:.06em}
  figcaption b{color:#857A6B;font-weight:600}
  .v{color:#C4362E;font-size:11px;margin:6px 0 0;max-width:${W}px}
  svg{display:block;max-width:100%;height:auto}
</style>
<h1>3D kit &mdash; ${SUBJECTS.length} subjects &times; ${VIEWS.length} angles</h1>
<p class="lede">Closed-form silhouettes: no mesh, no z-buffer, no hidden-line pass, no dependency.
Every shape here is ordinary <code>DrawCommand</code> paths on the board's own cream, audited before
repair. The number under each frame is its path count &mdash; compare with a mesh, which would be
several hundred triangles for the same vessel. Read across a row, not down: depth only shows up
when the camera moves.</p>
${built.map((b) => b.html).join('\n')}`, 'utf8');

    expect(broken).toEqual([]);
  });
});
