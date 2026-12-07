/* A prism splitting white light, with the normal drawn at the entry face.

   Dispersion is a consequence, not a decoration, so the picture has to show the
   cause: one ray in, bent at the first surface, bent again at the second, and
   only THEN a fan. A prism drawn with a rainbow simply leaving it teaches that
   prisms contain colours.

   Red is deviated least and violet most, so the fan is ordered red at the top.
   Getting that backwards is the commonest error in a hand-drawn prism and it
   inverts the one quantitative fact here — that refractive index rises as
   wavelength falls. */

import { polygon, type Pt } from './kit';
import { R, box, line, shadowPass, solid } from './paint';
import type { Glyph } from './types';

const GLASS: Pt[] = [[160, 44], [224, 168], [96, 168]];
const ENTRY: Pt = [125, 112];
const EXIT: Pt = [195, 112];

/** Least deviated first. The roles happen to run the spectrum in order, which
    is why the fan needs no hard-coded colour anywhere. */
const SPECTRUM = [R.heat, R.highlight, R.energy, R.plant, R.water, R.abstract];

export const prism: Glyph = {
  width: 320,
  height: 240,
  aliases: ['dispersion', 'spectrum', 'refraction of light', 'triangular prism'],
  defaults: [
    'prism', 'white_light', 'refraction', 'spectrum',
    'red_light', 'violet_light', 'normal',
  ],
  anchors: {
    prism: [160, 130],
    white_light: [60, 99],
    normal: [95, 96],
    refraction: [125, 112],
    spectrum: [306, 135],
    red_light: [280, 104],
    violet_light: [280, 158],
  },
  build: () => shadowPass([
    // Normal first: it is a construction line and belongs behind the glass.
    line([85, 91], [165, 133], R.muted, 1.1, true),

    line([20, 90], ENTRY, R.ink, 2.6),
    line(ENTRY, EXIT, R.ink, 2.2),
    ...SPECTRUM.map((role, i) => line(EXIT, [306, 100 + i * 14], role, 2.4)),

    solid(polygon(GLASS), R.water, 2.2),
    box(300, 80, 14, 110, R.muted, 2, 1.6),
  ]),
};
