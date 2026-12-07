/* A block of skin in section — three layers and the things that cross them.

   The layers are plain stacked bands because that is what they are, and the
   interest is entirely in what passes THROUGH them: a hair rooted in the
   dermis but emerging above the surface, a sweat gland coiled at the bottom
   with its duct climbing all the way out, a nerve arriving from below. Each of
   those crossings is a structure a student is asked to trace, so each is drawn
   as one continuous object rather than as a piece per layer.

   The bands go down first and everything that crosses them after, so no layer
   boundary can cut a hair or a duct in half. */

import { smoothClosed, smoothOpen, spiralPoints, tube, type Pt } from './kit';
import { R, box, dot, oval, pip, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const FAT_CELLS: Pt[] = [
  [46, 212], [82, 236], [122, 210], [160, 238], [200, 212], [242, 238], [278, 212],
];

/** The duct out of the sweat gland: a single wandering line from the coil in
    the hypodermis to a pore on the surface, so the route is traceable. */
const DUCT: Pt[] = [
  [212, 196], [204, 170], [212, 144], [204, 118], [210, 92], [204, 66], [208, 46],
];

export const skin: Glyph = {
  width: 320,
  height: 280,
  aliases: ['integumentary system', 'skin layers', 'skin structure', 'human skin'],
  defaults: [
    'epidermis', 'dermis', 'hypodermis', 'hair', 'hair_follicle',
    'sebaceous_gland', 'sweat_gland', 'blood_vessel', 'receptor',
  ],
  anchors: {
    epidermis: [60, 68],
    dermis: [60, 120],
    hypodermis: [60, 228],
    hair: [78, 26],
    hair_follicle: [92, 170],
    sebaceous_gland: [120, 136],
    sweat_gland: [214, 214],
    sweat_duct: [208, 120],
    pore: [208, 46],
    blood_vessel: [200, 170],
    nerve_ending: [260, 240],
    receptor: [274, 146],
  },
  build: () => shadowPass([
    box(14, 186, 292, 84, R.energy, 4, 1.8),
    box(14, 92, 292, 94, R.heat, 2, 1.8),
    box(14, 44, 292, 48, R.structure, 2, 1.8),
    ...FAT_CELLS.map(([x, y]) => dot(x, y, 13, R.muted, 1.2)),

    solid(tube([[150, 164], [200, 172], [250, 164], [300, 170]] as Pt[], 9), R.heat, 1.4),
    solid(tube([[150, 180], [200, 174], [250, 182], [298, 176]] as Pt[], 9), R.water, 1.4),

    stroke(smoothOpen([[262, 266], [256, 220], [262, 170], [258, 120], [262, 88]] as Pt[]),
      R.abstract, 2.2),
    oval(274, 146, 16, 11, R.abstract, 1.6),
    oval(274, 146, 9, 6, R.abstract, 1.2),

    solid(smoothClosed([
      [80, 146], [106, 152], [112, 180], [96, 194], [78, 186], [70, 160],
    ]), R.muted, 1.8),
    solid(tube([[92, 150], [86, 100], [80, 44], [76, 16]] as Pt[], 8), R.structure, 1.6),
    ...([[116, 128], [128, 138], [118, 148]] as Pt[]).map(([x, y]) => pip(x, y, 9, R.energy)),

    stroke(smoothOpen(spiralPoints(214, 214, 20, 5, 2.2, 48)), R.water, 3),
    stroke(smoothOpen(DUCT), R.water, 2.6),
  ]),
};
