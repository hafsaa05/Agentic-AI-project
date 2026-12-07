/* 3D drawing kit — closed-form silhouettes, no mesh.

   The whole kit rests on one fact: ORTHOGRAPHIC PROJECTION IS LINEAR. Three
   consequences follow, and between them they cover the shapes a lesson needs.

   1. A sphere-swept volume — the union of balls of varying radius along a 3D
      spine — is the Minkowski sum of that spine with a ball. Minkowski sums
      commute with linear maps, so

          proj(C + B(r))  =  proj(C) + disk(r)

      The silhouette is EXACTLY the 2D variable-width tube of the projected
      spine. That is `tubeR()` in kit.ts, which already ships. Hearts, vessels,
      limbs, muscles, guts, roots and worms are all this one primitive.

   2. A circle of radius r with unit normal n projects to an ELLIPSE with
      semi-axes r (perpendicular to the projected normal) and r·|n·v| (along
      it). Cross-sections, end openings, latitude lines, orbits and wheel rims
      are all `projectCircle()`.

   3. An ellipsoid is a linear image of a ball, so its silhouette is exactly an
      ellipse — the eigen-decomposition of a 2×2 matrix, no sampling.

   None of that needs a mesh, a z-buffer, a hidden-line pass or a GPU. Occlusion
   is the board's existing rule — draw order is depth — with the order COMPUTED
   from the camera instead of guessed by the author.

   PERSPECTIVE IS NOT SUPPORTED and cannot be bolted on: every identity above
   requires the projection to be linear, and perspective is not. Axonometric is
   the technical-illustration convention anyway. */

import { smoothOpen, tubeR, type Pt } from './kit';

export type Pt3 = [number, number, number];

const r2 = (n: number) => Math.round(n * 100) / 100;
const TAU = Math.PI * 2;

/* ── Camera ───────────────────────────────────────────────────────────────
   Orthographic. World axes match the board: +x right, +y DOWN, +z toward the
   viewer. `yaw` swings the camera around the vertical, `pitch` lifts it above
   the subject — so pitch > 0 looks down onto the object, which is the
   three-quarter view technical illustration uses. */

export interface Camera {
  /** Radians about the world's vertical (y) axis. */
  yaw: number;
  /** Radians about the camera's horizontal axis. Positive looks DOWN on it. */
  pitch: number;
  /** World units per board unit. */
  scale?: number;
  /** Where the world origin lands in the glyph's local box. */
  at?: Pt;
}

export const camera = (
  yawDeg: number, pitchDeg: number, scale = 1, at: Pt = [0, 0],
): Camera => ({
  yaw: (yawDeg * Math.PI) / 180,
  pitch: (pitchDeg * Math.PI) / 180,
  scale,
  at,
});

/** Rotate a DIRECTION into camera space. Length-preserving, no translation.

    Returns [x, y, depth]; depth > 0 points toward the viewer. Tangents and
    normals go through here — never through `project`, which also translates. */
export function projectDir(cam: Camera, [x, y, z]: Pt3): Pt3 {
  const cy = Math.cos(cam.yaw);
  const sy = Math.sin(cam.yaw);
  const x1 = x * cy + z * sy;
  const z1 = -x * sy + z * cy;
  const cp = Math.cos(cam.pitch);
  const sp = Math.sin(cam.pitch);
  return [x1, y * cp - z1 * sp, y * sp + z1 * cp];
}

/** Project a POINT to board coordinates. Returns [x, y, depth]. */
export function project(cam: Camera, p: Pt3): Pt3 {
  const [x, y, z] = projectDir(cam, p);
  const s = cam.scale ?? 1;
  const [ax, ay] = cam.at ?? [0, 0];
  return [x * s + ax, y * s + ay, z * s];
}

/** A point of the subject plus how far the surface reaches around it. */
export interface Extent {
  at: Pt3;
  /** Largest radius at this point, in world units. */
  r?: number;
}

/** Choose the scale and offset that centre a subject in its box.

    Hand-tuning a camera against a glyph's box is a loop with no end: move one
    vessel and the fit is wrong again, and the failure mode is an audit
    violation rather than anything visible in the code. Measuring instead makes
    the fit a consequence of the anatomy rather than a constant to maintain.

    The cloud only has to bound the subject, not describe it — spine points with
    their radii, and chamber centres with their largest semi-axis. Radii are
    world units and the kit multiplies them by the scale, so including them here
    before solving is what makes the result exact rather than approximate. */
