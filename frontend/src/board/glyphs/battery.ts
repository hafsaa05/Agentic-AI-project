/* A dry cell cut open, wired to a lamp.

   The external circuit is part of the glyph on purpose. A cell drawn alone is a
   labelled object; a cell drawn driving something is a labelled object plus the
   reason it exists, and it lets one picture carry both the chemistry inside
   (electrode, electrolyte, electrode) and the physics outside (current from the
   positive terminal, round, and back).

   Layers nest from the case inward — zinc, paste, carbon rod — so the reader
   can see that the can IS one of the electrodes, which is the detail a boxy
   battery symbol hides completely. */

import { R, arrow, box, line, ring, shadowPass } from './paint';
import type { Glyph } from './types';

export const battery: Glyph = {
  width: 300,
  height: 280,
  aliases: ['dry cell', 'electrochemical cell', 'voltaic cell'],
  defaults: [
    'positive_terminal', 'negative_terminal', 'cathode', 'anode',
    'electrolyte', 'casing', 'circuit',
  ],
  anchors: {
    positive_terminal: [150, 32],
    negative_terminal: [150, 247],
    casing: [92, 90],
    anode: [100, 150],
    electrolyte: [120, 150],
    cathode: [150, 120],
    carbon_rod: [150, 190],
    circuit: [254, 60],
    electron_flow: [220, 254],
  },
  build: () => shadowPass([
    // External circuit first, so the cell covers where the leads meet it.
    line([166, 30], [254, 30], R.ink, 2),
    line([254, 30], [254, 110], R.ink, 2),
    ring(254, 128, 18, R.energy, 2.2),
    line([242, 116], [266, 140], R.energy, 1.6),
    line([266, 116], [242, 140], R.energy, 1.6),
    line([254, 146], [254, 254], R.ink, 2),
    line([254, 254], [188, 254], R.ink, 2),
    arrow([254, 70], [254, 96], R.highlight, 1.8),

    box(134, 22, 32, 20, R.heat, 4, 2),
    box(88, 40, 124, 208, R.muted, 10, 2.2),
    box(96, 48, 108, 192, R.structure, 6, 1.8),
    box(106, 56, 88, 176, R.energy, 4, 1.8),
    box(140, 62, 20, 164, R.ink, 3, 2),
    box(112, 240, 76, 14, R.water, 2, 2),
  ]),
};
