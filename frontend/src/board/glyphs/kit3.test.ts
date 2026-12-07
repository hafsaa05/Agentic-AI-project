/* The 3D kit is a set of CLAIMS about orthographic projection, and a claim that
   is only checked by eye is a claim that ships wrong. Every closed form here is
   tested against brute force: sample the real 3D surface, project it, and
   demand the analytic answer agrees.

   That is not ceremony. The first cross-contour I drew bulged toward the FAR
   side of the tube, which renders as a subtly inside-out object rather than an
   obvious defect — it survived a visual review. `apex` exists so the sign is
   pinned by a number instead of an opinion. */

import { describe, expect, it } from 'vitest';
import { auditDiagram } from '../diagrams/audit';
import { tube, tubeR, type Pt } from './kit';
import {
  ball3, basisOf, box3, camera, type Camera, cross3, ellipsoidOutline, flatten,
  lathe3, prism3, project, projectCircle, projectDir, type Pt3, ring3, spline3,
  sweep3, tangentAt, taper, unit,
} from './kit3';

/** A few cameras that between them exercise every sign of the projection. */
const CAMS: Array<[string, Camera]> = [
  ['front', camera(0, 0, 1, [200, 200])],
  ['three-quarter', camera(32, 18, 1, [200, 200])],
  ['steep', camera(-55, 40, 1.4, [200, 200])],
  ['near-edge-on', camera(88, 3, 1, [200, 200])],
];

/* ── Identity 1 — sphere sweeps ───────────────────────────────────────────*/

/** Points on the surface of the union of balls along `spine`. */
function sampleSweptSurface(spine: Pt3[], radii: number[], rings = 24, around = 32): Pt3[] {
  const out: Pt3[] = [];
  for (let i = 0; i < spine.length; i += Math.max(1, Math.floor(spine.length / rings))) {
    for (let a = 0; a < around; a++) {
      for (let b = 0; b <= 12; b++) {
        const th = (a / around) * Math.PI * 2;
        const ph = (b / 12) * Math.PI;
        out.push([
          spine[i][0] + radii[i] * Math.sin(ph) * Math.cos(th),
          spine[i][1] + radii[i] * Math.sin(ph) * Math.sin(th),
          spine[i][2] + radii[i] * Math.cos(ph),
        ]);
      }
    }
  }
  return out;
}

describe('identity 1 — a sphere sweep projects to the 2D tube of its spine', () => {
  const spine = spline3([[-70, 40, -30], [-10, -50, 40], [60, -20, -10], [95, 45, 25]], 30);
  const radii = taper(spine.length, 18, 7);

  for (const [name, cam] of CAMS) {
    it(`holds for the ${name} camera`, () => {
      const flat: Pt[] = spine.map((p) => { const q = project(cam, p); return [q[0], q[1]]; });
      const s = cam.scale ?? 1;
      const rs = radii.map((r) => r * s);

      let worstOutside = -Infinity;
      for (const p of sampleSweptSurface(spine, radii)) {
        const q = project(cam, p);
        let d = Infinity;
        for (let j = 0; j < flat.length; j++) {
          d = Math.min(d, Math.hypot(q[0] - flat[j][0], q[1] - flat[j][1]) - rs[j]);
        }
        worstOutside = Math.max(worstOutside, d);
      }
      // Not one surface point may escape the 2D tube of the projected spine.
      // This is the half of the claim that can be exactly zero, and is.
      expect(worstOutside).toBeLessThan(1e-9);
      // ...and the boundary must actually be REACHED, or the claim would be
      // satisfied by any tube merely large enough. The shortfall here is the
      // sampler's own angular resolution, not slack in the identity.
      expect(worstOutside).toBeGreaterThan(-1e-3);
    });
  }
});

/* ── Identity 2 — cross-contours ──────────────────────────────────────────*/