export function fitCamera(
  yawDeg: number, pitchDeg: number, box: Pt, pad: number, cloud: Extent[],
): Camera {
  const probe = camera(yawDeg, pitchDeg, 1, [0, 0]);
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (const { at, r = 0 } of cloud) {
    const q = project(probe, at);
    x0 = Math.min(x0, q[0] - r);
    y0 = Math.min(y0, q[1] - r);
    x1 = Math.max(x1, q[0] + r);
    y1 = Math.max(y1, q[1] + r);
  }
  if (!Number.isFinite(x0)) return camera(yawDeg, pitchDeg, 1, [box[0] / 2, box[1] / 2]);

  const w = Math.max(1e-6, x1 - x0);
  const h = Math.max(1e-6, y1 - y0);
  const s = Math.min((box[0] - 2 * pad) / w, (box[1] - 2 * pad) / h);
  return camera(yawDeg, pitchDeg, s, [
    r2(box[0] / 2 - (s * (x0 + x1)) / 2),
    r2(box[1] / 2 - (s * (y0 + y1)) / 2),
  ]);
}

/** Every point of a spine, tagged with its radius — the usual cloud entry. */
export const extentsOf = (spine: Pt3[], radii: number[] | number): Extent[] =>
  spine.map((at, i) => ({ at, r: typeof radii === 'number' ? radii : radii[i] ?? 0 }));

/** Board-space point only, rounded — the common case. */
export const screen = (cam: Camera, p: Pt3): Pt => {
  const q = project(cam, p);
  return [r2(q[0]), r2(q[1])];
};

/* ── Output shape ─────────────────────────────────────────────────────────
   The kit returns path DATA, never colour — same split as the 2D kit, so
   `paint3()` in paint.ts owns the role and this file stays pure geometry.

   A Solid is a list of parts already ordered back to front. Most primitives
   return one part; a sweep that folds back toward the camera returns several,
   because that is how self-occlusion is expressed (see `sweep3`). */

export interface SolidPart {
  /** Closed filled outline. */
  body: string;
  /** Unfilled form lines drawn on top of this part's own body. */
  lines: string[];
  /** Camera-space depth of this part's centroid; larger is nearer. */
  depth: number;
}

export interface Solid {
  parts: SolidPart[];
  /** Depth of the whole solid, for ordering solids against each other. */
  depth: number;
}

const solidOf = (parts: SolidPart[]): Solid => ({
  parts,
  depth: parts.length ? parts.reduce((s, p) => s + p.depth, 0) / parts.length : 0,
});

/** Order whole solids back to front. Stable, so equal depths keep author order. */
export function depthSort(solids: Solid[]): Solid[] {
  return solids
    .map((s, i) => ({ s, i }))
    .sort((a, b) => a.s.depth - b.s.depth || a.i - b.i)
    .map(({ s }) => s);
}

/** Flatten solids into one back-to-front list of parts. */
export function flatten(solids: Solid[]): SolidPart[] {
  return depthSort(solids).flatMap((s) => s.parts);
}

/* ── Circles ──────────────────────────────────────────────────────────────*/

export interface ProjectedCircle {
  /** Centre in board coordinates. */
  at: Pt;
  /** Semi-axis perpendicular to the projected normal — never foreshortened. */
  major: number;
  /** Semi-axis along the projected normal — r·|n·v|, so 0 when edge-on. */
  minor: number;
  /** Rotation of the minor axis, degrees, for an SVG arc's x-axis-rotation. */
  tilt: number;
  /** The whole ellipse, closed. */
  full: string;
  /** The half on the viewer's side, or null when the circle is edge-on. */
  front: string | null;
  /** Board point at the front half's furthest bulge — the visible near point. */
  apex: Pt | null;
}

/** Project a 3D circle: centre, radius, unit normal.

    The two points of the circle at zero relative depth lie along n × v, which
    projects PERPENDICULAR to the projected normal — so the ellipse's major axis
    is exactly the horizon between the visible and hidden halves, and the front
    half is the one bulging toward the viewer.

    That bulge runs along −sign(n_z)·û, where û is the unit projected normal:
    the nearest point of the circle is r·(v − (n·v)n)/|…|, whose screen part is
    −n_z·û. Getting this backwards draws every form line on the far side of the
    surface, which reads as a subtly inside-out object rather than an obvious
    bug — hence `apex` is returned, and asserted against brute force in the
    tests. */
export function projectCircle(
  cam: Camera, centre: Pt3, radius: number, normal: Pt3,
): ProjectedCircle {
  const [e1, e2] = basisOf(unit(normal));
  return projectEllipse3(cam, centre, scale3(e1, radius), scale3(e2, radius));
}

