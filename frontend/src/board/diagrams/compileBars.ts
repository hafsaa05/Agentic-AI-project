/* bars — magnitudes or proportions (air is 78% nitrogen, revenue by segment).
   Horizontal bars: label in a left gutter, bar in the middle, value at the end.
   `shape: "stacked"` collapses them into one 100% band split by share, which is
   the right picture when the values are parts of a single whole. */

import type { BarItem, DiagramBlock, DrawCommand, RoleName } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import { type CompiledDiagram, tagWalk, fitText, INK_STROKE, MUTED_STROKE, r1, roleColors } from './contract';

const ROW_H = 30;
const BAR_H = 18;
const TRACK_W = 300;
const GAP = 12;
const LABEL_FS = 12;
const VALUE_FS = 11.5;
const STACK_H = 40;
const MIN_SEGMENT = 26; // below this a stacked segment cannot hold its label

interface Bar {
  text: string;
  value: number;
  role: RoleName | null;
}

const DEFAULT_ROLES: RoleName[] = ['water', 'plant', 'energy', 'heat', 'abstract', 'muted'];

function cleanBars(block: DiagramBlock): Bar[] {
  return (block.bars ?? [])
    .map((b: BarItem) => {
      if (!b || typeof b !== 'object' || typeof b.text !== 'string' || !b.text.trim()) return null;
      const value = typeof b.value === 'number' ? b.value : Number(b.value);
      if (!Number.isFinite(value) || value < 0) return null;
      return { text: b.text.trim(), value, role: b.role ?? null };
    })
    .filter((b): b is Bar => b !== null)
    .slice(0, 6);
}

/** Trim a trailing ".0" so 78 reads as "78%", but keep enough precision that a
    small share never collapses to a wrong "0%" — CO₂ at 0.04% is the case. */
function fmt(value: number, unit: string): string {
  if (Number.isInteger(value)) return `${value}${unit}`;
  const decimals = value >= 1 ? 1 : Math.min(4, Math.max(1, -Math.floor(Math.log10(Math.abs(value))) + 1));
  return `${Number(value.toFixed(decimals))}${unit}`;
}

export function compileBars(block: DiagramBlock): CompiledDiagram | null {
  const bars = cleanBars(block);
  if (bars.length < 2) return null;
  const total = bars.reduce((a, b) => a + b.value, 0);
  if (total <= 0) return null;
  const unit = typeof block.unit === 'string' ? block.unit.trim().slice(0, 6) : '';
  const stacked = typeof block.shape === 'string' && block.shape.trim().toLowerCase() === 'stacked';
  return stacked ? stack(bars, total, unit) : grouped(bars, total, unit);
}

function grouped(bars: Bar[], total: number, unit: string): CompiledDiagram {
  const max = Math.max(...bars.map((b) => b.value));
  const labelW = Math.max(...bars.map((b) => measureTextWidth(b.text, LABEL_FS, 600)));
  const valueW = Math.max(...bars.map((b) => measureTextWidth(fmt(b.value, unit), VALUE_FS, 600)));
  const trackX = labelW + GAP;
  const items: DrawCommand[] = [];

  bars.forEach((bar, i) => {
    const w0 = items.length;
    const y = i * ROW_H;
    const colors = roleColors(bar.role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    const w = max > 0 ? Math.max(3, (bar.value / max) * TRACK_W) : 3;
    items.push({
      type: 'text', x: r1(labelW), y: r1(y + BAR_H / 2 + 4.5), anchor: 'end',
      content: bar.text, color: INK_STROKE, fontSize: LABEL_FS,
    });
    // Empty track behind the bar so short bars still read as a proportion.
    items.push({
      type: 'rect', x: r1(trackX), y: r1(y), w: TRACK_W, h: BAR_H, rx: 4,
      stroke: MUTED_STROKE, fill: 'none', strokeWidth: 1,
    });
    items.push({
      type: 'rect', x: r1(trackX), y: r1(y), w: r1(w), h: BAR_H, rx: 4,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 2,
    });
    items.push({
      type: 'text', x: r1(trackX + TRACK_W + GAP), y: r1(y + BAR_H / 2 + 4.5), anchor: 'start',
      content: fmt(bar.value, unit), color: colors.stroke, fontSize: VALUE_FS,
    });
    tagWalk(items, w0, `m${i}`);
  });

  void total;
  return {
    width: r1(trackX + TRACK_W + GAP + valueW),
    height: r1(bars.length * ROW_H - (ROW_H - BAR_H)),
    items,
    rightEligible: false,
    walk: bars.map((b) => b.text),
  };
}

function stack(bars: Bar[], total: number, unit: string): CompiledDiagram {
  const W = 420;
  const items: DrawCommand[] = [];
  const legend: string[] = [];
  let x = 0;

  bars.forEach((bar, i) => {
    const colors = roleColors(bar.role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    // Last segment absorbs rounding so the band always closes exactly at W.
    const w = i === bars.length - 1 ? W - x : (bar.value / total) * W;
    const w0 = items.length;
    items.push({
      type: 'rect', x: r1(x), y: 0, w: r1(w), h: STACK_H, rx: i === 0 || i === bars.length - 1 ? 5 : 0,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 2,
    });
    if (w >= MIN_SEGMENT) {
      items.push({
        type: 'text', x: r1(x + w / 2), y: r1(STACK_H / 2 + 4),
        content: fitText(fmt(bar.value, unit), VALUE_FS, w - 12, 600),
        color: colors.onFill, fontSize: VALUE_FS,
      });
    }
    tagWalk(items, w0, `m${i}`);
    legend.push(bar.text);
    x += w;
  });

  // A legend row under the band — a sliver segment has no room for its name.
  const legendY = STACK_H + 18;
  const swatch = 9;
  const gaps = 14;
  const widths = legend.map((t) => measureTextWidth(t, LABEL_FS, 600) + swatch + 6);
  const legendW = widths.reduce((a, b) => a + b, 0) + (legend.length - 1) * gaps;
  let lx = Math.max(0, (W - legendW) / 2);
  legend.forEach((text, i) => {
    const colors = roleColors(bars[i].role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    const w0 = items.length;
    items.push({
      type: 'rect', x: r1(lx), y: r1(legendY - swatch), w: swatch, h: swatch, rx: 2,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 1.5,
    });
    items.push({
      type: 'text', x: r1(lx + swatch + 6), y: r1(legendY), anchor: 'start',
      content: text, color: INK_STROKE, fontSize: LABEL_FS,
    });
    tagWalk(items, w0, `c${i}`);       // the legend entry lights with its segment
    lx += widths[i] + gaps;
  });

  return {
    width: r1(Math.max(W, legendW)),
    height: r1(legendY + 6),
    items,
    rightEligible: false,
    walk: bars.map((b) => b.text),
  };
}
