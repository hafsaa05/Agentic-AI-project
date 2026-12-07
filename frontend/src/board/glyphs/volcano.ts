/* A stratovolcano in section: chamber, conduit, crater, and what comes out.

   The plumbing is the lesson, so it is drawn as one continuous red route from
   the magma chamber below the ground line, up the central conduit, out of the
   crater and down the flank as lava. A volcano drawn as a triangle with smoke
   is a mountain; a volcano drawn with its chamber is an explanation.

   The crater is cut into the cone's own outline rather than sitting on top of
   it, so the summit really is a hole. The side vent branching off the main
   conduit is what makes the picture say the conduit is a system under pressure,
   not a chimney. */

import { lobe, polygon, smoothOpen, tube, type Pt } from './kit';
import { R, line, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

/** Crater dip is part of the cone outline, so the summit is genuinely open. */
const CONE: Pt[] = [[20, 236], [126, 72], [144, 92], [176, 92], [194, 72], [300, 236]];

/** Alternating ash and lava beds — what makes it a STRATOvolcano. */
const STRATA: Pt[][] = [
  [[62, 168], [150, 148], [246, 178]],
  [[42, 200], [150, 176], [268, 208]],
  [[92, 136], [150, 124], [212, 142]],
];

export const volcano: Glyph = {
  width: 320,
  height: 280,
  aliases: ['stratovolcano', 'volcanic eruption', 'volcano cross section', 'eruption'],
  defaults: ['crater', 'vent', 'magma_chamber', 'conduit', 'lava', 'ash_cloud', 'side_vent'],
  anchors: {
    crater: [160, 88],
    vent: [160, 150],
    conduit: [160, 200],
    magma_chamber: [160, 258],
    lava: [236, 168],
    ash_cloud: [160, 40],
    side_vent: [124, 148],
    strata: [240, 190],
    slope: [70, 190],
  },
  build: () => shadowPass([
    solid(lobe(160, 44, 26, 44, 20, 44), R.muted, 1.8),
    solid(lobe(120, 34, 20, 30, 18, 30), R.muted, 1.6),
    solid(lobe(202, 36, 20, 30, 18, 30), R.muted, 1.6),

    solid(polygon(CONE), R.structure, 2.2),
    ...STRATA.map((s) => stroke(smoothOpen(s), R.structure, 1.4)),
    line([8, 236], [312, 236], R.structure, 2.4),

    // Chamber wholly BELOW the ground line: straddling it reads as a plinth
    // the mountain is standing on rather than as rock the mountain sits over.
    solid(lobe(160, 260, 20, 56, 16, 56), R.heat, 2),
    solid(tube([[160, 256], [160, 190], [160, 120], [160, 90]] as Pt[], 15), R.heat, 1.8),
    // Side vent out the far flank, so it cannot tangle with the lava flow.
    solid(tube([[160, 158], [126, 148], [98, 130]] as Pt[], 12), R.heat, 1.6),
    // Lava straddles the right slope — a flow is ON the flank, and drawn inside
    // the cone it reads as a second conduit.
    solid(tube([[186, 92], [218, 140], [252, 192], [282, 230]] as Pt[], 14), R.highlight, 1.8),
  ]),
};
