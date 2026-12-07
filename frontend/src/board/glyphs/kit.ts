/* Drawing kit for stock glyphs.

   Glyphs are hand-authored pictures of real objects. The AI never writes their
   geometry — it only names one and says which parts to label — so everything in
   here is deterministic, testable, and identical on every render.

   The helpers exist because raw bezier strings are unreadable and unreviewable.
   Authoring a glyph should read like describing a shape ("a lobe here, a tube
   along these points"), not like typing control points. */

export type Pt = [number, number];

const r = (n: number) => Math.round(n * 100) / 100;

/* ── Curves ───────────────────────────────────────────────────────────────
   Catmull-Rom splines: the curve passes THROUGH every point given, so a glyph
   author places points on the outline they want and gets a smooth organic
   shape. Converted to cubic beziers because SVG has no spline primitive. */

function bezierThrough(pts: Pt[], closed: boolean): string {
  const n = pts.length;
  if (n < 2) return '';
  const at = (i: number): Pt =>
    closed ? pts[((i % n) + n) % n] : pts[Math.max(0, Math.min(n - 1, i))];

  const out: string[] = [`M ${r(pts[0][0])} ${r(pts[0][1])}`];
  const last = closed ? n : n - 1;
  for (let i = 0; i < last; i++) {
    const p0 = at(i - 1);
    const p1 = at(i);
    const p2 = at(i + 1);
    const p3 = at(i + 2);
    const c1x = p1[0] + (p2[0] - p0[0]) / 6;
    const c1y = p1[1] + (p2[1] - p0[1]) / 6;
    const c2x = p2[0] - (p3[0] - p1[0]) / 6;
    const c2y = p2[1] - (p3[1] - p1[1]) / 6;
    out.push(`C ${r(c1x)} ${r(c1y)} ${r(c2x)} ${r(c2y)} ${r(p2[0])} ${r(p2[1])}`);
  }
  if (closed) out.push('Z');
  return out.join(' ');
}

/** Smooth closed outline through every point. */
export const smoothClosed = (pts: Pt[]): string => bezierThrough(pts, true);

/** Smooth open curve through every point. */
export const smoothOpen = (pts: Pt[]): string => bezierThrough(pts, false);

/** Straight closed polygon. */
export function polygon(pts: Pt[]): string {
  if (!pts.length) return '';
  return `M ${pts.map(([x, y]) => `${r(x)} ${r(y)}`).join(' L ')} Z`;
}

/* ── Shapes ───────────────────────────────────────────────────────────────*/

const K = 0.5523; // circular arc → cubic bezier constant

/** An irregular closed blob with independent radii per side.

    The workhorse for anything organic — chambers, cells, organs, leaves.
    Equal radii give a true ellipse; unequal ones give an asymmetric bulge
    that reads as hand-drawn rather than geometric. */
export function lobe(cx: number, cy: number, rT: number, rR: number, rB: number, rL: number): string {
  const t = cy - rT;
  const b = cy + rB;
  const l = cx - rL;
  const rt = cx + rR;
  return [
    `M ${r(cx)} ${r(t)}`,
    `C ${r(cx + rR * K)} ${r(t)} ${r(rt)} ${r(cy - rT * K)} ${r(rt)} ${r(cy)}`,
    `C ${r(rt)} ${r(cy + rB * K)} ${r(cx + rR * K)} ${r(b)} ${r(cx)} ${r(b)}`,
    `C ${r(cx - rL * K)} ${r(b)} ${r(l)} ${r(cy + rB * K)} ${r(l)} ${r(cy)}`,
    `C ${r(l)} ${r(cy - rT * K)} ${r(cx - rL * K)} ${r(t)} ${r(cx)} ${r(t)}`,
    'Z',
  ].join(' ');
}

/** Unit normals along a centreline, averaged at interior points. */
function normalsOf(pts: Pt[]): Pt[] {
  return pts.map((_, i) => {
    const a = pts[Math.max(0, i - 1)];
    const b = pts[Math.min(pts.length - 1, i + 1)];
    const dx = b[0] - a[0];
    const dy = b[1] - a[1];
    const len = Math.hypot(dx, dy) || 1;
    return [-dy / len, dx / len] as Pt;
  });
}

/** A closed tube of constant `width` following a centreline.

    The two sides are smoothed independently and joined by semicircular caps.

    Smoothing the whole offset ring instead — which is what this did first —
    splines ACROSS the cap, where Catmull-Rom's control point is one sixth of
    the distance to the far neighbour. On a long two-point tube that neighbour
    is the other end, so a 400px tube bulged 66px past each cap and was deleted
    by the containment check. Dense centrelines hid it; the first synthesised
    glyph that drew a full-width shaft in two points did not. An arc cap is
    bounded by the radius by construction. */
export function tube(centre: Pt[], width: number): string {
  return tubeR(centre, centre.map(() => width / 2));
}

/** A tube whose radius varies along the centreline.

    Same construction as `tube`, per-point. This is what makes the 2D kit a
    correct 3D silhouette renderer: under orthographic projection a sphere-swept
    volume projects exactly to the variable-width tube of its projected spine
    (see kit3.ts), and real vessels, limbs and vases all taper. */
