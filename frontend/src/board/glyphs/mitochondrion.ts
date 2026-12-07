/* A mitochondrion in section: two membranes, and the folds that are the point.

   The cristae are drawn as tubes whose rounded ends deliberately poke a few
   pixels PAST the inner membrane. That is not sloppiness — cristae are
   infoldings OF the inner membrane, not shelves stuck to it, and letting the
   fold and the membrane merge is what says so. Drawn as separate closed shapes
   floating in the matrix, they would teach the opposite.

   The surface-area story is the whole lesson, so the colours split the two
   membranes: `structure` outer, `energy` matrix, `process` for the folds that
   carry the electron transport chain. */

import { lobe, tube, type Pt } from './kit';
import { R, pip, ring, shadowPass, solid } from './paint';
import type { Glyph } from './types';

/** Cristae, alternating from the top and bottom membrane so the matrix between
    them stays a single connected space rather than a row of pockets. */
const CRISTAE: Array<[number, number, number]> = [
  [94, 56, 124],
  [158, 56, 124],
  [222, 56, 124],
  [126, 86, 154],
  [190, 86, 154],
];

export const mitochondrion: Glyph = {
  width: 320,
  height: 210,
  aliases: ['mitochondria', 'powerhouse of the cell', 'mitochondrion structure'],
  defaults: [
    'outer_membrane', 'inner_membrane', 'cristae', 'matrix',
    'intermembrane_space', 'ribosome', 'mitochondrial_dna',
  ],
  anchors: {
    outer_membrane: [160, 32],
    inner_membrane: [34, 105],
    intermembrane_space: [88, 44],
    cristae: [94, 90],
    matrix: [160, 150],
    ribosome: [244, 138],
    mitochondrial_dna: [256, 104],
  },
  build: () => shadowPass([
    solid(lobe(160, 105, 76, 146, 76, 146), R.structure, 2.2),
    solid(lobe(160, 105, 62, 132, 62, 132), R.energy, 1.9),
    ...CRISTAE.map(([x, y0, y1]) => solid(tube([[x, y0], [x, y1]] as Pt[], 24), R.process, 1.7)),

    ring(256, 104, 11, R.abstract, 2),
    ...([[70, 132], [244, 138], [284, 96], [110, 152], [206, 62]] as Pt[])
      .map(([x, y]) => pip(x, y, 4.5, R.heat)),
  ]),
};
