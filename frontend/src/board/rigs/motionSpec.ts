/* Declarative motion — how a glyph that is pure DATA gets moving parts.

   The four-stroke engine is a hand-written rig: real crank-slider maths in
   TypeScript. That cannot scale to every glyph, and it cannot reach glyphs
   synthesised AFTER a deploy, which arrive as JSON and must stay JSON (a
   model's output is never evaluated as code). So motion is data too: a short
   list of motions drawn from a fixed vocabulary, each moving one named PART.

   A part is a set of the glyph's primitives. It is written two ways:
   - inline, on a synthesised spec: each shape carries `"part": "piston"`;
   - as an overlay for art that already exists (TypeScript glyphs and shipped
     specs alike): `parts: { piston: [3, 4, 5] }`, indices into build().
   Both compile through compileMotion() into the same Rig the board already
   knows how to drive, so the animator, the `animate` directive, leader lines
   that follow moving parts and the static fallbacks all come for free.

   Every motion is periodic over the rig's cycle, so a looping glyph never
   jumps at the seam, and every unstaggered motion starts at its rest pose at
   phase 0 so the picture drawn in is the picture that starts moving. */

import type { DrawCommand } from '../../types/lesson';
import type { Pt } from '../glyphs/kit';
import { itemBBox } from '../diagrams/audit';
import { posePoint, wrap01 } from './motion';
import { registerRig } from './rigIndex';
import type { PartPose, Rig, RigPose, RigState } from './types';

export const MOTION_TYPES = [
  'rotate', 'swing', 'slide', 'travel', 'link', 'pulse', 'flow', 'flash', 'highlight', 'fade',
] as const;
export type MotionType = (typeof MOTION_TYPES)[number];

/** Motions that move geometry. A part may carry at most one. */
const TRANSFORMS: ReadonlySet<MotionType> = new Set(['rotate', 'swing', 'slide', 'travel', 'link', 'pulse']);
/** Motions that change visibility. A part may carry at most one. */
const OPACITIES: ReadonlySet<MotionType> = new Set(['flash', 'highlight', 'fade']);

export interface MotionDef {
  part: string;
  type: MotionType;
  /** rotate / swing / pulse: the point it turns or scales about. */
  pivot?: Pt;
  /** rotate: whole turns per cycle; negative turns anticlockwise. Default 1. */
  turns?: number;
  /** swing: degrees either side (default 20). pulse: scale fraction (default 0.08). */
  amp?: number;
  /** swing: degrees from the DRAWN rest to the centre of the swing. A pendulum
      drawn already displaced swings about the vertical, not about where the
      artist happened to leave it. */
  bias?: number;
  /** slide: displacement at the far end of the stroke (it slides out and back). */
  by?: Pt;
  /** travel: points the part passes through, in order. The part is carried so
      that the place it was drawn (path[0]) rides along a smooth curve through
      them. A path that ends where it starts loops; an open one runs forward
      and fades at the ends, so a thrown ball never flies backwards. */
  path?: Pt[];
  /** link: the parts its two ends are pinned to. One may be omitted for an end
      fixed to the frame (a spring between a wall and a block). */
  from?: string;
  to?: string;
  /** link: the rest positions of those two ends. Filled in from the part's
      own line when it has one. */
  a?: Pt;
  b?: Pt;
  /** flow: dash lengths travelled per cycle (whole number, default 4). */
  speed?: number;
  /** Active only while the rig is in one of these states. */
  states?: string[];
  /** 0..1 phase offset, to stagger parts that do the same thing. */
  offset?: number;
  /** Repeats per cycle (or per active state window). Default 1. */
  cycles?: number;
}

export interface MotionState {
  name: string;
  aliases?: string[];
}

export interface MotionSpec {
  /** Seconds per full cycle. Default 4. */
  period?: number;
  /** Named stages, in cycle order; each gets an equal share of the cycle. */
  states?: MotionState[];
  /** Overlay form: part name -> indices into the glyph's build() output. */
  parts?: Record<string, number[]>;
  motions: MotionDef[];
  /** Anchors that ride on a moving part. Inferred from geometry when absent. */
  anchor_parts?: Record<string, string>;
}

export const DEFAULT_PERIOD = 4;
/** Dash pattern for flow: 5 on, 7 off — one dash length is 12 units. */
const FLOW_DASH = '5 7';
const FLOW_UNIT = 12;

const num = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const isPt = (v: unknown): v is Pt => Array.isArray(v) && v.length === 2 && v.every(num);
const snake = (s: unknown): s is string => typeof s === 'string' && /^[a-z][a-z0-9_]*$/.test(s);
const whole = (v: unknown) => num(v) && Number.isInteger(v);

