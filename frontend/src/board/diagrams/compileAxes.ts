/* axes — a qualitative graph (v-t, decay, enzyme rate). The AI names the
   axes and each curve's shape; the compiler draws arrowed axes and smooth
   curves with collision-nudged end labels. */

import type { AxesCurve, CurveShape, DiagramBlock, DrawCommand, RoleName } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import { CURVE_SHAPES, samplesFor, toBezierPath, type Pt } from './curveShapes';
import { clamp, type CompiledDiagram, tagWalk, fitLabel, INK_STROKE, MUTED_STROKE, r1, roleColors } from './contract';

const MARGIN = { l: 46, r: 16, t: 16, b: 34 };
const FULL_PLOT = { w: 300, h: 190 };
const COMPACT_PLOT = { w: 220, h: 150 };
const DEFAULT_ROLES: RoleName[] = ['water', 'heat', 'plant'];

const SHAPE_SYNONYMS: Record<string, CurveShape> = {
  exponential: 'exp-up',
  growth: 'exp-up',
  decay: 'exp-down',
  sigmoid: 's-curve',
  logistic: 's-curve',
  bell: 'peak',
  parabola: 'peak',
  linear: 'linear-up',
  wave: 'sine',
  sin: 'sine',
  log: 'saturating',
  logarithmic: 'saturating',
  plateau: 'saturating',
  constant: 'flat',
};

interface Curve {
  label: string | null;
  role: string | null;
  points: [number, number][];
}

function normalizeCurve(raw: AxesCurve): Curve | null {
  if (!raw || typeof raw !== 'object') return null;
  const label = typeof raw.label === 'string' && raw.label.trim() ? fitLabel(raw.label, 20) : null;
  const role = raw.role ?? null;

  if (Array.isArray(raw.points)) {
    const pts = raw.points
      .filter((p): p is [number, number] => Array.isArray(p) && p.length >= 2)
      .map(([x, y]) => [clamp(Number(x) || 0, 0, 1), clamp(Number(y) || 0, 0, 1)] as [number, number])
      .slice(0, 12);
    if (pts.length >= 2) return { label, role, points: pts };
  }

  const rawShape = typeof raw.shape === 'string' ? raw.shape.trim().toLowerCase() : '';
  const shape = (CURVE_SHAPES as readonly string[]).includes(rawShape)
    ? (rawShape as CurveShape)
    : SHAPE_SYNONYMS[rawShape];
  if (!shape) return null;
  return { label, role, points: samplesFor(shape) };
}

