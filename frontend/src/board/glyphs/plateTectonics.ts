/* A subduction zone: dense oceanic plate diving under buoyant continental.

   Density is the mechanism and the picture has to state it, so the oceanic
   plate is drawn THIN and the continental plate THICK, and the thin one goes
   underneath. Two slabs of equal thickness meeting at a line would leave the
   direction of subduction looking arbitrary, which is exactly the thing a
   student is meant to be able to predict.

   The chain of consequences runs along one line: trench where the plate bends
   down, melt rising off the slab as it heats, and a volcanic arc on the
   continent above. Each is drawn where the slab's own geometry puts it. */

import { polygon, tube, type Pt } from './kit';
import { R, arrow, box, pip, shadowPass, solid } from './paint';
import type { Glyph } from './types';

/** The slab: flat ocean floor, then a bend into the mantle at the trench. */
const SLAB: Pt[] = [[20, 128], [120, 130], [186, 140], [232, 196], [250, 224]];

const CONTINENT: Pt[] = [[198, 104], [332, 98], [332, 166], [216, 158], [196, 134]];
const ARC: Pt[] = [[248, 100], [268, 58], [288, 100]];

export const plateTectonics: Glyph = {
  width: 340,
  height: 260,
  aliases: ['subduction', 'subduction zone', 'plate boundary', 'continental drift'],
  defaults: [
    'oceanic_plate', 'continental_plate', 'mantle',
    'subduction_zone', 'trench', 'volcano', 'magma',
  ],
  anchors: {
    oceanic_plate: [90, 130],
    continental_plate: [296, 130],
    mantle: [90, 216],
    subduction_zone: [216, 180],
    trench: [192, 120],
    volcano: [268, 76],
    magma: [252, 152],
    ocean: [100, 96],
    convergent_boundary: [196, 134],
  },
  build: () => shadowPass([
    box(8, 146, 324, 104, R.heat, 3, 1.8),
    box(20, 74, 172, 44, R.water, 2, 1.6),

    solid(tube(SLAB, 26), R.structure, 2),
    solid(polygon(CONTINENT), R.structure, 2.2),

    // Melt leaving the slab and rising into the arc above it.
    solid(tube([[238, 202], [252, 152], [266, 104]] as Pt[], 11), R.highlight, 1.6),
    ...([[224, 190], [244, 176], [258, 138]] as Pt[]).map(([x, y]) => pip(x, y, 5, R.highlight)),
    solid(polygon(ARC), R.structure, 2),

    arrow([62, 100], [124, 100], R.highlight, 2.4),
    arrow([308, 78], [252, 78], R.highlight, 2.4),
  ]),
};
