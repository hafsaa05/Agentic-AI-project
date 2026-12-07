/* Serialize a compiled DrawCommand exactly as the board's renderer draws it at
   progress = 1. Shared by the diagram contact sheet and the glyph sheet so the
   two dev views can never disagree about what a primitive looks like. */

import type { DrawCommand } from '../src/types/lesson';
import { resolveFill, resolveStroke, resolveText } from '../src/board/roles';
import { BOARD_DISPLAY_STACK, BOARD_FONT_STACK } from '../src/board/measure';

export const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/** Serialize one compiled primitive the way DrawCommand.tsx draws it at progress = 1.
 *  A laid-out diagram carries its position in `transform` (the layout engine's one
 *  translate + scale), so anything serializing LAYOUT output — not raw compiler
 *  output — has to wrap it, or every diagram lands back at the board's origin. */
export function toSvg(item: DrawCommand): string {
  const t = 'transform' in item && item.transform ? String(item.transform) : '';
  return t ? `<g transform="${esc(t)}">${draw(item)}</g>` : draw(item);
}

function draw(item: DrawCommand): string {
  const stroke = resolveStroke(('stroke' in item ? item.stroke : undefined) || '#e8e4d9');
  const fillRaw = 'fill' in item ? item.fill : undefined;
  const fill = fillRaw && fillRaw !== 'none' ? resolveFill(fillRaw) : 'none';
  const sw = ('strokeWidth' in item ? item.strokeWidth : undefined) || 2;
  const dash = 'dash' in item && item.dash ? ' stroke-dasharray="6 4"' : '';

  switch (item.type) {
    case 'rect':
      return `<rect x="${item.x}" y="${item.y}" width="${item.w}" height="${item.h}" rx="${item.rx ?? 0}" stroke="${stroke}" fill="${fill}" stroke-width="${sw}"/>`;
    case 'circle':
      return `<circle cx="${item.cx}" cy="${item.cy}" r="${item.r}" stroke="${stroke}" fill="${fill}" stroke-width="${sw}"/>`;
    case 'ellipse':
      return `<ellipse cx="${item.cx}" cy="${item.cy}" rx="${item.rx}" ry="${item.ry}" stroke="${stroke}" fill="${fill}" stroke-width="${sw}"/>`;
    case 'line':
      return `<line x1="${item.x1}" y1="${item.y1}" x2="${item.x2}" y2="${item.y2}" stroke="${stroke}" stroke-width="${sw}" stroke-linecap="round"${dash}/>`;
    case 'arrow': {
      const a = Math.atan2(item.y2 - item.y1, item.x2 - item.x1);
      const h = 9;
      const head = [a - 0.4, a + 0.4]
        .map((t) => `<line x1="${item.x2}" y1="${item.y2}" x2="${item.x2 - h * Math.cos(t)}" y2="${item.y2 - h * Math.sin(t)}" stroke="${stroke}" stroke-width="${sw}" stroke-linecap="round"/>`)
        .join('');
      return `<line x1="${item.x1}" y1="${item.y1}" x2="${item.x2}" y2="${item.y2}" stroke="${stroke}" stroke-width="${sw}" stroke-linecap="round"${dash}/>${head}`;
    }
    case 'path':
      return `<path d="${esc(item.d)}" stroke="${stroke}" fill="${fill}" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round"/>`;
    case 'text':
    case 'annotation': {
      const anchor = 'anchor' in item && item.anchor === 'start' ? 'start' : 'anchor' in item && item.anchor === 'end' ? 'end' : 'middle';
      const family = 'font' in item && item.font === 'display' ? BOARD_DISPLAY_STACK : BOARD_FONT_STACK;
      const color = resolveText(('color' in item ? item.color : undefined) || '#e8e4d9');
      return `<text x="${item.x}" y="${item.y}" text-anchor="${anchor}" font-size="${item.fontSize ?? 14}" font-weight="600" font-family="${esc(family)}" fill="${color}">${esc(item.content)}</text>`;
    }
    default:
      return '';
  }
}

