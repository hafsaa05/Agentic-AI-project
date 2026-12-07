/* A transverse wave with its four measurable quantities marked.

   Crest, trough, wavelength and amplitude are all read off ONE curve, and the
   marks are computed from the same sine the curve is drawn from — so the
   amplitude arrow lands exactly on the crest instead of near it. */

import { sinePoints, type Pt } from './kit';
import { R, arrow, line, pip, stroke } from './paint';
import type { Glyph } from './types';

const X0 = 30;
const X1 = 300;
const MID = 118;
const AMP = 48;
const CYCLES = 2;

const at = (t: number): Pt => [
  X0 + (X1 - X0) * t,
  MID - AMP * Math.sin(t * CYCLES * 2 * Math.PI),
];
const CREST_1 = at(0.125);
const CREST_2 = at(0.625);
const TROUGH = at(0.375);
const RULE = 52;

export const wave: Glyph = {
  width: 330,
  height: 220,
  aliases: ['transverse wave', 'wave properties', 'waves', 'wavelength'],
  defaults: ['crest', 'trough', 'wavelength', 'amplitude', 'equilibrium'],
  anchors: {
    crest: [CREST_1[0], CREST_1[1]],
    trough: [TROUGH[0], TROUGH[1]],
    wavelength: [(CREST_1[0] + CREST_2[0]) / 2, RULE],
    amplitude: [CREST_2[0], MID - AMP / 2],
    equilibrium: [292, MID],
    rest_position: [292, MID],
  },
  build: () => [
    line([12, MID], [318, MID], R.muted, 1.4, true),
    stroke(`M ${sinePoints(X0, X1, MID, -AMP, CYCLES, 64).map(([x, y]) => `${x} ${y}`).join(' L ')}`, R.abstract, 2.8),

    // Wavelength: crest to crest, measured off the same curve.
    line([CREST_1[0], CREST_1[1] - 8], [CREST_1[0], RULE - 8], R.highlight, 1.2, true),
    line([CREST_2[0], CREST_2[1] - 8], [CREST_2[0], RULE - 8], R.highlight, 1.2, true),
    arrow([CREST_1[0], RULE], [CREST_2[0], RULE], R.highlight, 1.8),
    arrow([CREST_2[0], RULE], [CREST_1[0], RULE], R.highlight, 1.8),

    // Amplitude: equilibrium to crest, on the second crest so the two marks
    // never share a column.
    arrow([CREST_2[0], MID], [CREST_2[0], CREST_2[1]], R.heat, 1.8),

    pip(CREST_1[0], CREST_1[1], 4, R.abstract),
    pip(TROUGH[0], TROUGH[1], 4, R.abstract),
  ],
};