/** The general case: an ellipse in 3D, given as centre + cosθ·u + sinθ·v.

    Every curve the kit draws on a surface is one of these — a tube's
    cross-section (u, v orthogonal and equal), an ellipsoid's principal section
    (u, v the two semi-axes), a wheel rim, an orbit.

    The projected shape comes from the eigen-decomposition of M·Mᵀ, where M is
    the 2×2 of the projected u and v. The visible half is bounded by the two
    parameter values where relative depth is zero — cosθ·u_z + sinθ·v_z = 0 —
    and bulges through the θ that maximises it. Both are solved in closed form
    rather than sampled, and `apex` is asserted against brute force in the
    tests, because a half drawn on the far side of the surface renders as a
    subtly inside-out object rather than as an obvious defect. */
export function projectEllipse3(cam: Camera, centre: Pt3, u: Pt3, v: Pt3): ProjectedCircle {
  const c = project(cam, centre);
  const at: Pt = [r2(c[0]), r2(c[1])];
  const s = cam.scale ?? 1;
  const U = projectDir(cam, u);
  const V = projectDir(cam, v);

  // M maps the unit circle to the projected ellipse.
  const m00 = U[0] * s;
  const m01 = V[0] * s;
  const m10 = U[1] * s;
  const m11 = V[1] * s;
  const { major, minor, tilt } = eigen2(
    m00 * m00 + m01 * m01,
    m00 * m10 + m01 * m11,
    m10 * m10 + m11 * m11,
  );
  const full = ellipsePath(at, minor, major, tilt);

  const uz = U[2];
  const vz = V[2];
  const point = (th: number): Pt => [
    r2(c[0] + Math.cos(th) * m00 + Math.sin(th) * m01),
    r2(c[1] + Math.cos(th) * m10 + Math.sin(th) * m11),
  ];

  // Face-on: relative depth never changes sign, so the whole ellipse IS the
  // silhouette and there is no near half to separate out.
  if (Math.hypot(uz, vz) < 1e-12) {
    return { at, major, minor, tilt, full, front: full, apex: null };
  }

  const horizon = Math.atan2(-uz, vz); // where relative depth crosses zero
  const peak = Math.atan2(vz, uz); // where it is greatest — the visible bulge
  // Travel from the horizon through the peak: pick the end that reaches it
  // first going forward in θ, so the arc always covers the visible half.
  const forward = (((peak - horizon) % TAU) + TAU) % TAU;
  const from = forward < Math.PI ? horizon : horizon + Math.PI;
  const A = point(from);
  const B = point(from + Math.PI);
  const apex = point(peak);

  // Increasing θ runs clockwise on screen — SVG's positive direction — only
  // when M preserves orientation. det < 0 mirrors it, and the flag follows.
  const sweep = m00 * m11 - m01 * m10 > 0 ? 1 : 0;
  const front = minor > 1e-6
    ? `M ${A[0]} ${A[1]} A ${r2(minor)} ${r2(major)} ${r2(tilt)} 0 ${sweep} ${B[0]} ${B[1]}`
    : null;

  return { at, major, minor, tilt, full, front, apex: front ? apex : null };
}

/** A form line that is nearly face-on has become the silhouette, not a contour
    on it — drawing it doubles the outline and, on the animated board, draws the
    same stroke twice. */
export const isSilhouette = (e: ProjectedCircle): boolean =>
  e.major > 0 && e.minor / e.major > 0.98;

/** A closed ellipse as two half-arcs. `rx` runs along the tilted x-axis. */
export function ellipsePath([cx, cy]: Pt, rx: number, ry: number, tiltDeg: number): string {
  const t = (tiltDeg * Math.PI) / 180;
  const ct = Math.cos(t);
  const st = Math.sin(t);
  // Ends of the ry axis in the tilted frame.
  const dx = -st * ry;
  const dy = ct * ry;
  const a: Pt = [r2(cx - dx), r2(cy - dy)];
  const b: Pt = [r2(cx + dx), r2(cy + dy)];
  return `M ${a[0]} ${a[1]}`
    + ` A ${r2(rx)} ${r2(ry)} ${r2(tiltDeg)} 0 1 ${b[0]} ${b[1]}`
    + ` A ${r2(rx)} ${r2(ry)} ${r2(tiltDeg)} 0 1 ${a[0]} ${a[1]} Z`;
}

/* ── Sweeps ───────────────────────────────────────────────────────────────*/

