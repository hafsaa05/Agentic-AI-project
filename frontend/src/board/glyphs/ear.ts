/* The ear in section, outer to inner, left to right.

   The layout IS the lesson: sound arrives as air on the left, becomes a
   mechanical push through three bones in the middle, and leaves as nerve
   impulses on the right. Reading the picture left to right walks that chain of
   energy conversions, which is the thing an ear diagram is for.

   The cochlea is a real spiral rather than a swirl, sampled densely enough that
   the tight end cannot overshoot its own centre — and it is drawn as one thick
   stroke, because it is one coiled tube. */

import { lobe, polygon, smoothClosed, smoothOpen, spiralPoints, tube, type Pt } from './kit';
import { R, line, oval, ring, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const PINNA: Pt[] = [
  [86, 34], [112, 52], [120, 96], [106, 148], [76, 178],
  [44, 168], [30, 120], [36, 70], [58, 42],
];

/** Malleus, incus, stapes — the three smallest bones in the body, drawn as
    hard-edged polygons so they read as bone against everything soft around. */
const OSSICLES: Pt[][] = [
  [[198, 110], [208, 86], [216, 92], [206, 116]],
  [[214, 84], [230, 82], [232, 96], [218, 100]],
  [[230, 92], [246, 96], [244, 110], [230, 106]],
];

export const ear: Glyph = {
  width: 320,
  height: 280,
  aliases: ['human ear', 'hearing', 'auditory system', 'ear anatomy'],
  defaults: [
    'pinna', 'ear_canal', 'eardrum', 'malleus', 'incus',
    'stapes', 'cochlea', 'semicircular_canal', 'auditory_nerve',
  ],
  anchors: {
    pinna: [64, 92],
    ear_canal: [148, 112],
    eardrum: [190, 112],
    malleus: [207, 100],
    incus: [223, 91],
    stapes: [238, 101],
    ossicles: [220, 118],
    vestibule: [258, 116],
    cochlea: [262, 166],
    semicircular_canal: [250, 50],
    auditory_nerve: [290, 220],
    eustachian_tube: [198, 178],
  },
  build: () => shadowPass([
    solid(smoothClosed(PINNA), R.biology, 2.2),
    stroke(smoothOpen([[92, 64], [80, 102], [88, 136]] as Pt[]), R.biology, 1.8),

    solid(tube([[104, 112], [152, 112], [186, 112]] as Pt[], 34), R.muted, 1.8),
    solid(tube([[214, 126], [202, 168], [188, 210]] as Pt[], 20), R.muted, 1.7),

    line([182, 92], [198, 132], R.structure, 3.2),
    ...OSSICLES.map((o) => solid(polygon(o), R.structure, 1.7)),

    ring(238, 72, 22, R.process, 2.6),
    ring(266, 84, 20, R.process, 2.6),
    ring(250, 50, 18, R.process, 2.6),
    oval(258, 116, 20, 14, R.process, 2.2),

    // The cochlea sits on a faint disc so the spiral reads as a coiled organ
    // rather than as a loose line drawn over the drawing behind it.
    solid(lobe(262, 166, 36, 36, 36, 36), R.process, 1.4),
    stroke(smoothOpen(spiralPoints(262, 166, 34, 7, 2.4, 72)), R.process, 5),

    solid(tube([[266, 182], [286, 206], [296, 236]] as Pt[], 18), R.abstract, 1.8),
  ]),
};
