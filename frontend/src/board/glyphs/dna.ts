/* DNA double helix.

   The two strands are sine waves half a period out of phase, which is what a
   helix projects to in 2D. Rungs are drawn only where the strands are far
   enough apart to fit one — at the crossings the base pair is edge-on and
   drawing it there produces the smear every hand-drawn helix has. */

import { smoothOpen, type Pt } from './kit';
import { R, line, pip, stroke, shadowPass } from './paint';
import type { Glyph } from './types';

const TOP = 26;
const BOTTOM = 296;
const MID = 112;
const SPREAD = 46;
const TURNS = 2.15;

const strand = (phase: number): Pt[] =>
  Array.from({ length: 49 }, (_, i) => {
    const t = i / 48;
    return [
      Math.round((MID + SPREAD * Math.sin(phase + t * TURNS * 2 * Math.PI)) * 10) / 10,
      Math.round((TOP + (BOTTOM - TOP) * t) * 10) / 10,
    ] as Pt;
  });

const A = strand(0);
const B = strand(Math.PI);
const RUNGS = A.map((a, i) => [a, B[i]] as const)
  .filter(([a, b], i) => i % 3 === 0 && Math.abs(a[0] - b[0]) > 26);

export const dna: Glyph = {
  width: 226,
  height: 320,
  aliases: ['double helix', 'dna structure', 'dna molecule'],
  defaults: ['sugar_phosphate_backbone', 'base_pair', 'hydrogen_bond', 'nucleotide', 'double_helix'],
  anchors: {
    sugar_phosphate_backbone: [158, 61],
    backbone: [158, 61],
    base_pair: [112, 128],
    hydrogen_bond: [112, 196],
    nucleotide: [66, 196],
    double_helix: [112, 26],
    adenine: [82, 128],
    thymine: [142, 128],
  },
  build: () => shadowPass([
    ...RUNGS.map(([a, b], i) =>
      line(a, b, i % 2 ? R.heat : R.water, 2.6)),
    stroke(smoothOpen(A), R.structure, 3.4),
    stroke(smoothOpen(B), R.structure, 3.4),
    ...RUNGS.flatMap(([a, b]) => [pip(a[0], a[1], 3, R.structure), pip(b[0], b[1], 3, R.structure)]),
  ]),
};
