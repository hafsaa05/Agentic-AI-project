/* The Board Contract — the invariants a compiled diagram must satisfy before
   it is allowed onto the board, checked in code rather than hoped for.

   Every defect this exists to catch was seen on a real lesson: a bezier that
   left its box and scribbled across the board, a label centered so near the
   left edge that half of it hung outside, two labels stamped on the same spot,
   and text wider than the box it was supposedly inside.

   The typed compilers compute geometry from measured text, so for them these
   assertions should be unreachable — that is exactly why the test suite runs
   the whole gallery through `auditDiagram` and demands an empty result. The
   `figure` kind still carries model-authored primitives, so there the audit is
   a live guard rather than a regression test. */

import type { DrawCommand } from '../../types/lesson';
import { measureTextWidth, BOARD_DISPLAY_STACK } from '../measure';
import type { CompiledDiagram } from './contract';

export type ViolationCode =
  | 'containment' // I1 — a primitive leaves the diagram's own box
  | 'text-overlap' // I2 — two labels occupy the same pixels
  | 'text-in-shape' // I3 — text wider than the shape it sits in
  | 'legibility' // I5 — a font too small to read after scaling
  | 'degenerate'; // I6 — a stroke with no length, drawn as nothing

export interface Violation {
  code: ViolationCode;
  detail: string;
  index: number;
}

export interface Box {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

/** Stroke width can push a shape a hair past its box; that is not a defect. */
const EDGE_TOLERANCE = 2.5;
/** Required clear space on each side of text inside a shape. */
const SHAPE_PADDING = 6;
/** Smallest font the board renders legibly at scale 1. */
const MIN_FONT = 11;
/** Labels that merely graze each other are fine; real stacking is not. */
const OVERLAP_TOLERANCE = 1.5;

const num = (v: unknown): number => (typeof v === 'number' && Number.isFinite(v) ? v : 0);

/** Extreme points of an SVG elliptical arc, endpoints included.

    Needed because an arc bulges AWAY from the chord between its endpoints, and
    recording only the endpoint made every bulge in the glyph library invisible
    to the containment check. A loose endpoint±radius bound would instead fail
    perfectly good arcs, so this converts to centre parameterisation the way the
    SVG spec does and keeps only the axis extremes the sweep actually crosses. */
function arcExtremes(
  x0: number, y0: number, rxIn: number, ryIn: number, phiDeg: number,
  largeArc: number, sweep: number, x1: number, y1: number,
): Array<[number, number]> {
  const pts: Array<[number, number]> = [[x0, y0], [x1, y1]];
  let rx = Math.abs(rxIn);
  let ry = Math.abs(ryIn);
  if (!rx || !ry || (x0 === x1 && y0 === y1)) return pts;

  const phi = (phiDeg * Math.PI) / 180;
  const cosP = Math.cos(phi);
  const sinP = Math.sin(phi);
  const dx = (x0 - x1) / 2;
  const dy = (y0 - y1) / 2;
  const px = cosP * dx + sinP * dy;
  const py = -sinP * dx + cosP * dy;

  // Radii too small to span the chord get scaled up, per the spec.
  const lambda = (px * px) / (rx * rx) + (py * py) / (ry * ry);
  if (lambda > 1) {
    const k = Math.sqrt(lambda);
    rx *= k;
    ry *= k;
  }

  const denom = rx * rx * py * py + ry * ry * px * px;
  let factor = Math.sqrt(Math.max(0, (rx * rx * ry * ry - denom) / denom));
  if (largeArc === sweep) factor = -factor;
  const cxp = (factor * rx * py) / ry;
  const cyp = (-factor * ry * px) / rx;
  const cx = cosP * cxp - sinP * cyp + (x0 + x1) / 2;
  const cy = sinP * cxp + cosP * cyp + (y0 + y1) / 2;

  const start = Math.atan2((py - cyp) / ry, (px - cxp) / rx);
  const end = Math.atan2((-py - cyp) / ry, (-px - cxp) / rx);
  let sweepAngle = end - start;
  if (!sweep && sweepAngle > 0) sweepAngle -= 2 * Math.PI;
  if (sweep && sweepAngle < 0) sweepAngle += 2 * Math.PI;

  // Only the axis extremes the arc actually passes through can widen the box.
  const covers = (t: number): boolean => {
    let rel = t - start;
    while (rel < 0) rel += 2 * Math.PI;
    while (rel > 2 * Math.PI) rel -= 2 * Math.PI;
    return sweepAngle >= 0 ? rel <= sweepAngle : rel - 2 * Math.PI >= sweepAngle;
  };
  for (let k = 0; k < 4; k++) {
    const t = (k * Math.PI) / 2;
    if (!covers(t)) continue;
    const ex = rx * Math.cos(t);
    const ey = ry * Math.sin(t);
    pts.push([cx + cosP * ex - sinP * ey, cy + sinP * ex + cosP * ey]);
  }
  return pts;
}

/** Bounding box of a path's command list, cursor-aware so relative commands count. */
export function pathBBox(d: string): Box | null {
  const tokens = d.match(/[MmLlHhVvCcSsQqTtAaZz]|-?\d*\.?\d+(?:[eE][-+]?\d+)?/g);
  if (!tokens?.length) return null;
  const arity: Record<string, number> = { M: 2, L: 2, T: 2, H: 1, V: 1, C: 6, S: 4, Q: 4, A: 7, Z: 0 };
  const xs: number[] = [];
  const ys: number[] = [];
  let cx = 0;
  let cy = 0;
  let sx = 0;
  let sy = 0;
  let cmd = '';
  let i = 0;

  while (i < tokens.length) {
    const tok = tokens[i];
    if (/^[A-Za-z]$/.test(tok)) {
      cmd = tok;
      i += 1;
      if (cmd === 'Z' || cmd === 'z') {
        cx = sx;
        cy = sy;
        continue;
      }
    } else if (!cmd) {
      return null;
    } else if (cmd === 'M' || cmd === 'm') {
      cmd = cmd === 'M' ? 'L' : 'l'; // implicit lineto after a moveto
    }

    const upper = cmd.toUpperCase();
    const n = arity[upper];
    if (n === undefined || i + n > tokens.length) return null;
    const nums = tokens.slice(i, i + n).map(Number);
    if (nums.some((v) => !Number.isFinite(v))) return null;
    i += n;
    const rel = cmd === cmd.toLowerCase();

    if (upper === 'H') cx = rel ? cx + nums[0] : nums[0];
    else if (upper === 'V') cy = rel ? cy + nums[0] : nums[0];
    else if (upper === 'A') {
      const ex = rel ? cx + nums[5] : nums[5];
      const ey = rel ? cy + nums[6] : nums[6];
      for (const [px, py] of arcExtremes(cx, cy, nums[0], nums[1], nums[2], nums[3], nums[4], ex, ey)) {
        xs.push(px);
        ys.push(py);
      }
      cx = ex;
      cy = ey;
    } else {
      for (let p = 0; p < n; p += 2) {
        xs.push(rel ? cx + nums[p] : nums[p]);
        ys.push(rel ? cy + nums[p + 1] : nums[p + 1]);
      }
      cx = xs[xs.length - 1];
      cy = ys[ys.length - 1];
      if (upper === 'M') {
        sx = cx;
        sy = cy;
      }
    }
    xs.push(cx);
    ys.push(cy);
  }
  if (!xs.length) return null;
  return { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) };
}