export interface SweepOptions {
  /** 'round' = hemispherical (a vessel), 'flat' = a cut opening (a pipe). */
  cap?: 'round' | 'flat';
  /** How many cross-contours to lay along the run. 0 for none. */
  contours?: number;
  /** Drop a cross-contour thinner than this — edge-on it is a stray tick. */
  minContour?: number;
  /** Split where the spine folds toward the camera, so it occludes itself. */
  split?: boolean;
  /** Add a longitudinal form line down the shadow side of the tube. */
  form?: boolean;
}

/** A sphere-swept solid along a 3D spine with per-point radius.

    The silhouette is exact (identity 1). Cross-contours are laid at equal
    ARC LENGTH along the projected spine, not every nth sample — sampling by
    index bunches them wherever the spine curves, which is exactly where the
    form most needs even spacing. */
export function sweep3(
  cam: Camera, spine: Pt3[], radii: number[] | number, opts: SweepOptions = {},
): Solid {
  if (spine.length < 2) return solidOf([]);
  const s = cam.scale ?? 1;
  const rs = (typeof radii === 'number' ? spine.map(() => radii) : radii).map((v) => v * s);
  const cap = opts.cap ?? 'round';
  const nContours = opts.contours ?? 0;
  const minContour = opts.minContour ?? 0.8;

  const proj = spine.map((p) => project(cam, p));
  const pts2: Pt[] = proj.map((p) => [r2(p[0]), r2(p[1])]);

  const runs = opts.split === false
    ? [range(0, spine.length - 1)]
    : depthRuns(proj, 2 * mean(rs));

  // `contours` is a budget for the WHOLE sweep, shared out by each run's share
  // of the arc length. Giving every run the full count instead multiplies the
  // form lines by however many times the spine happened to fold — the picture
  // gets busier precisely where it is already hardest to read.
  const runLen = runs.map(([i0, i1]) => arcLength(pts2.slice(i0, i1 + 1)));
  const totalLen = runLen.reduce((x, y) => x + y, 0) || 1;

  const parts: SolidPart[] = runs.map(([i0, i1], ri) => {
    const seg = pts2.slice(i0, i1 + 1);
    const segR = rs.slice(i0, i1 + 1);
    const body = tubeR(seg, segR);
    const depth = mean(proj.slice(i0, i1 + 1).map((p) => p[2]));
    const lines: string[] = [];

    // Flat caps replace the round end with the true elliptical opening.
    if (cap === 'flat') {
      for (const end of [i0, i1]) {
        const c = projectCircle(cam, spine[end], rs[end] / s, tangentAt(spine, end));
        lines.push(c.full);
      }
    }

    // Contours sit at the exact arc-length position, interpolated between
    // samples. Snapping each one to the nearest sample instead would reintroduce
    // the bunching that arc-length spacing exists to remove, on precisely the
    // spines that need it most: the ones sampled unevenly.
    const share = Math.round((nContours * runLen[ri]) / totalLen);
    for (const f of evenlySpaced(seg, share)) {
      const gi = i0 + f;
      const lo = Math.max(0, Math.min(spine.length - 2, Math.floor(gi)));
      const t = Math.min(1, Math.max(0, gi - lo));
      const at3 = lerp3(spine[lo], spine[lo + 1], t);
      const rad = (rs[lo] + (rs[lo + 1] - rs[lo]) * t) / s;
      const tan = unit(lerp3(tangentAt(spine, lo), tangentAt(spine, lo + 1), t));
      const c = projectCircle(cam, at3, rad, tan);
      if (c.front && c.minor >= minContour && !isSilhouette(c)) lines.push(c.front);
    }

    if (opts.form && seg.length >= 2) {
      const line = formLine(seg, segR);
      if (line) lines.push(line);
    }

    return { body, lines, depth };
  });

  // Back to front: a nearer run's fill covers the farther one where they cross,
  // which IS the occlusion — no hidden-line pass, same rule as the 2D glyphs.
  parts.sort((a, b) => a.depth - b.depth);
  return solidOf(parts);
}

/** Where the light comes from, in board space. Upper-left is the convention
    every technical illustration uses, so the shaded side is down and right. */
const LIGHT: Pt = [-0.7, -0.71];

/** A longitudinal form line: the tube's centreline offset toward its shadow
    side, at a fraction of the radius.

    This is what sells a cylinder seen SIDE-ON, where the cross-section circles
    are edge-on and correctly invisible — a tube running across the page gets no
    cross-contours from the geometry, and should not, but left bare it reads as
    a flat noodle. Illustrators draw the terminator instead, and so does this. */
