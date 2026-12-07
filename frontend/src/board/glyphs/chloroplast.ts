/* A chloroplast in section: envelope, grana, and the stroma around them.

   A granum is a STACK, so it is drawn as one — five separate discs, not a
   hatched blob. Counting the discs is how a student sees that thylakoid
   membranes are piled to multiply the light-catching area, which is the only
   structural fact this organelle exists to teach.

   The lamellae joining one granum to the next matter just as much: without
   them the picture says the stacks are independent, when in truth the thylakoid
   lumen is one continuous space running through the whole organelle. */

import { lobe, smoothOpen, type Pt } from './kit';
import { R, oval, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

/** [centre x, centre y, number of discs] — discs 14px apart, so a stack's
    height is set by its count and the spacing can never drift between them. */
const GRANA: Array<[number, number, number]> = [
  [86, 104, 5],
  [160, 80, 5],
  [238, 110, 5],
  [146, 148, 3],
];

const LAMELLAE: Pt[][] = [
  [[112, 100], [130, 90], [136, 84]],
  [[186, 86], [208, 98], [214, 104]],
  [[112, 116], [128, 138], [134, 144]],
  [[172, 150], [196, 138], [214, 126]],
];

export const chloroplast: Glyph = {
  width: 320,
  height: 210,
  aliases: ['chloroplasts', 'chloroplast structure', 'photosynthesis organelle'],
  defaults: ['outer_membrane', 'stroma', 'granum', 'thylakoid', 'lamella', 'starch_grain'],
  anchors: {
    outer_membrane: [160, 34],
    inner_membrane: [160, 46],
    stroma: [250, 140],
    granum: [160, 80],
    thylakoid: [86, 104],
    lamella: [130, 90],
    starch_grain: [204, 150],
  },
  build: () => shadowPass([
    solid(lobe(160, 105, 74, 146, 74, 146), R.structure, 2.2),
    solid(lobe(160, 105, 62, 134, 62, 134), R.plant, 1.9),

    ...LAMELLAE.map((l) => stroke(smoothOpen(l), R.process, 1.8)),
    ...GRANA.flatMap(([cx, cy, n]) =>
      Array.from({ length: n }, (_, i) =>
        oval(cx, cy + (i - (n - 1) / 2) * 14, 26, 7, R.process, 1.5))),

    oval(204, 150, 16, 10, R.muted, 1.6),
  ]),
};
