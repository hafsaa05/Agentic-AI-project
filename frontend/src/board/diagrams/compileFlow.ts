/* flow — an ordered process (glycolysis, digestion, reflex arc).
   Boxes sized to their labels, joined by labeled arrows; horizontal when it
   fits the board width, otherwise a vertical stack. */

import type { DiagramBlock, DrawCommand, FlowStage, RoleName } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import type { AmbientSlot } from '../rigs/ambient';
import { type CompiledDiagram, tagAmb, tagWalk, INK_STROKE, MUTED_STROKE, r1, roleColors } from './contract';

const BOX_H = 34;
const NOTE_H = 14;
const NOTE_FS = 11;
const TOP_PAD = 16;
const MIN_BOX_W = 72;
const MAX_TOTAL_W = 640;
const V_GAP = 34;

interface Stage {
  text: string;
  note: string | null;
  role: RoleName | null;
}

function cleanStages(block: DiagramBlock): Stage[] {
  return (block.stages ?? [])
    .map((s: FlowStage | string) => {
      if (typeof s === 'string') return { text: s.trim(), note: null, role: null };
      if (!s || typeof s.text !== 'string' || !s.text.trim()) return null;
      return {
        text: s.text.trim(),
        note: typeof s.note === 'string' && s.note.trim() ? s.note.trim() : null,
        role: s.role ?? null,
      };
    })
    .filter((s): s is Stage => s !== null && s.text.length > 0)
    .slice(0, 6);
}

export function compileFlow(block: DiagramBlock): CompiledDiagram | null {
  const stages = cleanStages(block);
  if (stages.length < 2) return null;
  const links = (block.links ?? []).map((l) => (typeof l === 'string' ? l.trim() : ''));

  const hasNote = stages.some((s) => s.note);
  const boxH = BOX_H + (hasNote ? NOTE_H : 0);
  // The note is drawn INSIDE the same box, under the title. Sizing the box from
  // the title alone let a longer note ("sister chromatids separate" under
  // "Meiosis II") run straight through both walls.
  const widths = stages.map((s) => Math.max(
    MIN_BOX_W,
    measureTextWidth(s.text, 14, 600) + 24,
    s.note ? measureTextWidth(s.note, NOTE_FS, 600) + 20 : 0,
  ));
  const gaps = stages.slice(0, -1).map((_, i) => {
    const link = links[i] ?? '';
    return link ? Math.max(44, measureTextWidth(link, 12, 600) + 16) : 44;
  });
  const totalW = widths.reduce((a, b) => a + b, 0) + gaps.reduce((a, b) => a + b, 0);

  return totalW <= MAX_TOTAL_W
    ? horizontal(stages, links, widths, gaps, boxH, hasNote)
    : vertical(stages, links, widths, boxH, hasNote);
}

function pushStage(
  items: DrawCommand[],
  stage: Stage,
  bx: number,
  by: number,
  w: number,
  boxH: number,
  hasNote: boolean,
): void {
  const colors = roleColors(stage.role, 'process');
  items.push({
    type: 'rect', x: r1(bx), y: r1(by), w: r1(w), h: boxH, rx: 8,
    stroke: colors.stroke, fill: colors.fill, strokeWidth: 2,
  });
  const cx = bx + w / 2;
  if (hasNote && stage.note) {
    items.push({ type: 'text', x: r1(cx), y: r1(by + 20), content: stage.text, color: colors.onFill, fontSize: 14 });
    items.push({ type: 'text', x: r1(cx), y: r1(by + 37), content: stage.note, color: colors.onFill, fontSize: NOTE_FS });
  } else {
    items.push({ type: 'text', x: r1(cx), y: r1(by + boxH / 2 + 5), content: stage.text, color: colors.onFill, fontSize: 14 });
  }
}

function horizontal(
  stages: Stage[],
  links: string[],
  widths: number[],
  gaps: number[],
  boxH: number,
  hasNote: boolean,
): CompiledDiagram {
  const items: DrawCommand[] = [];
  // Dashes run along every arrow: the process visibly moves forward.
  const ambient: Record<string, AmbientSlot> = {};
  const midY = TOP_PAD + boxH / 2;
  let x = 0;
  stages.forEach((stage, i) => {
    const w = widths[i];
    const w0 = items.length;
    pushStage(items, stage, x, TOP_PAD, w, boxH, hasNote);
    tagWalk(items, w0, `m${i}`);
    if (i < stages.length - 1) {
      const gap = gaps[i];
      const ax1 = x + w + 5;
      const ax2 = x + w + gap - 5;
      items.push({ type: 'arrow', x1: r1(ax1), y1: r1(midY), x2: r1(ax2), y2: r1(midY), stroke: INK_STROKE, strokeWidth: 2 });
      tagAmb(items, items.length - 1, ambient, `f${i}`, { kind: 'flow' });
      const link = links[i] ?? '';
      if (link) {
        items.push({ type: 'text', x: r1((ax1 + ax2) / 2), y: r1(midY - 9), content: link, color: MUTED_STROKE, fontSize: 12 });
      }
      x += w + gap;
    } else {
      x += w;
    }
    tagWalk(items, w0, `c${i + 1}`);      // the arrow leads INTO the next stage
  });
  return { width: r1(x), height: TOP_PAD + boxH + 10, items, rightEligible: false, walk: stages.map((s) => s.text), ambient };
}

function vertical(
  stages: Stage[],
  links: string[],
  widths: number[],
  boxH: number,
  hasNote: boolean,
): CompiledDiagram {
  const items: DrawCommand[] = [];
  const ambient: Record<string, AmbientSlot> = {};
  const maxW = Math.max(...widths);
  const colCx = maxW / 2;
  const linkW = Math.max(0, ...links.filter(Boolean).map((l) => measureTextWidth(l, 12, 600)));
  let y = 0;
  stages.forEach((stage, i) => {
    const w = widths[i];
    const w0 = items.length;
    pushStage(items, stage, colCx - w / 2, y, w, boxH, hasNote);
    tagWalk(items, w0, `m${i}`);
    if (i < stages.length - 1) {
      items.push({
        type: 'arrow',
        x1: r1(colCx), y1: r1(y + boxH + 4), x2: r1(colCx), y2: r1(y + boxH + V_GAP - 4),
        stroke: INK_STROKE, strokeWidth: 2,
      });
      tagAmb(items, items.length - 1, ambient, `f${i}`, { kind: 'flow' });
      const link = links[i] ?? '';
      if (link) {
        items.push({
          type: 'text', x: r1(colCx + 12), y: r1(y + boxH + V_GAP / 2 + 4),
          content: link, color: MUTED_STROKE, fontSize: 12, anchor: 'start',
        });
      }
      y += boxH + V_GAP;
    } else {
      y += boxH;
    }
    tagWalk(items, w0, `c${i + 1}`);
  });
  const width = r1(Math.max(maxW, colCx + 12 + linkW));
  return { width, height: r1(y), items, rightEligible: width <= 300, walk: stages.map((s) => s.text), ambient };
}