function formLine(pts: Pt[], radii: number[]): string | null {
  const out: Pt[] = [];
  for (let i = 0; i < pts.length; i++) {
    const a = pts[Math.max(0, i - 1)];
    const b = pts[Math.min(pts.length - 1, i + 1)];
    const dx = b[0] - a[0];
    const dy = b[1] - a[1];
    const len = Math.hypot(dx, dy);
    if (!len) continue;
    let nx = -dy / len;
    let ny = dx / len;
    // Take whichever normal points away from the light.
    if (nx * LIGHT[0] + ny * LIGHT[1] > 0) {
      nx = -nx;
      ny = -ny;
    }
    const k = radii[i] * 0.46;
    out.push([r2(pts[i][0] + nx * k), r2(pts[i][1] + ny * k)]);
  }
  // Trim the ends so the line stops short of the cap instead of crossing it.
  const trim = Math.max(1, Math.round(out.length * 0.12));
  const inner = out.slice(trim, out.length - trim);
  return inner.length >= 2 ? smoothOpen(inner) : null;
}

/** Unit tangent of a spine at index i, by central difference. */
export function tangentAt(spine: Pt3[], i: number): Pt3 {
  const a = spine[Math.max(0, i - 1)];
  const b = spine[Math.min(spine.length - 1, i + 1)];
  return unit([b[0] - a[0], b[1] - a[1], b[2] - a[2]]);
}

/** A reversal smaller than this share of the spine's depth range is noise. */
const FOLD_EPS = 0.06;

/** Split a projected spine at its depth turning points.

    A spine that recedes and then approaches crosses over itself on screen. Cut
    at the turn and the halves can be drawn back to front, so the near one
    paints over the far one — occlusion by the board's existing draw-order rule.
    Runs share their boundary sample, so no seam opens at the join.

    The reversal has to be MEANINGFUL. A Catmull-Rom spine wobbles by a
    floating-point hair at its waypoints, and cutting on the sign of the raw
    difference turned every smooth arc into two pieces — a fold nobody can see,
    splitting a shape that should be one stroke. */
function depthRuns(proj: Pt3[], minSpan = 0): Array<[number, number]> {
  const n = proj.length;
  const zs = proj.map((p) => p[2]);
  const span = Math.max(...zs) - Math.min(...zs);
  // A spine whose whole depth range is thinner than the tube itself cannot
  // meaningfully pass behind its own body, so there is nothing to occlude and
  // nothing to split. Without this a near-flat spine — where any wobble is a
  // large SHARE of a tiny range — gets chopped into pieces for no picture.
  if (span <= minSpan) return [range(0, n - 1)];
  const eps = span * FOLD_EPS;
  if (!(eps > 0)) return [range(0, n - 1)];

  let dir = 0;
  for (let i = 1; i < n && dir === 0; i++) {
    if (Math.abs(zs[i] - zs[0]) > eps) dir = Math.sign(zs[i] - zs[0]);
  }
  if (dir === 0) return [range(0, n - 1)];

  const cuts: number[] = [];
  let ext = zs[0];
  let extIdx = 0;
  for (let i = 1; i < n; i++) {
    const z = zs[i];
    if (dir > 0 ? z > ext : z < ext) {
      ext = z;
      extIdx = i;
    } else if (Math.abs(z - ext) > eps) {
      cuts.push(extIdx);
      dir = -dir;
      ext = z;
      extIdx = i;
    }
  }

  if (!cuts.length) return [range(0, n - 1)];
  const out: Array<[number, number]> = [];
  let start = 0;
  for (const c of cuts) {
    if (c - start >= 1) out.push(range(start, c));
    start = c;
  }
  if (n - 1 - start >= 1) out.push(range(start, n - 1));
  return out.length ? out : [range(0, n - 1)];
}

/** Positions along a polyline at equal arc length, excluding both ends.

    Returned as FRACTIONAL indices, so the caller can interpolate rather than
    snap to the nearest vertex. */
function evenlySpaced(pts: Pt[], count: number): number[] {
  if (count <= 0 || pts.length < 2) return [];
  const cum = [0];
  for (let i = 1; i < pts.length; i++) {
    cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  }
  const total = cum[cum.length - 1];
  if (total <= 0) return [];
  const out: number[] = [];
  for (let k = 1; k <= count; k++) {
    const target = (total * k) / (count + 1);
    let i = 1;
    while (i < cum.length - 1 && cum[i] < target) i++;
    const span = cum[i] - cum[i - 1] || 1;
    out.push(i - 1 + (target - cum[i - 1]) / span);
  }
  return out;
}

/* ── Ellipsoids ───────────────────────────────────────────────────────────*/

