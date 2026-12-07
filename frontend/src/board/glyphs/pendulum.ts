/* A simple pendulum, caught at one extreme of its swing.

   Drawn hanging straight down it is a plumb line and says nothing. Drawn at the
   extreme, with the equilibrium marked, the swept arc shown and a ghost bob at
   the opposite extreme, every term a lesson needs is visible at once:
   displacement from equilibrium, amplitude, and the angle whose smallness is
   the entire approximation behind T = 2*pi*sqrt(L/g).

   The bob, the arc and the ghost all come from one length and one angle, so the
   geometry stays consistent: the bob is ON the arc it sweeps, which a
   hand-placed circle never quite is. */

import { arc, onCircle } from './kit';
import { R, arrow, box, dot, line, pip, ring, shadowPass, stroke } from './paint';
import type { Glyph } from './types';

const PIVOT_X = 150;
const PIVOT_Y = 32;
const LENGTH = 180;
const SWING = 14.8; // degrees from vertical

const BOB = onCircle(PIVOT_X, PIVOT_Y, LENGTH, 180 - SWING);
const GHOST = onCircle(PIVOT_X, PIVOT_Y, LENGTH, 180 + SWING);

export const pendulum: Glyph = {
  width: 300,
  height: 280,
  aliases: ['simple pendulum', 'oscillation', 'swinging pendulum', 'simple harmonic motion'],
  defaults: ['pivot', 'string', 'bob', 'equilibrium', 'amplitude', 'angle'],
  anchors: {
    support: [150, 22],
    pivot: [150, 32],
    string: [172, 116],
    bob: [BOB[0], BOB[1]],
    equilibrium: [150, 160],
    arc_of_swing: [150, 210],
    amplitude: [172, 246],
    angle: [158, 91],
  },
  build: () => shadowPass([
    line([PIVOT_X, PIVOT_Y], [PIVOT_X, 236], R.muted, 1.1, true),
    stroke(arc(PIVOT_X, PIVOT_Y, LENGTH, 180 - SWING, 180 + SWING), R.muted, 1.3),
    stroke(arc(PIVOT_X, PIVOT_Y, 60, 180 - SWING, 180), R.muted, 1.4),
    ring(GHOST[0], GHOST[1], 24, R.muted, 1.2),
    arrow([150, 246], [BOB[0], 246], R.muted, 1.6),

    box(70, 16, 160, 14, R.structure, 2, 1.8),
    line([PIVOT_X, PIVOT_Y], BOB, R.ink, 2),
    pip(PIVOT_X, PIVOT_Y, 6, R.ink),
    dot(BOB[0], BOB[1], 24, R.heat, 2.2),
  ]),
};