export function compileAxes(block: DiagramBlock): CompiledDiagram | null {
  const curves = (block.curves ?? []).map(normalizeCurve).filter((c): c is Curve => c !== null).slice(0, 3);
  if (!curves.length) return null;

  const compact = block.placement === 'right';
  const plot = compact ? COMPACT_PLOT : FULL_PLOT;

  /* Mark labels sit under the axis at the x they mark; the axis NAME sits under
     its right-hand end. One band held both, so a mark late on the axis — "0.85,
     Thermosphere" — landed on "Altitude" with 2px of clear air between them:
     under the audit's grazing tolerance, over it to the eye. Labelled marks buy
     the name its own line, and the bottom margin to put it on. */
  const marks = (block.marks ?? [])
    .filter((m): m is NonNullable<typeof m> => !!m && typeof m === 'object')
    .slice(0, 2);
  const labelledMarks = marks.some((m) => typeof m.label === 'string' && m.label.trim());
  const marginB = labelledMarks ? MARGIN.b + 12 : MARGIN.b;
  const xNameDy = labelledMarks ? 38 : 26;

  const W = MARGIN.l + plot.w + MARGIN.r;
  const H = MARGIN.t + plot.h + marginB;
  const ox = MARGIN.l;
  const oy = MARGIN.t + plot.h; // origin (bottom-left of the plot)

  const items: DrawCommand[] = [];
  items.push({ type: 'arrow', x1: ox, y1: oy, x2: r1(ox + plot.w + 12), y2: oy, stroke: INK_STROKE, strokeWidth: 2 });
  items.push({ type: 'arrow', x1: ox, y1: oy, x2: ox, y2: r1(MARGIN.t - 10), stroke: INK_STROKE, strokeWidth: 2 });

  const yName = typeof block.y === 'string' && block.y.trim() ? fitLabel(block.y, 24) : null;
  const xName = typeof block.x === 'string' && block.x.trim() ? fitLabel(block.x, 24) : null;
  if (yName) {
    items.push({ type: 'text', x: r1(ox + 8), y: r1(MARGIN.t - 2), content: yName, color: MUTED_STROKE, fontSize: 12, anchor: 'start' });
  }
  if (xName) {
    items.push({ type: 'text', x: r1(ox + plot.w + 10), y: r1(oy + xNameDy), content: xName, color: MUTED_STROKE, fontSize: 12, anchor: 'end' });
  }

  const labelBoxes: { x0: number; x1: number; y0: number; y1: number }[] = [];
  let labelRight = 0;
  curves.forEach((curve, ci) => {
    const w0 = items.length;
    const colors = roleColors(curve.role, DEFAULT_ROLES[ci % DEFAULT_ROLES.length]);
    const pts: Pt[] = curve.points.map(([nx, ny]) => ({
      x: ox + nx * plot.w,
      y: MARGIN.t + (1 - ny) * plot.h,
    }));
    items.push({ type: 'path', d: toBezierPath(pts), stroke: colors.stroke, fill: 'none', strokeWidth: 2.25 });

    if (curve.label) {
      /* Always to the RIGHT of where the curve ends, and the box grows to make
         room. Flipping the label back over the curve when it ran past the right
         edge — the old fallback — put "Air temperature" straight across a
         descending line and the x-axis arrowhead, which is the one place on the
         plot it must not be. Widening costs the layout a little scale; writing
         a label over the curve it names costs the reader the curve. */
      const last = pts[pts.length - 1];
      const wpx = measureTextWidth(curve.label, 12, 600);
      const lx = last.x + 8;
      let ly = last.y - 6;
      for (let iter = 0; iter < 3; iter++) {
        const box = { x0: lx, x1: lx + wpx, y0: ly - 12, y1: ly + 3 };
        const hit = labelBoxes.find((b) => box.x0 < b.x1 && b.x0 < box.x1 && box.y0 < b.y1 && b.y0 < box.y1);
        if (!hit) break;
        ly = hit.y1 + 14;
      }
      // oy - 8 rather than oy - 4: the x-axis arrow runs along oy, and a label
      // resting on it reads as part of the axis.
      ly = clamp(ly, MARGIN.t + 10, oy - 8);
      labelBoxes.push({ x0: lx, x1: lx + wpx, y0: ly - 12, y1: ly + 3 });
      labelRight = Math.max(labelRight, lx + wpx);
      items.push({ type: 'text', x: r1(lx), y: r1(ly), content: curve.label, color: colors.stroke, fontSize: 12, anchor: 'start' });
    }
    tagWalk(items, w0, `m${ci}`);
  });

  for (const mark of marks) {
    const nx = clamp(Number(mark.x) || 0, 0, 1);
    const px = r1(ox + nx * plot.w);
    items.push({ type: 'line', x1: px, y1: oy, x2: px, y2: r1(MARGIN.t + 8), stroke: MUTED_STROKE, strokeWidth: 1.25, dash: true });
    if (typeof mark.label === 'string' && mark.label.trim()) {
      items.push({ type: 'text', x: px, y: r1(oy + 16), content: fitLabel(mark.label, 14), color: MUTED_STROKE, fontSize: 11 });
    }
  }

  const width = Math.max(W, labelRight + 4);
  // Two or more named curves are talked through one at a time.
  const named = curves.every((c) => c.label) && curves.length >= 2;
  return { width, height: H, items, rightEligible: compact && width <= 300, walk: named ? curves.map((c) => c.label as string) : undefined };
}
