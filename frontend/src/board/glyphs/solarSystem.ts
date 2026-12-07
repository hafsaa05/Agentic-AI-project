/* The solar system, drawn as orbit arcs off a Sun at the left edge.

   Full circles cannot be drawn to any useful scale in a 340px box — Neptune's
   orbit would be thirty times the page. Arcs solve it honestly: the radii are
   still ordered and still spaced, the Sun is still at one focus, and nothing
   about the picture claims the orbits are the size shown.

   Each arc's angular half-width is computed so every orbit reaches the SAME
   height on the page. Using one fixed angle instead makes the inner arcs
   stubs and the outer ones run off the top, which is the failure a hand-typed
   sweep angle always ends in.

   Planet sizes are ordered correctly against each other (Jupiter the largest,
   Mercury the smallest); they are not to scale against the orbits, and could
   not be — Earth at orbit scale would be invisible. */

import { arc, onCircle, type Pt } from './kit';
import { R, dot, line, oval, shadowPass, stroke } from './paint';
import type { Glyph } from './types';

const SUN: Pt = [46, 130];
const REACH = 70; // every arc rises and falls this far from the axis

interface Planet { name: string; orbit: number; at: number; size: number }

const PLANETS: Planet[] = [
  { name: 'mercury', orbit: 52, at: 64, size: 5 },
  { name: 'venus', orbit: 72, at: 104, size: 7 },
  { name: 'earth', orbit: 92, at: 82, size: 7.5 },
  { name: 'mars', orbit: 112, at: 118, size: 6 },
  { name: 'jupiter', orbit: 142, at: 72, size: 15 },
  { name: 'saturn', orbit: 178, at: 98, size: 13 },
  { name: 'uranus', orbit: 214, at: 78, size: 10 },
  { name: 'neptune', orbit: 246, at: 94, size: 10 },
];

const halfSpan = (r: number): number =>
  (r <= REACH ? 78 : (Math.asin(REACH / r) * 180) / Math.PI);

const positionOf = (p: Planet): Pt => onCircle(SUN[0], SUN[1], p.orbit, p.at);

export const solarSystem: Glyph = {
  width: 340,
  height: 260,
  aliases: ['planets', 'the planets', 'solar system model', 'orbits of the planets'],
  defaults: ['sun', 'mercury', 'venus', 'earth', 'mars', 'jupiter', 'saturn'],
  anchors: {
    sun: [46, 130],
    orbit: onCircle(SUN[0], SUN[1], 112, 90 - halfSpan(112) + 6),
    ...Object.fromEntries(PLANETS.map((p) => [p.name, positionOf(p)])),
  },
  build: () => shadowPass([
    ...PLANETS.map((p) =>
      stroke(arc(SUN[0], SUN[1], p.orbit, 90 - halfSpan(p.orbit), 90 + halfSpan(p.orbit)),
        R.muted, 1.2)),

    // Corona kept inside 44 units: at 9 o'clock a longer ray leaves the box,
    // and the audit deletes it rather than complaining.
    ...[196, 214, 232, 250, 268, 286, 304, 322].map((deg) =>
      line(onCircle(SUN[0], SUN[1], 34, deg), onCircle(SUN[0], SUN[1], 44, deg), R.energy, 1.8)),
    dot(SUN[0], SUN[1], 30, R.energy, 2.4),

    // Saturn's ring before Saturn, so the planet covers the near half of it.
    oval(positionOf(PLANETS[5])[0], positionOf(PLANETS[5])[1], 22, 7, R.muted, 1.4),
    ...PLANETS.map((p) => {
      const [x, y] = positionOf(p);
      return dot(x, y, p.size, p.name === 'earth' ? R.water : R.structure, 1.6);
    }),
  ]),
};
