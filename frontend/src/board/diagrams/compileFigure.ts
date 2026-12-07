/* figure — a labeled structure (heart, cell, circuit).

   Two sources for the body, one shared label system:
   - `glyph` names a stock picture whose geometry lives in board/glyphs. Code
     owns every coordinate, so an anatomical heart is as safe as a bar chart.
   - otherwise the AI's freeform `items` draw the body (legacy lessons and weak
     fallback models still take this path).

   Either way the structured labels are auto-placed in left/right gutters with
   leader lines to their anchor points, so labels can never sit on the figure.
   Left-gutter labels use negative local x; the compiler reports originX so the
   layout translate keeps everything on the board. */

import type { DiagramBlock, DrawCommand, FigureLabel, RoleName } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import { asNumber, clamp, type CompiledDiagram, fitLabel, INK_STROKE, MUTED_STROKE, r1 } from './contract';
import { isRole, ROLES } from '../roles';
import { type Glyph, normalizePart, resolveAnchorName, resolveGlyph } from '../glyphs';
import { runtimeGlyph } from '../glyphs/runtime';
import { liveFigure } from '../rigs/liveMotion';

const SLOT_GAP = 20;

interface PlacedLabel {
  text: string;
  ax: number;
  ay: number;
  side: 'left' | 'right';
  role: RoleName | null;
  sy: number;
}

/** Slot heights for one gutter, in the given order. Pure — the search below
    evaluates candidate orders before any of them is committed. */
function slotsFor(list: PlacedLabel[], figH: number): number[] {
  const ys: number[] = [];
  let prev = -Infinity;
  for (const l of list) {
    const y = Math.max(l.ay, prev + SLOT_GAP);
    ys.push(y);
    prev = y;
  }
  const nudge = (shift: number) => {
    let p = -Infinity;
    for (let i = 0; i < ys.length; i++) {
      ys[i] = Math.max(10, ys[i] - shift, p + SLOT_GAP);
      p = ys[i];
    }
  };
  const n = ys.length;
  if (!n) return ys;

  /* The first pass resolves every collision by pushing DOWNWARD, so a cluster
     of anchors at one height drags the last label of the run far below the part
     it points at — 80px on `solar_eclipse`, which reads as a label attached to
     the wrong thing. Lifting the whole run by half its overflow splits that
     drift between the top and the bottom of the cluster and halves the worst
     case. Gaps survive because every label moves by the same amount. */
  const overflow = ys[n - 1] - list[n - 1].ay;
  if (overflow > 0) nudge(overflow / 2);
  if (ys[n - 1] > figH - 6) nudge(ys[n - 1] - (figH - 6));
  return ys;
}

/** Do two segments properly cross? Shared endpoints and touching don't count. */
function segmentsCross(
  a: [number, number, number, number], b: [number, number, number, number],
): boolean {
  const side = (px: number, py: number, qx: number, qy: number, rx: number, ry: number) =>
    Math.sign((qx - px) * (ry - py) - (qy - py) * (rx - px));
  return side(a[0], a[1], a[2], a[3], b[0], b[1]) !== side(a[0], a[1], a[2], a[3], b[2], b[3])
    && side(b[0], b[1], b[2], b[3], a[0], a[1]) !== side(b[0], b[1], b[2], b[3], a[2], a[3]);
}

/** How many leader lines this order would make cross each other. */
function crossingsOf(list: PlacedLabel[], figH: number, leadX: number): number {
  const ys = slotsFor(list, figH);
  const segs = list.map((l, i): [number, number, number, number] => [leadX, ys[i], l.ax, l.ay]);
  let n = 0;
  for (let i = 0; i < segs.length; i++) {
    for (let j = i + 1; j < segs.length; j++) if (segmentsCross(segs[i], segs[j])) n += 1;
  }
  return n;
}

/* Order the labels of one gutter, then write their slot heights.

   Anchor y is the natural key — it puts a label beside its part — but on its
   own it CROSSES leader lines: when several anchors share a height and fan out
   to different distances, slotting them in anchor order makes the fan
   self-intersect (six crossings on `atp`; 43 of 152 glyphs library-wide). A
   crossed leader is the defect the eye cannot recover from, because the line
   you follow from a label is not the line that reaches the part.

   So: seed with anchor y, break ties by distance from the gutter (slots grow
   away from the anchor band, so the nearest target takes the innermost slot and
   the fan nests), then hill-climb over PAIR swaps, keeping any swap that
   strictly removes a crossing. Adjacent swaps alone stall in a local minimum —
   they got 43 glyphs down to one, and `magnet` needed a non-adjacent exchange.
   Ten labels is the cap, so the search is a few hundred comparisons, and it is
   deterministic: the same figure always lays out the same way, which replay
   depends on. */
const BAND = 14;