export interface MotionContext {
  width: number;
  height: number;
  /** How many primitives the glyph builds — overlay indices must be inside. */
  itemCount: number;
  /** Part name -> indices, after inline parts have been collected. */
  parts: Record<string, number[]>;
  anchors: Record<string, Pt>;
}

/** Everything wrong with a motion spec, as readable sentences — this list is
    fed straight back to whatever wrote the spec. Empty = valid. */
export function validateMotion(spec: MotionSpec, ctx: MotionContext): string[] {
  const bad: string[] = [];
  if (!spec || typeof spec !== 'object') return ['motion must be an object'];

  if (spec.period !== undefined && (!num(spec.period) || spec.period < 1.5 || spec.period > 12)) {
    bad.push('period must be 1.5-12 seconds');
  }

  const stateNames = new Set<string>();
  if (spec.states !== undefined) {
    if (!Array.isArray(spec.states) || spec.states.length < 2 || spec.states.length > 6) {
      bad.push('states must list 2-6 stages (or be omitted for a plain loop)');
    } else {
      const aliasSeen = new Set<string>();
      for (const s of spec.states) {
        if (!s || !snake(s.name)) { bad.push(`state name ${JSON.stringify(s?.name)} must be snake_case`); continue; }
        if (stateNames.has(s.name)) bad.push(`state ${s.name} is listed twice`);
        stateNames.add(s.name);
        for (const a of s.aliases ?? []) {
          if (!snake(a)) bad.push(`alias ${JSON.stringify(a)} of ${s.name} must be snake_case`);
          else if (aliasSeen.has(a)) bad.push(`alias ${a} is used twice`);
          aliasSeen.add(a);
        }
      }
      for (const s of spec.states) for (const a of s?.aliases ?? []) {
        if (stateNames.has(a)) bad.push(`alias ${a} is also a state name`);
      }
    }
  }

  const owner = new Map<number, string>();
  for (const [part, idx] of Object.entries(ctx.parts)) {
    if (!snake(part)) bad.push(`part ${JSON.stringify(part)} must be snake_case`);
    if (!Array.isArray(idx) || !idx.length) { bad.push(`part ${part} has no shapes`); continue; }
    for (const i of idx) {
      if (!whole(i) || i < 0 || i >= ctx.itemCount) {
        bad.push(`part ${part} names shape ${i}, but shapes run 0-${ctx.itemCount - 1}`);
      } else if (owner.has(i) && owner.get(i) !== part) {
        bad.push(`shape ${i} is in both ${owner.get(i)} and ${part} — a shape can move only one way`);
      } else owner.set(i, part);
    }
  }

  if (!Array.isArray(spec.motions) || !spec.motions.length) {
    bad.push('motions must be a non-empty array — an animated glyph has to move');
    return bad;
  }
  if (spec.motions.length > 24) bad.push('at most 24 motions');

  const span = Math.max(ctx.width, ctx.height);
  const perPart = new Map<string, { t: number; o: number; f: number }>();
  spec.motions.forEach((m, i) => {
    const where = `motions[${i}]`;
    if (!m || typeof m !== 'object') { bad.push(`${where} must be an object`); return; }
    if (!(MOTION_TYPES as readonly string[]).includes(m.type)) {
      bad.push(`${where}: unknown type ${JSON.stringify(m.type)} — use one of ${MOTION_TYPES.join(', ')}`);
      return;
    }
    if (!(m.part in ctx.parts)) {
      bad.push(`${where}: part ${JSON.stringify(m.part)} has no shapes — tag shapes with it first`);
      return;
    }
    const count = perPart.get(m.part) ?? { t: 0, o: 0, f: 0 };
    if (TRANSFORMS.has(m.type)) count.t += 1;
    else if (OPACITIES.has(m.type)) count.o += 1;
    else count.f += 1;
    perPart.set(m.part, count);

    const needsPivot = m.type === 'rotate' || m.type === 'swing' || m.type === 'pulse';
    if (needsPivot) {
      if (!isPt(m.pivot)) bad.push(`${where} (${m.type}): needs pivot:[x,y]`);
      else if (m.pivot[0] < -20 || m.pivot[0] > ctx.width + 20 || m.pivot[1] < -20 || m.pivot[1] > ctx.height + 20) {
        bad.push(`${where}: pivot ${m.pivot} is far outside the ${ctx.width}x${ctx.height} box`);
      }
    }
    if (m.type === 'rotate' && m.turns !== undefined && (!whole(m.turns) || m.turns === 0 || Math.abs(m.turns) > 4)) {
      bad.push(`${where}: turns must be a whole number from -4 to 4, not 0`);
    }
    if (m.type === 'swing' && m.amp !== undefined && (!num(m.amp) || m.amp < 0.5 || m.amp > 60)) {
      bad.push(`${where}: swing amp is degrees, 0.5-60`);
    }
    if (m.type === 'swing' && m.bias !== undefined && (!num(m.bias) || Math.abs(m.bias) > 90)) {
      bad.push(`${where}: swing bias is degrees, -90 to 90`);
    }
    if (m.type === 'pulse' && m.amp !== undefined && (!num(m.amp) || m.amp < 0.005 || m.amp > 0.3)) {
      bad.push(`${where}: pulse amp is a scale fraction, 0.005-0.3`);
    }
    if (m.type === 'slide') {
      if (!isPt(m.by)) bad.push(`${where} (slide): needs by:[dx,dy]`);
      else if (Math.hypot(m.by[0], m.by[1]) < 1) bad.push(`${where}: slide by ${m.by} is too small to see`);
      else if (Math.hypot(m.by[0], m.by[1]) > span * 0.45) bad.push(`${where}: slide by ${m.by} is longer than the drawing allows`);
    }
    if (m.type === 'travel') {
      if (!Array.isArray(m.path) || m.path.length < 2 || m.path.length > 24 || !m.path.every(isPt)) {
        bad.push(`${where} (travel): needs path:[[x,y],...] with 2-24 points, starting where the part is drawn`);
      } else if (m.path.some(([x, y]) => x < -20 || x > ctx.width + 20 || y < -20 || y > ctx.height + 20)) {
        bad.push(`${where}: travel path leaves the ${ctx.width}x${ctx.height} box`);
      } else if (pathLength(m.path) < 4) {
        bad.push(`${where}: travel path is too short to see`);
      }
    }
    if (m.type === 'link') {
      if (!m.from && !m.to) bad.push(`${where} (link): needs from and/or to, the moving parts its ends are pinned to`);
      for (const end of [m.from, m.to]) {
        if (end === undefined) continue;
        if (!(end in ctx.parts)) bad.push(`${where}: link end ${JSON.stringify(end)} is not a part`);
        else if (end === m.part) bad.push(`${where}: a link cannot be pinned to itself`);
      }
      if (!isPt(m.a) || !isPt(m.b)) bad.push(`${where} (link): needs a:[x,y] and b:[x,y], the two ends of the rod as drawn`);
      else if (Math.hypot(m.b[0] - m.a[0], m.b[1] - m.a[1]) < 4) bad.push(`${where}: link ends a and b are the same point`);
    }
    if (m.type === 'flow' && m.speed !== undefined && (!whole(m.speed) || m.speed < 1 || m.speed > 8)) {
      bad.push(`${where}: flow speed must be a whole number 1-8`);
    }
    if (m.cycles !== undefined && (!whole(m.cycles) || m.cycles < 1 || m.cycles > 6)) {
      bad.push(`${where}: cycles must be a whole number 1-6`);
    }
    if (m.offset !== undefined && (!num(m.offset) || m.offset < 0 || m.offset >= 1)) {
      bad.push(`${where}: offset must be 0 to under 1`);
    }
    if (m.states !== undefined) {
      if (!Array.isArray(m.states) || !m.states.length) bad.push(`${where}: states must be a non-empty list`);
      else for (const s of m.states) {
        if (!stateNames.has(s)) bad.push(`${where}: state ${JSON.stringify(s)} is not in the spec's states`);
      }
    }
    if (m.type === 'highlight' && !m.states?.length) {
      bad.push(`${where}: highlight needs states — it lights a part during those stages`);
    }
  });
  // A link reads its ends off other parts' poses, so those must not be links
  // themselves: one pass resolves every link, and there can be no cycles.
  const links = new Set(spec.motions.filter((m) => m?.type === 'link').map((m) => m.part));
  spec.motions.forEach((m, i) => {
    if (m?.type !== 'link') return;
    for (const end of [m.from, m.to]) {
      if (end !== undefined && end !== m.part && links.has(end)) {
        bad.push(`motions[${i}]: link end ${end} is itself a link; pin it to a part that rotates, swings, slides or travels`);
      }
    }
  });
  for (const [part, c] of perPart) {
    if (c.t > 1) bad.push(`part ${part} has ${c.t} geometry motions; it may have one (rotate, swing, slide, travel, link or pulse)`);
    if (c.o > 1) bad.push(`part ${part} has ${c.o} visibility motions; it may have one (flash, highlight or fade)`);
    if (c.f > 1) bad.push(`part ${part} has ${c.f} flow motions; it may have one`);
  }

  for (const [anchor, part] of Object.entries(spec.anchor_parts ?? {})) {
    if (!(anchor in ctx.anchors)) bad.push(`anchor_parts names anchor ${anchor}, which does not exist`);
    if (!(part in ctx.parts)) bad.push(`anchor_parts maps ${anchor} to part ${part}, which has no shapes`);
  }
  return bad;
}

