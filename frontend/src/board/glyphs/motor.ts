/* A DC motor: coil between two poles, fed through a split-ring commutator.

   The commutator is drawn as two separate half-rings with a visible gap,
   because that gap is the entire invention. A motor drawn with a plain slip
   ring turns a quarter turn and stops; the split is what reverses the current
   every half turn and keeps the couple pushing the same way round.

   The two force arrows are on OPPOSITE sides of the coil and point opposite
   ways. That is a couple, not a push — the coil turns rather than moves, and
   drawing both arrows the same way is how a motor diagram accidentally becomes
   a diagram of a rail gun. */

import { polygon, wedge, type Pt } from './kit';
import { R, arrow, box, line, pip, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const COIL: Pt[] = [[96, 96], [224, 96], [224, 164], [96, 164]];

export const motor: Glyph = {
  width: 320,
  height: 260,
  aliases: ['dc motor', 'electric motor', 'motor effect', 'electric machine'],
  defaults: [
    'north_pole', 'south_pole', 'armature', 'commutator',
    'brush', 'battery', 'axle', 'force',
  ],
  anchors: {
    magnet: [40, 104],
    north_pole: [40, 152],
    south_pole: [280, 152],
    armature: [160, 96],
    coil: [160, 164],
    axle: [252, 130],
    commutator: [86, 130],
    brush: [78, 160],
    battery: [200, 222],
    force: [96, 80],
  },
  build: () => shadowPass([
    box(14, 80, 52, 100, R.heat, 2, 2),
    box(254, 80, 52, 100, R.water, 2, 2),

    line([66, 130], [272, 130], R.structure, 3),
    stroke(polygon(COIL), R.ink, 2.6),

    // Split ring: two half-discs with a real gap between them.
    solid(wedge(86, 130, 17, 4, 176), R.structure, 1.8),
    solid(wedge(86, 130, 17, 184, 356), R.structure, 1.8),
    pip(86, 130, 3, R.ink),
    box(70, 148, 12, 26, R.muted, 2, 1.6),
    box(90, 148, 12, 26, R.muted, 2, 1.6),

    line([76, 174], [76, 222], R.ink, 1.8),
    line([76, 222], [194, 222], R.ink, 1.8),
    line([96, 174], [96, 242], R.ink, 1.8),
    line([96, 242], [214, 242], R.ink, 1.8),
    line([214, 242], [214, 222], R.ink, 1.8),
    line([200, 206], [200, 238], R.ink, 3),
    line([212, 214], [212, 230], R.ink, 3),

    arrow([96, 92], [96, 62], R.highlight, 2.4),
    arrow([224, 168], [224, 198], R.highlight, 2.4),
  ]),
};
