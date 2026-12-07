/* picture — the topic's things drawn as pictures: 2-5 big icons, each in a
   coloured disc with its name beneath, optionally joined by arrows into a
   story (weakened virus -> vaccine -> antibodies -> protected).

   Every lesson carries at least one of these (or a `groups`), so a learner
   always sees the ideas as images, not only as boxes of words. The icon can be
   any of ~2,200 Material symbols: the backend resolves the model's word and
   ships the paths of any icon outside the bundle (registered in ../icons). */

import type { DiagramBlock, DrawCommand, PictureTile, RoleName } from '../../types/lesson';
import { drawIcon, resolveIcon } from '../icons';
import { measureTextWidth } from '../measure';
import { ROLES } from '../roles';
import { iconMotion, type AmbientSlot } from '../rigs/ambient';
import { type CompiledDiagram, tagAmb, tagWalk, fitLabel, fitText, INK_STROKE, MUTED_STROKE, r1, roleColors } from './contract';

/** Light enough to read on any role's stroke colour. Must be a role FILL: the
    renderer remaps any other near-white hex to ink (roles.ts mapColor). */
const PAPER = ROLES.ink.fill;
const MAX_W = 640;
const LABEL_FS = 15;
const NOTE_FS = 12;
const DEFAULT_ROLES: RoleName[] = ['process', 'energy', 'plant', 'water', 'heat'];

interface Tile {
  text: string;
  icon: string | null;
  /** What the model asked for, resolvable or not: it still says how it moves. */
  asked: string | null;
  note: string | null;
  role: RoleName | null;
}

function cleanTiles(block: DiagramBlock): Tile[] {
  return (block.tiles ?? [])
    .map((t: PictureTile | string) => {
      if (typeof t === 'string') t = { text: t };
      if (!t || typeof t.text !== 'string' || !t.text.trim()) return null;
      return {
        text: fitLabel(t.text, 24),
        icon: resolveIcon(t.icon),
        asked: typeof t.icon === 'string' ? t.icon : null,
        note: typeof t.note === 'string' && t.note.trim() ? fitLabel(t.note, 28) : null,
        role: t.role ?? null,
      };
    })
    .filter((t): t is Tile => t !== null)
    .slice(0, 5);
}

/** Height of a label's second line. */
const LINE_H = 18;

/** A label on one line, or split at the word break that leaves the narrower
    pair of lines when one line does not fit: four linked tiles leave each
    label ~125 units, and "Memory recognises it" should read whole, not as
    "Memory...". */
export function labelLines(text: string, maxW: number): string[] {
  if (measureTextWidth(text, LABEL_FS, 600) <= maxW) return [text];
  const words = text.split(/\s+/).filter(Boolean);
  if (words.length < 2) return [fitText(text, LABEL_FS, maxW)];
  let best: [string, string] = [words[0], words.slice(1).join(' ')];
  let bestW = Infinity;
  for (let k = 1; k < words.length; k++) {
    const a = words.slice(0, k).join(' ');
    const b = words.slice(k).join(' ');
    const w = Math.max(measureTextWidth(a, LABEL_FS, 600), measureTextWidth(b, LABEL_FS, 600));
    if (w < bestW) { bestW = w; best = [a, b]; }
  }
  return best.map((line) => fitText(line, LABEL_FS, maxW));
}

export function compilePicture(block: DiagramBlock): CompiledDiagram | null {
  const tiles = cleanTiles(block);
  if (tiles.length < 2) return null;

  const n = tiles.length;
  const linked = block.linked === true;
  const gap = linked ? 46 : 22;
  const R = n <= 3 ? 52 : n === 4 ? 46 : 40;
  const want = Math.max(
    2 * R + 12,
    ...tiles.map((t) => Math.max(
      measureTextWidth(t.text, LABEL_FS, 600),
      t.note ? measureTextWidth(t.note, NOTE_FS, 600) : 0,
    ) + 8),
  );
  const tileW = Math.min(want, 170, (MAX_W - (n - 1) * gap) / n);
  const hasNote = tiles.some((t) => t.note);
  const lines = tiles.map((t) => labelLines(t.text, tileW - 4));
  const extra = lines.some((l) => l.length > 1) ? LINE_H : 0;
  const discCy = R + 4;
  const labelY = 2 * R + 8 + 20;
  const height = labelY + 8 + extra + (hasNote ? 18 : 0);
  const width = n * tileW + (n - 1) * gap;

  const items: DrawCommand[] = [];
  const ambient: Record<string, AmbientSlot> = {};
  const iconSize = R * 1.25;
  tiles.forEach((t, i) => {
    const colors = roleColors(t.role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    const cx = i * (tileW + gap) + tileW / 2;
    const w0 = items.length;
    items.push({
      type: 'circle', cx: r1(cx), cy: r1(discCy), r: R,
      stroke: colors.stroke, fill: colors.stroke, strokeWidth: 2,
    });
    const a0 = items.length;
    if (t.icon) {
      items.push(...drawIcon(t.icon, cx - iconSize / 2, discCy - iconSize / 2, iconSize, PAPER, colors.stroke));
    } else {
      // No icon found: the disc carries the label's initial instead of nothing.
      items.push({
        type: 'text', x: r1(cx), y: r1(discCy + R * 0.32), content: t.text.slice(0, 1).toUpperCase(),
        color: PAPER, fontSize: r1(R * 0.9), font: 'display',
      });
    }
    // The icon moves the way its thing moves (a gear turns, a heart beats),
    // the row rippling left to right.
    tagAmb(items, a0, ambient, `a${i}`, {
      kind: iconMotion(t.icon, t.asked, t.text), ox: r1(cx), oy: r1(discCy), size: r1(iconSize), delay: r1(i * 0.35),
    });
    lines[i].forEach((line, li) => {
      items.push({
        type: 'text', x: r1(cx), y: r1(labelY + li * LINE_H),
        content: line, color: colors.onFill, fontSize: LABEL_FS, font: 'display',
      });
    });
    if (t.note) {
      items.push({
        type: 'text', x: r1(cx), y: r1(labelY + extra + 18),
        content: fitText(t.note, NOTE_FS, tileW - 4), color: MUTED_STROKE, fontSize: NOTE_FS,
      });
    }
    tagWalk(items, w0, `m${i}`);
    if (linked && i < n - 1) {
      const nextCx = (i + 1) * (tileW + gap) + tileW / 2;
      items.push({
        type: 'arrow', x1: r1(cx + R + 6), y1: r1(discCy), x2: r1(nextCx - R - 6), y2: r1(discCy),
        stroke: INK_STROKE, strokeWidth: 2.5,
      });
      tagAmb(items, items.length - 1, ambient, `f${i}`, { kind: 'flow' });
    }
    tagWalk(items, w0, `c${i + 1}`);
  });

  return {
    width: r1(width), height: r1(height), items, rightEligible: false,
    walk: tiles.map((t) => (t.note ? `${t.text} ${t.note}` : t.text)),
    ambient,
  };
}
