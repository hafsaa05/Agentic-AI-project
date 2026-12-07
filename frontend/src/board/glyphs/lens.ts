/* A converging lens with the three standard construction rays.

   The object sits at 2F, so the image comes out at 2F on the other side, real,
   inverted and the same size — the one case a student can check by eye before
   trusting the construction. Put the object anywhere else and the diagram has
   to be believed rather than seen.

   All three rays are drawn because each carries a different rule: parallel in
   leaves through the focus, through the optical centre goes straight on, and
   through the focus leaves parallel. Any two would locate the image; the third
   is what turns the construction from a recipe into a check. */

import { R, arrow, line, pip, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const AXIS_Y = 120;
const CENTRE = 170;
const F = 56;

/** Biconvex, as two quadratics meeting at the rim — a lens drawn as an ellipse
    has no rim, and the rim is where the refraction is steepest. */
const LENS = `M ${CENTRE} 44 Q ${CENTRE + 30} ${AXIS_Y} ${CENTRE} 196`
  + ` Q ${CENTRE - 30} ${AXIS_Y} ${CENTRE} 44 Z`;

const TICKS = [CENTRE - 2 * F, CENTRE - F, CENTRE + F, CENTRE + 2 * F];

export const lens: Glyph = {
  width: 340,
  height: 240,
  aliases: ['convex lens', 'converging lens', 'ray diagram', 'refraction'],
  defaults: [
    'lens', 'object', 'image', 'focal_point',
    'principal_axis', 'optical_centre', 'focal_length',
  ],
  anchors: {
    lens: [170, 78],
    object: [58, 80],
    image: [282, 150],
    focal_point: [114, 120],
    principal_axis: [24, 120],
    optical_centre: [170, 120],
    focal_length: [142, 138],
    ray: [220, 146],
  },
  build: () => shadowPass([
    line([14, AXIS_Y], [326, AXIS_Y], R.muted, 1.4),
    ...TICKS.map((x) => line([x, AXIS_Y - 8], [x, AXIS_Y + 8], R.muted, 1.4)),
    ...TICKS.map((x) => pip(x, AXIS_Y, 3.5, R.muted)),
    arrow([114, 138], [168, 138], R.muted, 1.5),

    // The three construction rays, drawn before the object and image so the
    // arrows they locate sit on top of them.
    line([58, 62], [CENTRE, 62], R.energy, 1.6),
    line([CENTRE, 62], [282, 178], R.energy, 1.6),
    line([58, 62], [282, 178], R.energy, 1.6),
    line([58, 62], [CENTRE, 178], R.energy, 1.6),
    line([CENTRE, 178], [282, 178], R.energy, 1.6),

    solid(LENS, R.water, 2.2),
    stroke(`M ${CENTRE} 44 L ${CENTRE} 196`, R.water, 1.2),

    arrow([58, AXIS_Y], [58, 62], R.heat, 2.8),
    arrow([282, AXIS_Y], [282, 178], R.plant, 2.8),
  ]),
};