/** An axis-aligned ellipsoid. Silhouette is exact, by identity 3.

    The ellipsoid is the linear image of the unit ball under diag(a,b,c). Rotate
    by the camera, drop the depth row, and the 2×3 that remains maps the unit
    ball to the projected ellipse — whose shape is the eigen-decomposition of
    P·Pᵀ. Two eigenvalues, one arctangent, no sampling. */
export interface Outline {
  at: Pt;
  major: number;
  minor: number;
  /** Tilt of the MINOR axis, degrees — what ellipsePath takes as rx's angle. */
  tilt: number;
}

/** The exact projected outline of an axis-aligned ellipsoid.

    Separated from `ball3` because it is the claim worth testing: the tests
    brute-force the ellipsoid's surface and assert every projected point lands
    inside this ellipse, with the boundary attained. */
export function ellipsoidOutline(cam: Camera, centre: Pt3, radii: Pt3 | number): Outline {
  const [a, b, c] = typeof radii === 'number' ? [radii, radii, radii] : radii;
  const s = cam.scale ?? 1;
  // Rows 0 and 1 of R·diag(a,b,c): the images of the three scaled axes.
  const cols = [
    projectDir(cam, [a, 0, 0]),
    projectDir(cam, [0, b, 0]),
    projectDir(cam, [0, 0, c]),
  ];
  let m00 = 0;
  let m01 = 0;
  let m11 = 0;
  for (const col of cols) {
    m00 += col[0] * col[0];
    m01 += col[0] * col[1];
    m11 += col[1] * col[1];
  }
  const { major, minor, tilt } = eigen2(m00, m01, m11);
  return { at: screen(cam, centre), major: major * s, minor: minor * s, tilt };
}

export function ball3(
  cam: Camera, centre: Pt3, radii: Pt3 | number, opts: { contours?: boolean } = {},
): Solid {
  const [a, b, c] = typeof radii === 'number' ? [radii, radii, radii] : radii;
  const { at, major, minor, tilt } = ellipsoidOutline(cam, centre, radii);

  const lines: string[] = [];
  if (opts.contours) {
    // The two principal SECTIONS — the ellipsoid cut by the planes holding the
    // local vertical and the line of sight. A section of an ellipsoid is an
    // ellipse, not a circle: taking a circle of the smallest radius instead
    // draws a ring that does not lie on the surface at all, which reads as a
    // lens floating inside the shape.
    for (const [u, v] of [
      [[a, 0, 0], [0, 0, c]],
      [[a, 0, 0], [0, b, 0]],
    ] as Array<[Pt3, Pt3]>) {
      const section = projectEllipse3(cam, centre, u, v);
      if (section.front && section.minor > 0.8 && !isSilhouette(section)) {
        lines.push(section.front);
      }
    }
  }

  return solidOf([{
    body: ellipsePath(at, minor, major, tilt),
    lines,
    depth: project(cam, centre)[2],
  }]);
}

/** Principal axes of the 2×2 symmetric matrix [[m00,m01],[m01,m11]]. */
function eigen2(m00: number, m01: number, m11: number): { major: number; minor: number; tilt: number } {
  const half = (m00 + m11) / 2;
  const diff = (m00 - m11) / 2;
  const root = Math.sqrt(diff * diff + m01 * m01);
  const major = Math.sqrt(Math.max(0, half + root));
  const minor = Math.sqrt(Math.max(0, half - root));
  // Direction of the LARGER eigenvalue, then reported as the tilt of the
  // minor axis, because ellipsePath takes rx along the tilted x.
  const angle = 0.5 * Math.atan2(2 * m01, m00 - m11);
  return { major, minor, tilt: ((angle * 180) / Math.PI) + 90 };
}

/* ── Surfaces of revolution ───────────────────────────────────────────────*/

/** A lathe: a profile revolved about an axis.

    Each cross-section is a circle whose widest projected extent is ±r
    perpendicular to the projected axis — so the silhouette is the same
    variable-width tube as a sweep, and the ends are the true elliptical
    openings rather than round caps. Bottles, cones, cylinders, vases, barrels,
    funnels, drums and wheels are all this.

    `profile` is [t, r] pairs: t is the fraction along the axis, r the radius
    there. It must be sorted by t. */
export function lathe3(
  cam: Camera, from: Pt3, to: Pt3, profile: Array<[number, number]>,
  opts: Omit<SweepOptions, 'cap'> = {},
): Solid {
  if (profile.length < 2) return solidOf([]);
  const spine = profile.map(([t]) => lerp3(from, to, t));
  const radii = profile.map(([, r]) => r);
  return sweep3(cam, spine, radii, { ...opts, cap: 'flat', split: false });
}

