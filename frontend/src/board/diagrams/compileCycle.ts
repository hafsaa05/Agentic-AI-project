/* cycle — a repeating loop (water cycle, cardiac cycle, Krebs). Label pills
   sit on a circle, joined clockwise by arc connectors with arrowheads; link
   labels ride outside the arcs, an optional title sits at the hub. */

import type { CycleNode, DiagramBlock, DrawCommand, RoleName } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import type { AmbientSlot } from '../rigs/ambient';
import { clamp, type CompiledDiagram, tagAmb, tagWalk, fitLabel, INK_STROKE, MUTED_STROKE, r1, roleColors } from './contract';

const PILL_H = 26;
const LINK_FS = 11;
/** Clear space between a pill and the arc leaving it. */
const ARC_INSET = 10;
/** Shortest arc still worth drawing an arrowhead on, in radians. */
const MIN_ARC = 0.22;
/** A circle wider than this stops being a diagram and starts being a poster. */
const MAX_R = 210;
/** The board's full-width band (MARGIN_R - MARGIN_L in layoutEngine). */
const BAND_W = 660;

/** How much of the circle a pill of width `w` covers, measured from the hub.
 *  The width is a CHORD, so `w / 2R` — the obvious arc-length reading — over-
 *  states it by a fifth on a wide pill, and four of those ate the whole gap
 *  between the pills: the arrows came out as 20px stubs floating in space. */
const pillHalfAngle = (w: number, r: number) => Math.atan(w / (2 * r));

interface Node {
  text: string;
  role: RoleName | null;
}

/* How long a node label may be, by how many of them share the circle. Six
   26-character pills need a circle so big that the whole diagram stops fitting
   the board's band — and then the arrows between them get squeezed out too.
   The board's answer to a crowded cycle is shorter names, not a bigger board;
   the prompt asks for these lengths, and this is what enforces them. */
const NODE_CHARS = (n: number) => (n >= 5 ? 16 : 26);

function cleanNodes(block: DiagramBlock): Node[] {
  const kept = (block.nodes ?? [])
    .map((n: CycleNode | string) => {
      if (typeof n === 'string') return { text: n.trim(), role: null };
      if (!n || typeof n.text !== 'string' || !n.text.trim()) return null;
      return { text: n.text.trim(), role: n.role ?? null };
    })
    .filter((n): n is Node => n !== null && n.text.length > 0)
    .slice(0, 6);
  const limit = NODE_CHARS(kept.length);
  return kept.map((n) => ({ ...n, text: fitLabel(n.text, limit) }));
}

/** Box of the arc from a0 to a1 (clockwise, a1 > a0) on a circle of radius R.
 *  The endpoints alone are not enough: an arc that sweeps past an axis reaches
 *  the full radius there. Padded for the 2px stroke and the arrowhead, whose
 *  barbs splay ~3.5px off the tangent at the far end. */
function arcBox(a0: number, a1: number, R: number) {
  const xs = [Math.cos(a0), Math.cos(a1)];
  const ys = [Math.sin(a0), Math.sin(a1)];
  for (let k = Math.ceil(a0 / (Math.PI / 2)); (k * Math.PI) / 2 <= a1; k += 1) {
    xs.push(Math.cos((k * Math.PI) / 2));
    ys.push(Math.sin((k * Math.PI) / 2));
  }
  const reach = 6;
  return {
    x0: R * Math.min(...xs) - reach, x1: R * Math.max(...xs) + reach,
    y0: R * Math.min(...ys) - reach, y1: R * Math.max(...ys) + reach,
  };
}

