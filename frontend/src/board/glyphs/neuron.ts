/* Neuron, drawn left-to-right in the direction the signal travels: dendrites
   collect, soma sums, axon carries, terminals hand off. Reading order IS the
   mechanism, which is the one thing a static picture of a neuron can teach. */

import { lobe, smoothOpen, tube, type Pt } from './kit';
import { R, box, dot, line, pip, solid, stroke, shadowPass } from './paint';
import type { Glyph } from './types';

const SOMA: Pt = [86, 104];

/** Myelin segments; the gaps between them are the nodes of Ranvier. */
const SEGMENTS: [number, number][] = [[132, 60], [204, 60], [276, 52]];

export const neuron: Glyph = {
  width: 380,
  height: 210,
  aliases: ['nerve cell', 'neurone', 'neuron structure'],
  defaults: ['dendrite', 'cell_body', 'nucleus', 'axon', 'myelin_sheath', 'node_of_ranvier', 'axon_terminal'],
  anchors: {
    dendrite: [26, 52],
    cell_body: [86, 138],
    soma: [86, 138],
    nucleus: [86, 104],
    axon_hillock: [120, 104],
    axon: [186, 104],
    myelin_sheath: [166, 88],
    schwann_cell: [232, 88],
    node_of_ranvier: [198, 120],
    axon_terminal: [352, 66],
    synapse: [366, 104],
  },
  build: () => shadowPass([
    // Dendrites — a branching tree feeding the soma.
    ...([
      [[24, 50], [50, 74], [70, 88]],
      [[16, 108], [46, 106], [66, 104]],
      [[26, 160], [52, 138], [70, 120]],
      [[62, 24], [72, 56], [78, 78]],
    ] as Pt[][]).map((pts) => stroke(smoothOpen(pts), R.biology, 2)),
    stroke(smoothOpen([[8, 34], [26, 44], [40, 62]] as Pt[]), R.biology, 1.6),
    stroke(smoothOpen([[10, 178], [30, 164], [44, 148]] as Pt[]), R.biology, 1.6),

    // Axon, laid down before the myelin so the sheath sits ON it.
    solid(tube([[100, 104], [180, 104], [260, 104], [330, 104]], 13), R.process),

    solid(lobe(SOMA[0], SOMA[1], 34, 32, 34, 34), R.biology, 2),
    dot(SOMA[0], SOMA[1], 13, R.abstract, 1.6),

    ...SEGMENTS.map(([x, w]) => box(x, 90, w, 28, R.energy, 12)),

    // Terminals.
    ...([
      [[330, 104], [352, 82], [368, 70]],
      [[330, 104], [356, 104], [372, 104]],
      [[330, 104], [352, 126], [368, 140]],
    ] as Pt[][]).map((pts) => stroke(smoothOpen(pts), R.process, 2)),
    pip(370, 68, 5, R.highlight),
    pip(374, 104, 5, R.highlight),
    pip(370, 142, 5, R.highlight),

    line([198, 122], [198, 134], R.muted, 1.2, true),
  ]),
};
