/* Closed-form kit vs. a real 3D pipeline, on identical geometry.

   Run:  npm run kit3:compare      (writes frontend/kit3-compare.html)

   three-svg-renderer is the library whose ALGORITHM is right for this job: it
   builds a viewmap of a mesh's edges and computes which contours are visible
   and which are hidden — proper occlusion, not painter ordering. This harness
   puts it side by side with kit3 on the same subject and the same camera, so
   the trade is visible rather than argued.

   AS OF THIS RUN THE MESH SIDE DOES NOT RENDER, and that is itself the result.
   three@0.185 and the library's three-mesh-bvh / three-mesh-halfedge / svg.js
   dependencies all load fine once inlined (see vitest.config.ts). What does not
   is the rest of its chain: it pulls in `opencv-ts` and a GitHub-sourced
   `arrangement-2d-js`, both WASM, and neither initialises headless — the
   opencv-ts import simply never resolves. So the cost of that algorithm is not
   only the GPL: it is OpenCV.js and a bespoke WASM arrangement library behind a
   line renderer, on a package last published for three@0.14x. The page below
   reports the failure next to the kit's output rather than hiding it.

   ── Two things to keep in mind ────────────────────────────────────────────

   LICENCE. three-svg-renderer is GPL-3.0. It is a devDependency and it is
   imported ONLY from scripts/, never from src/, so it is a build-time
   authoring tool and nothing in the shipped bundle derives from it. That is
   also what keeps "sort the licence out later" an actual option: the moment
   anything under src/ imports it, the product is a derivative work and the
   decision has already been made for us.

   BUNDLE. three itself is a devDependency for the same reason. A minimal
   WebGL build is ~121 KB gzipped against a 1.2 MB main chunk, and importing
   WebGLRenderer defeats tree-shaking, so this must not drift into src/. The
   check at the bottom of this file fails the run if it ever does. */

import { describe, expect, it } from 'vitest';
import { readFileSync, writeFileSync } from 'node:fs';
import { readdirSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { ROLES } from '../src/board/roles';
import { camera, lathe3, sweep3, spline3, taper, type Pt3 } from '../src/board/glyphs/kit3';
import { paint3 } from '../src/board/glyphs/paint';
import { toSvg } from './svgSerialize';

const OUT = resolve(process.cwd(), 'kit3-compare.html');
const SRC = resolve(process.cwd(), 'src');
const W = 300;
const H = 300;

/* ── The kit's answer ─────────────────────────────────────────────────────*/

const VESSEL: Pt3[] = spline3([[-95, 55, -30], [-20, -60, 45], [55, -25, -10], [95, 55, 30]], 26);

function kitVessel(yaw: number, pitch: number): { svg: string; paths: number } {
  const cam = camera(yaw, pitch, 1, [W / 2, H / 2]);
  const items = paint3(sweep3(cam, VESSEL, taper(VESSEL.length, 26, 11), { contours: 6 }),
    ROLES.heat, { lineWidth: 0.9 });
  return { svg: items.map(toSvg).join(''), paths: items.length };
}

function kitFlask(yaw: number, pitch: number): { svg: string; paths: number } {
  const cam = camera(yaw, pitch, 1, [W / 2, H / 2]);
  const items = paint3(
    lathe3(cam, [0, 85, 0], [0, -85, 0],
      [[0, 20], [0.12, 52], [0.34, 60], [0.58, 40], [0.72, 17], [0.88, 15], [1, 21]],
      { contours: 3 }),
    ROLES.plant, { lineWidth: 0.9 },
  );
  return { svg: items.map(toSvg).join(''), paths: items.length };
}

/* ── The mesh pipeline's answer ───────────────────────────────────────────*/

/** Build the same two subjects as three.js meshes and render them through the
    viewmap renderer. Returns null with a reason if the pipeline cannot run
    headless — that is a result too, not a failure to hide. */
async function meshRender(
  subject: 'vessel' | 'flask', yaw: number, pitch: number,
): Promise<{ svg: string; note: string } | { error: string }> {
  try {
    // vitest may resolve three to its CJS build, where the whole namespace sits
    // on `default` instead of being the module record itself.
    const threeMod = await import('three') as Record<string, unknown>;
    const THREE = (threeMod.default ?? threeMod) as typeof import('three');
    const { SVGRenderer, SVGMesh, DrawPass } = await import('three-svg-renderer') as never as {
      SVGRenderer: new () => { generateSVG: (m: unknown[], c: unknown, s: unknown, o?: unknown) => Promise<{ svg: unknown }> };
      SVGMesh: new (m: unknown) => unknown;
      DrawPass: unknown;
    };
    void DrawPass;

    const geometry = subject === 'vessel'
      ? new THREE.TubeGeometry(
        new THREE.CatmullRomCurve3(VESSEL.map(([x, y, z]) => new THREE.Vector3(x, -y, z))),
        64, 18, 16, false,
      )
      : new THREE.LatheGeometry(
        [[0, 20], [0.12, 52], [0.34, 60], [0.58, 40], [0.72, 17], [0.88, 15], [1, 21]]
          .map(([t, r]) => new THREE.Vector2(r, 85 - t * 170)),
        48,
      );

    const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial());
    const svgMesh = new SVGMesh(mesh);

    const cam = new THREE.OrthographicCamera(-160, 160, 160, -160, 0.1, 2000);
    const yr = (yaw * Math.PI) / 180;
    const pr = (pitch * Math.PI) / 180;
    cam.position.set(
      500 * Math.sin(yr) * Math.cos(pr), 500 * Math.sin(pr), 500 * Math.cos(yr) * Math.cos(pr),
    );
    cam.lookAt(0, 0, 0);
    cam.updateMatrixWorld();

    const renderer = new SVGRenderer();
    const out = await renderer.generateSVG([svgMesh], cam, { w: W, h: H });
    const text = String((out as { svg?: { toString?: () => string } }).svg ?? out);
    return { svg: text, note: `${geometry.attributes.position.count} vertices` };
  } catch (err) {
    return { error: String(err instanceof Error ? err.message : err).slice(0, 400) };
  }
}

