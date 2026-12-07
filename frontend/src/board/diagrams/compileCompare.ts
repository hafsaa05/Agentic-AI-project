/* compare — 2-3 columns contrasting things (ionic vs covalent, mitosis vs
   meiosis). Header pills in role colors, plain ink rows with role-colored
   dash markers, thin dividers between columns. */

import type { CompareColumn, DiagramBlock, DrawCommand, RoleName } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import { type CompiledDiagram, tagWalk, fitLabel, fitText, INK_STROKE, MUTED_STROKE, r1, roleColors } from './contract';

const COL_GAP = 24;
const HEADER_H = 30;
const ROW_H = 26;
const MAX_ROWS = 4;


interface Col {
  header: string;
  rows: string[];
  role: RoleName | null;
}

function cleanColumns(block: DiagramBlock): Col[] {
  return (block.columns ?? [])
    .map((c: CompareColumn) => {
      if (!c || typeof c.header !== 'string' || !c.header.trim() || !Array.isArray(c.rows)) return null;
      const rows = c.rows
        .filter((row): row is string => typeof row === 'string' && row.trim().length > 0)
        .map((row) => row.trim())
        .slice(0, MAX_ROWS);
      if (!rows.length) return null;
      // Header kept at full length here: what fits depends on the column width,
      // which depends on the widest header. It is fitted to pixels below, once
      // that is known — the same two-pass shape the rows already use. The cap is
      // only so one runaway string cannot drag the measurement around.
      return { header: fitLabel(c.header, 60), rows, role: c.role ?? null };
    })
    .filter((c): c is Col => c !== null)
    .slice(0, 3);
}

const DEFAULT_ROLES: RoleName[] = ['water', 'heat', 'plant'];

export function compileCompare(block: DiagramBlock): CompiledDiagram | null {
  const cols = cleanColumns(block);
  if (cols.length < 2) return null;

  const n = cols.length;
  const maxLine = Math.max(
    ...cols.flatMap((c) => [
      measureTextWidth(c.header, 14, 600),
      ...c.rows.map((row) => measureTextWidth(row, 12.5, 600) + 20),
    ]),
  );
  const colW = Math.max(140, Math.min((640 - (n - 1) * COL_GAP) / n, maxLine + 28));
  const maxRows = Math.max(...cols.map((c) => c.rows.length));
  const width = n * colW + (n - 1) * COL_GAP;
  const height = HEADER_H + 16 + maxRows * ROW_H + 4;

  const items: DrawCommand[] = [];
  cols.forEach((col, i) => {
    const colX = i * (colW + COL_GAP);
    const colors = roleColors(col.role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    if (i > 0) {
      items.push({
        type: 'line',
        x1: r1(colX - COL_GAP / 2), y1: 4, x2: r1(colX - COL_GAP / 2), y2: r1(height - 6),
        stroke: MUTED_STROKE, strokeWidth: 1,
      });
    }
    const w0 = items.length;
    items.push({
      type: 'rect', x: r1(colX), y: 0, w: r1(colW), h: HEADER_H, rx: 10,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 1.5,
    });
    items.push({
      type: 'text', x: r1(colX + colW / 2), y: 20,
      content: fitText(col.header, 14, colW - 16, 600), color: colors.onFill, fontSize: 14,
    });
    col.rows.forEach((row, ri) => {
      const rowY = HEADER_H + 26 + ri * ROW_H;
      items.push({
        type: 'line',
        x1: r1(colX + 2), y1: r1(rowY - 4), x2: r1(colX + 12), y2: r1(rowY - 4),
        stroke: colors.stroke, strokeWidth: 2,
      });
      items.push({
        type: 'text', x: r1(colX + 18), y: r1(rowY),
        content: fitText(row, 12.5, colW - 22), color: INK_STROKE, fontSize: 12.5, anchor: 'start',
      });
    });
    tagWalk(items, w0, `m${i}`);
  });

  return { width: r1(width), height: r1(height), items, rightEligible: false, walk: cols.map((c) => c.header) };
}
