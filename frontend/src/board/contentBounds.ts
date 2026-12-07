/* What a scene actually inks, as a box in board (viewBox) units.
 *
 * The board is authored inside a fixed 780×680 frame, but almost no scene
 * fills it — text flows from the top and stops wherever the content ends. That
 * unused strip is why board type reads small: the SVG is fitted to the WHOLE
 * frame, so the empty half of it eats screen the words could have had.
 *
 * Measuring the content lets ChalkboardCanvas frame the words instead of the
 * frame. Every box here is computed the same way the renderer draws the
 * command (same measurer, same font stack, same weights), and anything this
 * module cannot bound with certainty returns null — the caller then falls back
 * to the full board, so an unknown shape can never be cropped off the screen.
 */
import type { DrawCommand } from '../types/lesson';
import { BOARD_DISPLAY_STACK, measureTextWidth } from './measure';

export interface Bounds {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

/** The only transform the layout engine emits: one translate, then one scale. */
const TRANSFORM_RE =
  /^translate\(\s*(-?\d+(?:\.\d+)?)[\s,]+(-?\d+(?:\.\d+)?)\s*\)\s*scale\(\s*(-?\d+(?:\.\d+)?)\s*\)$/;

/** Path data this module can bound: absolute commands only. A relative command
 *  would need a running pen position, so those are reported as unbounded. */
const PATH_SEG = /([MLCQTSAHVZ])([^MLCQTSAHVZ]*)/g;
const RELATIVE_CMD = /[mlcqtsahv]/;
const NUMBER = /-?\d+(?:\.\d+)?/g;

/** Ascent above the baseline, as a fraction of font size. */
const ASCENT = 0.82;
/** Descent below the baseline. */
const DESCENT = 0.28;

function box(x0: number, y0: number, x1: number, y1: number): Bounds {
  return { x0: Math.min(x0, x1), y0: Math.min(y0, y1), x1: Math.max(x0, x1), y1: Math.max(y0, y1) };
}

function textBounds(
  x: number,
  y: number,
  content: string,
  fontSize: number,
  anchor: 'start' | 'middle' | 'end',
  display: boolean,
): Bounds {
  const w = measureTextWidth(
    content,
    fontSize,
    display ? 700 : 500,
    display ? BOARD_DISPLAY_STACK : undefined,
  );
  const x0 = anchor === 'start' ? x : anchor === 'end' ? x - w : x - w / 2;
  return box(x0, y - fontSize * ASCENT, x0 + w, y + fontSize * DESCENT);
}

/** Box of one command in its own coordinates, or null when it cannot be bounded. */
function localBounds(cmd: DrawCommand): Bounds | null {
  switch (cmd.type) {
    case 'circle':
      return box(cmd.cx - cmd.r, cmd.cy - cmd.r, cmd.cx + cmd.r, cmd.cy + cmd.r);
    case 'ellipse':
      return box(cmd.cx - cmd.rx, cmd.cy - cmd.ry, cmd.cx + cmd.rx, cmd.cy + cmd.ry);
    case 'rect':
      return box(cmd.x, cmd.y, cmd.x + cmd.w, cmd.y + cmd.h);
    case 'line':
    case 'arrow':
      return box(cmd.x1, cmd.y1, cmd.x2, cmd.y2);
    case 'text':
      return textBounds(
        cmd.x,
        cmd.y,
        cmd.content ?? '',
        cmd.fontSize || 20,
        cmd.anchor || 'middle',
        cmd.font === 'display',
      );
    case 'annotation': {
      // Mirrors the pill AnimAnnotation draws around the label.
      const fs = cmd.fontSize || 18;
      const w = measureTextWidth(cmd.content ?? '', fs, 600) + 18;
      const h = fs + 18;
      return box(cmd.x - w / 2, cmd.y - h / 2, cmd.x + w / 2, cmd.y + h / 2);
    }
    case 'brace': {
      const dir = cmd.side === 'left' ? -1 : 1;
      const b = box(cmd.x, cmd.y, cmd.x + 18 * dir, cmd.y + cmd.height);
      if (!cmd.label) return b;
      const lw = measureTextWidth(cmd.label, 16, 600);
      const lx = cmd.x + 24 * dir;
      const label = box(
        dir < 0 ? lx - lw : lx,
        cmd.y + cmd.height / 2 - 16,
        dir < 0 ? lx : lx + lw,
        cmd.y + cmd.height / 2 + 8,
      );
      return box(
        Math.min(b.x0, label.x0),
        Math.min(b.y0, label.y0),
        Math.max(b.x1, label.x1),
        Math.max(b.y1, label.y1),
      );
    }
    case 'path': {
      const d = cmd.d;
      if (!d || RELATIVE_CMD.test(d)) return null;
      const xs: number[] = [];
      const ys: number[] = [];
      PATH_SEG.lastIndex = 0;
      let m: RegExpExecArray | null;
      while ((m = PATH_SEG.exec(d))) {
        const op = m[1];
        const nums = m[2].match(NUMBER)?.map(Number) ?? [];
        if (op === 'A') {
          // rx ry rotation large sweep x y — only the endpoint is a coordinate.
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
      // Control points bound their curve (bezier hull), so this is never tight
      // but never short either — exactly the direction a crop wants to err in.
      return box(Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys));
    }
    default:
      return null;
  }
}

/**
 * Union box of every command, or null when any of them cannot be bounded (an
 * unreadable transform, a relative path). Null means "frame the whole board".
 */
export function contentBounds(draws: DrawCommand[]): Bounds | null {
  let out: Bounds | null = null;
  for (const cmd of draws) {
    if (!cmd || !cmd.type) continue;
    let b = localBounds(cmd);
    if (!b) return null;
    if (cmd.transform) {
      const t = TRANSFORM_RE.exec(cmd.transform.trim());
      if (!t) return null;
      const tx = Number(t[1]);
      const ty = Number(t[2]);
      const s = Number(t[3]);
      if (!Number.isFinite(tx) || !Number.isFinite(ty) || !Number.isFinite(s)) return null;
      b = box(tx + b.x0 * s, ty + b.y0 * s, tx + b.x1 * s, ty + b.y1 * s);
    }
    if (!Number.isFinite(b.x0) || !Number.isFinite(b.y0) || !Number.isFinite(b.x1) || !Number.isFinite(b.y1)) {
      return null;
    }
    out = out
      ? box(Math.min(out.x0, b.x0), Math.min(out.y0, b.y0), Math.max(out.x1, b.x1), Math.max(out.y1, b.y1))
      : b;
  }
  return out;
}