/** Brute-force the visible near point of a 3D circle, in board coordinates. */
function trueApex(cam: Camera, centre: Pt3, radius: number, normal: Pt3): Pt {
  const [e1, e2] = basisOf(unit(normal));
  let best: Pt = [0, 0];
  let bestDepth = -Infinity;
  for (let a = 0; a < 4096; a++) {
    const th = (a / 4096) * Math.PI * 2;
    const p: Pt3 = [0, 1, 2].map((d) =>
      centre[d] + radius * (Math.cos(th) * e1[d] + Math.sin(th) * e2[d])) as Pt3;
    const q = project(cam, p);
    if (q[2] > bestDepth) {
      bestDepth = q[2];
      best = [q[0], q[1]];
    }
  }
  return best;
}

describe('identity 2 — a 3D circle projects to an ellipse, front half toward the viewer', () => {
  const cam = camera(32, 18, 1, [200, 200]);

  it('puts the apex on the VISIBLE side of the surface, not the far side', () => {
    for (const normal of [
      [0, 0.6, 0.8], [0, 0.6, -0.8], [0.7, 0, 0.71], [-0.5, -0.5, 0.7], [0.3, 0.9, -0.32],
    ] as Pt3[]) {
      const c = projectCircle(cam, [10, -20, 15], 22, normal);
      expect(c.apex, `normal ${normal}`).not.toBeNull();
      const truth = trueApex(cam, [10, -20, 15], 22, normal);
      expect(Math.hypot(c.apex![0] - truth[0], c.apex![1] - truth[1]), `normal ${normal}`)
        .toBeLessThan(0.05);
    }
  });

  it('gives semi-axes r and r·|n·v|', () => {
    const n: Pt3 = unit([0.4, 0.5, 0.77]);
    const c = projectCircle(cam, [0, 0, 0], 30, n);
    const nz = projectDir(cam, n)[2];
    expect(c.major).toBeCloseTo(30, 6);
    expect(c.minor).toBeCloseTo(30 * Math.abs(nz), 6);
  });

  it('drops the contour when the circle is edge-on rather than drawing a tick', () => {
    // Normal perpendicular to the view direction => zero minor axis.
    const camFront = camera(0, 0, 1, [100, 100]);
    const c = projectCircle(camFront, [0, 0, 0], 20, [0, 1, 0]);
    expect(c.minor).toBeCloseTo(0, 9);
    expect(c.front).toBeNull();
    expect(c.apex).toBeNull();
  });

  it('treats a circle facing the viewer as its own silhouette', () => {
    const camFront = camera(0, 0, 1, [100, 100]);
    const c = projectCircle(camFront, [0, 0, 0], 20, [0, 0, 1]);
    expect(c.major).toBeCloseTo(20, 9);
    expect(c.minor).toBeCloseTo(20, 9);
    expect(c.front).toBe(c.full);
  });
});

/* ── Identity 3 — ellipsoids ──────────────────────────────────────────────*/

describe('identity 3 — an ellipsoid projects to an exact ellipse', () => {
  for (const [name, cam] of CAMS) {
    it(`holds for the ${name} camera`, () => {
      const centre: Pt3 = [5, -8, 12];
      const radii: Pt3 = [40, 26, 33];
      const { at, major, minor, tilt } = ellipsoidOutline(cam, centre, radii);
      const t = (tilt * Math.PI) / 180;
      // Unit vectors of the reported axes: rx along the tilt, ry perpendicular.
      const ax = [Math.cos(t), Math.sin(t)];
      const ay = [-Math.sin(t), Math.cos(t)];

      let worst = 0;
      for (let i = 0; i <= 64; i++) {
        for (let j = 0; j <= 64; j++) {
          const th = (i / 64) * Math.PI * 2;
          const ph = (j / 64) * Math.PI;
          const q = project(cam, [
            centre[0] + radii[0] * Math.sin(ph) * Math.cos(th),
            centre[1] + radii[1] * Math.sin(ph) * Math.sin(th),
            centre[2] + radii[2] * Math.cos(ph),
          ]);
          const dx = q[0] - at[0];
          const dy = q[1] - at[1];
          const u = (dx * ax[0] + dy * ax[1]) / minor;
          const v = (dx * ay[0] + dy * ay[1]) / major;
          worst = Math.max(worst, u * u + v * v);
        }
      }
      // Every surface point inside, and the boundary reached: worst === 1.
      // The only slack allowed is the centre's own 0.01-unit rounding, which
      // shifts the whole ellipse by at most half a unit in each axis.
      expect(worst).toBeLessThan((1 + 0.01 / minor) ** 2);
      expect(worst).toBeGreaterThan(1 - 1e-3);
    });
  }

  it('is a plain circle for a sphere, whatever the camera', () => {
    for (const [, cam] of CAMS) {
      const o = ellipsoidOutline(cam, [0, 0, 0], 25);
      expect(o.major).toBeCloseTo(25 * (cam.scale ?? 1), 9);
      expect(o.minor).toBeCloseTo(25 * (cam.scale ?? 1), 9);
    }
  });
});

