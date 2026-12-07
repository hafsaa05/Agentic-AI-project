/* Stock glyph registry.

   A glyph is code-owned art for a real object. The AI picks one by NAME and
   says which parts to label; it never writes geometry. That is what makes a
   heart drawable at all — an anatomical heart is ~30 primitives, far past what
   a model can hand-place correctly, and past the token budget besides.

   Adding one: either author `<name>.ts` exporting a Glyph and register it in
   registry.ts, or drop `<name>.json` into specs/ — the latter registers itself.
   Either way add the same name to GLYPH_NAMES in backend/models/glyphs.py. A
   test asserts the two lists stay in sync — a name the prompt offers but the
   board lacks would silently degrade to a text block. */

import { OFFERED, REGISTRY } from './registry';
import type { Glyph } from './types';

/** "Right Atrium", "right-atrium" and "right atrium" all key the same anchor. */
export function normalizePart(s: string): string {
  return s.trim().toLowerCase().replace(/[\s\-/]+/g, '_').replace(/[^a-z0-9_]/g, '');
}

const INDEX = new Map<string, Glyph>();
for (const [name, glyph] of Object.entries(REGISTRY)) {
  INDEX.set(normalizePart(name), glyph);
  for (const alias of glyph.aliases ?? []) INDEX.set(normalizePart(alias), glyph);
}

/** Look up a glyph by name or alias. Unknown names return null — the caller
    falls back to the model's own items, never to a guessed picture. */
export function resolveGlyph(name?: string | null): Glyph | null {
  if (typeof name !== 'string' || !name.trim()) return null;
  return INDEX.get(normalizePart(name)) ?? null;
}

/** Canonical names, for the prompt-sync test and the gallery. */
/** Only the OFFERED set: a draft the model could name would render art that
    is not ready, which is the whole reason drafts are a separate tier. */
export const GLYPH_NAMES: string[] = Object.keys(OFFERED).sort();

export type { Glyph } from './types';

/* ── Part resolution ───────────────────────────────────────────────────────
   The model writes the ordinary name for a part, which is usually but not
   always the anchor key: "aortic arch" for `aorta`, "ventricle_left" for
   `left_ventricle`. Matching loosely recovers those without ever guessing.

   Scoring is token overlap on 4-character stems, and a match is only accepted
   when it is UNAMBIGUOUS. That second condition is the important one: "vena
   cava" scores equally against `superior_vena_cava` and `inferior_vena_cava`,
   and labelling the wrong vessel is worse than labelling neither. */

const STEM = 4;
const MIN_SCORE = 0.5;
const MIN_LEAD = 0.15;

const stems = (key: string): Set<string> =>
  new Set(key.split('_').filter(Boolean).map((t) => t.slice(0, STEM)));

function overlap(a: Set<string>, b: Set<string>): number {
  let shared = 0;
  for (const t of a) if (b.has(t)) shared += 1;
  const union = a.size + b.size - shared;
  return union ? shared / union : 0;
}

/** Name the glyph anchor a part refers to, or null when the name is unknown,
    matches two anchors equally well, or names an anchor already labelled.

    `taken` prevents two labels landing on one point. It deliberately does NOT
    open up second place: a real lesson asked for both "right_atrium" and the
    typo "right_atricle", and the typo scores a perfect 1.0 against
    `right_atrium`. Falling through to the next-best anchor would have pinned it
    on `right_ventricle` and confidently labelled the wrong chamber. */
export function resolveAnchorName(
  glyph: Glyph,
  part: string,
  taken?: ReadonlySet<string>,
): string | null {
  const key = normalizePart(part);
  if (glyph.anchors[key]) return taken?.has(key) ? null : key;

  // Names a lesson really writes for this glyph's parts ("a = 3" on a right
  // triangle is the side called `adjacent` here): the whole name, or its
  // first word when the rest is a value.
  const alias = glyph.partAliases?.[key] ?? glyph.partAliases?.[key.split('_').filter(Boolean)[0] ?? ''];
  if (alias && glyph.anchors[alias]) return taken?.has(alias) ? null : alias;

  const wanted = stems(key);
  let bestName: string | null = null;
  let best = 0;
  let runnerUp = 0;
  // Scored across ALL anchors, taken ones included, so excluding one can never
  // promote a worse match into an ambiguity it would otherwise have lost.
  for (const name of Object.keys(glyph.anchors)) {
    const score = overlap(wanted, stems(name));
    if (score > best) {
      runnerUp = best;
      best = score;
      bestName = name;
    } else if (score > runnerUp) {
      runnerUp = score;
    }
  }
  if (best < MIN_SCORE || best - runnerUp < MIN_LEAD) return null;
  return bestName && taken?.has(bestName) ? null : bestName;
}

/** Coordinates for a part name. Convenience over resolveAnchorName. */
export function resolveAnchor(glyph: Glyph, part: string): [number, number] | null {
  const name = resolveAnchorName(glyph, part);
  return name ? glyph.anchors[name] : null;
}
