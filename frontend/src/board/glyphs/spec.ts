/* Declarative glyph specs.

   A spec is DATA — a list of shape operations drawn from the same kit the
   hand-authored glyphs use. It is what the synthesis pipeline emits, and it is
   deliberately not code: a model writing a JSON shape list can only reach the
   vocabulary defined here, so a synthesised glyph is constrained to the same
   drawing language that makes the twelve hand-authored ones look like one set.
   Nothing is evaluated, and an unknown op is a validation error rather than a
   surprise at render time.

   Shapes draw in array order, back to front — that ordering is how a glyph
   expresses depth (a vessel behind an atrium, a sheath over an axon). */

import type { DrawCommand, RoleName } from '../../types/lesson';
import { isRole, ROLES } from '../roles';
import {
  arc, lobe, polygon, smoothClosed, smoothOpen, tube, wedge, zigzag, type Pt,
} from './kit';
import type { Glyph } from './types';
import { compileMotion, partsFromShapes, type MotionSpec } from '../rigs/motionSpec';

/** `part` names the moving part a shape belongs to (see rigs/motionSpec.ts). */
type Common = { role: RoleName; fill?: boolean; w?: number; part?: string };

export type SpecShape =
  | ({ op: 'blob'; points: Pt[] } & Common)
  | ({ op: 'lobe'; at: Pt; r: [number, number, number, number] } & Common)
  | ({ op: 'tube'; points: Pt[]; width: number } & Common)
  | ({ op: 'curve'; points: Pt[] } & Common)
  | ({ op: 'poly'; points: Pt[] } & Common)
  | ({ op: 'circle'; at: Pt; r: number } & Common)
  | ({ op: 'ellipse'; at: Pt; r: [number, number] } & Common)
  | ({ op: 'rect'; at: Pt; size: [number, number]; rx?: number } & Common)
  | ({ op: 'line'; from: Pt; to: Pt; dash?: boolean } & Common)
  | ({ op: 'arrow'; from: Pt; to: Pt } & Common)
  | ({ op: 'arc'; at: Pt; r: number; deg: [number, number] } & Common)
  | ({ op: 'wedge'; at: Pt; r: number; deg: [number, number] } & Common)
  | ({ op: 'zigzag'; from: number; to: number; y: number; amp: number; teeth: number } & Common)
  | ({ op: 'dot'; at: Pt; r: number } & Common);

export interface GlyphSpec {
  name: string;
  width: number;
  height: number;
  aliases?: string[];
  defaults: string[];
  anchors: Record<string, Pt>;
  shapes: SpecShape[];
  /** Optional: how its parts move. Shapes join a part with `"part": name`. */
  motion?: MotionSpec;
}

const num = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const pt = (v: unknown): v is Pt => Array.isArray(v) && v.length === 2 && v.every(num);
const pts = (v: unknown): v is Pt[] => Array.isArray(v) && v.length >= 2 && v.every(pt);

/** Turn one spec shape into a DrawCommand, or throw with a readable reason. */
function toCommand(s: SpecShape, i: number): DrawCommand {
  const where = `shapes[${i}] op=${(s as { op: string }).op}`;
  // Name the alternatives: this error is fed straight back to whatever wrote
  // the spec, and "unknown role" alone leaves it guessing again.
  if (!isRole(s.role)) {
    throw new Error(
      `${where}: unknown role ${JSON.stringify(s.role)} — use one of: ${Object.keys(ROLES).join(', ')}`,
    );
  }
  const c = ROLES[s.role];
  const sw = num(s.w) ? s.w : 1.7;
  const paint = (d: string): DrawCommand => ({
    type: 'path', d, stroke: c.stroke, fill: s.fill ? c.fill : 'none', strokeWidth: sw,
  });

  switch (s.op) {
    case 'blob':
      if (!pts(s.points)) throw new Error(`${where}: needs >=2 points`);
      return paint(smoothClosed(s.points));
    case 'curve':
      if (!pts(s.points)) throw new Error(`${where}: needs >=2 points`);
      return { type: 'path', d: smoothOpen(s.points), stroke: c.stroke, fill: 'none', strokeWidth: sw };
    case 'poly':
      if (!pts(s.points)) throw new Error(`${where}: needs >=2 points`);
      return paint(polygon(s.points));
    case 'tube':
      if (!pts(s.points)) throw new Error(`${where}: needs >=2 points`);
      if (!num(s.width) || s.width <= 0) throw new Error(`${where}: needs a positive width`);
      return paint(tube(s.points, s.width));
    case 'lobe':
      if (!pt(s.at) || !Array.isArray(s.r) || s.r.length !== 4 || !s.r.every(num)) {
        throw new Error(`${where}: needs at:[x,y] and r:[top,right,bottom,left]`);
      }
      return paint(lobe(s.at[0], s.at[1], s.r[0], s.r[1], s.r[2], s.r[3]));
    case 'circle':
      if (!pt(s.at) || !num(s.r)) throw new Error(`${where}: needs at:[x,y] and r`);
      return {
        type: 'circle', cx: s.at[0], cy: s.at[1], r: s.r,
        stroke: c.stroke, fill: s.fill ? c.fill : 'none', strokeWidth: sw,
      };
    case 'dot':
      if (!pt(s.at) || !num(s.r)) throw new Error(`${where}: needs at:[x,y] and r`);
      return { type: 'circle', cx: s.at[0], cy: s.at[1], r: s.r, stroke: c.stroke, fill: c.stroke, strokeWidth: 1 };
    case 'ellipse':
      if (!pt(s.at) || !pt(s.r)) throw new Error(`${where}: needs at:[x,y] and r:[rx,ry]`);
      return {
        type: 'ellipse', cx: s.at[0], cy: s.at[1], rx: s.r[0], ry: s.r[1],
        stroke: c.stroke, fill: s.fill ? c.fill : 'none', strokeWidth: sw,
      };
    case 'rect':
      if (!pt(s.at) || !pt(s.size)) throw new Error(`${where}: needs at:[x,y] and size:[w,h]`);
      return {
        type: 'rect', x: s.at[0], y: s.at[1], w: s.size[0], h: s.size[1], rx: num(s.rx) ? s.rx : 4,
        stroke: c.stroke, fill: s.fill ? c.fill : 'none', strokeWidth: sw,
      };
    case 'line':
      if (!pt(s.from) || !pt(s.to)) throw new Error(`${where}: needs from and to`);
      return {
        type: 'line', x1: s.from[0], y1: s.from[1], x2: s.to[0], y2: s.to[1],
        stroke: c.stroke, strokeWidth: sw, dash: !!s.dash,
      };
    case 'arrow':
      if (!pt(s.from) || !pt(s.to)) throw new Error(`${where}: needs from and to`);
      return {
        type: 'arrow', x1: s.from[0], y1: s.from[1], x2: s.to[0], y2: s.to[1],
        stroke: c.stroke, strokeWidth: sw,
      };
    case 'arc':
      if (!pt(s.at) || !num(s.r) || !pt(s.deg)) throw new Error(`${where}: needs at, r and deg:[a0,a1]`);
      return {
        type: 'path', d: arc(s.at[0], s.at[1], s.r, s.deg[0], s.deg[1]),
        stroke: c.stroke, fill: 'none', strokeWidth: sw,
      };
    case 'wedge':
      if (!pt(s.at) || !num(s.r) || !pt(s.deg)) throw new Error(`${where}: needs at, r and deg:[a0,a1]`);
      return paint(wedge(s.at[0], s.at[1], s.r, s.deg[0], s.deg[1]));
    case 'zigzag':
      if (![s.from, s.to, s.y, s.amp, s.teeth].every(num)) throw new Error(`${where}: needs from,to,y,amp,teeth`);
      return {
        type: 'path', d: zigzag(s.from, s.to, s.y, s.amp, s.teeth),
        stroke: c.stroke, fill: 'none', strokeWidth: sw,
      };
    default:
      throw new Error(`${where}: unknown op`);
  }
}

