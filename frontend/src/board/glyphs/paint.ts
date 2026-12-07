/* Paint helpers shared by every glyph.

   Twelve glyphs repeating `{type:'path', d, stroke: role.stroke, fill:
   role.fill, strokeWidth: 1.7}` is noise that hides the geometry, which is the
   only part worth reading. */

import type { DrawCommand } from '../../types/lesson';
import { ROLES } from '../roles';
import type { RoleColors } from '../roles';
import type { Pt } from './kit';
import type { Solid } from './kit3';

export const R = ROLES;
export const INK = ROLES.ink.stroke;
export const BODY = ROLES.ink.fill;

/** A closed shape with its role's soft fill. */
export const solid = (d: string, role: RoleColors, strokeWidth = 1.7): DrawCommand =>
  ({ type: 'path', d, stroke: role.stroke, fill: role.fill, strokeWidth });

/** A stroke only — arcs, spines, cristae, field lines. */
export const stroke = (d: string, role: RoleColors, strokeWidth = 1.7): DrawCommand =>
  ({ type: 'path', d, stroke: role.stroke, fill: 'none', strokeWidth });

export const dot = (cx: number, cy: number, r: number, role: RoleColors, strokeWidth = 1.4): DrawCommand =>
  ({ type: 'circle', cx, cy, r, stroke: role.stroke, fill: role.fill, strokeWidth });

/** A filled disc in the role's own stroke colour — electrons, ribosomes. */
export const pip = (cx: number, cy: number, r: number, role: RoleColors): DrawCommand =>
  ({ type: 'circle', cx, cy, r, stroke: role.stroke, fill: role.stroke, strokeWidth: 1 });

export const ring = (cx: number, cy: number, r: number, role: RoleColors, strokeWidth = 1.5): DrawCommand =>
  ({ type: 'circle', cx, cy, r, stroke: role.stroke, fill: 'none', strokeWidth });

export const oval = (cx: number, cy: number, rx: number, ry: number, role: RoleColors, strokeWidth = 1.6): DrawCommand =>
  ({ type: 'ellipse', cx, cy, rx, ry, stroke: role.stroke, fill: role.fill, strokeWidth });

export const arrow = (a: Pt, b: Pt, role: RoleColors, strokeWidth = 1.6): DrawCommand =>
  ({ type: 'arrow', x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: role.stroke, strokeWidth });

export const line = (a: Pt, b: Pt, role: RoleColors, strokeWidth = 1.5, dash = false): DrawCommand =>
  ({ type: 'line', x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: role.stroke, strokeWidth, dash });

export const box = (
  x: number, y: number, w: number, h: number, role: RoleColors, rx = 4, strokeWidth = 1.7,
): DrawCommand => ({ type: 'rect', x, y, w, h, rx, stroke: role.stroke, fill: role.fill, strokeWidth });

/* ── Depth ────────────────────────────────────────────────────────────────*/

/** The soft warm grey a shape casts on whatever is behind it. Dark enough to
    read on cream, light enough that the ink outline still dominates. */
export const SHADOW = '#C9BFAE';

/** Put a shadow under every filled shape.

    The cheapest depth there is: an offset copy of each filled path, drawn
    immediately BEFORE the shape it belongs to. Because it goes before, the
    shape covers its own shadow and the shadow falls on whatever was already
    drawn — so a chamber's shadow lands on the muscle behind it and the chamber
    reads as recessed, for one extra primitive.

    Only FILLED shapes cast: an unfilled contour, an arrow or a label has no
    surface to lift off the page, and shadowing them just smudges the drawing.

    A generic INNER shading pass was tried alongside this and does not work — a
    crescent derived from a shape's bounding box falls outside anything that is
    not roughly elliptical, and scribbles across the picture. Inner shading
    needs to know the real surface, which is what kit3 has and a flat glyph
    does not. */
export function shadowPass(items: DrawCommand[], dx = 2.5, dy = 3.2): DrawCommand[] {
  const out: DrawCommand[] = [];
  for (const cmd of items) {
    const fill = (cmd as { fill?: string }).fill;
    if (fill && fill !== 'none') {
      out.push({
        ...cmd,
        stroke: SHADOW,
        fill: SHADOW,
        strokeWidth: 1,
        transform: `translate(${dx} ${dy})`,
      } as DrawCommand);
    }
    out.push(cmd);
  }
  return out;
}

/* ── 3D ───────────────────────────────────────────────────────────────────
   kit3 returns geometry only, so colour is applied here — same split as the
   2D helpers above. A Solid's parts arrive already ordered back to front. */

/** One solid: each part's filled body, then its form lines on top of it.

    Lines are drawn per part rather than all at the end, because a nearer part's
    fill has to cover the farther part's contours. Batching every line last
    would print the far side's form lines straight over the near side. */
export function paint3(
  solid: Solid,
  role: RoleColors,
  opts: { fill?: boolean; strokeWidth?: number; lineWidth?: number; lineRole?: RoleColors } = {},
): DrawCommand[] {
  const sw = opts.strokeWidth ?? 1.7;
  const lw = opts.lineWidth ?? 1;
  const lineStroke = (opts.lineRole ?? role).stroke;
  const out: DrawCommand[] = [];
  for (const part of solid.parts) {
    out.push({
      type: 'path',
      d: part.body,
      stroke: role.stroke,
      fill: opts.fill === false ? 'none' : role.fill,
      strokeWidth: sw,
    });
    for (const d of part.lines) {
      out.push({ type: 'path', d, stroke: lineStroke, fill: 'none', strokeWidth: lw });
    }
  }
  return out;
}

export interface SceneEntry {
  solid: Solid;
  role: RoleColors;
  fill?: boolean;
  strokeWidth?: number;
  lineWidth?: number;
  lineRole?: RoleColors;
}

/** Several solids, ordered back to front by their own depth.

    This is the whole of hidden-surface removal for a glyph: a nearer solid's
    fill covers the farther one. `after` pins a solid to the front regardless of
    depth, for the rare case where the anatomy reads better than the geometry —
    a cutaway face, or a vessel that must stay visible where it enters. */
export function scene3(entries: Array<SceneEntry & { after?: boolean }>): DrawCommand[] {
  const ordered = entries
    .map((e, i) => ({ e, i }))
    .sort((a, b) => {
      if (!!a.e.after !== !!b.e.after) return a.e.after ? 1 : -1;
      return a.e.solid.depth - b.e.solid.depth || a.i - b.i;
    })
    .map(({ e }) => e);
  return ordered.flatMap((e) => paint3(e.solid, e.role, e));
}
