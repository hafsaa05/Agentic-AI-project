/* Human eye in horizontal cross-section, light entering from the left.

   Laid out so the optical path reads left to right in one line: cornea → pupil
   → lens → vitreous → retina → optic nerve. A student who follows the arrow has
   followed the light.

   Every part that touches the globe has its endpoints computed ON the globe
   with onCircle rather than eyeballed — the first draft put the cornea's ends
   99px from a 92px centre and it floated off the front of the eye. */

import { onCircle, smoothOpen, tube, type Pt } from './kit';
import { arc } from './kit';
import { R, dot, line, oval, solid, stroke, shadowPass } from './paint';
import type { Glyph } from './types';

const CX = 176;
const CY = 126;
const RG = 92;

// Where the cornea meets the sclera, and where the nerve leaves the back.
const LIMBUS_TOP = onCircle(CX, CY, RG, 300);
const LIMBUS_LOW = onCircle(CX, CY, RG, 240);
const NERVE_HEAD = onCircle(CX, CY, RG, 118);

export const eye: Glyph = {
  width: 330,
  height: 254,
  aliases: ['human eye', 'eyeball', 'eye anatomy', 'eye cross section'],
  defaults: ['cornea', 'pupil', 'iris', 'lens', 'retina', 'optic_nerve', 'sclera'],
  anchors: {
    cornea: [58, 126],
    pupil: [116, 126],
    iris: [104, 96],
    lens: [136, 126],
    retina: [252, 74],
    sclera: [176, 36],
    optic_nerve: [300, 186],
    vitreous_humour: [196, 152],
    aqueous_humour: [88, 126],
    blind_spot: [NERVE_HEAD[0], NERVE_HEAD[1]],
  },
  build: () => shadowPass([
    // Optic nerve first, so the globe covers where it joins.
    solid(tube([[314, 196], [288, 182], [NERVE_HEAD[0], NERVE_HEAD[1]]], 26), R.energy),

    dot(CX, CY, RG, R.ink, 2.4),

    // Retina — light-sensitive lining, back two-thirds only.
    stroke(arc(CX, CY, RG - 9, 22, 208), R.heat, 3.4),

    // Cornea: transparent bulge, anchored on the limbus at both ends.
    stroke(smoothOpen([
      LIMBUS_TOP, [70, 96], [58, 126], [70, 156], LIMBUS_LOW,
    ] as Pt[]), R.water, 2.6),

    // Iris. The gap between the two leaves IS the pupil.
    line(LIMBUS_TOP, [120, 106], R.water, 4.5),
    line(LIMBUS_LOW, [120, 146], R.water, 4.5),

    oval(138, 126, 17, 32, R.abstract, 2),

    { type: 'arrow', x1: 18, y1: 126, x2: 52, y2: 126, stroke: R.energy.stroke, strokeWidth: 2.2 },
    { type: 'arrow', x1: 158, y1: 126, x2: 246, y2: 92, stroke: R.energy.stroke, strokeWidth: 1.4, dash: true },
  ]),
};