/* ── Evaluation ─────────────────────────────────────────────────────────── */

function pathLength(pts: readonly Pt[]): number {
  let sum = 0;
  for (let i = 1; i < pts.length; i++) sum += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
  return sum;
}

interface Track { pts: Pt[]; at: number[]; total: number; closed: boolean }
const TRACKS = new WeakMap<object, Track>();

/** A travel path, smoothed (Catmull-Rom through every point) and measured, so
    the part moves at an even speed along a curve instead of jerking between
    corners. Built once per motion. */
function trackOf(m: MotionDef): Track {
  const hit = TRACKS.get(m);
  if (hit) return hit;
  const src = m.path ?? [[0, 0], [0, 0]];
  const first = src[0];
  const last = src[src.length - 1];
  const closed = src.length > 2 && Math.hypot(last[0] - first[0], last[1] - first[1]) < 3;
  const ring = closed ? src.slice(0, -1) : src;
  const n = ring.length;
  const get = (i: number): Pt => (closed ? ring[((i % n) + n) % n] : ring[Math.max(0, Math.min(n - 1, i))]);
  const pts: Pt[] = [];
  const segs = closed ? n : n - 1;
  for (let i = 0; i < segs; i++) {
    const [p0, p1, p2, p3] = [get(i - 1), get(i), get(i + 1), get(i + 2)];
    for (let k = 0; k < 10; k++) {
      const t = k / 10;
      const t2 = t * t;
      const t3 = t2 * t;
      const f = (a: number, b: number, c: number, d: number) =>
        0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t2 + (3 * b - a - 3 * c + d) * t3);
      pts.push([f(p0[0], p1[0], p2[0], p3[0]), f(p0[1], p1[1], p2[1], p3[1])]);
    }
  }
  pts.push(closed ? get(0) : get(n - 1));
  const at = [0];
  for (let i = 1; i < pts.length; i++) at.push(at[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const track = { pts, at, total: at[at.length - 1] || 1, closed };
  TRACKS.set(m, track);
  return track;
}

/** The point a fraction `f` (0..1) of the way along a track. */
function trackPoint(track: Track, f: number): Pt {
  const want = Math.max(0, Math.min(1, f)) * track.total;
  let lo = 0;
  let hi = track.at.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (track.at[mid] <= want) lo = mid; else hi = mid;
  }
  const span = track.at[hi] - track.at[lo] || 1;
  const t = (want - track.at[lo]) / span;
  const [a, b] = [track.pts[lo], track.pts[hi]];
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
}

