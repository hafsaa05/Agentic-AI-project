/* Three meshed gears, with real teeth on a shared module.

   A gear drawn as a circle with bumps cannot mesh, and meshing is the entire
   subject. So the teeth here come from one module (tooth size) applied to every
   wheel: pitch radius = module x teeth / 2, tip and root offset from it by fixed
   amounts. Two gears built that way ALWAYS interlock, whatever their counts,
   which is what makes the ratio visible instead of asserted.

   Phases are set so a tooth on one wheel lands in a gap on the next along the
   line of centres. Get that wrong and the picture shows teeth colliding — the
   one thing a gear train must never do. */

import { onCircle, polygon, type Pt } from './kit';
import { R, arrow, pip, ring, shadowPass, solid } from './paint';
import type { Glyph } from './types';

const MODULE = 8;

interface Gear { at: Pt; teeth: number; phase: number }

const GEARS: Gear[] = [
  { at: [96, 132], teeth: 14, phase: 12.86 },
  { at: [192, 132], teeth: 10, phase: 0 },
  { at: [268, 72], teeth: 14, phase: 6.43 },
];

const pitchOf = (g: Gear): number => (MODULE * g.teeth) / 2;

/** One tooth is four points: up the flank, across the tip, down the far flank,
    and along the root. Blunt, but at board scale it reads as a gear and it
    interlocks exactly. */
function gearOutline(g: Gear): Pt[] {
  const [cx, cy] = g.at;
  const pitch = pitchOf(g);
  const tip = pitch + MODULE / 2;
  const root = pitch - MODULE * 0.62;
  const step = 360 / g.teeth;
  return Array.from({ length: g.teeth }, (_, i) => g.phase + i * step).flatMap((a) => [
    onCircle(cx, cy, root, a - step * 0.28),
    onCircle(cx, cy, tip, a - step * 0.13),
    onCircle(cx, cy, tip, a + step * 0.13),
    onCircle(cx, cy, root, a + step * 0.28),
  ]);
}

export const gearTrain: Glyph = {
  width: 340,
  height: 240,
  aliases: ['gears', 'gear ratio', 'meshing gears', 'gear system'],
  defaults: ['driver_gear', 'driven_gear', 'output_gear', 'tooth', 'axle', 'meshing_point'],
  anchors: {
    driver_gear: [70, 162],
    driven_gear: [192, 162],
    output_gear: [268, 104],
    tooth: [109, 74],
    axle: [96, 132],
    hub: [192, 132],
    meshing_point: [152, 132],
  },
  build: () => shadowPass([
    ...GEARS.flatMap((g) => [
      solid(polygon(gearOutline(g)), R.structure, 1.8),
      ring(g.at[0], g.at[1], pitchOf(g) * 0.42, R.muted, 1.4),
      pip(g.at[0], g.at[1], 6, R.ink),
    ]),

    // Adjacent wheels always turn opposite ways — the first thing a train is
    // used to teach, and the reason the third one matches the first.
    arrow([80, 58], [114, 58], R.highlight, 2.2),
    arrow([210, 76], [176, 76], R.highlight, 2.2),
  ]),
};
