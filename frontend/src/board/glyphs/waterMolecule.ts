/* Water, drawn bent — which is the entire lesson.

   If H2O were linear it would have no net dipole, ice would not float, and
   nothing on this planet would dissolve in anything. So the 104.5 degree angle
   is not a detail to get roughly right: the marked angle, the two lone pairs
   crowding the bonds together, and the net dipole arrow are three statements of
   the same fact and the picture makes all three.

   Atom radii are drawn to relative size (oxygen large, hydrogen small) because
   "the oxygen pulls the shared electrons toward itself" is the next sentence in
   every lesson that uses this figure. */

import { arc, type Pt } from './kit';
import { R, arrow, dot, line, pip, shadowPass, stroke } from './paint';
import type { Glyph } from './types';

const O: Pt = [150, 96];
const H1: Pt = [71, 157];
const H2: Pt = [229, 157];

/** Two lone pairs on the far side of the oxygen from the bonds — the reason
    the H-O-H angle is squeezed below the tetrahedral 109.5. */
const LONE_PAIRS: Pt[] = [[126, 42], [140, 34], [160, 34], [174, 42]];

export const waterMolecule: Glyph = {
  width: 300,
  height: 240,
  aliases: ['water', 'h2o', 'water molecule structure', 'polar molecule'],
  defaults: ['oxygen', 'hydrogen', 'covalent_bond', 'lone_pair', 'bond_angle', 'dipole'],
  anchors: {
    oxygen: [150, 96],
    hydrogen: [71, 157],
    covalent_bond: [110, 128],
    lone_pair: [150, 38],
    bond_angle: [150, 158],
    dipole: [272, 118],
  },
  build: () => shadowPass([
    line(O, H1, R.ink, 3),
    line(O, H2, R.ink, 3),

    // The marked angle, drawn between the bonds rather than beside them.
    stroke(arc(150, 96, 62, 128, 232), R.muted, 1.4),

    dot(O[0], O[1], 44, R.heat, 2.2),
    dot(H1[0], H1[1], 26, R.water, 2),
    dot(H2[0], H2[1], 26, R.water, 2),

    ...LONE_PAIRS.map(([x, y]) => pip(x, y, 5, R.abstract)),

    arrow([272, 166], [272, 70], R.highlight, 2.2),
  ]),
};