/** How much of an open travel is spent fading in, and again fading out. */
const TRAVEL_FADE = 0.08;

/** Pose of a link whose ends ride on other parts: the transform that carries
    its drawn ends (a, b) onto where those parts have taken them. A rod drawn
    along an axis stretches along that axis only, so a spring lengthens
    without getting fatter. */
function linkPose(m: MotionDef, pose: RigPose): PartPose {
  const a = m.a ?? [0, 0];
  const b = m.b ?? [0, 0];
  const a2 = m.from && pose[m.from] ? posePoint(pose[m.from], a[0], a[1]) : a;
  const b2 = m.to && pose[m.to] ? posePoint(pose[m.to], b[0], b[1]) : b;
  const rest = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const now = Math.hypot(b2[0] - a2[0], b2[1] - a2[1]);
  const k = Math.max(0.05, now / rest);
  let turn = ((Math.atan2(b2[1] - a2[1], b2[0] - a2[0]) - Math.atan2(b[1] - a[1], b[0] - a[0])) * 180) / Math.PI;
  if (turn > 180) turn -= 360;
  if (turn < -180) turn += 360;
  const along = Math.abs(b[1] - a[1]) < rest * 0.09 ? 'x' : Math.abs(b[0] - a[0]) < rest * 0.09 ? 'y' : null;
  return {
    ox: a[0], oy: a[1],
    sx: along === 'y' ? 1 : k,
    sy: along === 'x' ? 1 : k,
    rot: Math.abs(turn) < 1e-6 ? 0 : turn,
    tx: a2[0] - a[0], ty: a2[1] - a[1],
  };
}

interface Window { from: number; to: number }

/** Local time of a motion at `phase`: how far through its own repeat it is,
    and whether it is running at all. */
function localTime(m: MotionDef, phase: number, windows: Record<string, Window>): { u: number; active: boolean } {
  const cycles = m.cycles ?? 1;
  if (m.states?.length) {
    for (const s of m.states) {
      const w = windows[s];
      if (w && phase >= w.from && phase < w.to) {
        return { u: ((phase - w.from) / (w.to - w.from)) * cycles, active: true };
      }
    }
    return { u: 0, active: false };
  }
  return { u: phase * cycles + (m.offset ?? 0), active: true };
}

