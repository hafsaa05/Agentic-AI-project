/* The water cycle as a closed loop: ocean → evaporation → condensation →
   precipitation → collection → back to the ocean. The arrows are the content;
   the sun, cloud and mountain exist to give them somewhere to start and end. */

import { onCircle, polygon, sinePoints, smoothClosed, smoothOpen, type Pt } from './kit';
import { R, arrow, dot, line, solid } from './paint';
import type { Glyph } from './types';

const CLOUD: Pt[] = [
  [196, 78], [224, 58], [258, 62], [278, 84], [270, 104], [226, 110], [196, 100],
];
const MOUNTAIN: Pt[] = [[206, 214], [268, 116], [330, 214]];
const SEA_TOP = 212;

export const waterCycle: Glyph = {
  width: 350,
  height: 268,
  aliases: ['water cycle', 'hydrological cycle', 'hydrologic cycle', 'rain cycle'],
  defaults: ['sun', 'evaporation', 'condensation', 'precipitation', 'collection', 'ocean'],
  anchors: {
    sun: [50, 46],
    evaporation: [122, 148],
    transpiration: [166, 186],
    condensation: [238, 84],
    cloud: [238, 84],
    precipitation: [296, 150],
    collection: [296, 236],
    runoff: [230, 196],
    ocean: [70, 240],
    groundwater: [140, 250],
  },
  build: () => [
    // Sun.
    dot(50, 46, 24, R.energy, 2),
    ...[0, 45, 90, 135, 180, 225, 270, 315].map((deg) => {
      const a = onCircle(50, 46, 30, deg);
      const b = onCircle(50, 46, 40, deg);
      return line(a, b, R.energy, 2);
    }),

    // polygon, not a spline: three points through smoothClosed round off into a
    // hill and lose the one feature a mountain needs, which is a peak.
    solid(polygon(MOUNTAIN), R.structure, 2),

    // Ocean: a wavy surface over a straight-sided body. Splining the whole ring
    // rounds the two bottom corners so hard the curve bulges 36px off the left
    // edge of the box — the sides have to stay straight lines.
    solid(
      `${smoothOpen(sinePoints(4, 214, SEA_TOP, 6, 2.5, 32))} L 214 262 L 4 262 Z`,
      R.water,
      1.8,
    ),

    solid(smoothClosed(CLOUD), R.muted, 2),

    arrow([104, 200], [128, 108], R.water, 2.2),
    arrow([170, 196], [196, 116], R.plant, 1.8),
    arrow([282, 112], [300, 190], R.water, 2.2),
    arrow([262, 178], [216, 210], R.process, 2),

    // Where the runoff collects. This used to be an anchor with no art under
    // it: the label pointed at empty cream below the mountain, which is worse
    // than no label, and nothing caught it until the anchors were tested
    // against what is actually drawn.
    solid(
      `${smoothOpen(sinePoints(232, 342, 218, 4, 1.5, 24))} L 342 262 L 232 262 Z`,
      R.water,
      1.8,
    ),
    arrow([312, 192], [296, 214], R.process, 2),

    // Rain under the cloud.
    ...([[212, 118], [228, 124], [244, 120], [260, 126]] as Pt[])
      .map(([x, y]) => line([x, y], [x - 5, y + 16], R.water, 1.8)),
  ],
};
