/* Which way a rig should be moving on the current step.

   The AI writes `animate` on a STEP, not on the figure, because the figure is
   drawn once and then narrated over several steps ("first the intake…", "now
   the power stroke…"). A directive is sticky: it holds from its step until a
   later step in the same scene sets another one. Steps before the rig was
   drawn cannot drive it — the rig did not exist yet. */

import type { AnimateDirective, AnimateMode, LessonStep } from '../../types/lesson';
import { normalizePart, resolveGlyph } from '../glyphs';
import { resolveState, type ResolvedDirective } from './motion';
import type { Rig } from './types';

const MODES: readonly AnimateMode[] = ['cycle', 'focus', 'hold', 'play'];

/** Does this directive address this rig? An untargeted one addresses any. */
function targets(d: AnimateDirective, rig: Rig): boolean {
  if (!d.glyph) return true;
  const named = resolveGlyph(d.glyph);
  return named?.rig ? named.rig.name === rig.name : normalizePart(d.glyph) === rig.name;
}

/** Clean one raw directive against a rig. Unknown states and modes degrade to
    the whole cycle rather than to stillness: a moving engine with the wrong
    stroke lit is a smaller error than a figure that silently stopped. */
export function normalizeDirective(rig: Rig, d: AnimateDirective | null | undefined): ResolvedDirective {
  const state = resolveState(rig, d?.state);
  const raw = typeof d?.mode === 'string' ? (d.mode.trim().toLowerCase() as AnimateMode) : null;
  let mode: AnimateMode = raw && MODES.includes(raw) ? raw : state ? 'focus' : 'cycle';
  if ((mode === 'focus' || mode === 'play') && !state) mode = 'cycle';
  return { mode, state };
}

/** The directive in force at `current` for a rig first drawn at `rigStep`. */
export function resolveDirective(
  steps: readonly LessonStep[], rigStep: number, current: number, rig: Rig,
): ResolvedDirective {
  const scene = steps[rigStep]?.scene;
  let found: AnimateDirective | null = null;
  for (let i = rigStep; i <= current && i < steps.length; i++) {
    const step = steps[i];
    if (!step || step.scene !== scene) break;
    const d = step.animate;
    if (d && typeof d === 'object' && targets(d, rig)) found = d;
  }
  // A rig that can read the lesson for itself does so unless a step named one
  // of ITS states: an untargeted directive written for an engine in the same
  // scene must not freeze the flow chart beside it.
  if (rig.follow && !(found && resolveState(rig, found.state))) {
    return rig.follow(steps, rigStep, Math.min(current, steps.length - 1));
  }
  return normalizeDirective(rig, found);
}