/** One motion's contribution to its part's pose. */
function motionPose(m: MotionDef, phase: number, windows: Record<string, Window>): PartPose {
  const { u, active } = localTime(m, phase, windows);
  const f = wrap01(u);
  const wave = (1 - Math.cos(2 * Math.PI * f)) / 2; // 0 → 1 → 0, smooth at both ends
  const [ox, oy] = m.pivot ?? [0, 0];

  switch (m.type) {
    case 'rotate':
      // Whole turns per repeat, so the seam (and every inactive stretch)
      // lands on the rest orientation.
      return { rot: active ? 360 * (m.turns ?? 1) * f : 0, ox, oy };
    case 'swing': {
      const bias = m.bias ?? 0;
      return { rot: active ? bias + (m.amp ?? 20) * Math.sin(2 * Math.PI * f) : bias, ox, oy };
    }
    case 'slide': {
      const [dx, dy] = m.by ?? [0, 0];
      return active ? { tx: dx * wave, ty: dy * wave } : { tx: 0, ty: 0 };
    }
    case 'travel': {
      if (!active || !m.path?.length) return { tx: 0, ty: 0 };
      const track = trackOf(m);
      const [x, y] = trackPoint(track, f);
      const out: PartPose = { tx: x - m.path[0][0], ty: y - m.path[0][1] };
      if (!track.closed) out.opacity = Math.max(0, Math.min(1, f / TRAVEL_FADE, (1 - f) / TRAVEL_FADE));
      return out;
    }
    case 'link':
      return {}; // resolved once every other part has its pose; see compileMotion
    case 'pulse': {
      const s = active ? 1 + (m.amp ?? 0.08) * wave : 1;
      return { sx: s, sy: s, ox, oy };
    }
    case 'flow': {
      const travel = active ? -FLOW_UNIT * (m.speed ?? 4) * f : 0;
      return { dash: FLOW_DASH, dashOffset: travel, opacity: active ? 1 : 0.35 };
    }
    case 'flash':
      if (m.states?.length) return { opacity: active ? Math.sin(Math.PI * f) : 0 };
      return { opacity: 0.25 + 0.75 * wave };
    case 'highlight':
      return { opacity: active ? 1 : 0.3 };
    case 'fade':
      return { opacity: active ? 0.4 + 0.6 * (1 - wave) : 1 };
    default:
      return {};
  }
}

/** Fold one motion's pose into the part's accumulated pose. Validation allows
    one geometry, one visibility and one flow motion per part, so the fields
    they write never collide — except flow's own dimming, which a visibility
    motion overrides on purpose. */
function merge(into: PartPose, add: PartPose, type: MotionType): void {
  for (const [k, v] of Object.entries(add) as [keyof PartPose, never][]) {
    if (k === 'opacity' && type === 'flow' && into.opacity !== undefined) continue;
    (into as Record<string, unknown>)[k] = v;
  }
}

/** Give every link without drawn ends the ends of its own line. A connecting
    rod is almost always one line, and making a model repeat its coordinates
    is one more number to get wrong. */
export function fillLinkEnds(
  spec: MotionSpec, items: readonly DrawCommand[], parts: Record<string, number[]>,
): MotionSpec {
  const open = (m: MotionDef) => m?.type === 'link' && (!isPt(m.a) || !isPt(m.b));
  if (!Array.isArray(spec?.motions) || !spec.motions.some(open)) return spec;
  return {
    ...spec,
    motions: spec.motions.map((m) => {
      if (!open(m)) return m;
      for (const i of parts[m.part] ?? []) {
        const it = items[i];
        if (it && (it.type === 'line' || it.type === 'arrow')) {
          return { ...m, a: [it.x1, it.y1] as Pt, b: [it.x2, it.y2] as Pt };
        }
      }
      return m;
    }),
  };
}

/** Collect inline `part` tags from a spec's shapes into an index map. */
export function partsFromShapes(shapes: readonly { part?: unknown }[]): Record<string, number[]> {
  const out: Record<string, number[]> = {};
  shapes.forEach((s, i) => {
    if (typeof s?.part === 'string' && s.part) (out[s.part] ??= []).push(i);
  });
  return out;
}

/** Anchors sitting on a part that MOVES get their leaders to follow it. The
    smallest part whose shapes contain the anchor wins, since an anchor on a
    valve that sits inside a moving engine block belongs to the valve. */
