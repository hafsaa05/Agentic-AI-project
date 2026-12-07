/* Qualitative curve presets for the axes diagram kind, plus Catmull-Rom →
   cubic-bezier smoothing. All presets return normalized samples: x 0..1 left
   to right, y 0..1 with y UP (the compiler flips into plot space). */

import type { CurveShape } from '../../types/lesson';

export const CURVE_SHAPES: readonly CurveShape[] = [
  'linear-up',
  'linear-down',
  'flat',
  'exp-up',
  'exp-down',
  'saturating',
  'parabola-up',
  'parabola-down',
  's-curve',
  'sine',
  'step',
  'peak',
  'u-curve',
];

const SAMPLES = 24;

function fn(shape: CurveShape): (x: number) => number {
  switch (shape) {
    case 'linear-up':
      return (x) => x;
    case 'linear-down':
      return (x) => 1 - x;
    case 'flat':
      return () => 0.5;
    case 'exp-up':
      return (x) => (Math.exp(3 * x) - 1) / (Math.exp(3) - 1);
    case 'exp-down':
      return (x) => (Math.exp(-3 * x) - Math.exp(-3)) / (1 - Math.exp(-3));
    case 'saturating':
      return (x) => (1 - Math.exp(-3 * x)) / (1 - Math.exp(-3));
    case 'parabola-up':
      return (x) => x * x;
    case 'parabola-down':
      return (x) => 1 - x * x;
    case 's-curve': {
      const lo = 1 / (1 + Math.exp(5));
      const hi = 1 / (1 + Math.exp(-5));
      return (x) => (1 / (1 + Math.exp(-10 * (x - 0.5))) - lo) / (hi - lo);
    }
    case 'sine':
      return (x) => 0.5 + 0.5 * Math.sin(2 * Math.PI * x);
    case 'step':
      return (x) => (x < 0.5 ? 0.22 : 0.78);
    case 'peak': {
      const bell = (x: number) => Math.exp(-((x - 0.5) ** 2) / (2 * 0.16 ** 2));
      const lo = bell(0);
      return (x) => (bell(x) - lo) / (1 - lo);
    }
    case 'u-curve': {
      const bell = (x: number) => Math.exp(-((x - 0.5) ** 2) / (2 * 0.16 ** 2));
      const lo = bell(0);
      return (x) => 1 - (bell(x) - lo) / (1 - lo);
    }
  }
}

/** 24 normalized [x, y-up] samples for a preset shape. */
export function samplesFor(shape: CurveShape): [number, number][] {
  const f = fn(shape);
  const pts: [number, number][] = [];
  for (let i = 0; i < SAMPLES; i++) {
    const x = i / (SAMPLES - 1);
    const y = Math.max(0, Math.min(1, f(x)));
    pts.push([x, y]);
  }
  return pts;
}

export interface Pt {
  x: number;
  y: number;
}

/** Catmull-Rom spline through the points, emitted as an SVG cubic path. */
export function toBezierPath(pts: Pt[]): string {
  if (pts.length === 0) return '';
  const r = (n: number) => Math.round(n * 10) / 10;
  if (pts.length === 1) return `M${r(pts[0].x)} ${r(pts[0].y)}`;
  let d = `M${r(pts[0].x)} ${r(pts[0].y)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] ?? pts[i];
    const p1 = pts[i];
    const p2 = pts[i + 1];
    const p3 = pts[i + 2] ?? p2;
    const c1x = p1.x + (p2.x - p0.x) / 6;
    const c1y = p1.y + (p2.y - p0.y) / 6;
    const c2x = p2.x - (p3.x - p1.x) / 6;
    const c2y = p2.y - (p3.y - p1.y) / 6;
    d += ` C${r(c1x)} ${r(c1y)}, ${r(c2x)} ${r(c2y)}, ${r(p2.x)} ${r(p2.y)}`;
  }
  return d;
}
