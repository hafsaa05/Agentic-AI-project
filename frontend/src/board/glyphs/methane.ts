/* Methane in wedge-and-dash — a 3D shape stated on a flat page.

   The notation is the lesson. Two bonds drawn as plain lines lie in the page,
   the solid wedge comes toward you and the hashed one goes away, and together
   they say "tetrahedral" without a model kit. Drawing all four bonds as plain
   lines instead — the usual shortcut — draws a flat cross and teaches a bond
   angle of 90 degrees, which is wrong by nearly twenty.

   The hash marks lengthen along the bond going away, because that is the
   perspective cue that decides which of the two special bonds is which. */

import { arc, polygon, type Pt } from './kit';
import { R, dot, line, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const C: Pt = [150, 140];
const H_UP: Pt = [150, 46];
const H_LEFT: Pt = [62, 200];
const H_WEDGE: Pt = [238, 196];
const H_DASH: Pt = [240, 78];

/** Hash marks across the receding bond, growing as it goes back. */
const HASHES: Array<[Pt, Pt]> = [
  [[175.3, 118.9], [178.7, 123.9]],
  [[187.9, 108.4], [193.1, 115.8]],
  [[200.6, 97.8], [207.4, 107.8]],
  [[213.2, 87.3], [221.8, 99.7]],
  [[225.9, 76.8], [236.1, 91.6]],
];

export const methane: Glyph = {
  width: 300,
  height: 250,
  aliases: ['ch4', 'methane molecule', 'tetrahedral molecule', 'alkane'],
  defaults: ['carbon', 'hydrogen', 'covalent_bond', 'wedge_bond', 'dashed_bond', 'bond_angle'],
  anchors: {
    carbon: [150, 140],
    hydrogen: [150, 46],
    covalent_bond: [150, 92],
    wedge_bond: [200, 168],
    dashed_bond: [200, 110],
    bond_angle: [110, 168],
  },
  build: () => shadowPass([
    line(C, H_UP, R.ink, 3),
    line(C, H_LEFT, R.ink, 3),
    solid(polygon([C, [216, 194], [228, 178]] as Pt[]), R.ink, 1.4),
    ...HASHES.map(([a, b]) => line(a, b, R.ink, 2.4)),

    stroke(arc(150, 140, 58, 236, 360), R.muted, 1.4),

    dot(C[0], C[1], 34, R.structure, 2.2),
    ...[H_UP, H_LEFT, H_WEDGE, H_DASH].map(([x, y]) => dot(x, y, 24, R.water, 2)),
  ]),
};
