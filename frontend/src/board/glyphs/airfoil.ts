/* A wing section in a flow, with the streamlines that explain the lift.

   The streamlines above the wing are drawn CLOSER TOGETHER than the ones below.
   That is the whole argument: the same air arriving as an even stack is
   squeezed over the curved upper surface, so it must move faster there, so the
   pressure there is lower, so the wing is pushed up. Draw the streamlines
   evenly and the diagram shows an aerofoil sitting in air doing nothing.

   The section is asymmetric — curved on top, near flat underneath — with a
   round leading edge and a sharp trailing edge. Every one of those four
   features is doing a job, and a lens-shaped blob has none of them. */

import { smoothClosed, smoothOpen, type Pt } from './kit';
import { R, arrow, line, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const SECTION: Pt[] = [
  [62, 132], [86, 108], [130, 96], [184, 96], [240, 116], [270, 136],
  [286, 146], [262, 146], [214, 145], [160, 147], [110, 147], [78, 143],
];

/** Above: pinched over the camber. Below: barely disturbed. The spacing IS the
    physics, so the two groups are authored separately rather than mirrored. */
const OVER: Pt[][] = [
  [[10, 112], [62, 122], [130, 86], [200, 86], [262, 110], [330, 130]],
  [[10, 88], [80, 80], [160, 70], [240, 80], [330, 96]],
  [[10, 64], [90, 58], [170, 52], [250, 62], [330, 74]],
];

const UNDER: Pt[][] = [
  [[10, 168], [90, 166], [170, 166], [250, 168], [330, 172]],
  [[10, 194], [90, 193], [170, 192], [250, 193], [330, 196]],
];

export const airfoil: Glyph = {
  width: 340,
  height: 220,
  aliases: ['aerofoil', 'wing', 'aerofoil section', 'lift and drag', 'wing cross section'],
  defaults: ['leading_edge', 'trailing_edge', 'upper_surface', 'lower_surface', 'lift', 'drag', 'airflow'],
  anchors: {
    leading_edge: [64, 128],
    trailing_edge: [284, 146],
    upper_surface: [160, 98],
    lower_surface: [160, 146],
    chord: [174, 139],
    lift: [172, 50],
    drag: [312, 158],
    airflow: [40, 62],
  },
  build: () => shadowPass([
    ...OVER.map((s) => stroke(smoothOpen(s), R.water, 1.5)),
    ...UNDER.map((s) => stroke(smoothOpen(s), R.water, 1.5)),
    arrow([10, 62], [46, 61], R.water, 1.8),

    line([62, 132], [286, 146], R.muted, 1.1, true),
    solid(smoothClosed(SECTION), R.structure, 2.2),

    arrow([172, 92], [172, 30], R.highlight, 3),
    arrow([290, 158], [332, 158], R.muted, 2.4),
  ]),
};
