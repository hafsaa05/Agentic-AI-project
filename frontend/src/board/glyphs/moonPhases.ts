/* Why the Moon has phases: eight positions round one Earth, one Sun direction.

   Every moon here is lit on the SAME side — the side facing the sunlight coming
   in from the left — because that is the entire point. Half the Moon is always
   lit; what changes is how much of that lit half we happen to be looking at.
   A phase chart that draws eight differently-shaped moons teaches the opposite,
   that the Moon itself changes shape.

   The Moon runs counterclockwise round the Earth as seen from the north, and
   the page IS that view, so the order from the new moon on the left goes down
   the page first: new, waxing crescent, first quarter at the bottom, waxing
   gibbous, full on the right. Read anticlockwise, the names come out right. */

import { onCircle, wedge, type Pt } from './kit';
import { R, arrow, dot, ring, shadowPass, solid } from './paint';
import type { Glyph } from './types';

const CX = 160;
const CY = 160;
const ORBIT = 112;
const MOON = 22;

/** Degrees clockwise from 12 o'clock — the kit's convention throughout. */
const PHASES: Array<[string, number]> = [
  ['new_moon', 270],
  ['waxing_crescent', 225],
  ['first_quarter', 180],
  ['waxing_gibbous', 135],
  ['full_moon', 90],
  ['waning_gibbous', 45],
  ['third_quarter', 0],
  ['waning_crescent', 315],
];

const seatOf = (deg: number): Pt => onCircle(CX, CY, ORBIT, deg);

/** The half facing the Sun: 6 o'clock round through 9 o'clock to 12. */
const litHalf = ([x, y]: Pt, r: number): string => wedge(x, y, r, 180, 360);

export const moonPhases: Glyph = {
  width: 320,
  height: 320,
  aliases: ['phases of the moon', 'lunar phases', 'moon cycle', 'lunar cycle'],
  defaults: ['new_moon', 'first_quarter', 'full_moon', 'third_quarter', 'earth', 'sunlight'],
  anchors: {
    earth: [CX, CY],
    sunlight: [26, 110],
    orbit: onCircle(CX, CY, ORBIT, 22),
    ...Object.fromEntries(PHASES.map(([name, deg]) => [name, seatOf(deg)])),
  },
  build: () => shadowPass([
    ring(CX, CY, ORBIT, R.muted, 1.2),
    ...[92, 110, 210, 228].map((y) => arrow([10, y], [44, y], R.energy, 2)),

    dot(CX, CY, 26, R.water, 2.2),
    solid(litHalf([CX, CY], 26), R.energy, 1.4),

    ...PHASES.flatMap(([, deg]) => {
      const seat = seatOf(deg);
      return [
        dot(seat[0], seat[1], MOON, R.muted, 1.8),
        solid(litHalf(seat, MOON), R.energy, 1.4),
      ];
    }),
  ]),
};
