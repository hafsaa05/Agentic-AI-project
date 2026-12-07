/* Icon library — one-colour silhouettes of everyday things (a gavel, a ballot
   box, a party animal) for diagrams that are about PEOPLE and IDEAS rather than
   a physical object with labelled parts. Glyphs are anatomy; icons are symbols.

   Most icons are Material icon paths (muiIcons.ts, generated). A few symbols
   Material does not have — the two US party animals — are drawn here, in the
   same 24x24 box so every icon scales the same way.

   The model names an icon; code owns every coordinate. backend/models/icons.py
   carries the same name list for the prompt (test_icon_sync.py). */

import type { DrawCommand } from '../../types/lesson';
import { MUI_ICONS } from './muiIcons';
import { transformPath } from './svgPath';

interface HandIcon {
  /** Filled silhouette, 24x24. */
  body: string;
  /** Detail lines drawn in the BACKGROUND colour on top (an ear, an eye). */
  cuts?: string;
}

const HAND_ICONS: Record<string, HandIcon> = {
  // Side view, facing left: long ears, slim legs, rope tail.
  donkey: {
    body:
      'M6.5 10.4C8.4 9.5 15 9.3 17.6 9.9L19.6 9.2L21 12.7L20.3 13L18.9 11.1' +
      'C19 12.6 18.7 14 18.1 14.9L18.3 20.2L16.9 20.2L16.5 15.6L15.7 15.7L15.6 20.2L14.3 20.2L14.1 15.8' +
      'C12.2 16.1 10.4 16.1 9.1 15.8L8.9 20.2L7.6 20.2L7.4 15.5L6.7 15.3L6.4 20.2L5.1 20.2L5.3 14.4' +
      'C4.9 13.2 4.9 12.1 5.1 11.1L3.7 9.6L2.1 10.3C1.1 10.6 0.5 9.7 0.9 8.9L2.6 6.3L3.6 4.9' +
      'C3.3 3.4 3.3 1.4 4.2 1C4.9 1.2 5 3 4.9 4.4C5.4 3 6.2 1.2 7 1.1C7.6 1.5 6.8 3.6 5.8 5.3' +
      'C6.5 6.9 6.8 8.7 6.5 10.4Z',
    cuts: 'M3.3 6.4L3.4 6.4M1.4 9.2L1.5 9.2',
  },
  // Side view, facing left: domed back, trunk curling down, pillar legs.
  elephant: {
    body:
      'M6.8 8.6C9 6.1 16.2 6 19.1 8.4C20.2 9.4 20.6 10.9 20.4 12.4L21.8 14.6L21.1 15L20.1 13.4' +
      'C20 14.6 19.8 15.5 19.4 16.1L19.4 20.2L17.3 20.2L17.1 16.7L16 16.9L16 20.2L13.9 20.2L13.8 16.9' +
      'C12.6 17.1 11.6 17.1 10.7 16.9L10.6 20.2L8.5 20.2L8.4 16.4L7.7 16.1L7.6 20.2L5.5 20.2L5.6 14.6' +
      'C5 13.9 4.6 13.3 4.3 12.6C3.6 13.9 3.5 15.4 3.8 16.8L4.4 16.8L4.4 17.6L2.6 17.6' +
      'C2 15.4 2.1 12.6 2.9 10.4C3.7 8.6 5.3 7.8 6.8 8.6Z',
    cuts: 'M7.4 9.6C9.4 9.4 10.4 11 10 13.2C9.6 14.6 8.2 14.8 7.4 14M5 10.2L5.1 10.2M5.4 12.9C5.2 13.8 4.6 14.2 4 14.1',
  },
};

export const ICON_NAMES: readonly string[] = Object.freeze(
  [...Object.keys(MUI_ICONS), ...Object.keys(HAND_ICONS)].sort(),
);

const key = (name: unknown): string | null =>
  typeof name === 'string' && name.trim()
    ? name.trim().toLowerCase().replace(/[\s-]+/g, '_')
    : null;

/* Icons outside the bundle. The backend can resolve a model's word against the
   whole Material set (~2,200 icons); the paths of any it picks travel with the
   diagram block (`icon_paths`) and are registered here before it compiles.
   Bundled names always win, so a lesson can never redraw a built-in icon. */
const RUNTIME_ICONS = new Map<string, string[]>();
const PATH_CHARS = /^[MmLlHhVvCcSsQqTtAaZz0-9.,\s+eE-]+$/;

/** Register icon paths that arrived with a lesson. Malformed entries are dropped. */
export function registerIcons(paths: unknown): void {
  if (!paths || typeof paths !== 'object') return;
  for (const [name, parts] of Object.entries(paths as Record<string, unknown>)) {
    const k = key(name);
    if (!k || k in MUI_ICONS || k in HAND_ICONS || RUNTIME_ICONS.has(k)) continue;
    if (!Array.isArray(parts) || !parts.length || parts.length > 12) continue;
    if (!parts.every((p) => typeof p === 'string' && p.length < 6000 && PATH_CHARS.test(p))) continue;
    try {
      parts.forEach((p) => transformPath(p, 1, 0, 0)); // parses, or throws
    } catch {
      continue;
    }
    RUNTIME_ICONS.set(k, parts as string[]);
  }
}

/** Canonical icon name, or null if there is no such icon. Never guesses. */
export function resolveIcon(name: unknown): string | null {
  const k = key(name);
  if (!k) return null;
  // Aliases ("democrat" -> donkey) are resolved by the backend before the
  // lesson is stored, so the board only ever sees canonical names.
  return k in MUI_ICONS || k in HAND_ICONS || RUNTIME_ICONS.has(k) ? k : null;
}

/** Draw icon `name` in a size x size square whose top-left is (x, y).
    `color` fills the silhouette; `bg` paints detail lines over it. */
export function drawIcon(name: string, x: number, y: number, size: number, color: string, bg: string): DrawCommand[] {
  const k = resolveIcon(name);
  if (!k) return [];
  const s = size / 24;
  const out: DrawCommand[] = [];
  const hand = HAND_ICONS[k];
  const parts = hand ? [hand.body] : (MUI_ICONS[k] ?? RUNTIME_ICONS.get(k) ?? []);
  const d = parts.map((p) => transformPath(p, s, x, y)).join('');
  out.push({ type: 'path', d, stroke: color, fill: color, strokeWidth: 0.6 });
  if (hand?.cuts) {
    out.push({
      type: 'path', d: transformPath(hand.cuts, s, x, y), stroke: bg, fill: 'none',
      strokeWidth: Math.max(1.2, s * 0.55),
    });
  }
  return out;
}