function inferAnchorParts(
  items: readonly DrawCommand[], spec: MotionSpec, parts: Record<string, number[]>, anchors: Record<string, Pt>,
): Record<string, string> {
  const moving = new Set(spec.motions.filter((m) => TRANSFORMS.has(m.type)).map((m) => m.part));
  const out: Record<string, string> = { ...(spec.anchor_parts ?? {}) };
  for (const [anchor, [x, y]] of Object.entries(anchors)) {
    if (anchor in out) continue;
    let best: { part: string; area: number } | null = null;
    for (const part of moving) {
      for (const i of parts[part] ?? []) {
        const b = itemBBox(items[i]);
        if (!b || x < b.x0 - 4 || x > b.x1 + 4 || y < b.y0 - 4 || y > b.y1 + 4) continue;
        const area = (b.x1 - b.x0 + 1) * (b.y1 - b.y0 + 1);
        if (!best || area < best.area) best = { part, area };
      }
    }
    if (best) out[anchor] = best.part;
  }
  return out;
}

export interface CompiledMotion {
  items: DrawCommand[];
  rig: Rig;
}

/**
 * Turn a validated motion spec into tagged primitives plus a Rig. Throws with
 * every problem listed if the spec is invalid.
 */
export function compileMotion(
  name: string,
  items: readonly DrawCommand[],
  spec: MotionSpec,
  box: { width: number; height: number; anchors: Record<string, Pt> },
  inlineParts?: Record<string, number[]>,
): CompiledMotion {
  const parts = inlineParts ?? spec.parts ?? {};
  spec = fillLinkEnds(spec, items, parts);
  const problems = validateMotion(spec, {
    width: box.width, height: box.height, itemCount: items.length, parts, anchors: box.anchors,
  });
  if (problems.length) throw new Error(`invalid motion for ${name}: ${problems.join('; ')}`);

  const partOf = new Map<number, string>();
  for (const [part, idx] of Object.entries(parts)) for (const i of idx) partOf.set(i, part);
  // Only parts something actually moves get wrappers; tagging an idle part
  // would cost a DOM wrapper for nothing.
  const animated = new Set(spec.motions.map((m) => m.part));
  const tagged = items.map((item, i) => {
    const part = partOf.get(i);
    return part && animated.has(part) ? { ...item, anim: { rig: name, part } } : item;
  });

  const list = spec.states ?? [];
  const states: Record<string, RigState> = {};
  const windows: Record<string, Window> = {};
  list.forEach((s, i) => {
    const from = i / list.length;
    const to = (i + 1) / list.length;
    states[s.name] = { from, to, key: (from + to) / 2 };
    windows[s.name] = { from, to };
  });
  const stateAliases: Record<string, string> = {};
  for (const s of list) for (const a of s.aliases ?? []) stateAliases[a] = s.name;

  const motions = spec.motions.slice();
  const pose = (phase: number): RigPose => {
    const p = wrap01(phase);
    const out: RigPose = {};
    for (const m of motions) merge((out[m.part] ??= {}), motionPose(m, p, windows), m.type);
    for (const m of motions) if (m.type === 'link') merge((out[m.part] ??= {}), linkPose(m, out), m.type);
    return out;
  };

  const rig: Rig = {
    name,
    period: spec.period ?? DEFAULT_PERIOD,
    states,
    stateAliases,
    pose,
    anchorParts: inferAnchorParts(items, spec, parts, box.anchors),
  };
  registerRig(rig);
  return { items: tagged, rig };
}

/** Points whose posed positions bound a primitive under ANY rotation or
    scale. Bounding-box corners will not do: a gear's bbox corner sits r·√2
    from its centre, so a gear turning in place would be reported as leaving a
    box it never leaves. Circles and ellipses are sampled on their outline;
    paths contribute their control points, which bound a Bézier (convex hull)
    and so stay on the safe side. A path with arcs or relative commands falls
    back to bbox corners. */
export function outlinePoints(item: DrawCommand): Pt[] {
  const ring = (cx: number, cy: number, rx: number, ry: number): Pt[] =>
    Array.from({ length: 24 }, (_, k) => {
      const a = (k / 24) * 2 * Math.PI;
      return [cx + rx * Math.cos(a), cy + ry * Math.sin(a)];
    });
  const pad = (('strokeWidth' in item ? item.strokeWidth : undefined) ?? 2) / 2;
  switch (item.type) {
    case 'circle':
      return ring(item.cx, item.cy, item.r + pad, item.r + pad);
    case 'ellipse':
      return ring(item.cx, item.cy, item.rx + pad, item.ry + pad);
    case 'line':
    case 'arrow':
      return [[item.x1, item.y1], [item.x2, item.y2]];
    case 'rect':
      return [[item.x, item.y], [item.x + item.w, item.y], [item.x, item.y + item.h], [item.x + item.w, item.y + item.h]];
    case 'path':
      if (/^[\sMLCZ\d.,eE+-]*$/.test(item.d)) {
        const nums = (item.d.match(/-?\d*\.?\d+(?:e-?\d+)?/g) ?? []).map(Number);
        const pts: Pt[] = [];
        for (let k = 0; k + 1 < nums.length; k += 2) pts.push([nums[k], nums[k + 1]]);
        if (pts.length) return pts;
      }
      break;
    default:
      break;
  }
  const b = itemBBox(item);
  return b ? [[b.x0, b.y0], [b.x1, b.y0], [b.x0, b.y1], [b.x1, b.y1]] : [];
}