/** Where a text command actually lands, honoring its anchor and baseline. */
export function textBBox(item: Extract<DrawCommand, { type: 'text' | 'annotation' }>): Box {
  const fs = num(item.fontSize) || 14;
  const anchor = 'anchor' in item ? item.anchor ?? 'middle' : 'middle';
  const stack = 'font' in item && item.font === 'display' ? BOARD_DISPLAY_STACK : undefined;
  const w = measureTextWidth(item.content, fs, 600, stack);
  const x = num(item.x);
  const x0 = anchor === 'start' ? x : anchor === 'end' ? x - w : x - w / 2;
  // y is the baseline: ascenders sit above it, descenders just below.
  return { x0, x1: x0 + w, y0: num(item.y) - fs * 0.8, y1: num(item.y) + fs * 0.25 };
}

/** Bounding box of any primitive, or null for one with no meaningful extent. */
export function itemBBox(item: DrawCommand): Box | null {
  switch (item.type) {
    case 'text':
    case 'annotation':
      return textBBox(item);
    case 'rect':
      return { x0: num(item.x), y0: num(item.y), x1: num(item.x) + num(item.w), y1: num(item.y) + num(item.h) };
    case 'circle':
      return {
        x0: num(item.cx) - num(item.r), y0: num(item.cy) - num(item.r),
        x1: num(item.cx) + num(item.r), y1: num(item.cy) + num(item.r),
      };
    case 'ellipse':
      return {
        x0: num(item.cx) - num(item.rx), y0: num(item.cy) - num(item.ry),
        x1: num(item.cx) + num(item.rx), y1: num(item.cy) + num(item.ry),
      };
    case 'line':
    case 'arrow':
      return {
        x0: Math.min(num(item.x1), num(item.x2)), y0: Math.min(num(item.y1), num(item.y2)),
        x1: Math.max(num(item.x1), num(item.x2)), y1: Math.max(num(item.y1), num(item.y2)),
      };
    case 'brace':
      return { x0: num(item.x) - 8, y0: num(item.y), x1: num(item.x) + 8, y1: num(item.y) + num(item.height) };
    case 'path':
      return pathBBox(item.d);
    default:
      return null;
  }
}

