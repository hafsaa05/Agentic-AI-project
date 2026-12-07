/* Motion maths for rigs — all pure, so every piece is unit-testable without a
   DOM or a clock.

   Three layers:
   - kinematics (crankSlider): where real mechanisms put their parts;
   - pose algebra (poseTransform, posePoint): how a PartPose becomes an SVG
     transform, and where a point on the part ends up;
   - playback (advancePhase): how the phase moves each frame for a directive. */

import type { AnimateMode } from '../../types/lesson';
import type { PartPose, Rig } from './types';

/** Wrap any number into [0, 1). */
export function wrap01(x: number): number {
  const w = x - Math.floor(x);
  return w >= 1 ? 0 : w;
}

/* ── Kinematics ─────────────────────────────────────────────────────────── */

export interface CrankSlider {
  /** Crank pin position. */
  pinX: number;
  pinY: number;
  /** Piston (wrist) pin height — the slider. */
  wristY: number;
  /** Connecting-rod angle from straight down, degrees, clockwise on screen. */
  rodDeg: number;
}

/** Inline crank-slider: crank centre (cx, cy), crank radius r, rod length l,
    crank angle theta (radians, 0 = pin at top, clockwise on screen). The slider
    runs on the vertical line x = cx, above the crank. */
export function crankSlider(cx: number, cy: number, r: number, l: number, theta: number): CrankSlider {
  const s = Math.sin(theta);
  const c = Math.cos(theta);
  const pinX = cx + r * s;
  const pinY = cy - r * c;
  const wristY = cy - (r * c + Math.sqrt(l * l - r * r * s * s));
  // Rod points from the wrist pin down to the crank pin: (pinX - cx, pinY - wristY).
  // Rotating straight-down (0, 1) clockwise by a gives (-sin a, cos a).
  const rodDeg = (-Math.atan2(pinX - cx, pinY - wristY) * 180) / Math.PI;
  return { pinX, pinY, wristY, rodDeg };
}

/* ── Pose algebra ───────────────────────────────────────────────────────── */

const n3 = (v: number) => Math.round(v * 1000) / 1000;

/** SVG transform for a pose: translate · rotate(about o) · scale(about o). */
export function poseTransform(p: PartPose): string {
  const ox = p.ox ?? 0;
  const oy = p.oy ?? 0;
  const out: string[] = [];
  if (p.tx || p.ty) out.push(`translate(${n3(p.tx ?? 0)} ${n3(p.ty ?? 0)})`);
  if (p.rot) out.push(`rotate(${n3(p.rot)} ${n3(ox)} ${n3(oy)})`);
  const sx = p.sx ?? 1;
  const sy = p.sy ?? 1;
  if (sx !== 1 || sy !== 1) {
    out.push(`translate(${n3(ox)} ${n3(oy)}) scale(${n3(sx)} ${n3(sy)}) translate(${n3(-ox)} ${n3(-oy)})`);
  }
  return out.join(' ');
}

/** Where the rest-pose point (x, y) of a part lands under pose p. */
export function posePoint(p: PartPose, x: number, y: number): [number, number] {
  const ox = p.ox ?? 0;
  const oy = p.oy ?? 0;
  let px = ox + (x - ox) * (p.sx ?? 1);
  let py = oy + (y - oy) * (p.sy ?? 1);
  if (p.rot) {
    const a = (p.rot * Math.PI) / 180;
    const dx = px - ox;
    const dy = py - oy;
    px = ox + dx * Math.cos(a) - dy * Math.sin(a);
    py = oy + dx * Math.sin(a) + dy * Math.cos(a);
  }
  return [px + (p.tx ?? 0), py + (p.ty ?? 0)];
}

/* ── States ─────────────────────────────────────────────────────────────── */

/** The state whose window holds `phase`, or null. */
export function stateAt(rig: Rig, phase: number): string | null {
  const p = wrap01(phase);
  for (const [name, s] of Object.entries(rig.states)) {
    if (p >= s.from && p < s.to) return name;
  }
  return null;
}

