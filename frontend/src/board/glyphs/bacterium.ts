/* A rod-shaped bacterium (bacillus), cut open enough to name what is inside.

   The body is three nested stadiums from one centreline — capsule, cell wall,
   cytoplasm — so the envelope layers are concentric by construction and a
   student can count them. Drawing them as three separate hand-placed outlines
   is how you end up with a wall that crosses its own capsule.

   Everything a prokaryote is defined by NOT having is absent on purpose: no
   nucleus, no mitochondria, no membrane-bound anything. What it does have —
   free DNA in the cytoplasm and a separate small plasmid ring — is the whole
   reason the picture is worth drawing. */

import { sinePoints, smoothClosed, smoothOpen, tube, type Pt } from './kit';
import { R, line, pip, ring, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const SPINE: Pt[] = [[110, 110], [236, 110]];

/** The nucleoid: one loop of naked chromosome, drawn as a stroked squiggle
    rather than a neat circle, because that irregularity is the point — it is
    not packaged and it is not in anything. */
const NUCLEOID: Pt[] = [[136, 96], [172, 84], [206, 100], [198, 126], [162, 136], [132, 120]];

const RIBOSOMES: Pt[] = [
  [96, 96], [104, 132], [130, 148], [166, 150], [206, 140], [242, 128],
  [250, 96], [214, 76], [124, 72], [86, 116],
];

/** Pili: short bristles on the envelope. Straight, and clearly not the tail. */
const PILI: Array<[Pt, Pt]> = [
  [[140, 49], [132, 26]],
  [[180, 48], [180, 24]],
  [[220, 49], [228, 26]],
  [[150, 171], [142, 194]],
  [[200, 171], [208, 194]],
  [[60, 84], [42, 68]],
];

export const bacterium: Glyph = {
  width: 340,
  height: 220,
  aliases: ['bacteria', 'prokaryote', 'prokaryotic cell', 'bacterial cell'],
  defaults: [
    'capsule', 'cell_wall', 'cytoplasm', 'nucleoid',
    'plasmid', 'ribosome', 'flagellum', 'pilus',
  ],
  anchors: {
    capsule: [173, 51],
    cell_wall: [173, 162],
    cytoplasm: [150, 132],
    nucleoid: [168, 110],
    plasmid: [246, 88],
    ribosome: [206, 140],
    flagellum: [318, 110],
    pilus: [180, 32],
  },
  build: () => shadowPass([
    // Tail first: the body then covers where it enters, so it reads as anchored
    // in the envelope instead of glued to the outside of it.
    stroke(smoothOpen(sinePoints(292, 334, 110, 13, 2.2, 40)), R.process, 2.6),
    ...PILI.map(([a, b]) => line(a, b, R.muted, 1.3)),

    solid(tube(SPINE, 124), R.muted, 1.6),
    solid(tube(SPINE, 110), R.structure, 2),
    solid(tube(SPINE, 98), R.plant, 1.6),

    stroke(smoothClosed(NUCLEOID), R.abstract, 2.2),
    ring(246, 88, 13, R.abstract, 2),
    ...RIBOSOMES.map(([x, y]) => pip(x, y, 4.5, R.process)),
  ]),
};
