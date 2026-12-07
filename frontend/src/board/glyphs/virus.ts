/* An enveloped virus — the spiked sphere everyone has now seen.

   Three shells with three different jobs, and the picture has to keep them
   apart: the studded lipid ENVELOPE it stole from its last host cell, the
   protein CAPSID inside that, and the genome coiled in the middle. A virus
   drawn as one circle with bumps teaches that a virus is a ball; drawn as
   nested shells it teaches why a soap film destroys one.

   The spikes are on radii from a single centre, so they cannot drift into a
   ring of leaning pins — and each is a stalk plus a knob, because it is the
   knob that fits the receptor. */

import { onCircle, smoothOpen, type Pt } from './kit';
import { R, dot, line, pip, ring, shadowPass, stroke } from './paint';
import type { Glyph } from './types';

const CX = 150;
const CY = 150;
const ENVELOPE = 82;
const SPIKES = 18;

/** The genome: one coiled strand, not a scribble — it has two ends. */
const GENOME: Pt[] = [
  [112, 168], [124, 132], [152, 116], [180, 132], [188, 164], [164, 182], [132, 176],
];

export const virus: Glyph = {
  width: 300,
  height: 300,
  aliases: ['viral particle', 'virion', 'coronavirus', 'virus structure'],
  defaults: ['envelope', 'spike_protein', 'capsid', 'rna', 'lipid_bilayer', 'matrix_protein'],
  anchors: {
    envelope: [150, 70],
    lipid_bilayer: [150, 230],
    spike_protein: [150, 44],
    glycoprotein: [222, 78],
    capsid: [150, 88],
    rna: [150, 150],
    genome: [150, 150],
    nucleocapsid: [134, 162],
    matrix_protein: [110, 112],
  },
  build: () => shadowPass([
    // Spikes go down first so the envelope covers the inner end of every stalk.
    ...Array.from({ length: SPIKES }, (_, i) => {
      const deg = (360 * i) / SPIKES;
      return line(onCircle(CX, CY, ENVELOPE - 6, deg), onCircle(CX, CY, ENVELOPE + 16, deg), R.heat, 2);
    }),
    ...Array.from({ length: SPIKES }, (_, i) => {
      const [x, y] = onCircle(CX, CY, ENVELOPE + 24, (360 * i) / SPIKES);
      return pip(x, y, 8, R.heat);
    }),

    dot(CX, CY, ENVELOPE, R.biology, 2.2),
    // Matrix studs IN the bilayer, which is what makes it read as a membrane
    // the virus wrapped itself in rather than as a drawn circle.
    ...Array.from({ length: 12 }, (_, i) => {
      const [x, y] = onCircle(CX, CY, ENVELOPE, 15 + (360 * i) / 12);
      return pip(x, y, 4, R.biology);
    }),

    ring(CX, CY, 62, R.process, 2.2),
    stroke(smoothOpen(GENOME), R.abstract, 2.8),
  ]),
};