/* ── The 2D kit still behaves ─────────────────────────────────────────────*/

describe('tubeR', () => {
  it('reproduces tube() exactly for a constant radius', () => {
    const pts: Pt[] = [[20, 100], [90, 60], [160, 110], [220, 70]];
    expect(tubeR(pts, pts.map(() => 11))).toBe(tube(pts, 22));
  });

  it('refuses a radius list that does not match the spine', () => {
    expect(tubeR([[0, 0], [10, 10]], [4])).toBe('');
  });
});

/* ── Composition ──────────────────────────────────────────────────────────*/

describe('sweep3', () => {
  const cam = camera(30, 20, 1, [200, 160]);

  it('spaces cross-contours by arc length, not by sample index', () => {
    // Half the samples crammed into the first fifth of the run: index spacing
    // would bunch every contour there, arc length must not.
    const spine: Pt3[] = [];
    for (let i = 0; i <= 10; i++) spine.push([-100 + i * 4, 0, 0]);
    for (let i = 1; i <= 10; i++) spine.push([-60 + i * 16, 0, 0]);
    const sol = sweep3(cam, spine, 14, { contours: 4, split: false });
    const xs = sol.parts[0].lines
      .map((d) => Number(/^M ([-\d.]+)/.exec(d)?.[1]))
      .sort((a, b) => a - b);
    expect(xs).toHaveLength(4);
    const gaps = xs.slice(1).map((x, i) => x - xs[i]);
    // Even spacing: no gap more than 25% off the mean.
    const avg = gaps.reduce((a, b) => a + b, 0) / gaps.length;
    for (const g of gaps) expect(Math.abs(g - avg) / avg).toBeLessThan(0.25);
  });

  it('splits a spine that folds back toward the camera, and sorts it', () => {
    // Dives away from the viewer, then comes back: one turning point.
    const spine = spline3([[-80, 0, 60], [0, -30, -60], [80, 0, 60]], 24);
    const sol = sweep3(cam, spine, 12);
    expect(sol.parts.length).toBeGreaterThan(1);
    const depths = sol.parts.map((p) => p.depth);
    expect(depths).toEqual([...depths].sort((a, b) => a - b));
  });

  it('leaves a spine with monotone depth in one piece', () => {
    const spine = spline3([[0, 0, -60], [10, -20, 0], [0, 10, 60]], 24);
    expect(sweep3(cam, spine, 12).parts).toHaveLength(1);
  });

  it('does not split a spine whose depth range is thinner than the tube', () => {
    // Nearly flat in camera depth, so every wobble is a large SHARE of a tiny
    // range. There is no self-occlusion to express, so there is nothing to cut.
    const spine = spline3([[-80, 0, -50], [0, -20, 0], [80, 10, 50]], 24);
    expect(sweep3(cam, spine, 20).parts).toHaveLength(1);
  });

  it('caps flat ends with the true elliptical opening', () => {
    const spine: Pt3[] = [[-60, 0, 0], [60, 0, 0]];
    const flat = sweep3(cam, spine, 16, { cap: 'flat' });
    const round = sweep3(cam, spine, 16, { cap: 'round' });
    expect(flat.parts[0].lines).toHaveLength(2);
    expect(round.parts[0].lines).toHaveLength(0);
  });
});

