/* Live motion — a figure the lesson model drew itself, moving in the same lesson.

   Stock glyphs get their motion from reviewed overlays, and synthesised ones
   from a pipeline that takes minutes. Neither helps the first student to ask
   about something the library has never seen: that lesson's figure is the
   model's own handful of primitives, and until now it stood still.

   So the model may tag those primitives with `part` and send a `motion` block
   beside them, in the same vocabulary as every other rig (motionSpec.ts). It
   costs no extra model call and no server-side tooling, because the checks
   run here, on the board, with the board's own code:

     repairMotion  drops what cannot work (dangling parts, text, bad numbers)
     fitMotion     shrinks or drops whatever would carry a part out of its box
     compileMotion validates what is left and builds the rig

   Anything that still fails leaves the figure exactly as it was: still. A
   model's motion is never allowed to cost the picture it was added to. */

import type { DiagramBlock, DrawCommand } from '../../types/lesson';
import type { Pt } from '../glyphs/kit';
import { compileMotion, fitMotion, partsFromShapes, repairMotion, type MotionSpec } from './motionSpec';
import type { Rig } from './types';

export interface LiveFigure {
  items: DrawCommand[];
  rig: Rig;
}

/* Compiled once per block object: a lesson re-renders on every step, and the
   same figure would otherwise be repaired, fitted and compiled each time.
   null is cached too, for a motion that failed and will fail identically. */
const BUILT = new WeakMap<object, LiveFigure | null>();

/** Small stable hash, so one figure keeps one rig name across renders and two
    figures in a lesson never share one. */
function hash(text: string): string {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(36);
}

/**
 * The block's own items with its motion compiled onto them, or null when the
 * block carries no usable motion. `anchors` are the label points, so a label
 * on a moving part gets a leader that follows it.
 */
export function liveFigure(block: DiagramBlock, anchors: Record<string, Pt>): LiveFigure | null {
  const raw = block.motion;
  if (!raw || typeof raw !== 'object' || !Array.isArray(block.items) || !block.items.length) return null;
  const cached = BUILT.get(block);
  if (cached !== undefined) return cached ? { ...cached, items: cached.items.slice() } : null;

  let built: LiveFigure | null = null;
  try {
    const items = block.items;
    const box = { width: block.width, height: block.height, anchors };
    const name = `live_${hash(JSON.stringify([raw, items.length, block.width, block.height, block.caption ?? '']))}`;
    const repaired = repairMotion(raw as MotionSpec, items, partsFromShapes(items));
    if (repaired.spec.motions.length) {
      const fitted = fitMotion(name, items, repaired.spec, box);
      if (fitted.spec.motions.length) {
        // fitMotion may have dropped a motion a link was pinned to; one more
        // repair pass lets the link go with it instead of failing the compile.
        const final = repairMotion(fitted.spec, items);
        if (final.spec.motions.length) built = compileMotion(name, items, final.spec, box);
      }
    }
  } catch (err) {
    if (import.meta.env?.DEV) console.warn('[rigs] live motion rejected:', (err as Error).message);
    built = null;
  }
  BUILT.set(block, built);
  return built ? { ...built, items: built.items.slice() } : null;
}
