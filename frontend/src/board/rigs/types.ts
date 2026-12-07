/* Rigs — glyphs whose parts move.

   A rig keeps the glyph contract (the AI names it, code owns every coordinate)
   and adds one thing: a pure function from a PHASE (0..1, one full cycle of
   the mechanism) to a pose per named part. The picture is still built once,
   at its rest pose (phase 0), as ordinary DrawCommands, so everything static —
   bounds, the audit, the PDF export — sees a normal glyph. Only the board's
   animator reads the poses, and only after the figure has been drawn in.

   The AI drives a rig by naming one of its STATES ("power") on a step; how the
   phase moves through that state is code's job (board/rigs/motion.ts). */

import type { LessonStep } from '../../types/lesson';
import type { Pt } from '../glyphs/kit';
import type { ResolvedDirective } from './motion';

/** Where one part sits at a given phase, relative to its rest pose. */
export interface PartPose {
  /** Translation, applied last. */
  tx?: number;
  ty?: number;
  /** Rotation in degrees (clockwise on screen) about (ox, oy). */
  rot?: number;
  /** Scale about (ox, oy), applied first. */
  sx?: number;
  sy?: number;
  ox?: number;
  oy?: number;
  opacity?: number;
  /** Colour overrides for the part's primitives. */
  fill?: string;
  stroke?: string;
  /** stroke-dasharray / offset — moving dashes read as flow. */
  dash?: string;
  dashOffset?: number;
  /** Replaces the text of a text primitive (a live readout). */
  text?: string;
  /** Absolute endpoints [x1,y1,x2,y2] for a line primitive: a link whose two
      ends ride on two different moving parts (board/glyphs/trace.ts). */
  line?: [number, number, number, number];
}

export type RigPose = Record<string, PartPose>;

/** A named stage of the cycle the AI can point at. */
export interface RigState {
  /** Phase window [from, to) inside 0..1. */
  from: number;
  to: number;
  /** The single frame that best shows this state — used by hold mode, reduced
      motion, and as the place a focus loop lingers. */
  key: number;
}

export interface Rig {
  /** Same as the glyph's registry name. */
  name: string;
  /** Seconds for one full cycle at normal speed. */
  period: number;
  /** States in cycle order. Windows must tile 0..1 without gaps or overlap. */
  states: Record<string, RigState>;
  /** Extra names a model may write for a state ("ignition" → power). */
  stateAliases?: Record<string, string>;
  /** Pose of every moving part at `phase` (0..1, wraps). Pure. */
  pose: (phase: number) => RigPose;
  /** Anchors that sit on a moving part: the label's leader follows that part. */
  anchorParts: Record<string, string>;
  /** Pose the figure at phase 0 even while it is still being drawn in. For a
      rig whose rest picture includes parts that start hidden (a trace). */
  poseAtRest?: boolean;
  /** With no usable `animate` on the lesson's steps, the directive this rig
      wants at step `current` (it was drawn at `rigStep`). A walk reads the
      narration to find the member being talked about. */
  follow?: (steps: readonly LessonStep[], rigStep: number, current: number) => ResolvedDirective;
  /** `play` may run the phase backwards to reach its key frame: nothing in
      this rig is a mechanism that would look broken in reverse. */
  reversible?: boolean;
  /** Overrides how far (seconds) a `play` target may be before it is
      skipped to rather than played through. */
  playFarSeconds?: number;
  /** Share (0..1) of its step's draw-in after which the rig may start
      moving. Default 1: motion waits for the finished picture. */
  startsAt?: number;
  /** Motion that runs on its own clock (seconds since the rig started), not
      on the phase: an icon that keeps spinning while the walk holds still.
      Keyed by the primitives' `anim.amb` slot, written on an inner wrapper. */
  ambient?: (seconds: number) => RigPose;
}

export type { Pt };