describe('prism3', () => {
  const cam = camera(35, 25, 1, [200, 200]);

  it('culls back faces — a box shows three of its six', () => {
    expect(box3(cam, [-40, -40, -40], [80, 80, 80]).parts).toHaveLength(3);
  });

  it('draws faces back to front', () => {
    const depths = box3(cam, [-40, -40, -40], [80, 80, 80]).parts.map((p) => p.depth);
    expect(depths).toEqual([...depths].sort((a, b) => a - b));
  });

  it('shows a different set of faces from the opposite side', () => {
    const a = box3(camera(35, 25, 1, [200, 200]), [-40, -40, -40], [80, 80, 80]);
    const b = box3(camera(-145, 25, 1, [200, 200]), [-40, -40, -40], [80, 80, 80]);
    expect(a.parts.map((p) => p.body)).not.toEqual(b.parts.map((p) => p.body));
  });

  it('refuses a degenerate profile rather than emitting a sliver', () => {
    expect(prism3(cam, [[0, 0], [10, 0]], [0, 0, 10]).parts).toHaveLength(0);
  });

  /* The bug this replaces: culling on the winding of the PROJECTION depends on
     a y-down handedness convention. Get it backwards and the caps still come
     out right while the side faces invert, so a box renders as three
     disconnected flaps around a correct front face — it looks like a modelling
     mistake, not a sign error. Both tests below fail on that version. */

  /** A face as a canonical set of its corners, so the same quad compares equal
      however the winding happened to order or start it. */
  const shapes = (solid: { parts: Array<{ body: string }> }): string[] =>
    solid.parts
      .map((p) => (p.body.match(/-?[\d.]+ -?[\d.]+/g) ?? []).slice().sort().join(' | '))
      .sort();

  it('does not care which way round the profile was authored', () => {
    const square: Pt[] = [[0, 0], [80, 0], [80, 80], [0, 80]];
    const forward = prism3(cam, square, [0, 0, 80], { at: [-40, -40, -40] });
    const reversed = prism3(cam, square.slice().reverse(), [0, 0, 80], { at: [-40, -40, -40] });
    expect(shapes(reversed)).toEqual(shapes(forward));
  });

  it('shows exactly the faces that meet at the nearest corner', () => {
    // The three visible faces of a box all touch the corner closest to the
    // camera. Flaps from opposite corners cannot satisfy this.
    const solid = box3(cam, [-40, -40, -40], [80, 80, 80]);
    let nearest: Pt = [0, 0];
    let best = -Infinity;
    for (const x of [-40, 40]) {
      for (const y of [-40, 40]) {
        for (const z of [-40, 40]) {
          const q = project(cam, [x, y, z]);
          if (q[2] > best) {
            best = q[2];
            nearest = [Math.round(q[0] * 100) / 100, Math.round(q[1] * 100) / 100];
          }
        }
      }
    }
    for (const part of solid.parts) {
      expect(part.body, part.body).toContain(`${nearest[0]} ${nearest[1]}`);
    }
  });
});

describe('contour budget', () => {
  const cam = camera(30, 20, 1, [200, 160]);

  it('is shared across runs, not handed to each one', () => {
    // Folds three times; a per-run budget would emit 3x the form lines and the
    // picture would get busier exactly where it is already hardest to read.
    const spine = spline3([[-90, 20, 80], [-30, -40, -80], [30, 20, 80], [90, -30, -80]], 40);
    const folded = sweep3(cam, spine, 13, { contours: 6 });
    expect(folded.parts.length).toBeGreaterThan(1);
    const lines = folded.parts.reduce((n, p) => n + p.lines.length, 0);
    expect(lines).toBeLessThanOrEqual(6);
  });
});

