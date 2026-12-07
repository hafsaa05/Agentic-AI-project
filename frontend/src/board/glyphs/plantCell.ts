/* Plant cell. Deliberately the same organelle colours as the animal cell, so
   the three differences that matter — rigid wall, big central vacuole,
   chloroplasts — are the only things that read as new. */

import { lobe, smoothClosed, zigzag, type Pt } from './kit';
import { R, box, dot, oval, pip, solid, stroke, shadowPass } from './paint';
import type { Glyph } from './types';

const VACUOLE: Pt[] = [
  [176, 52], [246, 68], [262, 128], [242, 190], [172, 200], [130, 152], [136, 88],
];

export const plantCell: Glyph = {
  width: 300,
  height: 250,
  aliases: ['plant cell'],
  defaults: ['cell_wall', 'vacuole', 'nucleus', 'chloroplast', 'cytoplasm', 'mitochondrion'],
  anchors: {
    cell_wall: [150, 14],
    cell_membrane: [150, 28],
    vacuole: [200, 128],
    tonoplast: [246, 72],
    nucleus: [66, 92],
    nucleolus: [66, 92],
    chloroplast: [70, 178],
    cytoplasm: [104, 224],
    mitochondrion: [214, 222],
    cytoplasm_strand: [104, 224],
  },
  build: () => shadowPass([
    // Rigid wall, then the membrane pressed against the inside of it.
    box(8, 8, 284, 234, R.structure, 16, 3),
    box(20, 20, 260, 210, R.plant, 12, 1.4),

    solid(smoothClosed(VACUOLE), R.water),

    dot(66, 92, 34, R.abstract, 1.9),
    pip(66, 92, 11, R.abstract),

    // Chloroplasts — the organelle that makes this a plant.
    oval(70, 178, 22, 13, R.plant),
    stroke(zigzag(54, 86, 178, 4, 3), R.plant, 1.2),
    oval(120, 214, 22, 13, R.plant),
    stroke(zigzag(104, 136, 214, 4, 3), R.plant, 1.2),
    oval(46, 138, 19, 12, R.plant),

    solid(lobe(214, 222, 12, 22, 12, 22), R.heat),
    stroke(zigzag(198, 230, 222, 5, 3), R.heat, 1.2),

    pip(112, 56, 3, R.muted),
    pip(150, 226, 3, R.muted),
    pip(258, 210, 3, R.muted),
  ]),
};
