/* matrix — a 2×2 quadrant grid (SWOT, risk matrix, BCG, Eisenhower). The two
   axes name what increases to the right and what increases upward; quadrants
   arrive in reading order TL, TR, BL, BR. Cells are a fixed grid, so the only
   thing that can vary is how much text fits — which the compiler enforces. */

import type { DiagramBlock, DrawCommand, MatrixQuadrant, RoleName } from '../../types/lesson';

import { type CompiledDiagram, tagWalk, fitText, INK_STROKE, MUTED_STROKE, r1, roleColors } from './contract';

const CELL_W = 168;
const CELL_H = 92;
const AXIS_PAD = 26; // gutter for the y-axis name and the up arrow
const AXIS_FOOT = 24; // gutter under the grid for the x-axis name
const TITLE_FS = 13.5;
const NOTE_FS = 11;

interface Quadrant {
  text: string;
  note: string | null;
  role: RoleName | null;
}

/* TL, TR, BL, BR — reading order, which is how the prompt asks for them. */
const DEFAULT_ROLES: RoleName[] = ['plant', 'energy', 'water', 'muted'];

function cleanQuadrants(block: DiagramBlock): Quadrant[] {
  return (block.quadrants ?? [])
    .map((q: MatrixQuadrant | string) => {
      if (typeof q === 'string') return { text: q.trim(), note: null, role: null };
      if (!q || typeof q.text !== 'string' || !q.text.trim()) return null;
      return {
        text: q.text.trim(),
        note: typeof q.note === 'string' && q.note.trim() ? q.note.trim() : null,
        role: q.role ?? null,
      };
    })
    .filter((q): q is Quadrant => q !== null && q.text.length > 0)
    .slice(0, 4);
}

export function compileMatrix(block: DiagramBlock): CompiledDiagram | null {
  const quads = cleanQuadrants(block);
  if (quads.length < 4) return null;

  const xName = typeof block.x === 'string' && block.x.trim() ? block.x.trim() : null;
  const yName = typeof block.y === 'string' && block.y.trim() ? block.y.trim() : null;

  const gridW = CELL_W * 2;
  const gridH = CELL_H * 2;
  const ox = AXIS_PAD;
  const oy = 0;
  const items: DrawCommand[] = [];

  quads.forEach((quad, i) => {
    const w0 = items.length;
    const col = i % 2;
    const row = Math.floor(i / 2);
    const cx = ox + col * CELL_W;
    const cy = oy + row * CELL_H;
    const colors = roleColors(quad.role, DEFAULT_ROLES[i]);
    items.push({
      type: 'rect', x: r1(cx), y: r1(cy), w: CELL_W, h: CELL_H, rx: 4,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 1.5,
    });
    const midX = cx + CELL_W / 2;
    const titleY = quad.note ? cy + CELL_H / 2 - 4 : cy + CELL_H / 2 + 5;
    items.push({
      type: 'text', x: r1(midX), y: r1(titleY),
      content: fitText(quad.text, TITLE_FS, CELL_W - 18, 600),
      color: colors.onFill, fontSize: TITLE_FS,
    });
    if (quad.note) {
      items.push({
        type: 'text', x: r1(midX), y: r1(cy + CELL_H / 2 + 16),
        content: fitText(quad.note, NOTE_FS, CELL_W - 16),
        color: colors.onFill, fontSize: NOTE_FS,
      });
    }
    tagWalk(items, w0, `m${i}`);
  });

  // Axis cross drawn over the cells so the quadrant split reads clearly.
  items.push({
    type: 'line', x1: r1(ox + CELL_W), y1: r1(oy), x2: r1(ox + CELL_W), y2: r1(oy + gridH),
    stroke: INK_STROKE, strokeWidth: 2,
  });
  items.push({
    type: 'line', x1: r1(ox), y1: r1(oy + CELL_H), x2: r1(ox + gridW), y2: r1(oy + CELL_H),
    stroke: INK_STROKE, strokeWidth: 2,
  });

  // The renderer cannot rotate text, so the y-axis name sits above the left
  // gutter with an upward arrow beneath it rather than running vertically.
  if (yName) {
    items.push({
      type: 'arrow', x1: r1(ox - 12), y1: r1(oy + gridH - 6), x2: r1(ox - 12), y2: r1(oy + 8),
      stroke: MUTED_STROKE, strokeWidth: 1.5,
    });
    // Left-anchored from x=0 rather than centered on the narrow gutter — a
    // centered label wider than AXIS_PAD would hang off the left edge.
    items.push({
      type: 'text', x: 0, y: r1(oy - 6), anchor: 'start',
      content: fitText(yName, NOTE_FS + 0.5, ox + gridW / 2), color: MUTED_STROKE, fontSize: NOTE_FS + 0.5,
    });
  }
  if (xName) {
    items.push({
      type: 'arrow', x1: r1(ox + 6), y1: r1(oy + gridH + 11), x2: r1(ox + gridW - 6), y2: r1(oy + gridH + 11),
      stroke: MUTED_STROKE, strokeWidth: 1.5,
    });
    items.push({
      type: 'text', x: r1(ox + gridW / 2), y: r1(oy + gridH + AXIS_FOOT + 1),
      content: fitText(xName, NOTE_FS + 0.5, gridW), color: MUTED_STROKE, fontSize: NOTE_FS + 0.5,
    });
  }

  const topPad = yName ? 18 : 0;
  if (topPad) {
    for (const item of items) {
      if ('y' in item && typeof item.y === 'number') item.y = r1(item.y + topPad);
      if ('cy' in item && typeof item.cy === 'number') item.cy = r1(item.cy + topPad);
      if ('y1' in item && typeof item.y1 === 'number') item.y1 = r1(item.y1 + topPad);
      if ('y2' in item && typeof item.y2 === 'number') item.y2 = r1(item.y2 + topPad);
    }
  }

  return {
    width: r1(ox + gridW),
    height: r1(topPad + gridH + (xName ? AXIS_FOOT + 6 : 0)),
    items,
    rightEligible: false,
    walk: quads.map((q) => (q.note ? `${q.text} ${q.note}` : q.text)),
  };
}
