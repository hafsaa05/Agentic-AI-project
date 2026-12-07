/* A step-up transformer: two coils on one iron core.

   The turns are COUNTABLE and the secondary has more of them, because the whole
   device is one ratio — Vs/Vp = Ns/Np — and a picture with the same number of
   loops on both limbs quietly denies it. Nine against six is close enough to
   read at a glance and exact enough to point at.

   The core is drawn as four bars rather than one rectangle with a hole, so its
   window is genuinely open and the flux loop can be drawn running round inside
   it. That loop is the mechanism: the primary makes it, the secondary is cut by
   it, and nothing electrical passes between the two sides at all. */

import { sinePoints, smoothClosed, smoothOpen, type Pt } from './kit';
import { R, arrow, box, line, oval, ring, shadowPass, stroke } from './paint';
import type { Glyph } from './types';

const FLUX: Pt[] = [[160, 88], [188, 120], [160, 152], [132, 120]];

export const transformer: Glyph = {
  width: 320,
  height: 240,
  aliases: ['step-up transformer', 'electrical transformer', 'induction coil', 'step down transformer'],
  defaults: ['core', 'primary_coil', 'secondary_coil', 'input', 'output', 'magnetic_flux'],
  anchors: {
    core: [160, 60],
    primary_coil: [111, 90],
    secondary_coil: [209, 90],
    input: [30, 120],
    output: [290, 120],
    magnetic_flux: [160, 88],
  },
  build: () => shadowPass([
    box(96, 52, 30, 136, R.structure, 1, 2),
    box(194, 52, 30, 136, R.structure, 1, 2),
    box(96, 52, 128, 30, R.structure, 1, 2),
    box(96, 158, 128, 30, R.structure, 1, 2),

    stroke(smoothClosed(FLUX), R.abstract, 1.6),
    arrow([186, 112], [186, 130], R.abstract, 1.8),

    // Primary: six turns, driven by an AC source on the left.
    ...Array.from({ length: 6 }, (_, k) => oval(111, 70 + k * 20, 26, 8, R.heat, 2)),
    line([85, 62], [30, 62], R.heat, 1.8),
    line([85, 178], [30, 178], R.heat, 1.8),
    line([30, 62], [30, 102], R.heat, 1.8),
    line([30, 138], [30, 178], R.heat, 1.8),
    ring(30, 120, 18, R.heat, 2),
    stroke(smoothOpen(sinePoints(18, 42, 120, 7, 1, 20)), R.heat, 1.6),

    // Secondary: nine turns, feeding a lamp on the right.
    ...Array.from({ length: 9 }, (_, k) => oval(209, 62 + k * 14, 26, 6, R.water, 2)),
    line([235, 56], [290, 56], R.water, 1.8),
    line([235, 174], [290, 174], R.water, 1.8),
    line([290, 56], [290, 102], R.water, 1.8),
    line([290, 138], [290, 174], R.water, 1.8),
    ring(290, 120, 18, R.water, 2),
    line([278, 108], [302, 132], R.water, 1.6),
    line([302, 108], [278, 132], R.water, 1.6),
  ]),
};
