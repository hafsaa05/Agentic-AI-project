/* A fixed pulley: one wheel, one rope, load down one side and effort down the
   other.

   The rope is a SINGLE path — straight up the load side, round the wheel on a
   real arc, straight down the effort side. Drawn as three separate strokes it
   comes apart at the tangents, and the one idea a fixed pulley exists to teach
   is that the tension is the same all the way along, which a rope in pieces
   cannot say.

   The arc leaves and rejoins at the true tangent points (the horizontal
   diameter), so the rope never cuts a corner across the wheel. */

import { R, arrow, box, dot, pip, ring, shadowPass, stroke } from './paint';
import type { Glyph } from './types';

const CX = 150;
const CY = 96;
const RIM = 44;

/** Up the load side, over the rim, down the effort side. */
const ROPE = `M ${CX - RIM} 240 L ${CX - RIM} ${CY}`
  + ` A ${RIM} ${RIM} 0 0 1 ${CX + RIM} ${CY}`
  + ` L ${CX + RIM} 206`;

export const pulley: Glyph = {
  width: 300,
  height: 280,
  aliases: ['pulleys', 'fixed pulley', 'block and tackle', 'pulley system'],
  defaults: ['wheel', 'groove', 'axle', 'rope', 'load', 'effort', 'support'],
  anchors: {
    support: [150, 22],
    wheel: [150, 56],
    groove: [118, 96],
    axle: [150, 96],
    rope: [106, 170],
    tension: [194, 150],
    load: [106, 254],
    effort: [194, 226],
  },
  build: () => shadowPass([
    box(40, 14, 220, 16, R.structure, 2, 1.8),
    stroke(`M ${CX} 30 L ${CX} ${CY}`, R.structure, 2.4),

    stroke(ROPE, R.energy, 3.4),

    dot(CX, CY, RIM, R.muted, 2.4),
    ring(CX, CY, 32, R.muted, 1.6),
    pip(CX, CY, 7, R.structure),

    box(78, 240, 56, 30, R.heat, 3, 1.8),
    arrow([194, 204], [194, 250], R.highlight, 2.6),
  ]),
};
