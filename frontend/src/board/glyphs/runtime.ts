/* Glyphs that were not in the bundle when it was built.

   The registry is compiled: `specs/*.json` is globbed at build time, so art
   drawn AFTER a deploy cannot be in it. Those glyphs live in Mongo and ride to
   the board inside the lesson itself, as `glyph_spec` on the figure block (see
   backend/glyph_store.py). This module turns one of those payloads into a
   Glyph, and is the only place a spec from off the wire is trusted.

   Two rules it exists to enforce:

   - **A bad spec must not take the board down.** `specToGlyph` throws on an
     unknown op or a missing anchor, which is right for a build-time glob — you
     want the build to fail. Here the same throw would blank a lesson mid-render
     over one figure, so it is caught and the figure falls back to whatever the
     model drew itself.
   - **Build each spec once.** A lesson re-renders on every step; recompiling
     the same twenty shapes each time is pure waste. Keyed on the spec OBJECT,
     so it also holds across steps that share a block, and lets go of the whole
     lesson's specs when the lesson does. */

import { specToGlyph, type GlyphSpec } from './spec';
import { traceGlyph } from './trace';
import type { Glyph } from './types';
import { fitMotion, partsFromShapes, repairMotion, type MotionSpec } from '../rigs/motionSpec';

/* Motion off the wire gets the same mechanical help a model-drawn figure's
   does (rigs/liveMotion.ts): drop what cannot work, shrink what would carry a
   part out of the box. A spec drawn during the request (backend/live_glyph.py)
   has had no critic and no browser, so this is the only fitting it ever gets;
   one that came through the synthesis pipeline was fitted there and passes
   through unchanged. Returns undefined when nothing usable is left. */
function fittedMotion(raw: GlyphSpec): MotionSpec | undefined {
  const still = specToGlyph({ ...raw, motion: undefined });
  const items = still.build();
  const box = { width: raw.width, height: raw.height, anchors: raw.anchors };
  const repaired = repairMotion(raw.motion as MotionSpec, items, partsFromShapes(raw.shapes));
  if (!repaired.spec.motions.length) return undefined;
  const fitted = fitMotion(raw.name, items, repaired.spec, box);
  const final = repairMotion(fitted.spec, items);
  if (!final.spec.motions.length) return undefined;
  // Parts stay on the shapes: specToGlyph reads them from there.
  const motion: MotionSpec = { ...final.spec };
  delete motion.parts;
  return motion;
}

/* null is cached too: a spec that failed to build will fail identically every
   render, and re-throwing it sixty times a lesson costs the same as building
   the good ones. */
const BUILT = new WeakMap<object, Glyph | null>();

/** Build a Glyph from a spec that arrived with the lesson, or null if unusable. */
export function runtimeGlyph(spec: unknown): Glyph | null {
  if (!spec || typeof spec !== 'object') return null;
  const key = spec as object;
  const cached = BUILT.get(key);
  if (cached !== undefined) return cached;

  const raw = spec as GlyphSpec;
  let built: Glyph | null = null;
  // A dry run (values in boxes, moved step by step) is a different kind of
  // spec with its own compiler; it shares only the way it reaches the board.
  if ((spec as { kind?: unknown }).kind === 'trace') {
    try {
      built = traceGlyph(spec);
    } catch (err) {
      if (import.meta.env?.DEV) console.warn('[glyphs] trace rejected:', (err as Error).message);
      built = null;
    }
    BUILT.set(key, built);
    return built;
  }
  try {
    built = specToGlyph(raw.motion ? { ...raw, motion: fittedMotion(raw) } : raw);
  } catch (err) {
    // Not thrown on: a synthesised glyph is a nice-to-have, and the block still
    // has the model's own items to fall back to.
    if (import.meta.env?.DEV) {
      console.warn('[glyphs] runtime spec rejected:', (err as Error).message);
    }
    // Bad MOTION must not cost the picture, though: a still drawing of the
    // right object beats the model's fallback primitives.
    if (raw.motion) {
      try {
        built = specToGlyph({ ...raw, motion: undefined });
      } catch {
        built = null;
      }
    }
  }
  BUILT.set(key, built);
  return built;
}
