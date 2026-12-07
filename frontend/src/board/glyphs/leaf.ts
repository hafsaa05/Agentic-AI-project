/* A leaf with its venation, plus one stoma blown up beside it.

   The inset is the point of the glyph. A leaf on its own is a shape; a leaf
   with a magnified stoma is the whole gas-exchange story — the pore CO2 comes
   in through and water leaves by, and the two guard cells that open and shut
   it. The dashed leader from blade to inset is what makes that read as a
   magnification rather than as a second object lying nearby.

   The apex stays sharp because two points crowd in either side of the tip: a
   Catmull-Rom through widely spaced points rounds a corner off, and a leaf with
   a rounded tip has stopped being a leaf. */

import { lobe, smoothClosed, smoothOpen, tube, type Pt } from './kit';
import { R, line, ring, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const BLADE: Pt[] = [
  [150, 16], [166, 30], [196, 56], [214, 96], [208, 138],
  [182, 168], [150, 182], [118, 168], [92, 138], [86, 96], [104, 56], [134, 30],
];

/** Secondary veins, mirrored into pairs off the midrib. Each stops short of the
    margin: a vein drawn all the way to the edge crosses the outline and reads
    as a tear in the blade. */
const VEINS: Pt[][] = [
  [[150, 48], [172, 54], [190, 70]],
  [[150, 76], [176, 84], [196, 100]],
  [[150, 106], [174, 116], [192, 132]],
  [[150, 134], [168, 146], [180, 158]],
];

export const leaf: Glyph = {
  width: 300,
  height: 232,
  aliases: ['leaf structure', 'leaf anatomy', 'foliage', 'lamina'],
  defaults: ['blade', 'midrib', 'vein', 'apex', 'margin', 'petiole', 'stoma', 'guard_cell'],
  anchors: {
    blade: [120, 78],
    midrib: [150, 110],
    vein: [178, 118],
    apex: [150, 24],
    margin: [92, 108],
    base: [150, 178],
    petiole: [150, 204],
    stoma: [250, 178],
    guard_cell: [232, 178],
    pore: [250, 178],
  },
  build: () => shadowPass([
    solid(tube([[150, 178], [150, 198], [150, 212]] as Pt[], 12), R.plant, 1.8),
    solid(smoothClosed(BLADE), R.plant, 2.1),

    stroke(smoothOpen([[150, 26], [150, 100], [150, 178]] as Pt[]), R.plant, 2.4),
    ...VEINS.flatMap((v) => [
      stroke(smoothOpen(v), R.plant, 1.3),
      stroke(smoothOpen(v.map(([x, y]) => [300 - x, y] as Pt)), R.plant, 1.3),
    ]),

    // The magnified stoma. Dashed leader first, so the inset covers its end.
    line([206, 146], [226, 158], R.muted, 1.1, true),
    ring(250, 178, 34, R.muted, 1.4),
    solid(lobe(236, 178, 17, 7, 17, 8), R.plant, 1.6),
    solid(lobe(264, 178, 17, 8, 17, 7), R.plant, 1.6),
  ]),
};