function arrangeSide(list: PlacedLabel[], figH: number, leadX: number, gutterX: number): void {
  list.sort((a, b) =>
    (Math.round(a.ay / BAND) - Math.round(b.ay / BAND))
    || (Math.abs(gutterX - a.ax) - Math.abs(gutterX - b.ax))
    || (a.ay - b.ay));

  for (let pass = 0; pass < list.length; pass++) {
    let improved = false;
    for (let i = 0; i < list.length && !improved; i++) {
      for (let j = i + 1; j < list.length; j++) {
        const before = crossingsOf(list, figH, leadX);
        if (!before) return commit(list, figH);
        [list[i], list[j]] = [list[j], list[i]];
        if (crossingsOf(list, figH, leadX) < before) {
          improved = true;
          break;
        }
        [list[i], list[j]] = [list[j], list[i]];
      }
    }
    if (!improved) break;
  }

  commit(list, figH);
}

/** Write the chosen order's slot heights back onto the labels. */
function commit(list: PlacedLabel[], figH: number): void {
  const ys = slotsFor(list, figH);
  list.forEach((l, i) => { l.sy = ys[i]; });
}

/* Words a sentence-case pass would wreck.

   A default label is the ONLY text a bare {"glyph":"x"} puts on the board, and
   "Trna", "Atp" and "Complex i" are worse than no label at all — a student
   reads them as typos of the thing they name, in a subject where the casing IS
   part of the name (mRNA, pH). Single letters are handled by rule, which covers
   `a_band`, `p_site`, `g2_m_checkpoint` and the roman numeral `complex_i`. */
const CAPS: Record<string, string> = {
  dna: 'DNA', rna: 'RNA', mrna: 'mRNA', trna: 'tRNA', rrna: 'rRNA',
  atp: 'ATP', adp: 'ADP', amp: 'AMP', gtp: 'GTP',
  nad: 'NAD', nadh: 'NADH', nadp: 'NADP', nadph: 'NADPH',
  fad: 'FAD', fadh2: 'FADH2', coa: 'CoA',
  fsh: 'FSH', lh: 'LH', ph: 'pH',
  co2: 'CO2', o2: 'O2', h2o: 'H2O',
  g3p: 'G3P', pga: 'PGA', rubp: 'RuBP', er: 'ER',
  ii: 'II', iii: 'III', iv: 'IV', vi: 'VI', vii: 'VII', viii: 'VIII', ix: 'IX',
};

/** "left_ventricle" -> "Left ventricle". Used when the AI names a glyph but no
    parts, so a bare {"glyph":"heart"} still teaches something. */
function humanize(part: string): string {
  const words = part.split('_').filter(Boolean);
  if (!words.length) return part.trim();
  return words
    .map((w, i) => {
      const fixed = CAPS[w] ?? (w.length === 1 ? w.toUpperCase() : null);
      if (fixed) return fixed;
      return i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w;
    })
    .join(' ');
}

/** Turn label entries into anchored ones.

    On a glyph, `part` is resolved against its named anchors — an unknown part
    is DROPPED rather than placed at a guessed coordinate, because a leader line
    pointing at the wrong organ teaches the wrong thing. */
function anchorLabels(glyph: Glyph | null, raw: FigureLabel[]): FigureLabel[] {
  const named = raw.filter((l) => l && typeof l.text === 'string' && l.text.trim());
  if (!glyph) return named;

  // Two passes so an exactly-named part always wins its anchor over some other
  // label that merely fuzzy-matches to it.
  const taken = new Set<string>();
  const placed = new Map<FigureLabel, string>();
  for (const pass of [true, false]) {
    for (const l of named) {
      if (placed.has(l) || typeof l.part !== 'string') continue;
      const exact = normalizePart(l.part) in glyph.anchors;
      if (exact !== pass) continue;
      const name = resolveAnchorName(glyph, l.part, taken);
      if (!name) continue;
      taken.add(name);
      placed.set(l, name);
    }
  }

  const anchored: FigureLabel[] = [];
  for (const l of named) {
    const name = placed.get(l);
    if (name) {
      const [x, y] = glyph.anchors[name];
      anchored.push({ ...l, x, y });
    } else if (import.meta.env?.DEV) {
      console.warn(`[glyphs] no free anchor for part "${l.part}"`);
    }
  }
  if (anchored.length) return anchored;

  return glyph.defaults.flatMap((part) => {
    const anchor = glyph.anchors[part];
    return anchor ? [{ text: humanize(part), x: anchor[0], y: anchor[1] }] : [];
  });
}

