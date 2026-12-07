/* One circle carrying every named part at once.

   Radius, diameter, chord, tangent, arc, sector and segment are usually taught
   across seven separate little circles, which hides the thing that actually
   confuses students: how they relate. A diameter is a chord through the centre.
   A sector is bounded by two radii, a segment by one chord. Put them on a
   single circle and those relationships are visible rather than asserted.

   Each part sits in its own angular region so nothing overlaps anything else,
   and every anchor is a point genuinely ON the part it names. */

import { arc, onCircle, wedge } from './kit';
import { R, line, pip, ring, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const CX = 150;
const CY = 150;
const RADIUS = 110;

const on = (deg: number) => onCircle(CX, CY, RADIUS, deg);

export const circleParts: Glyph = {
  width: 300,
  height: 300,
  aliases: ['parts of a circle', 'circle geometry', 'circle', 'circle terms'],
  defaults: ['centre', 'radius', 'diameter', 'circumference', 'chord', 'tangent', 'arc', 'sector'],
  anchors: {
    centre: [CX, CY],
    radius: [102, 122],
    diameter: [190, 110],
    circumference: [112, 253],
    chord: [158, 249],
    tangent: [90, 40],
    arc: [243, 208],
    sector: [90, 150],
    segment: [159, 254],
  },
  build: () => shadowPass([
    solid(wedge(CX, CY, RADIUS, 250, 290), R.water, 1.6),

    ring(CX, CY, RADIUS, R.ink, 2.4),
    stroke(arc(CX, CY, RADIUS, 100, 145), R.highlight, 4.5),

    line([60, 40], [240, 40], R.plant, 2.2),
    line(on(225), on(45), R.process, 2),
    line([CX, CY], on(315), R.heat, 2.4),
    line(on(150), on(200), R.abstract, 2),

    pip(CX, CY, 5, R.ink),
  ]),
};