/* ── The sheet ────────────────────────────────────────────────────────────*/

const VIEWS: Array<[string, number, number]> = [
  ['front', 0, 0],
  ['three-quarter', 35, 20],
];

describe('kit3 vs a mesh pipeline', () => {
  it('renders both on the same geometry and reports what each costs', async () => {
    const rows: string[] = [];
    const notes: string[] = [];

    for (const [subject, kit] of [
      ['vessel', kitVessel], ['flask', kitFlask],
    ] as Array<['vessel' | 'flask', (y: number, p: number) => { svg: string; paths: number }]>) {
      for (const [label, yaw, pitch] of VIEWS) {
        const own = kit(yaw, pitch);
        const mesh = await meshRender(subject, yaw, pitch);
        const meshCell = 'error' in mesh
          ? `<div class="fail"><b>three-svg-renderer did not run headless</b><br>its opencv-ts / arrangement-2d-js WASM deps do not initialise in Node<pre>${escapeHtml(mesh.error)}</pre></div>`
          : `<div class="mesh">${mesh.svg}</div><figcaption>${escapeHtml(mesh.note)}</figcaption>`;
        if ('error' in mesh) notes.push(`${subject}/${label}: ${mesh.error.split('\n')[0]}`);

        rows.push(`<section>
  <h2>${subject} &middot; ${label}</h2>
  <div class="pair">
    <figure>
      <svg viewBox="0 0 ${W} ${H}" width="${W}" xmlns="http://www.w3.org/2000/svg">
        <rect width="${W}" height="${H}" fill="#FFFDF9"/>${own.svg}</svg>
      <figcaption>kit3 &mdash; <b>${own.paths} paths</b>, closed form, no dependency</figcaption>
    </figure>
    <figure>${meshCell}</figure>
  </div>
</section>`);
      }
    }

    writeFileSync(OUT, `<!doctype html><meta charset="utf-8"><title>Sir Jee — kit3 vs mesh</title>
<style>
  body{margin:0;padding:26px;background:#F5F1E8;font:14px/1.55 system-ui,sans-serif;color:#2A2320}
  h1{font-size:21px;margin:0 0 4px}
  .lede{color:#857A6B;margin:0 0 24px;max-width:80ch}
  section{margin:0 0 26px;padding:0 0 20px;border-bottom:1px solid #E1D9CC}
  h2{font-size:12px;margin:0 0 10px;text-transform:uppercase;letter-spacing:.08em;color:#857A6B;
     font-family:ui-monospace,Menlo,monospace}
  .pair{display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start}
  figure{margin:0;padding:10px;background:#FFFDF9;border:1px solid #E1D9CC;border-radius:9px;
         min-width:${W + 20}px}
  figcaption{font-size:11px;color:#A99C88;margin-top:6px;text-align:center}
  figcaption b{color:#857A6B}
  .fail{color:#C4362E;font-size:12px;width:${W}px;min-height:${H}px}
  .fail pre{white-space:pre-wrap;font-size:10px;color:#8F241E;background:#F9E3E0;padding:8px;
            border-radius:5px;overflow:auto;max-height:${H - 60}px}
  .mesh svg,.mesh{width:${W}px;height:${H}px;background:#FFFDF9;overflow:hidden}
  svg{display:block}
</style>
<h1>kit3 vs a mesh pipeline</h1>
<p class="lede">Same subject, same camera, two routes. <b>Left</b>: the closed-form kit &mdash;
ordinary <code>DrawCommand</code> paths, no runtime dependency, animatable stroke by stroke.
<b>Right</b>: three.js geometry through three-svg-renderer's viewmap, which computes true visible
and hidden contours. Both are devDependencies used only from <code>scripts/</code>: nothing in
<code>src/</code> imports either, so neither reaches the shipped bundle and neither makes the
product a derivative work.</p>
${rows.join('\n')}`, 'utf8');

    // The comparison is the product; a headless failure is reported in the page
    // rather than failing the run, because "it cannot run in Node" is itself a
    // finding worth seeing next to the pictures.
    if (notes.length) console.warn('[kit3:compare] mesh pipeline notes:\n' + notes.join('\n'));
    expect(rows.length).toBe(VIEWS.length * 2);
  }, 120_000);

  it('keeps three.js and three-svg-renderer out of the shipped bundle', () => {
    // A devDependency only stays out of the bundle while nothing under src/
    // imports it. This is the check that makes that a rule rather than a hope —
    // and for the GPL dependency it is the difference between a build tool and
    // a licence obligation on the whole product.
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const entry of readdirSync(dir)) {
        const full = join(dir, entry);
        if (statSync(full).isDirectory()) {
          walk(full);
        } else if (/\.(ts|tsx)$/.test(entry)) {
          const text = readFileSync(full, 'utf8');
          if (/from\s+['"](three|three-svg-renderer)(\/|['"])/.test(text)) {
            offenders.push(full.slice(SRC.length + 1));
          }
        }
      }
    };
    walk(SRC);
    expect(offenders, 'src/ must never import three or three-svg-renderer').toEqual([]);
  });
});

const escapeHtml = (s: string): string =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
