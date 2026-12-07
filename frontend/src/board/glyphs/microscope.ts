/* A compound light microscope, side on.

   Compound is the word that matters: light passes through TWO lenses, the
   objective near the specimen and the eyepiece at the top, and the total
   magnification is their product. So both are drawn, separated by the body tube
   that holds them apart, and the specimen sits on a stage between the objective
   and the light below it.

   The three objectives on a rotating nosepiece are what make the instrument
   switchable rather than fixed, and they are drawn at different lengths because
   the longer barrel is the higher power — a detail every lab class has to be
   told and no diagram usually shows. */

import { lobe, polygon, tube, type Pt } from './kit';
import { R, box, dot, shadowPass, solid } from './paint';
import type { Glyph } from './types';

const FOOT: Pt[] = [[40, 302], [220, 302], [212, 270], [48, 270]];

/** Barrel length rises with power, so the turret reads as a set of choices. */
const OBJECTIVES: Array<[Pt, Pt, number]> = [
  [[120, 160], [114, 178], 14],
  [[137, 162], [137, 190], 16],
  [[154, 160], [160, 178], 14],
];

export const microscope: Glyph = {
  width: 260,
  height: 320,
  aliases: ['compound microscope', 'light microscope', 'optical microscope', 'lab microscope'],
  defaults: [
    'eyepiece', 'body_tube', 'nosepiece', 'objective_lens',
    'stage', 'arm', 'base', 'focus_knob', 'illuminator',
  ],
  anchors: {
    eyepiece: [137, 42],
    body_tube: [137, 100],
    nosepiece: [137, 152],
    objective_lens: [137, 178],
    stage: [90, 198],
    slide: [128, 186],
    arm: [80, 220],
    base: [130, 286],
    focus_knob: [70, 206],
    illuminator: [128, 244],
  },
  build: () => shadowPass([
    solid(polygon(FOOT), R.structure, 2.2),
    solid(tube([[92, 272], [76, 220], [86, 168], [112, 132]] as Pt[], 26), R.structure, 2),

    dot(128, 244, 20, R.energy, 2),
    box(66, 190, 124, 16, R.muted, 2, 2),
    box(96, 180, 64, 9, R.water, 1, 1.4),

    box(120, 58, 34, 90, R.structure, 3, 2),
    box(118, 24, 38, 36, R.muted, 3, 2),
    solid(lobe(137, 152, 10, 26, 12, 26), R.structure, 2),
    ...OBJECTIVES.map(([a, b, w]) => solid(tube([a, b], w), R.muted, 1.7)),

    dot(70, 206, 18, R.muted, 2),
    dot(70, 232, 11, R.muted, 2),
  ]),
};
