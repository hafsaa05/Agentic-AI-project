/* A bar magnet with its field, drawn as CLOSED loops.

   Field lines that start at the north pole and stop in mid-air are the standard
   classroom drawing and they are wrong in the way that matters: magnetic field
   lines have no ends, which is why there is no magnetic monopole. Each loop
   here leaves the north face, travels round outside and enters the south face,
   so the picture states that on its own.

   Loops crowd near the poles and spread out between them, because line density
   IS field strength — a diagram with evenly spaced lines says the field is
   uniform, and beside a bar magnet it is anything but. */

import { smoothOpen, type Pt } from './kit';
import { R, arrow, box, line, shadowPass, stroke } from './paint';
import type { Glyph } from './types';

/** Each loop runs north face -> around -> south face. Mirrored top and bottom
    from one set of coordinates so the field cannot come out lopsided. */
const LOOPS: Pt[][] = [
  [[100, 126], [64, 104], [86, 72], [160, 60], [234, 72], [256, 104], [220, 126]],
  [[100, 120], [46, 92], [80, 42], [160, 26], [240, 42], [274, 92], [220, 120]],
];

const flip = (pts: Pt[]): Pt[] => pts.map(([x, y]) => [x, 264 - y] as Pt);

export const magnet: Glyph = {
  width: 320,
  height: 260,
  aliases: ['bar magnet', 'magnetism', 'magnetic field', 'magnetic field lines'],
  defaults: ['north_pole', 'south_pole', 'bar_magnet', 'field_line', 'magnetic_field', 'magnetic_axis'],
  anchors: {
    north_pole: [116, 132],
    south_pole: [204, 132],
    bar_magnet: [160, 120],
    field_line: [86, 72],
    magnetic_field: [160, 60],
    magnetic_axis: [238, 132],
  },
  build: () => shadowPass([
    line([70, 132], [250, 132], R.muted, 1.1, true),

    ...LOOPS.flatMap((l) => [
      stroke(smoothOpen(l), R.abstract, 1.7),
      stroke(smoothOpen(flip(l)), R.abstract, 1.7),
    ]),
    // Direction, stated once above and once below: out of north, into south.
    arrow([152, 60], [174, 60], R.abstract, 2),
    arrow([152, 204], [174, 204], R.abstract, 2),

    box(100, 110, 60, 44, R.heat, 0, 2.2),
    box(160, 110, 60, 44, R.water, 0, 2.2),
  ]),
};
