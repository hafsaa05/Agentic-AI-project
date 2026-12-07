/* Animal cell, cutaway. Organelles are colour-coded by what they DO — the
   mitochondrion is `heat` because it is the power plant, the chloroplast in
   the plant cell is `plant`. A student reading two cells side by side should
   be able to tell them apart by colour before reading a single label. */

import { lobe, smoothClosed, smoothOpen, zigzag, type Pt } from './kit';
import { arc } from './kit';
import { R, dot, oval, pip, solid, stroke, shadowPass } from './paint';
import type { Glyph } from './types';

const MEMBRANE: Pt[] = [
  [150, 18], [216, 30], [268, 78], [280, 138],
  [240, 206], [158, 234], [78, 222], [26, 164], [20, 94], [70, 36],
];

/** A bean with cristae — the shape everyone draws for a mitochondrion. */
const mito = (cx: number, cy: number) => [
  solid(lobe(cx, cy, 17, 30, 17, 30), R.heat),
  stroke(zigzag(cx - 22, cx + 22, cy, 7, 3), R.heat, 1.3),
];

export const animalCell: Glyph = {
  width: 300,
  height: 250,
  aliases: ['cell', 'animal cell', 'eukaryotic cell', 'cell structure'],
  defaults: ['cell_membrane', 'cytoplasm', 'nucleus', 'mitochondrion', 'endoplasmic_reticulum', 'golgi_apparatus', 'ribosome'],
  anchors: {
    cell_membrane: [279, 130],
    cytoplasm: [196, 60],
    nucleus: [112, 112],
    nucleolus: [112, 112],
    nuclear_membrane: [112, 68],
    mitochondrion: [220, 92],
    endoplasmic_reticulum: [178, 158],
    ribosome: [150, 44],
    golgi_apparatus: [72, 186],
    lysosome: [250, 168],
    vacuole: [46, 128],
  },
  build: () => shadowPass([
    solid(smoothClosed(MEMBRANE), R.biology, 2.2),

    // Nucleus: envelope, then nucleolus inside it.
    dot(112, 112, 44, R.abstract, 1.9),
    pip(112, 112, 14, R.abstract),

    ...mito(220, 92),
    ...mito(176, 196),

    // Rough ER — folded sheets running off the nuclear envelope. Long enough
    // to read as folded membrane rather than a squiggle.
    stroke(smoothOpen([[150, 138], [196, 128], [214, 148], [176, 162], [206, 180]]), R.process, 2),
    stroke(smoothOpen([[142, 154], [186, 148], [204, 170], [166, 182], [196, 200]]), R.process, 2),
    ...([[168, 132], [204, 140], [190, 158], [186, 176], [176, 196]] as [number, number][])
      .map(([x, y]) => pip(x, y, 2.6, R.process)),

    // Golgi — stacked cisternae, opening left.
    stroke(arc(84, 182, 32, 196, 344), R.energy, 2),
    stroke(arc(84, 182, 25, 194, 346), R.energy, 2),
    stroke(arc(84, 182, 18, 192, 348), R.energy, 2),

    oval(250, 168, 14, 11, R.highlight),
    oval(48, 126, 20, 16, R.water),

    // Free ribosomes.
    pip(150, 44, 3, R.muted),
    pip(196, 56, 3, R.muted),
    pip(228, 140, 3, R.muted),
    pip(96, 208, 3, R.muted),
    pip(58, 74, 3, R.muted),
  ]),
};