export function tubeR(centre: Pt[], radii: number[]): string {
  if (centre.length < 2 || radii.length !== centre.length) return '';
  const n = normalsOf(centre);
  const left: Pt[] = centre.map((p, i) => [r(p[0] + n[i][0] * radii[i]), r(p[1] + n[i][1] * radii[i])]);
  const right: Pt[] = centre.map((p, i) => [r(p[0] - n[i][0] * radii[i]), r(p[1] - n[i][1] * radii[i])]);
  const back = right.slice().reverse();
  // sweep 0: with `left` offset along +normal, the outward bulge runs
  // counter-clockwise in the board's y-down space. sweep 1 curves the cap
  // INWARD and notches every vessel end into a fishtail.
  const cap = ([x, y]: Pt, rad: number) => `A ${r(rad)} ${r(rad)} 0 0 0 ${x} ${y}`;
  // Drop the second run's "M x y" so it continues the same subpath.
  const returnLeg = smoothOpen(back).replace(/^M[^C]*/, '');
  const last = radii[radii.length - 1];
  return `${smoothOpen(left)} ${cap(back[0], last)}${returnLeg} ${cap(left[0], radii[0])} Z`;
}

/** A pie slice from `a0` to `a1`, degrees, 0 = 12 o'clock, clockwise. */
export function wedge(cx: number, cy: number, radius: number, a0: number, a1: number): string {
  const p = (deg: number): Pt => {
    const rad = ((deg - 90) * Math.PI) / 180;
    return [cx + radius * Math.cos(rad), cy + radius * Math.sin(rad)];
  };
  const s = p(a0);
  const e = p(a1);
  const large = Math.abs(a1 - a0) > 180 ? 1 : 0;
  return `M ${r(cx)} ${r(cy)} L ${r(s[0])} ${r(s[1])} A ${r(radius)} ${r(radius)} 0 ${large} 1 ${r(e[0])} ${r(e[1])} Z`;
}

/** Point on a circle, degrees, 0 = 12 o'clock, clockwise. Useful for anchors. */
export function onCircle(cx: number, cy: number, radius: number, deg: number): Pt {
  const rad = ((deg - 90) * Math.PI) / 180;
  return [r(cx + radius * Math.cos(rad)), r(cy + radius * Math.sin(rad))];
}

/** Push a closed ring outward from its centroid.

    Lets a glyph author define ONE boundary and derive a wall of real thickness
    from it — the inner ring bounds the chambers, the outer ring is the muscle
    around them, and the two can never drift apart. */
export function expandRing(pts: Pt[], distance: number): Pt[] {
  const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length;
  const cy = pts.reduce((s, p) => s + p[1], 0) / pts.length;
  return pts.map(([x, y]) => {
    const dx = x - cx;
    const dy = y - cy;
    const len = Math.hypot(dx, dy) || 1;
    return [r(x + (dx / len) * distance), r(y + (dy / len) * distance)] as Pt;
  });
}

/** Points along a sine wave. The basis for helices, waves and membranes. */
export function sinePoints(
  x0: number, x1: number, y: number, amp: number, cycles: number, steps = 48, phase = 0,
): Pt[] {
  const out: Pt[] = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    out.push([r(x0 + (x1 - x0) * t), r(y + amp * Math.sin(phase + t * cycles * 2 * Math.PI))]);
  }
  return out;
}

/** A sawtooth run — resistors, mountains, cristae. */
export function zigzag(x0: number, x1: number, y: number, amp: number, teeth: number): string {
  const step = (x1 - x0) / (teeth * 2);
  const pts: Pt[] = [[x0, y]];
  for (let i = 1; i <= teeth * 2; i++) {
    pts.push([r(x0 + step * i), r(y + (i % 2 ? -amp : amp))]);
  }
  pts.push([x1, y]);
  return `M ${pts.map(([x, py]) => `${x} ${py}`).join(' L ')}`;
}

/** An open arc of a circle, degrees, 0 = 12 o'clock, clockwise. */
export function arc(cx: number, cy: number, radius: number, a0: number, a1: number): string {
  const s = onCircle(cx, cy, radius, a0);
  const e = onCircle(cx, cy, radius, a1);
  const large = Math.abs(a1 - a0) > 180 ? 1 : 0;
  const sweep = a1 > a0 ? 1 : 0;
  return `M ${s[0]} ${s[1]} A ${r(radius)} ${r(radius)} 0 ${large} ${sweep} ${e[0]} ${e[1]}`;
}

/** Evenly spaced points along a line — electrons on a shell, rungs on a helix. */
export function spread(a: Pt, b: Pt, count: number): Pt[] {
  if (count < 2) return [a];
  return Array.from({ length: count }, (_, i) => {
    const t = i / (count - 1);
    return [r(a[0] + (b[0] - a[0]) * t), r(a[1] + (b[1] - a[1]) * t)] as Pt;
  });
}

/** Vertices of a regular polygon, first vertex `rotDeg` from 12 o'clock.

    Benzene rings, crystal cells, capsids, nuts and bolts, dice — anything whose
    identity IS its regularity. Hand-typing six hexagon corners is where sign
    errors live, and a hexagon that is 2px off reads as a mistake rather than a
    molecule. */
export function regularPoints(
  cx: number, cy: number, radius: number, sides: number, rotDeg = 0,
): Pt[] {
  return Array.from({ length: Math.max(3, sides) }, (_, i) =>
    onCircle(cx, cy, radius, rotDeg + (360 * i) / Math.max(3, sides)));
}

/** Points along an Archimedean spiral, `rFrom` outward to `rTo`.

    A cochlea, a sweat gland, a shell, a clock spring, a galaxy arm. Sampled
    densely enough that smoothOpen cannot overshoot: a spiral's curvature is
    highest at the tight end, which is exactly where a sparse spline blows out
    past the centre. */
export function spiralPoints(
  cx: number, cy: number, rFrom: number, rTo: number, turns: number,
  steps = 72, rotDeg = 0,
): Pt[] {
  return Array.from({ length: steps + 1 }, (_, i) => {
    const t = i / steps;
    return onCircle(cx, cy, rFrom + (rTo - rFrom) * t, rotDeg + turns * 360 * t);
  });
}