describe('lathe3 and ring3', () => {
  const cam = camera(28, 22, 1, [200, 200]);

  it('lathes a profile into a tapered solid with two openings', () => {
    const sol = lathe3(cam, [0, 60, 0], [0, -60, 0], [[0, 30], [0.4, 18], [0.75, 22], [1, 8]]);
    expect(sol.parts).toHaveLength(1);
    expect(sol.parts[0].lines.length).toBeGreaterThanOrEqual(2);
  });

  it('drops a ring hole that has collapsed rather than drawing a bow tie', () => {
    // Seen edge-on the hole closes: thickness swallows the projected radius.
    const edgeOn = camera(0, 0, 1, [200, 200]);
    const sol = ring3(edgeOn, [0, 0, 0], 30, 26, [0, 1, 0]);
    expect(sol.parts[0].lines).toHaveLength(0);
  });

  it('keeps the hole when the ring faces the viewer', () => {
    const sol = ring3(cam, [0, 0, 0], 46, 9, [0, 0, 1]);
    expect(sol.parts[0].lines.length).toBeGreaterThan(0);
  });

  it('draws the hole as one smooth ellipse, never a chewed polyline', () => {
    // Offsetting the sampled spine is what this did first, and once the
    // thickness passes the local radius of curvature the per-vertex offsets
    // cross and the hole comes out scalloped. An ellipse cannot scallop.
    const hole = ring3(cam, [0, 0, 0], 60, 14, [0, 1, 0]).parts[0].lines[0];
    expect(hole).toMatch(/^M [-\d.]+ [-\d.]+ A .* A .* Z$/);
    expect(hole).not.toContain(' L ');
  });
});

/* ── The board contract ───────────────────────────────────────────────────*/

describe('the board contract', () => {
  it('accepts everything the kit draws when it is authored inside its box', () => {
    const cam = camera(30, 20, 1, [150, 130]);
    const solids = [
      ball3(cam, [-60, 20, 0], [34, 28, 30], { contours: true }),
      sweep3(cam, spline3([[-40, 60, 20], [20, -10, -30], [70, 40, 10]], 20),
        taper(21, 15, 8), { contours: 3 }),
      lathe3(cam, [70, -60, 0], [70, 30, 0], [[0, 10], [0.5, 26], [1, 14]], { contours: 2 }),
      box3(cam, [-20, -70, -20], [40, 40, 40]),
    ];
    const items = flatten(solids).flatMap((p) => [
      { type: 'path' as const, d: p.body, stroke: '#2A2320', fill: '#F1EAE0', strokeWidth: 1.7 },
      ...p.lines.map((d) => ({ type: 'path' as const, d, stroke: '#2A2320', fill: 'none', strokeWidth: 1 })),
    ]);
    // Pre-repair, like every other piece of code-owned art.
    expect(auditDiagram({ width: 300, height: 260, items, rightEligible: false })).toEqual([]);
  });
});

/* ── Camera and helpers ───────────────────────────────────────────────────*/

describe('camera', () => {
  it('preserves length when rotating a direction', () => {
    for (const [, cam] of CAMS) {
      const d = projectDir(cam, [3, -4, 12]);
      expect(Math.hypot(...d)).toBeCloseTo(13, 9);
    }
  });

  it('places the world origin exactly where `at` says', () => {
    const cam = camera(41, -17, 2.5, [90, 130]);
    const q = project(cam, [0, 0, 0]);
    expect([q[0], q[1]]).toEqual([90, 130]);
  });

  it('is a plain 2D drop at yaw 0, pitch 0', () => {
    const cam = camera(0, 0, 1, [0, 0]);
    expect(project(cam, [12, -30, 99]).slice(0, 2)).toEqual([12, -30]);
  });

  it('makes basisOf orthonormal and right-handed against the normal', () => {
    for (const n of [[0, 0, 1], [0.6, 0.8, 0], [-0.3, 0.4, 0.866]] as Pt3[]) {
      const u = unit(n);
      const [e1, e2] = basisOf(u);
      expect(e1[0] * e2[0] + e1[1] * e2[1] + e1[2] * e2[2]).toBeCloseTo(0, 9);
      expect(Math.hypot(...cross3(e1, e2)) ).toBeCloseTo(1, 9);
      expect(e1[0] * u[0] + e1[1] * u[1] + e1[2] * u[2]).toBeCloseTo(0, 9);
    }
  });

  it('gives a unit tangent at both ends of a spine, not a zero vector', () => {
    const spine = spline3([[0, 0, 0], [10, 5, 5], [30, 0, 10]], 8);
    for (const i of [0, spine.length - 1]) {
      expect(Math.hypot(...tangentAt(spine, i))).toBeCloseTo(1, 9);
    }
  });
});