/** Moving primitives that leave the box at some phase — the containment audit
    for motion, which the static audit cannot see. */
export function motionEscapes(
  glyph: { width: number; height: number; build: () => DrawCommand[]; rig?: Rig },
  samples = 96,
  tolerance = 2.5,
): string[] {
  const rig = glyph.rig;
  if (!rig) return [];
  const items = glyph.build();
  const out: string[] = [];
  const seen = new Set<string>();
  for (let s = 0; s < samples; s++) {
    const phase = s / samples;
    const pose = rig.pose(phase);
    items.forEach((item, i) => {
      if (!item.anim || item.anim.follow) return;
      const p = pose[item.anim.part];
      if (!p) return;
      for (const [x, y] of outlinePoints(item)) {
        const [px, py] = posePoint(p, x, y);
        if (px < -tolerance || py < -tolerance || px > glyph.width + tolerance || py > glyph.height + tolerance) {
          const key = `${item.anim.part}#${i}`;
          if (!seen.has(key)) {
            seen.add(key);
            out.push(`part ${item.anim.part} (shape ${i}) leaves the box at phase ${phase.toFixed(2)}, reaching ${px.toFixed(0)},${py.toFixed(0)}`);
          }
          return;
        }
      }
    });
  }
  return out;
}

/* ── Repair ─────────────────────────────────────────────────────────────── */

const clampNum = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

/**
 * Mechanical fixes for a model-written motion spec, so a cheap slip costs no
 * extra model call: dangling parts and motions are dropped, a shape claimed by
 * two parts stays with the first, text never moves, numbers are clamped into
 * range, and a part with two motions of one kind keeps the first. Anything a
 * human would have to judge (a wrong pivot, the wrong physics) is left alone
 * for the checks and the critic. Returns the repaired spec and what changed.
 */
export function repairMotion(
  raw: MotionSpec, items: readonly DrawCommand[], partsIn?: Record<string, number[]>,
): { spec: MotionSpec; parts: Record<string, number[]>; notes: string[] } {
  const notes: string[] = [];
  const spec: MotionSpec = JSON.parse(JSON.stringify(raw ?? {}));
  const owner = new Map<number, string>();
  const parts: Record<string, number[]> = {};
  for (const [part, idx] of Object.entries(partsIn ?? spec.parts ?? {})) {
    if (!Array.isArray(idx)) continue;
    const key = String(part).toLowerCase().replace(/[^a-z0-9_]/g, '_').replace(/^[^a-z]+/, '') || 'part';
    const kept = idx.filter((i) => {
      if (!whole(i) || i < 0 || i >= items.length) { notes.push(`dropped shape ${i} from ${key}: no such shape`); return false; }
      if (items[i].type === 'text') { notes.push(`dropped text shape ${i} from ${key}: text never moves`); return false; }
      if (owner.has(i)) { notes.push(`shape ${i} stays in ${owner.get(i)}, not ${key}`); return false; }
      owner.set(i, key);
      return true;
    });
    if (kept.length) parts[key] = [...(parts[key] ?? []), ...kept];
  }

  if (Array.isArray(spec.motions)) spec.motions = fillLinkEnds(spec, items, parts).motions;
  const states = new Set((spec.states ?? []).map((s) => s?.name));
  const seen = new Map<string, Set<string>>();
  const kind = (t: MotionType) => (TRANSFORMS.has(t) ? 't' : OPACITIES.has(t) ? 'o' : 'f');
  spec.motions = (Array.isArray(spec.motions) ? spec.motions : []).filter((m) => {
    if (!m || !(MOTION_TYPES as readonly string[]).includes(m.type)) { notes.push(`dropped motion of unknown type ${m?.type}`); return false; }
    if (!(m.part in parts)) { notes.push(`dropped ${m.type} on ${m.part}: part has no shapes`); return false; }
    const kinds = seen.get(m.part) ?? new Set<string>();
    if (kinds.has(kind(m.type))) { notes.push(`dropped second ${m.type} on ${m.part}`); return false; }
    kinds.add(kind(m.type));
    seen.set(m.part, kinds);
    if (m.states) {
      m.states = m.states.filter((s) => states.has(s));
      if (!m.states.length) delete m.states;
    }
    if (m.type === 'highlight' && !m.states) { notes.push(`dropped highlight on ${m.part}: no valid states`); return false; }
    if (m.type === 'travel') {
      const path = Array.isArray(m.path) ? m.path.filter(isPt).slice(0, 24) : [];
      if (path.length < 2) { notes.push(`dropped travel on ${m.part}: no usable path`); return false; }
      m.path = path;
    }
    if (m.type === 'link') {
      if (m.from !== undefined && !(m.from in parts)) delete m.from;
      if (m.to !== undefined && !(m.to in parts)) delete m.to;
      if ((!m.from && !m.to) || !isPt(m.a) || !isPt(m.b)) { notes.push(`dropped link on ${m.part}: nothing to pin it to`); return false; }
    }
    if (m.type === 'rotate' && m.turns !== undefined) m.turns = Math.round(clampNum(m.turns, -4, 4)) || 1;
    if (m.type === 'swing' && num(m.amp)) m.amp = clampNum(m.amp, 2, 60);
    if (m.type === 'swing' && num(m.bias)) m.bias = clampNum(m.bias, -90, 90);
    if (m.type === 'pulse' && num(m.amp)) m.amp = clampNum(m.amp, 0.02, 0.3);
    if (m.type === 'flow' && num(m.speed)) m.speed = Math.round(clampNum(m.speed, 1, 8));
    if (num(m.cycles)) m.cycles = Math.round(clampNum(m.cycles, 1, 6));
    if (num(m.offset)) m.offset = clampNum(m.offset, 0, 0.99);
    return true;
  });
  // A link whose end lost its motion, or is pinned to another link, has
  // nothing to follow there.
  const moved = new Set(spec.motions.filter((m) => TRANSFORMS.has(m.type) && m.type !== 'link').map((m) => m.part));
  spec.motions = spec.motions.filter((m) => {
    if (m.type !== 'link') return true;
    if (m.from !== undefined && !moved.has(m.from)) delete m.from;
    if (m.to !== undefined && !moved.has(m.to)) delete m.to;
    if (m.from || m.to) return true;
    notes.push(`dropped link on ${m.part}: its ends do not move`);
    return false;
  });
  if (num(spec.period)) spec.period = clampNum(spec.period, 1.5, 12);
  // Parts nothing moves are just noise in the spec.
  const used = new Set(spec.motions.map((m) => m.part));
  for (const p of Object.keys(parts)) if (!used.has(p)) delete parts[p];
  if (spec.anchor_parts) {
    for (const [a, p] of Object.entries(spec.anchor_parts)) if (!(p in parts)) delete spec.anchor_parts[a];
  }
  spec.parts = parts;
  return { spec, parts, notes };
}

