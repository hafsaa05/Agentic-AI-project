/* timeline — dated events along a spine (history, how a standard evolved,
   project phases, geological eras). Cards alternate above and below the spine
   so each one gets a full slot's width instead of half of it; the `at` marker
   rides on the spine itself. Falls to a vertical spine when the horizontal
   run would be wider than the board. */

import type { DiagramBlock, DrawCommand, RoleName, TimelineEvent } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import type { AmbientSlot } from '../rigs/ambient';
import { type CompiledDiagram, tagAmb, tagWalk, fitText, INK_STROKE, MUTED_STROKE, r1, roleColors } from './contract';

const CARD_H = 30;
const CARD_PAD = 18;
const MIN_SLOT = 96;
const SLOT_GAP = 22;
const MAX_TOTAL_W = 620;
const STEM = 16; // spine → card gap
const AT_FS = 11;
const TEXT_FS = 12.5;
const V_ROW_H = 46;

interface Event {
  at: string | null;
  text: string;
  role: RoleName | null;
}

const DEFAULT_ROLES: RoleName[] = ['water', 'highlight', 'plant', 'energy', 'heat', 'abstract'];

function cleanEvents(block: DiagramBlock): Event[] {
  return (block.events ?? [])
    .map((e: TimelineEvent | string) => {
      if (typeof e === 'string') return { at: null, text: e.trim(), role: null };
      if (!e || typeof e.text !== 'string' || !e.text.trim()) return null;
      return {
        at: typeof e.at === 'string' && e.at.trim() ? e.at.trim() : null,
        text: e.text.trim(),
        role: e.role ?? null,
      };
    })
    .filter((e): e is Event => e !== null && e.text.length > 0)
    .slice(0, 6);
}

export function compileTimeline(block: DiagramBlock): CompiledDiagram | null {
  const events = cleanEvents(block);
  if (events.length < 2) return null;

  const cardWs = events.map((e) => Math.max(MIN_SLOT, measureTextWidth(e.text, TEXT_FS, 600) + CARD_PAD));
  const slot = Math.max(...cardWs) + SLOT_GAP;
  const total = slot * events.length;
  return total <= MAX_TOTAL_W ? horizontal(events, slot) : vertical(events, cardWs);
}

function horizontal(events: Event[], slot: number): CompiledDiagram {
  const items: DrawCommand[] = [];
  const W = slot * events.length;
  // Two card rows plus the spine band in the middle.
  const bandH = CARD_H + STEM;
  const midY = bandH + 14;
  const H = midY + bandH + 14;

  items.push({
    type: 'arrow', x1: 0, y1: r1(midY), x2: r1(W), y2: r1(midY),
    stroke: INK_STROKE, strokeWidth: 2,
  });
  // Time runs along the spine, and each event's dot pulses in date order.
  const ambient: Record<string, AmbientSlot> = {};
  tagAmb(items, 0, ambient, 'spine', { kind: 'flow' });
  const every = r1(events.length * 0.6 + 1.2);

  events.forEach((event, i) => {
    const w0 = items.length;
    const cx = slot * i + slot / 2;
    const above = i % 2 === 0;
    const colors = roleColors(event.role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    const cw = Math.max(MIN_SLOT, measureTextWidth(event.text, TEXT_FS, 600) + CARD_PAD);
    const cy = above ? midY - STEM - CARD_H : midY + STEM;

    items.push({
      type: 'line',
      x1: r1(cx), y1: r1(above ? midY - 5 : midY + 5),
      x2: r1(cx), y2: r1(above ? cy + CARD_H : cy),
      stroke: MUTED_STROKE, strokeWidth: 1.25,
    });
    items.push({
      type: 'rect', x: r1(cx - cw / 2), y: r1(cy), w: r1(cw), h: CARD_H, rx: 7,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 2,
    });
    items.push({
      type: 'text', x: r1(cx), y: r1(cy + CARD_H / 2 + 4.5),
      content: fitText(event.text, TEXT_FS, cw - CARD_PAD + 6, 600),
      color: colors.onFill, fontSize: TEXT_FS,
    });
    items.push({
      type: 'circle', cx: r1(cx), cy: r1(midY), r: 4.5,
      stroke: colors.stroke, fill: colors.stroke, strokeWidth: 1.5,
    });
    tagAmb(items, items.length - 1, ambient, `d${i}`, { kind: 'blink', ox: r1(cx), oy: r1(midY), delay: r1(i * 0.6), every });
    if (event.at) {
      // The `at` marker sits on the spine, opposite its card, so it never
      // collides with the card's stem.
      items.push({
        type: 'text', x: r1(cx), y: r1(above ? midY + 15 : midY - 8),
        content: fitText(event.at, AT_FS, slot - 8), color: MUTED_STROKE, fontSize: AT_FS,
      });
    }
    tagWalk(items, w0, `m${i}`);
  });

  return { width: r1(W), height: r1(H), items, rightEligible: false, walk: events.map((e) => e.text), ambient };
}

function vertical(events: Event[], cardWs: number[]): CompiledDiagram {
  const items: DrawCommand[] = [];
  const atW = Math.max(0, ...events.filter((e) => e.at).map((e) => measureTextWidth(e.at as string, AT_FS, 600)));
  const spineX = atW ? atW + 12 : 8;
  const cardX = spineX + 20;
  const cardW = Math.max(...cardWs);
  const H = events.length * V_ROW_H;

  items.push({
    type: 'arrow', x1: r1(spineX), y1: 0, x2: r1(spineX), y2: r1(H),
    stroke: INK_STROKE, strokeWidth: 2,
  });
  const ambient: Record<string, AmbientSlot> = {};
  tagAmb(items, 0, ambient, 'spine', { kind: 'flow' });
  const every = r1(events.length * 0.6 + 1.2);

  events.forEach((event, i) => {
    const w0 = items.length;
    const cy = i * V_ROW_H + V_ROW_H / 2 - CARD_H / 2;
    const dotY = cy + CARD_H / 2;
    const colors = roleColors(event.role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    items.push({
      type: 'line', x1: r1(spineX + 5), y1: r1(dotY), x2: r1(cardX), y2: r1(dotY),
      stroke: MUTED_STROKE, strokeWidth: 1.25,
    });
    items.push({
      type: 'rect', x: r1(cardX), y: r1(cy), w: r1(cardW), h: CARD_H, rx: 7,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 2,
    });
    items.push({
      type: 'text', x: r1(cardX + cardW / 2), y: r1(cy + CARD_H / 2 + 4.5),
      content: fitText(event.text, TEXT_FS, cardW - CARD_PAD + 6, 600),
      color: colors.onFill, fontSize: TEXT_FS,
    });
    items.push({
      type: 'circle', cx: r1(spineX), cy: r1(dotY), r: 4.5,
      stroke: colors.stroke, fill: colors.stroke, strokeWidth: 1.5,
    });
    tagAmb(items, items.length - 1, ambient, `d${i}`, { kind: 'blink', ox: r1(spineX), oy: r1(dotY), delay: r1(i * 0.6), every });
    if (event.at) {
      items.push({
        type: 'text', x: r1(spineX - 10), y: r1(dotY + 4),
        content: event.at, color: MUTED_STROKE, fontSize: AT_FS, anchor: 'end',
      });
    }
    tagWalk(items, w0, `m${i}`);
  });

  const width = r1(cardX + cardW);
  return { width, height: r1(H), items, rightEligible: width <= 300, walk: events.map((e) => e.text), ambient };
}
