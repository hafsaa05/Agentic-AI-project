/* A simple series circuit: cell, switch, lamp, resistor on one loop.

   Drawn with standard schematic symbols rather than pictures of components,
   because the symbols are what a student has to recognise on an exam paper. */

import { zigzag, type Pt } from './kit';
import { R, line, pip, ring, stroke } from './paint';
import type { Glyph } from './types';

const L = 44;
const RGT = 300;
const TOP = 44;
const BOT = 182;
const BULB: Pt = [172, TOP];

export const circuit: Glyph = {
  width: 344,
  height: 224,
  aliases: ['electric circuit', 'series circuit', 'simple circuit', 'circuit diagram'],
  defaults: ['cell', 'switch', 'lamp', 'resistor', 'wire'],
  anchors: {
    cell: [L, 118],
    battery: [L, 118],
    switch: [316, 108],
    lamp: BULB,
    bulb: BULB,
    resistor: [180, BOT],
    wire: [250, TOP],
    positive_terminal: [L, 104],
    negative_terminal: [L, 132],
    current: [96, TOP],
  },
  build: () => [
    // Top rail, broken where the lamp sits.
    line([L, TOP], [BULB[0] - 24, TOP], R.ink, 2),
    line([BULB[0] + 24, TOP], [RGT, TOP], R.ink, 2),
    // Right rail, broken for the switch.
    line([RGT, TOP], [RGT, 92], R.ink, 2),
    line([RGT, 128], [RGT, BOT], R.ink, 2),
    // Bottom rail, broken for the resistor.
    line([RGT, BOT], [224, BOT], R.ink, 2),
    line([136, BOT], [L, BOT], R.ink, 2),
    // Left rail, broken for the cell.
    line([L, BOT], [L, 136], R.ink, 2),
    line([L, 100], [L, TOP], R.ink, 2),

    // Cell: long plate positive, short plate negative.
    line([L - 16, 104], [L + 16, 104], R.energy, 3),
    line([L - 8, 114], [L + 8, 114], R.energy, 3),
    line([L - 16, 124], [L + 16, 124], R.energy, 3),
    line([L - 8, 134], [L + 8, 134], R.energy, 3),

    // Lamp: circle with a cross.
    ring(BULB[0], BULB[1], 24, R.highlight, 2.2),
    line([BULB[0] - 17, BULB[1] - 17], [BULB[0] + 17, BULB[1] + 17], R.highlight, 2),
    line([BULB[0] + 17, BULB[1] - 17], [BULB[0] - 17, BULB[1] + 17], R.highlight, 2),

    // Switch, drawn OPEN so the gap is visible.
    pip(RGT, 92, 4, R.process),
    pip(RGT, 128, 4, R.process),
    line([RGT, 128], [RGT + 26, 96], R.process, 2.4),

    stroke(zigzag(136, 224, BOT, 11, 3), R.heat, 2.4),

    { type: 'arrow', x1: 80, y1: TOP - 14, x2: 124, y2: TOP - 14, stroke: R.water.stroke, strokeWidth: 1.8 },
  ],
};
