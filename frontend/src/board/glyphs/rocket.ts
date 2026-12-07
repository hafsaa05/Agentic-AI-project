/* A rocket in section, with its two tanks and its thrust.

   Both tanks are drawn and coloured differently because that is the whole
   difference between a rocket and a jet: a rocket carries its own oxidiser and
   therefore works where there is no air. A single undivided fuel tank quietly
   removes the reason space flight is hard.

   Thrust is shown as an arrow pointing UP beside an exhaust pointing DOWN.
   Newton's third law is the one law this picture is ever used for, and drawing
   the pair opposed states it without a caption. */

import { lobe, polygon, type Pt } from './kit';
import { R, arrow, box, line, ring, shadowPass, solid } from './paint';
import type { Glyph } from './types';

const NOSE: Pt[] = [[120, 26], [150, 92], [90, 92]];
const FIN_LEFT: Pt[] = [[90, 208], [56, 268], [90, 260]];
const FIN_RIGHT: Pt[] = [[150, 208], [184, 268], [150, 260]];
const NOZZLE: Pt[] = [[98, 258], [142, 258], [152, 294], [88, 294]];

export const rocket: Glyph = {
  width: 240,
  height: 340,
  aliases: ['space rocket', 'launch vehicle', 'rocket engine', 'spacecraft'],
  defaults: ['nose_cone', 'payload', 'oxidiser', 'fuel_tank', 'fin', 'nozzle', 'exhaust', 'thrust'],
  anchors: {
    nose_cone: [120, 60],
    payload: [120, 120],
    body: [120, 152],
    oxidiser: [120, 192],
    fuel_tank: [120, 234],
    fin: [74, 244],
    nozzle: [120, 278],
    exhaust: [120, 314],
    thrust: [196, 240],
  },
  build: () => shadowPass([
    solid(lobe(120, 314, 22, 26, 22, 26), R.energy, 1.8),
    solid(lobe(120, 304, 12, 16, 14, 16), R.highlight, 1.6),

    solid(polygon(FIN_LEFT), R.structure, 2),
    solid(polygon(FIN_RIGHT), R.structure, 2),
    solid(polygon(NOZZLE), R.structure, 2.2),

    box(90, 90, 60, 170, R.muted, 4, 2.2),
    solid(polygon(NOSE), R.heat, 2.2),
    ring(120, 120, 14, R.water, 2),
    box(98, 172, 44, 38, R.energy, 2, 1.5),
    box(98, 214, 44, 40, R.water, 2, 1.5),
    line([90, 166], [150, 166], R.structure, 1.6),

    arrow([196, 300], [196, 180], R.highlight, 2.6),
  ]),
};
