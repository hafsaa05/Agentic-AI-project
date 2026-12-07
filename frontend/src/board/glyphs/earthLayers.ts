/* Earth's internal layers, drawn to scale in the one way that matters: the
   crust is a HAIRLINE. Textbook cutaways routinely draw it as a thick band and
   leave students thinking it is a meaningful fraction of the radius. */

import { R, dot, pip, stroke, shadowPass } from './paint';
import { arc } from './kit';
import type { Glyph } from './types';

const CX = 150;
const CY = 152;

export const earthLayers: Glyph = {
  width: 300,
  height: 304,
  aliases: ['earth structure', 'structure of the earth', 'earth interior', 'layers of the earth'],
  defaults: ['crust', 'mantle', 'outer_core', 'inner_core'],
  anchors: {
    crust: [150, 8],
    lithosphere: [30, 118],
    mantle: [150, 56],
    asthenosphere: [44, 196],
    outer_core: [150, 106],
    inner_core: [150, 152],
    core: [150, 128],
  },
  build: () => shadowPass([
    // Outermost disc IS the crust; each inner disc covers all but a ring of the
    // one outside it, so the visible band is that layer's true thickness.
    dot(CX, CY, 144, R.structure, 2.2),
    dot(CX, CY, 138, R.heat, 1.4),
    dot(CX, CY, 74, R.energy, 1.6),
    // Solid fill, not the soft one: at this size two pale discs nested inside
    // each other read as one blurry blob rather than two distinct cores.
    pip(CX, CY, 34, R.highlight),

    // Convection in the mantle — why the plates above it move at all.
    stroke(arc(CX, CY, 106, 200, 250), R.heat, 1.4),
    stroke(arc(CX, CY, 106, 290, 340), R.heat, 1.4),
  ]),
};