/** Structural problems a spec can have that the geometry auditor cannot see. */
export function validateSpec(spec: GlyphSpec): string[] {
  const bad: string[] = [];
  if (!spec.name || !/^[a-z][a-z0-9_]*$/.test(spec.name)) {
    bad.push(`name must be snake_case, got ${JSON.stringify(spec.name)}`);
  }
  if (!num(spec.width) || spec.width <= 0 || spec.width > 700) bad.push('width must be 1-700');
  if (!num(spec.height) || spec.height <= 0 || spec.height > 460) bad.push('height must be 1-460');
  if (!Array.isArray(spec.shapes) || !spec.shapes.length) bad.push('shapes must be a non-empty array');

  const anchors = spec.anchors ?? {};
  if (Object.keys(anchors).length < 3) {
    bad.push('needs at least 3 anchors — a glyph nobody can label teaches nothing');
  }
  for (const [part, p] of Object.entries(anchors)) {
    if (!/^[a-z][a-z0-9_]*$/.test(part)) bad.push(`anchor ${JSON.stringify(part)} must be snake_case`);
    if (!pt(p)) {
      bad.push(`anchor ${part} must be [x,y]`);
      continue;
    }
    if (p[0] < 0 || p[0] > spec.width || p[1] < 0 || p[1] > spec.height) {
      bad.push(`anchor ${part} at ${p} is outside 0-${spec.width} x 0-${spec.height}`);
    }
  }
  for (const part of spec.defaults ?? []) {
    if (!(part in anchors)) bad.push(`defaults names ${part}, which is not an anchor`);
  }
  if (!(spec.defaults ?? []).length) bad.push('defaults must name at least one anchor');
  return bad;
}

/** Build a runnable Glyph from a spec. Throws on the first unusable shape. */
export function specToGlyph(spec: GlyphSpec): Glyph {
  const problems = validateSpec(spec);
  if (problems.length) throw new Error(`invalid spec ${spec.name}: ${problems.join('; ')}`);
  let items = spec.shapes.map(toCommand);
  let rig: Glyph['rig'];
  if (spec.motion) {
    const compiled = compileMotion(
      spec.name, items, spec.motion,
      { width: spec.width, height: spec.height, anchors: spec.anchors },
      partsFromShapes(spec.shapes),
    );
    items = compiled.items;
    rig = compiled.rig;
  }
  return {
    width: spec.width,
    height: spec.height,
    anchors: spec.anchors,
    defaults: spec.defaults,
    aliases: spec.aliases,
    rig,
    // A COPY per call. compileFigure appends its leader lines, anchor dots and
    // gutter text onto the array a glyph hands back, so returning the cached
    // one would let the first render's labels accumulate into the art itself —
    // the second lesson to use the glyph gets two sets of labels stacked on the
    // same anchors, and the third gets three. Hand-authored glyphs build a
    // fresh array every call and never saw this.
    build: () => items.slice(),
  };
}
