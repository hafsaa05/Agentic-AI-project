/* groups — 2-3 groups of PEOPLE side by side, each a crowd of silhouettes
   under a speech bubble holding its symbol (Democrats: a donkey; Republicans:
   an elephant), with its name and up to three things it stands for.

   It is the picture for topics where the "parts" are people, not organs:
   political parties, the two houses of a legislature, plaintiff and defendant,
   buyers and sellers, two sides of a war. A compare table says the same words;
   this lets the learner SEE two camps before reading what divides them. */

import type { DiagramBlock, DrawCommand, GroupEntry, RoleName } from '../../types/lesson';
import { drawIcon, resolveIcon } from '../icons';
import { MUI_ICONS } from '../icons/muiIcons';
import { transformPath } from '../icons/svgPath';
import { ROLES } from '../roles';
import { iconMotion, type AmbientSlot } from '../rigs/ambient';
import { type CompiledDiagram, tagAmb, tagWalk, fitLabel, fitText, INK_STROKE, r1, roleColors } from './contract';

/** Light enough to read on any role's stroke colour. Must be a role FILL: the
    renderer remaps any other near-white hex to ink (roles.ts mapColor). */
const PAPER = ROLES.ink.fill;
const COL_GAP = 28;
const BUBBLE_RY = 46;
const BUBBLE_H = BUBBLE_RY * 2 + 22; // ellipse + tail
const CROWD_H = 100;
const NAME_FS = 17;
const POINT_FS = 12.5;
const POINT_H = 19;

interface Group {
  text: string;
  icon: string | null;
  points: string[];
  role: RoleName | null;
}

const DEFAULT_ROLES: RoleName[] = ['water', 'heat', 'plant'];

function cleanGroups(block: DiagramBlock): Group[] {
  return (block.groups ?? [])
    .map((g: GroupEntry | string) => {
      if (typeof g === 'string') g = { text: g };
      if (!g || typeof g.text !== 'string' || !g.text.trim()) return null;
      const points = (Array.isArray(g.points) ? g.points : [])
        .filter((p): p is string => typeof p === 'string' && p.trim().length > 0)
        .map((p) => fitLabel(p, 40))
        .slice(0, 3);
      return { text: fitLabel(g.text, 24), icon: resolveIcon(g.icon), points, role: g.role ?? null };
    })
    .filter((g): g is Group => g !== null)
    .slice(0, 3);
}

/** One person: head and shoulders, outlined in paper so overlapping people
    stay distinguishable instead of merging into one blob. */
function person(cx: number, top: number, size: number, color: string): DrawCommand {
  return {
    type: 'path',
    d: MUI_ICONS.person.map((p) => transformPath(p, size / 24, cx - size / 2, top)).join(''),
    stroke: PAPER, fill: color, strokeWidth: 1.6,
  };
}

/** Where crowd() puts each person: centre offset and top offset. */
const CROWD_X = [-54, 54, 0, -28, 28];
const CROWD_TOP = [0, 0, -6, 24, 24];

/** Five people in two rows: three behind, two in front — reads as a crowd. */
function crowd(cx: number, top: number, color: string): DrawCommand[] {
  return [
    person(cx - 54, top, 72, color),
    person(cx + 54, top, 72, color),
    person(cx, top - 6, 74, color),
    person(cx - 28, top + 24, 82, color),
    person(cx + 28, top + 24, 82, color),
  ];
}

export function compileGroups(block: DiagramBlock): CompiledDiagram | null {
  const groups = cleanGroups(block);
  if (groups.length < 2) return null;

  const n = groups.length;
  const colW = n === 2 ? 220 : 194;
  const width = n * colW + (n - 1) * COL_GAP;
  const maxPoints = Math.max(...groups.map((g) => g.points.length));
  const nameY = BUBBLE_H + CROWD_H + 30;
  const height = nameY + 8 + (maxPoints ? 8 + maxPoints * POINT_H : 0);

  const items: DrawCommand[] = [];
  const ambient: Record<string, AmbientSlot> = {};
  groups.forEach((g, i) => {
    const w0 = items.length;
    const colors = roleColors(g.role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    const cx = i * (colW + COL_GAP) + colW / 2;
    const bubbleCy = BUBBLE_RY + 2;
    const rx = Math.min(84, colW / 2 - 6);

    // Speech bubble with its tail pointing down into the crowd; tails lean
    // toward the middle of the diagram so the bubbles read as a conversation.
    const lean = n === 1 ? 0 : i === 0 ? 12 : i === n - 1 ? -12 : 0;
    const tailTop = bubbleCy + BUBBLE_RY - 8;
    items.push({
      type: 'path',
      d: `M${r1(cx - 16 + lean)} ${r1(tailTop)}L${r1(cx + 14 + lean)} ${r1(tailTop)}L${r1(cx + lean / 2)} ${r1(BUBBLE_H - 2)}Z`,
      stroke: colors.stroke, fill: colors.stroke, strokeWidth: 1.5,
    });
    items.push({
      type: 'ellipse', cx: r1(cx), cy: r1(bubbleCy), rx: r1(rx), ry: BUBBLE_RY,
      stroke: colors.stroke, fill: colors.stroke, strokeWidth: 1.5,
    });
    const a0 = items.length;
    if (g.icon) {
      items.push(...drawIcon(g.icon, cx - 42, bubbleCy - 41, 84, PAPER, colors.stroke));
    } else {
      // No symbol: the bubble carries the group's initial instead of nothing.
      items.push({
        type: 'text', x: r1(cx), y: r1(bubbleCy + 14), content: g.text.slice(0, 1).toUpperCase(),
        color: PAPER, fontSize: 40, font: 'display',
      });
    }

    // The group's symbol moves the way the thing moves.
    tagAmb(items, a0, ambient, `a${i}`, {
      kind: iconMotion(g.icon, g.text), ox: r1(cx), oy: r1(bubbleCy), size: 64, delay: r1(i * 0.5),
    });

    // The crowd breathes, each person a beat behind the last, so it reads as
    // people rather than a stamp.
    crowd(cx, BUBBLE_H - 4, colors.stroke).forEach((person, k) => {
      const p0 = items.length;
      items.push(person);
      tagAmb(items, p0, ambient, `p${i}_${k}`, {
        kind: 'breathe', ox: r1(cx + CROWD_X[k]), oy: r1(BUBBLE_H - 4 + CROWD_TOP[k] + 36), size: 72,
        delay: r1(i * 0.5 + k * 0.4),
      });
    });

    items.push({
      type: 'text', x: r1(cx), y: r1(nameY),
      content: fitText(g.text.toUpperCase(), NAME_FS, colW - 8), color: colors.onFill, fontSize: NAME_FS,
      font: 'display',
    });
    g.points.forEach((p, pi) => {
      items.push({
        type: 'text', x: r1(cx), y: r1(nameY + 8 + (pi + 1) * POINT_H),
        content: fitText(p, POINT_FS, colW - 8), color: INK_STROKE, fontSize: POINT_FS,
      });
    });
    tagWalk(items, w0, `m${i}`);
  });

  return { width: r1(width), height: r1(height), items, rightEligible: false, walk: groups.map((g) => g.text), ambient };
}
