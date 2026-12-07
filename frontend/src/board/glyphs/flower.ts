/* A flower in longitudinal section — the half-cut view, not the face-on one.

   Face-on is prettier and teaches nothing: the ovary, the ovules and the fact
   that the style is a tube down to them are all hidden behind the petals.
   Cutting the flower in half is what turns "pollen lands on the stigma, grows
   down the style and reaches the ovule" from a sentence into a picture.

   Both halves come from one set of coordinates through `mirror`, so the flower
   cannot come out lopsided and a change to one petal is a change to both. */

import { lobe, smoothClosed, smoothOpen, tube, type Pt } from './kit';
import { R, oval, pip, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const AXIS = 150;
const mirror = (pts: Pt[]): Pt[] => pts.map(([x, y]) => [2 * AXIS - x, y] as Pt);

const PETAL: Pt[] = [[136, 198], [110, 168], [80, 122], [72, 84], [94, 82], [118, 130], [136, 172]];
const INNER_PETAL: Pt[] = [[142, 196], [128, 158], [116, 118], [132, 112], [146, 156]];
const SEPAL: Pt[] = [[134, 202], [100, 226], [90, 210], [116, 196]];
const FILAMENT: Pt[] = [[138, 200], [126, 168], [118, 134]];

export const flower: Glyph = {
  width: 300,
  height: 300,
  aliases: ['flower structure', 'flower parts', 'angiosperm', 'blossom'],
  defaults: ['petal', 'sepal', 'anther', 'filament', 'stigma', 'style', 'ovary', 'stamen'],
  anchors: {
    petal: [90, 104],
    sepal: [104, 214],
    stamen: [122, 148],
    anther: [116, 122],
    filament: [130, 176],
    stigma: [150, 106],
    style: [150, 146],
    ovary: [150, 192],
    ovule: [140, 194],
    receptacle: [150, 216],
    stem: [150, 268],
    leaf: [190, 252],
  },
  build: () => shadowPass([
    solid(tube([[150, 214], [150, 250], [150, 284]] as Pt[], 17), R.plant, 1.9),
    solid(smoothClosed([[152, 244], [186, 232], [214, 248], [186, 264], [154, 258]]), R.plant, 1.8),

    solid(smoothClosed(SEPAL), R.plant, 1.7),
    solid(smoothClosed(mirror(SEPAL)), R.plant, 1.7),

    solid(smoothClosed(PETAL), R.biology, 1.8),
    solid(smoothClosed(mirror(PETAL)), R.biology, 1.8),
    solid(smoothClosed(INNER_PETAL), R.biology, 1.6),
    solid(smoothClosed(mirror(INNER_PETAL)), R.biology, 1.6),

    // Stamens: filament out, anther on the tip. Laid down before the pistil so
    // the central column reads as the nearest thing to the viewer.
    stroke(smoothOpen(FILAMENT), R.energy, 2.2),
    stroke(smoothOpen(mirror(FILAMENT)), R.energy, 2.2),
    oval(116, 122, 9, 13, R.energy, 1.7),
    oval(184, 122, 9, 13, R.energy, 1.7),

    solid(tube([[150, 176], [150, 146], [150, 118]] as Pt[], 10), R.highlight, 1.7),
    solid(lobe(150, 108, 11, 17, 11, 17), R.highlight, 1.8),

    solid(lobe(150, 192, 22, 28, 24, 28), R.plant, 1.9),
    pip(140, 194, 6, R.energy),
    pip(160, 194, 6, R.energy),

    solid(lobe(150, 216, 8, 22, 10, 22), R.structure, 1.7),
  ]),
};
