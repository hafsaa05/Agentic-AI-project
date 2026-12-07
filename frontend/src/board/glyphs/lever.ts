/* A first-class lever: load, fulcrum and effort, with both arms marked.

   The beam is drawn slightly tilted rather than level. A level beam reads as a
   static diagram of parts; a tilted one reads as a machine caught mid-turn, and
   the tilt is what makes the effort arrow and the rising load obviously the
   same event.

   The two arm measurements below the beam are not decoration — the whole of
   moments is load x load-arm = effort x effort-arm, and a lever diagram without
   its arms marked cannot support that sentence. The effort arm is drawn longer
   than the load arm, which is the reason anyone picks up a lever. */

import { polygon, type Pt } from './kit';
import { R, arrow, box, line, shadowPass, solid } from './paint';
import type { Glyph } from './types';

const BEAM: Pt[] = [[26, 120], [274, 104], [276, 122], [28, 138]];
const FULCRUM: Pt[] = [[128, 190], [168, 190], [148, 130]];

export const lever: Glyph = {
  width: 300,
  height: 220,
  aliases: ['levers', 'moments', 'class 1 lever', 'law of moments'],
  defaults: ['beam', 'fulcrum', 'load', 'effort', 'load_arm', 'effort_arm'],
  anchors: {
    beam: [200, 112],
    fulcrum: [148, 168],
    pivot: [148, 134],
    load: [60, 92],
    effort: [250, 70],
    load_arm: [102, 200],
    effort_arm: [210, 200],
  },
  build: () => shadowPass([
    // Measurement guides go down first: they belong behind the machine.
    line([60, 112], [60, 206], R.muted, 1.1, true),
    line([148, 130], [148, 206], R.muted, 1.1, true),
    line([250, 104], [250, 206], R.muted, 1.1, true),
    arrow([62, 200], [144, 200], R.muted, 1.6),
    arrow([248, 200], [172, 200], R.muted, 1.6),

    solid(polygon(BEAM), R.structure, 2),
    solid(polygon(FULCRUM), R.ink, 2),
    box(34, 72, 52, 40, R.heat, 3, 1.8),
    arrow([250, 58], [250, 100], R.highlight, 2.6),
  ]),
};
