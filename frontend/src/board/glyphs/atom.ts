/* Atom, Bohr model. Protons and neutrons are colour-split inside the nucleus
   (`heat` vs `muted`) so "the nucleus contains two different things" is visible
   before any label is read — the point students most often miss. */

import { onCircle } from './kit';
import { R, pip, ring } from './paint';
import type { Glyph } from './types';

const CX = 150;
const CY = 150;
const INNER = 64;
const OUTER = 112;

/** Nucleons, packed as a cluster rather than a ring. */
const NUCLEONS: [number, number, boolean][] = [
  [150, 132, true], [136, 144, false], [164, 144, false],
  [142, 160, false], [160, 162, true], [150, 148, true],
];

export const atom: Glyph = {
  width: 300,
  height: 300,
  aliases: ['atomic structure', 'bohr model', 'atom structure'],
  defaults: ['nucleus', 'proton', 'electron', 'electron_shell', 'energy_level'],
  anchors: {
    nucleus: [150, 150],
    proton: [150, 132],
    neutron: [136, 144],
    electron: [150, 38],
    electron_shell: [262, 150],
    outer_shell: [262, 150],
    inner_shell: [214, 150],
    orbit: [150, 86],
    energy_level: [214, 150],
  },
  build: () => [
    ring(CX, CY, OUTER, R.abstract, 1.6),
    ring(CX, CY, INNER, R.abstract, 1.6),

    // Electrons ON the shells: 2 inner, 8 outer.
    ...[0, 180].map((deg) => {
      const [x, y] = onCircle(CX, CY, INNER, deg);
      return pip(x, y, 7, R.water);
    }),
    ...[0, 45, 90, 135, 180, 225, 270, 315].map((deg) => {
      const [x, y] = onCircle(CX, CY, OUTER, deg);
      return pip(x, y, 7, R.water);
    }),

    ...NUCLEONS.map(([x, y, proton]) => pip(x, y, 12, proton ? R.heat : R.muted)),
  ] as ReturnType<Glyph['build']>,
};