/** A closed sphere-swept ring — torus, wheel rim, orbit, O-ring.

    The projection of a closed sphere-sweep is an annulus: the outer boundary is
    the spine offset outward by r, the inner is the same offset inward. Where
    the tube is thicker than the projected ring is narrow, the hole closes up
    and is dropped rather than drawn inside out. */
export function ring3(
  cam: Camera, centre: Pt3, radius: number, thickness: number, normal: Pt3,
  opts: { contours?: number } = {},
): Solid {
  const n = unit(normal);
  const s = cam.scale ?? 1;
  const t = thickness * s;

  // The spine is a circle, so its projection is an exact ellipse — no sampling.
  // Growing and shrinking that ellipse's semi-axes by the tube thickness is
  // exact at all four extremes and smooth everywhere between.
  //
  // Offsetting the sampled polyline instead is what the first version did, and
  // it SCALLOPS: once the thickness exceeds the local radius of curvature the
  // per-vertex offsets cross each other and the hole comes out looking chewed.
  // The analytic form cannot do that.
  const { at, major, minor, tilt } = projectCircle(cam, centre, radius, n);

  const lines: string[] = [];
  // The hole survives only while the ring is still open enough to have one.
  if (minor - t > 1.5) lines.push(ellipsePath(at, minor - t, major - t, tilt));

  const [e1, e2] = basisOf(n);
  const midDepth = project(cam, centre)[2];
  for (let k = 0; k < (opts.contours ?? 0); k++) {
    const a = ((k + 0.5) / (opts.contours ?? 1)) * TAU;
    const at3: Pt3 = [0, 1, 2].map((d) =>
      centre[d] + radius * (Math.cos(a) * e1[d] + Math.sin(a) * e2[d])) as Pt3;
    const tan: Pt3 = [0, 1, 2].map((d) =>
      -Math.sin(a) * e1[d] + Math.cos(a) * e2[d]) as Pt3;
    const c = projectCircle(cam, at3, thickness, tan);
    // Only the NEAR half of the ring carries visible cross-contours; on the far
    // half they would be sitting behind the tube's own body.
    if (c.front && c.minor > 0.8 && !isSilhouette(c) && project(cam, at3)[2] > midDepth) {
      lines.push(c.front);
    }
  }

  return solidOf([{
    body: ellipsePath(at, minor + t, major + t, tilt),
    lines,
    depth: midDepth,
  }]);
}

const closedPath = (pts: Pt[]): string =>
  `M ${pts.map(([x, y]) => `${r2(x)} ${r2(y)}`).join(' L ')} Z`;

/** A 3D curve as a plain stroked path — surface landmarks that have no volume
    of their own: an interventricular groove, a suture, a fold, a seam. */
export function curve3(cam: Camera, pts: Pt3[]): string {
  if (pts.length < 2) return '';
  return smoothOpen(pts.map((p) => screen(cam, p)));
}

/* ── Extrusions ───────────────────────────────────────────────────────────
   Family P: the hard-edged half of the world. Cars, engines, keyboards,
   buildings, crystals, gears, bricks.

   Rendered by backface culling plus painter ordering on face centroid depth.
   For a CONVEX profile that is provably exact — every visible face is
   front-facing and no two overlap — and for an assembly the parts sort against
   each other the same way. */

/** Extrude a 2D profile (in the world z = 0 plane) along a 3D vector. */
export function prism3(
  cam: Camera, profile: Pt[], along: Pt3, opts: { at?: Pt3; smooth?: boolean } = {},
): Solid {
  if (profile.length < 3 || (along[0] === 0 && along[1] === 0 && along[2] === 0)) {
    return solidOf([]);
  }
  const [ox, oy, oz] = opts.at ?? [0, 0, 0];
  const front: Pt3[] = profile.map(([x, y]) => [x + ox, y + oy, oz]);
  const back: Pt3[] = front.map(([x, y, z]) => [x + along[0], y + along[1], z + along[2]]);

  const faces: Pt3[][] = [front, back];
  for (let i = 0; i < front.length; i++) {
    const j = (i + 1) % front.length;
    faces.push([front[i], front[j], back[j], back[i]]);
  }

  // Cull on the face's real 3D normal, oriented outward against the solid's
  // own centroid — NOT on the winding of its projection.
  //
  // The screen-space signed-area test is the same thing in principle and is
  // what this did first, but its sign depends on a y-down handedness
  // convention that is easy to get backwards and gives no visible warning when
  // you do: the caps come out right and the SIDE faces come out inverted, so a
  // box renders as three disconnected flaps around the correct front face.
  // Deriving the normal in 3D has no convention to get wrong.
  const centre = centroid3(faces.flat());
  const parts: SolidPart[] = [];
  for (const face of faces) {
    const n = outwardNormal(face, centre);
    if (projectDir(cam, n)[2] <= 0) continue; // facing away from the camera
    const flat = face.map((p) => project(cam, p));
    const pts: Pt[] = flat.map((p) => [r2(p[0]), r2(p[1])]);
    parts.push({
      body: opts.smooth ? `${smoothOpen(pts)} Z` : closedPath(pts),
      lines: [],
      depth: mean(flat.map((p) => p[2])),
    });
  }
  parts.sort((a, b) => a.depth - b.depth);
  return solidOf(parts);
}

