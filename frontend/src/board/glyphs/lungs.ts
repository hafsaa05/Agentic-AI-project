/* Lungs with the airway tree. The left lung is drawn smaller and notched —
   that asymmetry is real (the heart sits in the notch) and is the detail that
   separates a lung diagram from two grey blobs. */

import { smoothClosed, smoothOpen, tube, type Pt } from './kit';
import { R, pip, solid, stroke, shadowPass } from './paint';
import type { Glyph } from './types';

const RIGHT_LUNG: Pt[] = [
  [126, 84], [136, 150], [130, 218], [96, 248], [52, 236], [34, 176], [44, 112], [82, 78],
];
// Viewer's right = the patient's LEFT lung: smaller, with the cardiac notch.
const LEFT_LUNG: Pt[] = [
  [180, 84], [216, 78], [252, 112], [262, 176], [244, 236], [200, 248], [176, 214], [190, 168], [172, 140],
];

export const lungs: Glyph = {
  width: 300,
  height: 290,
  aliases: ['lung', 'respiratory system', 'human lungs'],
  defaults: ['trachea', 'bronchus', 'bronchiole', 'alveoli', 'right_lung', 'left_lung', 'diaphragm'],
  anchors: {
    trachea: [150, 34],
    larynx: [150, 12],
    bronchus: [118, 108],
    bronchiole: [92, 156],
    alveoli: [72, 196],
    alveolus: [72, 196],
    right_lung: [62, 130],
    left_lung: [236, 130],
    diaphragm: [150, 272],
    pleura: [40, 200],
    cardiac_notch: [180, 196],
  },
  build: () => shadowPass([
    solid(smoothClosed(RIGHT_LUNG), R.biology, 2.2),
    solid(smoothClosed(LEFT_LUNG), R.biology, 2.2),

    // The airway tree goes ON TOP of the lungs. Drawn underneath — as it was
    // first time — the lungs' own fill hides every bronchiole inside them,
    // which is the half of the picture worth having.
    // Starts at y=16, not y=8: a 24-wide tube caps with a 12px radius, so a
    // centreline any higher pushes the rounded end past the top of the box.
    solid(tube([[150, 16], [150, 46], [150, 78]], 24), R.process),
    solid(tube([[150, 62], [128, 90], [110, 120]], 17), R.process),
    solid(tube([[150, 62], [172, 90], [190, 120]], 17), R.process),
    stroke(smoothOpen([[110, 118], [98, 144], [86, 170]] as Pt[]), R.process, 4),
    stroke(smoothOpen([[112, 122], [122, 150], [124, 182]] as Pt[]), R.process, 3),
    stroke(smoothOpen([[190, 118], [204, 144], [214, 174]] as Pt[]), R.process, 4),
    stroke(smoothOpen([[188, 122], [180, 148], [180, 178]] as Pt[]), R.process, 3),

    // Alveolar cluster on the end of one bronchiole — the gas-exchange unit.
    stroke(smoothOpen([[86, 170], [80, 182], [76, 190]] as Pt[]), R.process, 2.4),
    ...([[64, 198], [80, 204], [70, 216], [88, 216], [56, 210]] as Pt[])
      .map(([x, y]) => pip(x, y, 7, R.heat)),

    stroke(smoothOpen([[24, 258], [90, 276], [150, 280], [212, 276], [276, 258]] as Pt[]), R.structure, 3),
  ]),
};