export function compileFigure(block: DiagramBlock): CompiledDiagram | null {
  /* Shipped art wins over anything that arrives on the wire. A synthesised
     glyph has passed a vision critic; a hand-authored one has passed a person,
     and letting the lesson payload override `heart` would swap the reviewed
     picture for an unreviewed one with nothing on screen to say so. */
  const glyph = resolveGlyph(block.glyph) ?? runtimeGlyph(block.glyph_spec);
  const figW = glyph ? glyph.width : block.width;
  const figH = glyph ? glyph.height : block.height;
  let items: DrawCommand[] = glyph ? glyph.build() : (block.items ?? []).slice();
  if (!items.length) return null;

  const labels: PlacedLabel[] = anchorLabels(glyph, block.labels ?? [])
    .map((l: FigureLabel) => {
      if (!l || typeof l.text !== 'string' || !l.text.trim()) return null;
      const ax = clamp(asNumber(l.x, figW / 2), 0, figW);
      const ay = clamp(asNumber(l.y, figH / 2), 0, figH);
      const side: 'left' | 'right' =
        l.side === 'left' || l.side === 'right' ? l.side : ax < figW / 2 ? 'left' : 'right';
      return { text: fitLabel(l.text, 22), ax, ay, side, role: l.role ?? null, sy: ay };
    })
    .filter((l): l is PlacedLabel => l !== null)
    .slice(0, 10);

  /* A figure the model drew itself may carry its own motion. Its label points
     stand in for anchors, so a label on a moving part follows it exactly as it
     would on a stock rig. */
  const liveAnchors: Record<string, [number, number]> = {};
  labels.forEach((l, i) => { liveAnchors[`label_${i}`] = [l.ax, l.ay]; });
  const live = glyph ? null : liveFigure(block, liveAnchors);
  if (live) items = live.items;

  if (!labels.length) {
    return { width: figW, height: figH, items, rightEligible: figW <= 300, originX: 0 };
  }

  const left = labels.filter((l) => l.side === 'left');
  const right = labels.filter((l) => l.side === 'right');
  arrangeSide(left, figH, -6, 0);
  arrangeSide(right, figH, figW + 6, figW);

  const gutterOf = (list: PlacedLabel[]) =>
    list.length ? Math.max(...list.map((l) => measureTextWidth(l.text, 12, 600))) + 18 : 0;
  const gutterL = gutterOf(left);
  const gutterR = gutterOf(right);

  /* On a rig, an anchor can sit on a part that moves (the piston). Its dot
     rides with the part and its leader stretches to follow, while the label
     itself stays parked in the gutter. Matched by position, because labels
     carry the anchor's coordinates rather than its name by this point. */
  const rig = glyph?.rig ?? live?.rig;
  const anchorTable = glyph ? glyph.anchors : liveAnchors;
  const movingAt = new Map<string, string>();
  if (rig) {
    for (const [anchor, part] of Object.entries(rig.anchorParts)) {
      const at = anchorTable[anchor];
      if (at) movingAt.set(`${at[0]},${at[1]}`, part);
    }
  }

  /* A figure with no moving parts still follows the voice: the label of the
     part being talked about lifts, with its leader and dot, and the other
     labels step back (board/rigs/walk.ts). */
  const walkNames: string[] = [];
  let maxSlot = 0;
  for (const l of [...left, ...right]) {
    const isLeft = l.side === 'left';
    const textX = isLeft ? -10 : figW + 10;
    const leadX = isLeft ? -6 : figW + 6;
    const part = rig ? movingAt.get(`${l.ax},${l.ay}`) : undefined;
    const leader: DrawCommand = {
      type: 'line',
      x1: r1(leadX), y1: r1(l.sy), x2: r1(l.ax), y2: r1(l.ay),
      stroke: MUTED_STROKE, strokeWidth: 1.25,
    };
    const dot: DrawCommand = {
      type: 'circle', cx: r1(l.ax), cy: r1(l.ay), r: 2, stroke: MUTED_STROKE, fill: MUTED_STROKE, strokeWidth: 1,
    };
    if (rig && part) {
      leader.anim = { rig: rig.name, part, follow: 'end' };
      dot.anim = { rig: rig.name, part };
    }
    if (!rig) {
      leader.walk = `c${walkNames.length}`;
      dot.walk = `c${walkNames.length}`;
    }
    items.push(leader, dot);
    const key = typeof l.role === 'string' ? l.role.trim().toLowerCase() : l.role;
    const color = isRole(key) ? ROLES[key].stroke : INK_STROKE;
    items.push({
      type: 'text',
      x: r1(textX), y: r1(l.sy + 4),
      content: l.text, color, fontSize: 12, anchor: isLeft ? 'end' : 'start',
      ...(rig ? {} : { walk: `m${walkNames.length}` }),
    });
    walkNames.push(l.text);
    maxSlot = Math.max(maxSlot, l.sy);
  }

  const width = r1(gutterL + figW + gutterR);
  return {
    width,
    height: r1(Math.max(figH, maxSlot + 12)),
    items,
    rightEligible: width <= 300,
    originX: r1(gutterL),
    walk: !rig && walkNames.length >= 2 ? walkNames : undefined,
  };
}
