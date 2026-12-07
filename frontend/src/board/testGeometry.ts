/* Shared geometry helpers for board/layout tests. Test-only module.

   Runs under the deterministic fallback measurer (no canvas in node), so
   every box estimate below is reproducible. */

import type { DrawCommand } from '../types/lesson';

/** Must match measure.ts FALLBACK_CHAR_W. */
export const FS_ESTIMATE = 0.52;

export interface Box {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export function textBox(cmd: Extract<DrawCommand, { type: 'text' }>): Box {
  const fs = cmd.fontSize || 20;
  const w = cmd.content.length * fs * FS_ESTIMATE;
  const x0 = cmd.anchor === 'start' ? cmd.x : cmd.anchor === 'end' ? cmd.x - w : cmd.x - w / 2;
  return { x0, y0: cmd.y - fs * 0.75, x1: x0 + w, y1: cmd.y + fs * 0.25 };
}

export function overlap(a: Box, b: Box): boolean {
  return a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
}

export function parseTransform(t: string): { tx: number; ty: number; s: number } {
  const m = /translate\(([-\d.]+) ([-\d.]+)\) scale\(([-\d.]+)\)/.exec(t);
  if (!m) throw new Error(`unparseable transform: ${t}`);
  return { tx: Number(m[1]), ty: Number(m[2]), s: Number(m[3]) };
}

/** Conservative local-coordinate bounding box of any primitive. For paths the
    box of all coordinates in `d` bounds the curve (bezier hull property). */
export function itemBox(cmd: DrawCommand): Box | null {
  switch (cmd.type) {
    case 'circle':
      return { x0: cmd.cx - cmd.r, y0: cmd.cy - cmd.r, x1: cmd.cx + cmd.r, y1: cmd.cy + cmd.r };
    case 'ellipse':
      return { x0: cmd.cx - cmd.rx, y0: cmd.cy - cmd.ry, x1: cmd.cx + cmd.rx, y1: cmd.cy + cmd.ry };
    case 'rect':
      return { x0: cmd.x, y0: cmd.y, x1: cmd.x + cmd.w, y1: cmd.y + cmd.h };
    case 'line':
    case 'arrow':
      return {
        x0: Math.min(cmd.x1, cmd.x2),
        y0: Math.min(cmd.y1, cmd.y2),
        x1: Math.max(cmd.x1, cmd.x2),
        y1: Math.max(cmd.y1, cmd.y2),
      };
    case 'text':
      return textBox(cmd);
    case 'annotation': {
      const fs = cmd.fontSize || 18;
      const w = cmd.content.length * fs * FS_ESTIMATE + 18;
      return { x0: cmd.x - w / 2, y0: cmd.y - fs, x1: cmd.x + w / 2, y1: cmd.y + fs };
    }
    case 'brace': {
      const dir = cmd.side === 'left' ? -1 : 1;
      const x1 = cmd.x + 18 * dir;
      return {
        x0: Math.min(cmd.x, x1),
        y0: cmd.y,
        x1: Math.max(cmd.x, x1),
        y1: cmd.y + cmd.height,
      };
    }
    case 'path': {
      // Walk the path per command: arcs carry rx/ry/rotation/flags before the
      // endpoint, so blind x/y alternation would misread them.
      const xs: number[] = [];
      const ys: number[] = [];
      const seg = /([MLCQTSAHVZmlcqtsahvz])([^MLCQTSAHVZmlcqtsahvz]*)/g;
      let m: RegExpExecArray | null;
      while ((m = seg.exec(cmd.d))) {
        const op = m[1].toUpperCase();
        const nums = m[2].match(/-?\d+(?:\.\d+)?/g)?.map(Number) ?? [];
        if (op === 'A') {
          for (let i = 0; i + 7 <= nums.length; i += 7) {
            xs.push(nums[i + 5]);
            ys.push(nums[i + 6]);
          }
        } else if (op === 'H') {
          xs.push(...nums);
        } else if (op === 'V') {
          ys.push(...nums);
        } else {
          for (let i = 0; i + 2 <= nums.length; i += 2) {
            xs.push(nums[i]);
            ys.push(nums[i + 1]);
          }
        }
      }
      if (!xs.length || !ys.length) return null;
      return { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) };
    }
    default:
      return null;
  }
}

interface CompiledLike {
  width: number;
  height: number;
  items: DrawCommand[];
  originX?: number;
}

/** Items outside the compiled local box `[-originX .. width-originX] × [0..height]`. */
export function boundsViolations(c: CompiledLike, tolerance = 0.5): string[] {
  const lo = -(c.originX ?? 0) - tolerance;
  const hi = c.width - (c.originX ?? 0) + tolerance;
  const out: string[] = [];
  c.items.forEach((item, i) => {
    const b = itemBox(item);
    if (!b) return;
    if (b.x0 < lo || b.x1 > hi || b.y0 < -tolerance || b.y1 > c.height + tolerance) {
      out.push(`item ${i} (${item.type}) box [${b.x0},${b.y0} → ${b.x1},${b.y1}] outside ${lo}..${hi} × 0..${c.height}`);
    }
  });
  return out;
}

/** Pairs of overlapping text boxes among the items. */
export function textOverlaps(items: DrawCommand[]): string[] {
  const texts = items
    .map((d, i) => ({ d, i }))
    .filter((e): e is { d: Extract<DrawCommand, { type: 'text' }>; i: number } => e.d.type === 'text');
  const out: string[] = [];
  for (let a = 0; a < texts.length; a++) {
    for (let b = a + 1; b < texts.length; b++) {
      if (overlap(textBox(texts[a].d), textBox(texts[b].d))) {
        out.push(`text ${texts[a].i} "${texts[a].d.content}" overlaps text ${texts[b].i} "${texts[b].d.content}"`);
      }
    }
  }
  return out;
}