/** Newell's normal for a polygon, flipped to point away from `away`. */
function outwardNormal(face: Pt3[], away: Pt3): Pt3 {
  let nx = 0;
  let ny = 0;
  let nz = 0;
  for (let i = 0; i < face.length; i++) {
    const a = face[i];
    const b = face[(i + 1) % face.length];
    nx += (a[1] - b[1]) * (a[2] + b[2]);
    ny += (a[2] - b[2]) * (a[0] + b[0]);
    nz += (a[0] - b[0]) * (a[1] + b[1]);
  }
  const c = centroid3(face);
  const outward = (c[0] - away[0]) * nx + (c[1] - away[1]) * ny + (c[2] - away[2]) * nz;
  const sign = outward < 0 ? -1 : 1;
  return unit([nx * sign, ny * sign, nz * sign]);
}

const centroid3 = (pts: Pt3[]): Pt3 => [
  mean(pts.map((p) => p[0])), mean(pts.map((p) => p[1])), mean(pts.map((p) => p[2])),
];

/** An axis-aligned box, as a prism of its own rectangle. */
export function box3(cam: Camera, at: Pt3, size: Pt3): Solid {
  const [w, h, d] = size;
  return prism3(cam, [[0, 0], [w, 0], [w, h], [0, h]], [0, 0, d], { at });
}

/* ── Small vector helpers ─────────────────────────────────────────────────*/

export function unit([x, y, z]: Pt3): Pt3 {
  const l = Math.hypot(x, y, z) || 1;
  return [x / l, y / l, z / l];
}

export const lerp3 = (a: Pt3, b: Pt3, t: number): Pt3 =>
  [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];

export function cross3(a: Pt3, b: Pt3): Pt3 {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

/** Any orthonormal pair spanning the plane with the given unit normal. */
export function basisOf(n: Pt3): [Pt3, Pt3] {
  const helper: Pt3 = Math.abs(n[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
  const e1 = unit(cross3(n, helper));
  return [e1, unit(cross3(n, e1))];
}

/** Sample a smooth 3D spine through waypoints — the usual way to author one. */
export function spline3(waypoints: Pt3[], samples = 24): Pt3[] {
  if (waypoints.length < 2) return waypoints.slice();
  const out: Pt3[] = [];
  const at = (i: number) => waypoints[Math.max(0, Math.min(waypoints.length - 1, i))];
  const segs = waypoints.length - 1;
  for (let k = 0; k <= samples; k++) {
    const g = (k / samples) * segs;
    const i = Math.min(segs - 1, Math.floor(g));
    const t = g - i;
    const p0 = at(i - 1);
    const p1 = at(i);
    const p2 = at(i + 1);
    const p3 = at(i + 2);
    const c: Pt3 = [0, 0, 0];
    for (let d = 0; d < 3; d++) {
      const m1 = (p2[d] - p0[d]) / 2;
      const m2 = (p3[d] - p1[d]) / 2;
      c[d] = (2 * t ** 3 - 3 * t ** 2 + 1) * p1[d]
        + (t ** 3 - 2 * t ** 2 + t) * m1
        + (-2 * t ** 3 + 3 * t ** 2) * p2[d]
        + (t ** 3 - t ** 2) * m2;
    }
    out.push(c);
  }
  return out;
}

/** Radii tapering smoothly between two values along a spine. */
export const taper = (count: number, from: number, to: number): number[] =>
  Array.from({ length: count }, (_, i) => from + (to - from) * (count < 2 ? 0 : i / (count - 1)));

const arcLength = (pts: Pt[]): number => {
  let d = 0;
  for (let i = 1; i < pts.length; i++) d += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
  return d;
};

export const scale3 = (v: Pt3, k: number): Pt3 => [v[0] * k, v[1] * k, v[2] * k];

const mean = (xs: number[]): number => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0);
const range = (a: number, b: number): [number, number] => [a, b];