function overlaps(a: Box, b: Box, tol = 0): boolean {
  return (
    a.x0 + tol < b.x1 - tol && b.x0 + tol < a.x1 - tol && a.y0 + tol < b.y1 - tol && b.y0 + tol < a.y1 - tol
  );
}

const label = (item: DrawCommand): string =>
  item.type === 'text' || item.type === 'annotation' ? `"${item.content}"` : item.type;

/** Check a compiled diagram against the Board Contract. Empty result = clean. */
export function auditDiagram(diagram: CompiledDiagram): Violation[] {
  const out: Violation[] = [];
  const { width: W, height: H, items } = diagram;
  const texts: { box: Box; index: number; item: DrawCommand }[] = [];
  const rects: Box[] = [];

  /* `originX` shifts the whole diagram right at layout time so a compiler can
     use NEGATIVE local x — compileFigure does exactly that for its left-gutter
     labels. The legal x range is therefore [-originX, width - originX], not
     [0, width]. Getting this wrong reads every left-gutter label as an escape
     and the repair pass then deletes them. */
  const ox = diagram.originX ?? 0;
  const minX = -ox - EDGE_TOLERANCE;
  const maxX = W - ox + EDGE_TOLERANCE;

  items.forEach((item, index) => {
    const box = itemBBox(item);

    // I1 — every primitive stays inside the box the compiler declared.
    if (box) {
      if (box.x0 < minX || box.y0 < -EDGE_TOLERANCE || box.x1 > maxX || box.y1 > H + EDGE_TOLERANCE) {
        out.push({
          code: 'containment',
          index,
          detail: `${label(item)} spans (${box.x0.toFixed(1)}, ${box.y0.toFixed(1)})–(${box.x1.toFixed(1)}, ${box.y1.toFixed(1)}) outside ${(-ox).toFixed(0)}–${(W - ox).toFixed(0)} × 0–${H}`,
        });
      }
    } else if (item.type === 'path') {
      out.push({ code: 'containment', index, detail: 'path has an unparseable "d"' });
    }

    // I6 — a line or arrow with no length draws nothing and hides a layout bug.
    if ((item.type === 'line' || item.type === 'arrow') && box) {
      if (Math.abs(box.x1 - box.x0) < 0.5 && Math.abs(box.y1 - box.y0) < 0.5) {
        out.push({ code: 'degenerate', index, detail: `${item.type} has zero length` });
      }
    }

    if (item.type === 'rect' && box) rects.push(box);
    if (item.type === 'text' || item.type === 'annotation') {
      // I5 — legibility.
      const fs = num(item.fontSize) || 14;
      if (fs < MIN_FONT) {
        out.push({ code: 'legibility', index, detail: `${label(item)} is ${fs}px, below the ${MIN_FONT}px floor` });
      }
      if (box) texts.push({ box, index, item });
    }
  });

  // I2 — no two labels occupy the same pixels.
  for (let a = 0; a < texts.length; a++) {
    for (let b = a + 1; b < texts.length; b++) {
      if (overlaps(texts[a].box, texts[b].box, OVERLAP_TOLERANCE)) {
        out.push({
          code: 'text-overlap',
          index: texts[b].index,
          detail: `${label(texts[b].item)} overlaps ${label(texts[a].item)}`,
        });
      }
    }
  }

  // I3 — text sitting inside a shape must clear its walls.
  for (const { box, index, item } of texts) {
    const cx = (box.x0 + box.x1) / 2;
    const cy = (box.y0 + box.y1) / 2;
    const holder = rects
      .filter((r) => r.x0 <= cx && cx <= r.x1 && r.y0 <= cy && cy <= r.y1)
      .sort((p, q) => (p.x1 - p.x0) * (p.y1 - p.y0) - (q.x1 - q.x0) * (q.y1 - q.y0))[0];
    if (!holder) continue;
    if (box.x0 < holder.x0 + SHAPE_PADDING - 0.5 || box.x1 > holder.x1 - SHAPE_PADDING + 0.5) {
      out.push({
        code: 'text-in-shape',
        index,
        detail: `${label(item)} is ${(box.x1 - box.x0).toFixed(1)}px wide inside a ${(holder.x1 - holder.x0).toFixed(1)}px shape`,
      });
    }
  }

  return out;
}

/** Drop the primitives that break containment, keeping the rest of the picture. */
export function repairDiagram(diagram: CompiledDiagram, violations: Violation[]): CompiledDiagram {
  const doomed = new Set(violations.filter((v) => v.code === 'containment').map((v) => v.index));
  if (!doomed.size) return diagram;
  return { ...diagram, items: diagram.items.filter((_item, i) => !doomed.has(i)) };
}