/**
 * Shrink motions that carry a part out of the box until it stays in, so an
 * over-eager amplitude is fixed instead of rejected. Each offending geometry
 * motion is scaled by 0.75 up to eight times; one that still escapes is
 * dropped. Flow, fade and the other visibility motions never move geometry
 * and are untouched.
 */
export function fitMotion(
  name: string, items: readonly DrawCommand[], spec: MotionSpec,
  box: { width: number; height: number; anchors: Record<string, Pt> },
): { spec: MotionSpec; notes: string[] } {
  const notes: string[] = [];
  const current: MotionSpec = JSON.parse(JSON.stringify(spec));
  for (let round = 0; round < 10; round++) {
    let escapes: string[];
    try {
      const { items: tagged, rig } = compileMotion(name, items, current, box);
      escapes = motionEscapes({ width: box.width, height: box.height, build: () => tagged, rig }, 48);
    } catch {
      return { spec: current, notes };
    }
    if (!escapes.length) return { spec: current, notes };
    const bad = new Set(escapes.map((e) => /^part (\S+)/.exec(e)?.[1]).filter(Boolean) as string[]);
    let changed = false;
    current.motions = current.motions.filter((m) => {
      if (!bad.has(m.part) || !TRANSFORMS.has(m.type)) return true;
      if (round >= 8) { notes.push(`dropped ${m.type} on ${m.part}: still leaves the box`); changed = true; return false; }
      if (m.type === 'swing') m.amp = (m.amp ?? 20) * 0.75;
      else if (m.type === 'pulse') m.amp = Math.max(0.005, (m.amp ?? 0.08) * 0.75);
      else if (m.type === 'slide' && m.by) m.by = [m.by[0] * 0.75, m.by[1] * 0.75];
      else if (m.type === 'link') return true; // it only follows; what it is pinned to gets shrunk
      else if (m.type === 'travel' || m.type === 'rotate') {
        notes.push(`dropped ${m.type} on ${m.part}: its sweep leaves the box`); changed = true; return false;
      }
      changed = true;
      return true;
    });
    if (!current.motions.length) return { spec: current, notes };
    if (!changed) return { spec: current, notes };
    if (round === 0) notes.push(`shrank motion of ${[...bad].join(', ')} to stay inside the box`);
  }
  return { spec: current, notes };
}
