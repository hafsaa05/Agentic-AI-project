/* A kidney in coronal section, hilum facing right.

   One authored outline does all the work: the capsule IS that outline, and the
   medulla is the same ring pushed 20px inward, so the cortex is the band left
   between them and cannot drift out of register with the shape it lines. Same
   trick the heart uses for its septa — a wall you never draw is a wall that
   can never be wrong.

   Colour carries what the picture is for: `energy` amber is the whole urine
   path (pyramid, calyx, pelvis, ureter), `heat` the artery in, `water` the vein
   out. A student who reads only the colours already has the direction. */

import { expandRing, polygon, smoothClosed, smoothOpen, tube, type Pt } from './kit';
import { R, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

/* The notch is cut with THREE points, not one. A single indented point gets
   smoothed back out by the spline and the kidney comes out an egg — and a
   kidney without its hilum has nowhere for the vessels to enter. */
const OUTLINE: Pt[] = [
  [148, 26], [192, 38], [218, 70], [224, 106], [206, 122], [190, 140], [206, 156],
  [224, 190], [204, 222], [160, 240], [116, 232], [90, 200], [82, 152], [88, 98], [112, 50],
];

/** Renal pyramids, apexes all aimed at the pelvis — which is what makes the
    picture say "everything drains to one place" without drawing an arrow. */
const PYRAMIDS: Pt[][] = [
  [[100, 118], [102, 152], [148, 138]],
  [[104, 84], [132, 66], [150, 108]],
  [[142, 56], [172, 70], [162, 106]],
  [[116, 188], [148, 206], [156, 164]],
  [[156, 214], [186, 196], [166, 168]],
];

export const kidney: Glyph = {
  width: 300,
  height: 280,
  aliases: ['kidneys', 'renal system', 'kidney anatomy', 'excretory system'],
  defaults: [
    'cortex', 'medulla', 'renal_pyramid', 'renal_pelvis',
    'ureter', 'renal_artery', 'renal_vein',
  ],
  anchors: {
    capsule: [148, 32],
    cortex: [122, 56],
    medulla: [138, 152],
    renal_pyramid: [120, 136],
    calyx: [160, 120],
    renal_pelvis: [180, 136],
    hilum: [198, 136],
    ureter: [224, 216],
    renal_artery: [258, 93],
    renal_vein: [258, 178],
  },
  build: () => shadowPass([
    solid(smoothClosed(OUTLINE), R.structure, 2.2),
    solid(smoothClosed(expandRing(OUTLINE, -20)), R.biology, 1.6),
    ...PYRAMIDS.map((p) => solid(polygon(p), R.energy, 1.4)),

    // Calyces: the cups each pyramid empties into. Two short arcs are enough to
    // make the pelvis read as a collecting tree rather than one bag.
    stroke(smoothOpen([[152, 120], [168, 116], [178, 126]] as Pt[]), R.energy, 1.8),
    stroke(smoothOpen([[156, 148], [170, 152], [180, 144]] as Pt[]), R.energy, 1.8),

    // Vessels first, so the pelvis covers where all three meet at the hilum
    // and each one emerges from behind it instead of lying across it.
    solid(tube([[192, 108], [232, 96], [268, 92]] as Pt[], 14), R.heat, 1.8),
    solid(tube([[194, 156], [234, 172], [268, 180]] as Pt[], 16), R.water, 1.8),
    solid(tube([[188, 140], [216, 186], [228, 236]] as Pt[], 16), R.energy, 1.8),

    solid(smoothClosed([
      [162, 112], [188, 118], [204, 134], [188, 152], [162, 158], [152, 134],
    ]), R.energy, 1.7),
  ]),
};