export function compileCycle(block: DiagramBlock): CompiledDiagram | null {
  const nodes = cleanNodes(block);
  if (nodes.length < 3) return null;
  const links = (block.links ?? []).map((l) => (typeof l === 'string' ? fitLabel(l, 18) : ''));

  const N = nodes.length;
  const widths = nodes.map((n) => Math.max(64, measureTextWidth(n.text, 13, 600) + 20));
  const maxW = Math.max(...widths);
  /* Radius. Two things set it, and only one of them used to:

     - chord: adjacent pills must not touch, which needs their CENTRES
       (maxW + 18) apart around the circle;
     - arc: what is left of the circle after both pills is the connector, and
       it has to still read as an arrow. That is an ANGULAR budget, and the
       18-unit chord gap does not buy it back — the two insets eat more arc
       than the gap provides. A five- or six-node cycle therefore came out with
       NO arrows at all: pills on an invisible circle, which does not read as a
       cycle, and no contract rule can see an arrow that was never drawn.

     `arcSpan` rises with R and never falls, so bisection finds the smallest
     circle that fits an arrow. Starting from the chord radius means a cycle
     that already had room keeps exactly the size it had. */
  const maxLinkW = Math.max(0, ...links.filter(Boolean).map((l) => measureTextWidth(l, LINK_FS, 600)));
  const chordR = (maxW + 18) / (2 * Math.sin(Math.PI / N));
  const arcSpan = (r: number) =>
    (2 * Math.PI) / N - 2 * pillHalfAngle(maxW, r) - (2 * ARC_INSET) / r;
  /* Ceiling on growth: whatever hangs off the circle — half a pill, or a link
     label starting 18 out from it — still has to land inside the board's
     full-width band, or the layout scales the whole diagram down and takes the
     label sizes with it. */
  const overhang = Math.max(maxW / 2, maxLinkW ? 18 + maxLinkW : 0);
  const ceiling = clamp(BAND_W / 2 - overhang - 6, 70, MAX_R);
  const R = (() => {
    let lo = Math.max(70, Math.min(chordR, ceiling));
    if (chordR > ceiling) return chordR;          // pills must not touch, whatever it costs
    if (arcSpan(lo) >= MIN_ARC) return lo;        // already roomy — keep the old size
    if (arcSpan(ceiling) < MIN_ARC) return ceiling;
    let hi = ceiling;
    for (let k = 0; k < 24; k += 1) {
      const mid = (lo + hi) / 2;
      if (arcSpan(mid) >= MIN_ARC) hi = mid;
      else lo = mid;
    }
    return hi;
  })();
  const angleOf = (i: number) => -Math.PI / 2 + (i * 2 * Math.PI) / N;

  /* The connector arc from node i to node i+1, inset to clear both pills.
     Null when the two pills leave no room between them for an arc. */
  const arcs = nodes.map((_, i) => {
    const a0 = angleOf(i) + pillHalfAngle(widths[i], R) + ARC_INSET / R;
    const a1 = angleOf(i + 1) - pillHalfAngle(widths[(i + 1) % N], R) - ARC_INSET / R;
    return a1 > a0 + 0.05 ? { a0, a1 } : null;
  });

  /* Where each link label lands, relative to the hub. A label used to be
     CENTRED on the arc midpoint, so it grew symmetrically — half of it toward
     the pill on each side. On a four-node cycle the midpoint is only 45° from
     both neighbours, and "align at equator" grew straight into "Anaphase".
     Anchoring it to grow AWAY from the hub keeps that half out of the way; the
     ones near the vertical stay centred, where there is no pill to hit. */
  const linkPlacements = arcs.map((arc, i) => {
    const link = links[i] ?? '';
    if (!arc || !link) return null;
    const am = (arc.a0 + arc.a1) / 2;
    const w = measureTextWidth(link, LINK_FS, 600);
    const anchor: 'start' | 'middle' | 'end' =
      Math.cos(am) > 0.25 ? 'start' : Math.cos(am) < -0.25 ? 'end' : 'middle';
    const x = (R + 18) * Math.cos(am);
    const y = (R + 18) * Math.sin(am) + 4;
    const x0 = anchor === 'start' ? x : anchor === 'end' ? x - w : x - w / 2;
    return { link, anchor, x, y, box: { x0, x1: x0 + w, y0: y - LINK_FS * 0.8, y1: y + LINK_FS * 0.25 } };
  });

  /* Size the box from what is actually in it. The old constants guessed at how
     far a link label reached and had to guess conservatively in every direction
     at once; measuring is both tighter and exact.

     The arcs need their own entry. Pills sit centred ON the circle, so their
     corners bound the circle only in the four directions a pill happens to
     face — between them the arc bulges out to the full radius, which on a
     3-node cycle is 0.5R below the lowest pill. */
  const boxes = [
    ...nodes.map((_, i) => {
      const th = angleOf(i);
      const px = R * Math.cos(th);
      const py = R * Math.sin(th);
      return { x0: px - widths[i] / 2, x1: px + widths[i] / 2, y0: py - PILL_H / 2, y1: py + PILL_H / 2 };
    }),
    ...arcs.filter((a) => a !== null).map((a) => arcBox(a.a0, a.a1, R)),
    ...linkPlacements.filter((p) => p !== null).map((p) => p.box),
  ];
  const PAD = 6;
  const minX = Math.min(...boxes.map((b) => b.x0)) - PAD;
  const minY = Math.min(...boxes.map((b) => b.y0)) - PAD;
  const W = Math.max(...boxes.map((b) => b.x1)) + PAD - minX;
  const H = Math.max(...boxes.map((b) => b.y1)) + PAD - minY;
  const cx0 = -minX;
  const cy0 = -minY;

  const items: DrawCommand[] = [];
  const ambient: Record<string, AmbientSlot> = {};
  const title = typeof block.title === 'string' && block.title.trim() ? fitLabel(block.title, 24) : null;
  if (title) {
    items.push({ type: 'text', x: r1(cx0), y: r1(cy0 + 5), content: title, color: INK_STROKE, fontSize: 14, font: 'display' });
  }

  nodes.forEach((node, i) => {
    const w0 = items.length;
    const th = angleOf(i);
    const px = cx0 + R * Math.cos(th);
    const py = cy0 + R * Math.sin(th);
    const w = widths[i];
    const colors = roleColors(node.role, 'process');
    items.push({
      type: 'rect', x: r1(px - w / 2), y: r1(py - PILL_H / 2), w: r1(w), h: PILL_H, rx: 13,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 2,
    });
    items.push({ type: 'text', x: r1(px), y: r1(py + 4.5), content: node.text, color: colors.onFill, fontSize: 13 });
    tagWalk(items, w0, `m${i}`);

    // Clockwise arc connector to the next node, inset to clear both pills.
    const arc = arcs[i];
    if (arc) {
      const { a0, a1 } = arc;
      const sx = cx0 + R * Math.cos(a0);
      const sy = cy0 + R * Math.sin(a0);
      const ex = cx0 + R * Math.cos(a1);
      const ey = cy0 + R * Math.sin(a1);
      items.push({
        type: 'path',
        d: `M${r1(sx)} ${r1(sy)} A${r1(R)} ${r1(R)} 0 0 1 ${r1(ex)} ${r1(ey)}`,
        stroke: INK_STROKE, fill: 'none', strokeWidth: 2,
      });
      // Dashes run clockwise round the loop: the cycle turns.
      tagAmb(items, items.length - 1, ambient, `f${i}`, { kind: 'flow' });
      // Arrowhead along the clockwise tangent at the arc end.
      const phi = Math.atan2(Math.cos(a1), -Math.sin(a1));
      const hs = 8;
      for (const spread of [-0.45, 0.45]) {
        items.push({
          type: 'line',
          x1: r1(ex), y1: r1(ey),
          x2: r1(ex - hs * Math.cos(phi + spread)), y2: r1(ey - hs * Math.sin(phi + spread)),
          stroke: INK_STROKE, strokeWidth: 2,
        });
      }
      const placed = linkPlacements[i];
      if (placed) {
        items.push({
          type: 'text',
          x: r1(cx0 + placed.x), y: r1(cy0 + placed.y),
          content: placed.link, color: MUTED_STROKE, fontSize: LINK_FS, anchor: placed.anchor,
        });
      }
    }
    tagWalk(items, w0, `c${(i + 1) % N}`);   // the arc leads INTO the next node
  });

  return { width: r1(W), height: r1(H), items, rightEligible: W <= 300, walk: nodes.map((nd) => nd.text), ambient };
}
