/* stack — a layered structure read top to bottom (OSI model, atmosphere,
   rock strata, Maslow, trophic levels). Bands are sized to the widest label,
   so text can never overflow its band; `pyramid` and `funnel` taper the band
   widths while keeping every label inside its own band. */

import type { DiagramBlock, DrawCommand, RoleName, StackLayer } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import { type CompiledDiagram, tagWalk, fitText, MUTED_STROKE, r1, roleColors } from './contract';

const BAND_H = 34;
const BAND_GAP = 4;
const PAD_X = 26; // label breathing room inside a band
const MIN_W = 210;
const MAX_W = 470;
const NOTE_GAP = 12;
const LABEL_FS = 13.5;
const NOTE_FS = 11;
/* Narrowest band as a fraction of the widest, for the tapering shapes. Chosen
   so a 6-layer pyramid still leaves the apex band wide enough to read. */
const TAPER = 0.46;

type Shape = 'layers' | 'pyramid' | 'funnel';

interface Layer {
  text: string;
  note: string | null;
  role: RoleName | null;
}

const DEFAULT_ROLES: RoleName[] = ['water', 'plant', 'energy', 'heat', 'abstract', 'structure'];

function cleanLayers(block: DiagramBlock): Layer[] {
  return (block.layers ?? [])
    .map((l: StackLayer | string) => {
      if (typeof l === 'string') return { text: l.trim(), note: null, role: null };
      if (!l || typeof l.text !== 'string' || !l.text.trim()) return null;
      return {
        text: l.text.trim(),
        note: typeof l.note === 'string' && l.note.trim() ? l.note.trim() : null,
        role: l.role ?? null,
      };
    })
    .filter((l): l is Layer => l !== null && l.text.length > 0)
    .slice(0, 6);
}

function shapeOf(block: DiagramBlock): Shape {
  const s = typeof block.shape === 'string' ? block.shape.trim().toLowerCase() : '';
  return s === 'pyramid' || s === 'funnel' ? s : 'layers';
}

/** Band width for row `i` of `n`, as a fraction of the widest band. */
function widthFactor(shape: Shape, i: number, n: number): number {
  if (shape === 'layers' || n < 2) return 1;
  const t = i / (n - 1); // 0 at the top row, 1 at the bottom
  return shape === 'pyramid' ? TAPER + (1 - TAPER) * t : 1 - (1 - TAPER) * t;
}

export function compileStack(block: DiagramBlock): CompiledDiagram | null {
  const layers = cleanLayers(block);
  if (layers.length < 2) return null;
  const shape = shapeOf(block);
  const n = layers.length;

  // Size the widest band so that EVERY label fits the band it actually lands
  // in — a tapered top band needs more total width than a flat one.
  const needed = layers.map(
    (l, i) => (measureTextWidth(l.text, LABEL_FS, 600) + PAD_X) / widthFactor(shape, i, n),
  );
  const W = Math.min(MAX_W, Math.max(MIN_W, ...needed));

  const notes = layers.filter((l) => l.note);
  const noteW = notes.length
    ? Math.max(...notes.map((l) => measureTextWidth(l.note as string, NOTE_FS, 600))) + NOTE_GAP
    : 0;

  const items: DrawCommand[] = [];
  layers.forEach((layer, i) => {
    const w0 = items.length;
    const bw = W * widthFactor(shape, i, n);
    const bx = (W - bw) / 2;
    const by = i * (BAND_H + BAND_GAP);
    const colors = roleColors(layer.role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    items.push({
      type: 'rect', x: r1(bx), y: r1(by), w: r1(bw), h: BAND_H, rx: 6,
      stroke: colors.stroke, fill: colors.fill, strokeWidth: 2,
    });
    items.push({
      type: 'text',
      x: r1(bx + bw / 2), y: r1(by + BAND_H / 2 + 4.5),
      content: fitText(layer.text, LABEL_FS, bw - PAD_X + 12, 600),
      color: colors.onFill, fontSize: LABEL_FS,
    });
    if (layer.note) {
      items.push({
        type: 'text',
        x: r1(W + NOTE_GAP), y: r1(by + BAND_H / 2 + 4),
        content: layer.note, color: MUTED_STROKE, fontSize: NOTE_FS, anchor: 'start',
      });
    }
    tagWalk(items, w0, `m${i}`);
  });

  const width = r1(W + noteW);
  return {
    width,
    height: r1(n * (BAND_H + BAND_GAP) - BAND_GAP),
    items,
    rightEligible: width <= 300,
    walk: layers.map((l) => (l.note ? `${l.text} ${l.note}` : l.text)),
  };
}
