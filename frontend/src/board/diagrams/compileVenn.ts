/* venn — 2 or 3 overlapping sets (prokaryote vs eukaryote, mitosis vs meiosis,
   the classic three-circle split). Set names sit outside their own lobe; the
   shared items sit in the lens. Every text anchor is a computed centroid, so
   an item can never land on a circle's edge or in the wrong region. */

import type { DiagramBlock, DrawCommand, RoleName, VennSet } from '../../types/lesson';
import { type CompiledDiagram, tagWalk, fitText, MUTED_STROKE, r1, roleColors } from './contract';

const R2 = 84; // circle radius, 2-set layout
const R3 = 70; // circle radius, 3-set layout
const OFFSET2 = 0.58; // centre offset as a fraction of R — controls lens width
const OFFSET3 = 0.56;
const NAME_FS = 13;
const ITEM_FS = 11;
const ITEM_LH = 14;
const PAD = 10;

interface Vset {
  text: string;
  items: string[];
  role: RoleName | null;
}

const DEFAULT_ROLES: RoleName[] = ['water', 'heat', 'plant'];

function cleanSets(block: DiagramBlock, maxItems: number): Vset[] {
  return (block.sets ?? [])
    .map((s: VennSet | string) => {
      if (typeof s === 'string') return { text: s.trim(), items: [], role: null };
      if (!s || typeof s.text !== 'string' || !s.text.trim()) return null;
      const items = (Array.isArray(s.items) ? s.items : [])
        .filter((i): i is string => typeof i === 'string' && i.trim().length > 0)
        .map((i) => i.trim())
        .slice(0, maxItems);
      return { text: s.text.trim(), items, role: s.role ?? null };
    })
    .filter((s): s is Vset => s !== null && s.text.length > 0)
    .slice(0, 3);
}

/** Stack short lines around a centre point, clipped to `maxW`. */
/** What a sentence may name a set by: its title or anything listed in it. */
const setWords = (set: Vset): string => [set.text, ...set.items].join(' ');

function pushLines(
  items: DrawCommand[], lines: string[], cx: number, cy: number, maxW: number, color: string,
): void {
  const top = cy - ((lines.length - 1) * ITEM_LH) / 2;
  lines.forEach((line, i) => {
    items.push({
      type: 'text', x: r1(cx), y: r1(top + i * ITEM_LH),
      content: fitText(line, ITEM_FS, maxW), color, fontSize: ITEM_FS,
    });
  });
}

export function compileVenn(block: DiagramBlock): CompiledDiagram | null {
  const twoSet = (block.sets ?? []).length < 3;
  const sets = cleanSets(block, twoSet ? 3 : 2);
  if (sets.length < 2) return null;
  const overlap = (block.overlap ?? [])
    .filter((o): o is string => typeof o === 'string' && o.trim().length > 0)
    .map((o) => o.trim())
    .slice(0, sets.length === 2 ? 3 : 2);

  return sets.length === 2 ? twoCircles(sets, overlap) : threeCircles(sets, overlap);
}

function twoCircles(sets: Vset[], overlap: string[]): CompiledDiagram {
  const R = R2;
  const d = R * OFFSET2;
  const cy = PAD + NAME_FS + 6 + R;
  const cxL = PAD + R;
  const cxR = cxL + 2 * d;
  const W = cxR + R + PAD;
  const H = cy + R + PAD;
  const items: DrawCommand[] = [];

  sets.slice(0, 2).forEach((set, i) => {
    const w0 = items.length;
    const colors = roleColors(set.role, DEFAULT_ROLES[i]);
    const cx = i === 0 ? cxL : cxR;
    items.push({
      type: 'circle', cx: r1(cx), cy: r1(cy), r: R,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 2,
    });
    // Name above its own lobe, pulled outward so it clears the lens.
    items.push({
      type: 'text', x: r1(i === 0 ? cxL - d / 2 : cxR + d / 2), y: r1(cy - R - 8),
      content: fitText(set.text, NAME_FS, R * 1.6, 600), color: colors.stroke, fontSize: NAME_FS,
    });
    // Only the circle lifts; its name and items light with it ("c": no scale).
    items[w0].walk = `m${i}`;
    tagWalk(items, w0, `c${i}`);
  });

  /* The left-only region runs from cxL−R to cxR−R, so it is 2d wide and its
     centre is cxL−R+d. Anchoring on that (rather than a fraction of d) is what
     gives the items the full lobe to sit in instead of ellipsizing early. */
  sets.slice(0, 2).forEach((set, i) => {
    if (!set.items.length) return;
    const cx = i === 0 ? cxL - R + d : cxR + R - d;
    const w0 = items.length;
    pushLines(items, set.items, cx, cy, 2 * d - 14, roleColors(set.role, DEFAULT_ROLES[i]).onFill);
    tagWalk(items, w0, `c${i}`);
  });
  if (overlap.length) {
    pushLines(items, overlap, (cxL + cxR) / 2, cy, 2 * (R - d) - 8, MUTED_STROKE);
  }

  return { width: r1(W), height: r1(H), items, rightEligible: false, walk: sets.slice(0, 2).map(setWords) };
}

function threeCircles(sets: Vset[], overlap: string[]): CompiledDiagram {
  const R = R3;
  const d = R * OFFSET3;
  const top = PAD + NAME_FS + 6;
  const cx0 = PAD + R + d;
  const cy0 = top + R + d * 0.5;
  // Standard arrangement: one circle up, two below at ±120°.
  const angles = [-Math.PI / 2, Math.PI / 6, (5 * Math.PI) / 6];
  const centres = angles.map((a) => ({ x: cx0 + d * Math.cos(a), y: cy0 + d * Math.sin(a) }));
  const items: DrawCommand[] = [];

  sets.forEach((set, i) => {
    const colors = roleColors(set.role, DEFAULT_ROLES[i]);
    items.push({
      type: 'circle', cx: r1(centres[i].x), cy: r1(centres[i].y), r: R,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 2, walk: `m${i}`,
    });
  });

  sets.forEach((set, i) => {
    const colors = roleColors(set.role, DEFAULT_ROLES[i]);
    const w0 = items.length;
    // Name radially outside its own circle.
    const a = angles[i];
    items.push({
      type: 'text',
      x: r1(centres[i].x + (R + 4) * Math.cos(a) * 0.55),
      y: r1(centres[i].y + (R + 16) * Math.sin(a) + (Math.sin(a) < 0 ? -4 : 10)),
      content: fitText(set.text, NAME_FS, R * 1.5, 600), color: colors.stroke, fontSize: NAME_FS,
    });
    if (set.items.length) {
      pushLines(
        items, set.items,
        centres[i].x + d * 0.72 * Math.cos(a), centres[i].y + d * 0.72 * Math.sin(a),
        R * 0.95, colors.onFill,
      );
    }
    tagWalk(items, w0, `c${i}`);
  });

  if (overlap.length) pushLines(items, overlap, cx0, cy0, R * 0.8, MUTED_STROKE);

  const maxY = Math.max(...centres.map((c) => c.y)) + R;
  return {
    width: r1(cx0 + R + d + PAD),
    height: r1(maxY + NAME_FS + PAD + 6),
    items,
    rightEligible: false,
    walk: sets.map(setWords),
  };
}
