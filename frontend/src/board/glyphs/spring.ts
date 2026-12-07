/* A helical spring on a stand, with a mass on the end.

   This is the glyph the 3D kit was built for. A helix drawn flat is a row of
   ellipses or a zigzag, and both lie about the same thing: which turns are in
   front. Here the spine is a real helix in space and `sweep3` splits it wherever
   it folds toward the camera, so a near turn covers the far turn behind it.
   That occlusion is not drawn — it falls out of the depth of the spine.

   Everything else hangs off the projection rather than off typed coordinates:
   the camera is solved against the box, and the hook, the bar and the mass are
   placed from `screen()` of the helix's own ends. Change the turn count or the
   coil radius and the stand still meets the spring. */

import { extentsOf, fitCamera, screen, sweep3, type Pt3 } from './kit3';
import { R, arrow, box, line, paint3, shadowPass } from './paint';
import type { Glyph } from './types';

const TURNS = 6;
const COIL_R = 46;
const WIRE = 8;
const SAMPLES = 132;

/** Phase 0 puts both ends on the axis (sin 0 = 0), so the hooks at top and
    bottom line up with the stand without a correction term. */
const SPINE: Pt3[] = Array.from({ length: SAMPLES + 1 }, (_, i) => {
  const t = i / SAMPLES;
  const a = t * TURNS * 2 * Math.PI;
  return [COIL_R * Math.sin(a), -70 + t * 140, COIL_R * Math.cos(a)];
});

const CAM = fitCamera(0, 16, [300, 210], 40, extentsOf(SPINE, WIRE));
const TOP = screen(CAM, SPINE[0]);
const BOTTOM = screen(CAM, SPINE[SAMPLES]);

export const spring: Glyph = {
  width: 300,
  height: 280,
  aliases: ['helical spring', 'coil spring', 'hookes law', 'extension of a spring'],
  defaults: ['support', 'hook', 'coil', 'wire', 'load', 'extension'],
  anchors: {
    support: [150, 21],
    hook: [150, (28 + TOP[1]) / 2],
    coil: [150, 110],
    turn: [150, 74],
    wire: [188, 140],
    load: [150, BOTTOM[1] + 42],
    extension: [256, (TOP[1] + BOTTOM[1]) / 2],
  },
  build: () => shadowPass([
    line([206, TOP[1]], [262, TOP[1]], R.muted, 1.1, true),
    line([206, BOTTOM[1]], [262, BOTTOM[1]], R.muted, 1.1, true),
    arrow([256, TOP[1] + 4], [256, BOTTOM[1] - 4], R.highlight, 2),

    box(60, 14, 180, 14, R.structure, 2, 1.8),
    line([150, 28], TOP, R.structure, 2.4),
    ...paint3(sweep3(CAM, SPINE, WIRE, { split: true }), R.muted, { strokeWidth: 1.6 }),
    line(BOTTOM, [150, BOTTOM[1] + 24], R.structure, 2.4),
    box(120, BOTTOM[1] + 24, 60, 38, R.heat, 3, 1.8),
  ]),
};
