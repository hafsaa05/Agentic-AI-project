/* A right triangle labelled the way trigonometry needs it.

   "Opposite" and "adjacent" are not properties of the sides; they are relative
   to the angle you picked. So the angle is MARKED, with its own arc at one
   vertex, and the two short sides are named from there. A right triangle drawn
   without the reference angle makes SOH-CAH-TOA impossible to state, which is
   the only reason to draw one.

   3-4-5 proportions (200 by 150 by 250 board units) so the picture is a real
   Pythagorean triple, and a student who measures it gets an answer that works.
   The right angle carries the little square, because that mark is what makes it
   a right triangle rather than a triangle that happens to look like one. */

import { arc, polygon, type Pt } from './kit';
import { R, pip, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const A: Pt = [50, 220]; // the reference angle
const B: Pt = [250, 220]; // the right angle
const C: Pt = [250, 70];

export const rightTriangle: Glyph = {
  width: 300,
  height: 260,
  aliases: ['right angled triangle', 'pythagoras', 'trigonometry', 'sohcahtoa', 'triangle'],
  defaults: ['hypotenuse', 'opposite', 'adjacent', 'right_angle', 'angle'],
  // Pythagoras lessons name the sides a, b, c and write values beside them.
  partAliases: {
    a: 'adjacent', leg_a: 'adjacent', side_a: 'adjacent', base: 'adjacent',
    b: 'opposite', leg_b: 'opposite', side_b: 'opposite', height: 'opposite', perpendicular: 'opposite',
    c: 'hypotenuse', side_c: 'hypotenuse',
  },
  anchors: {
    hypotenuse: [150, 145],
    opposite: [250, 145],
    adjacent: [150, 220],
    right_angle: [240, 210],
    angle: [92, 206],
    apex: [250, 70],
    vertex: [50, 220],
  },
  build: () => shadowPass([
    solid(polygon([A, B, C]), R.abstract, 2.4),
    stroke('M 232 220 L 232 202 L 250 202', R.ink, 1.8),
    stroke(arc(A[0], A[1], 46, 53.1, 90), R.highlight, 2),
    ...[A, B, C].map(([x, y]) => pip(x, y, 4.5, R.ink)),
  ]),
};