/** Canonical state name for whatever a model wrote, or null if unknown. */
export function resolveState(rig: Rig, raw: unknown): string | null {
  if (typeof raw !== 'string') return null;
  const key = raw.trim().toLowerCase().replace(/[\s\-/]+/g, '_').replace(/_?stroke$/, '');
  if (!key) return null;
  if (key in rig.states) return key;
  const alias = rig.stateAliases?.[key];
  return alias && alias in rig.states ? alias : null;
}

/* ── Playback ───────────────────────────────────────────────────────────── */

export interface ResolvedDirective {
  mode: AnimateMode;
  /** A canonical state of the rig, or null for the whole cycle. */
  state: string | null;
}

/** Phase speed inside / outside the focused state, in cycles per period. Picked
    so a focused stroke takes about two seconds at the engine's 4 s period and
    the other three flick past in about one — slow enough to narrate over,
    fast enough that the mechanism still reads as one continuous machine. */
export const FOCUS_SLOW = 0.45;
export const FOCUS_FAST = 2.5;
/** How much faster than normal a hold catches up to its key frame. */
const HOLD_CATCHUP = 3;
/** A `play` directive further than this from its key frame skips ahead at
    PLAY_CATCHUP times the speed rather than replaying everything between. */
const PLAY_FAR_SECONDS = 7;
const PLAY_CATCHUP = 8;

/**
 * Next phase after `dt` seconds. Never runs backwards: a mechanism that
 * reverses to reach a key frame looks broken, so hold always goes forward,
 * the way the real crank would.
 *
 * `reduced` (prefers-reduced-motion) snaps to the key frame and otherwise
 * stands still.
 */
export function advancePhase(
  rig: Rig, phase: number, dt: number, d: ResolvedDirective, reduced: boolean,
): number {
  const state = d.state ? rig.states[d.state] : undefined;
  if (reduced) return state ? state.key : phase;
  if (!(dt > 0)) return phase;
  const step = dt / rig.period;

  if (d.mode === 'hold') {
    // Hold with no state freezes wherever the mechanism is.
    if (!state) return phase;
    const gap = wrap01(state.key - phase);
    // Already there (or a hair past, from float error): stay put.
    if (gap < 1e-4 || gap > 1 - 1e-4) return state.key;
    return wrap01(phase + Math.min(gap, step * HOLD_CATCHUP));
  }
  if (d.mode === 'play' && state) {
    // A narrated dry run: the voice says step k while the board plays INTO
    // step k at its own pace, then waits there for the next line. A big gap
    // (the learner skipped ahead or back) is crossed quickly instead of
    // making them sit through every step in between.
    const far = rig.playFarSeconds ?? PLAY_FAR_SECONDS;
    if (rig.reversible) {
      // A walk has no direction of its own: go straight to the member named,
      // backwards if that is where it is.
      // The shorter way round: from the whole picture (the end of the cycle)
      // the first member is one step ahead across the seam, not a sweep back
      // through every other member.
      let delta = state.key - wrap01(phase);
      if (delta > 0.5) delta -= 1;
      else if (delta < -0.5) delta += 1;
      const dist = Math.abs(delta);
      if (dist < 1e-4) return state.key;
      const speed = dist * rig.period > far ? PLAY_CATCHUP : 1;
      return wrap01(wrap01(phase) + Math.sign(delta) * Math.min(dist, step * speed));
    }
    const gap = wrap01(state.key - phase);
    if (gap < 1e-4 || gap > 1 - 1e-4) return state.key;
    const speed = gap * rig.period > far ? PLAY_CATCHUP : 1;
    return wrap01(phase + Math.min(gap, step * speed));
  }
  if (d.mode === 'focus' && state) {
    const p = wrap01(phase);
    const inside = p >= state.from && p < state.to;
    return wrap01(phase + step * (inside ? FOCUS_SLOW : FOCUS_FAST));
  }
  return wrap01(phase + step);
}
