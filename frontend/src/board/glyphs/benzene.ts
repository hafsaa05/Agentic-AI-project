/* Benzene, drawn with the delocalisation circle rather than Kekule's
   alternating double bonds.

   Both notations are correct; only one is honest. Alternating doubles say the
   ring has three short bonds and three long ones, and it does not — all six are
   the same length, which is exactly the observation the circle records. A
   lesson that shows the circle can still mention Kekule; a lesson that shows
   only Kekule has to un-teach it later.

   The hexagon comes from `regularPoints`, so it is regular by construction.
   Hand-typing six corners is where a molecule quietly becomes a blob. */

import { polygon, regularPoints, type Pt } from './kit';
import { R, line, pip, ring, shadowPass, stroke } from './paint';
import type { Glyph } from './types';

const CX = 150;
const CY = 128;
const CARBONS = regularPoints(CX, CY, 80, 6);
const HYDROGENS = regularPoints(CX, CY, 112, 6);

export const benzene: Glyph = {
  width: 300,
  height: 270,
  aliases: ['benzene ring', 'aromatic ring', 'c6h6', 'aromatic compound'],
  defaults: [
    'carbon', 'hydrogen', 'carbon_carbon_bond',
    'carbon_hydrogen_bond', 'delocalised_electrons', 'ring',
  ],
  anchors: {
    carbon: [150, 48],
    hydrogen: [150, 16],
    carbon_hydrogen_bond: [150, 32],
    carbon_carbon_bond: [185, 68],
    delocalised_electrons: [150, 80],
    ring: [150, 128],
  },
  build: () => shadowPass([
    ...CARBONS.map((c, i) => line(c, HYDROGENS[i], R.ink, 2)),
    stroke(polygon(CARBONS), R.ink, 2.6),
    ring(CX, CY, 48, R.abstract, 2.6),

    ...CARBONS.map(([x, y]) => pip(x, y, 7, R.ink)),
    ...HYDROGENS.map(([x, y]: Pt) => pip(x, y, 9, R.water)),
  ]),
};
