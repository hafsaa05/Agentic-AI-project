/* The sodium chloride lattice — a 3x3x3 block of alternating ions.

   This is the one glyph where a real camera earns its keep. The picture has to
   say three things at once: the ions alternate in EVERY direction, the big ones
   and the small ones are different elements, and it repeats. Flat, you can show
   two of those; in projection all three fall out of the geometry, and the
   painter ordering that makes near ions cover far ones is computed from the
   camera rather than typed in by hand.

   Ball and STICK, not close-packed spheres. Drawn at true ionic radii the balls
   touch, and twenty-seven touching balls in projection are a heap — the
   alternation, the cubic symmetry and the repeat all disappear into one green
   mass. Shrinking the ions and drawing the bonds between them trades a fact
   nobody reads off this picture for the three that are the whole point.

   Each bond is emitted just before the NEARER of the two ions it joins, so a
   bond is covered by anything in front of it and by nothing behind it. Drawing
   every bond first is a subtler version of the same heap: far ions then paint
   over bonds that are closer to the viewer than they are.

   `fitCamera` solves the scale and offset against the box by measuring the ion
   cloud, so the lattice can be re-angled or resized without any coordinate
   being re-tuned. */

import { ball3, extentsOf, fitCamera, project, screen, type Pt3 } from './kit3';
import type { Pt } from './kit';
import { R, line, paint3 } from './paint';
import type { Glyph } from './types';

const W = 300;
const H = 300;
const STEP = 62;
const AXIS = [-1, 0, 1];

interface Site { p: Pt3; chloride: boolean }

const SITES: Site[] = AXIS.flatMap((i) =>
  AXIS.flatMap((j) =>
    AXIS.map((k): Site => ({
      p: [i * STEP, j * STEP, k * STEP],
      // Alternating in every direction IS the structure: parity of the index
      // sum decides the element, so it cannot be got wrong site by site.
      chloride: (i + j + k + 3) % 2 === 0,
    }))));

const radiusOf = (s: Site): number => (s.chloride ? 16 : 10);

const CAM = fitCamera(34, 24, [W, H], 18,
  extentsOf(SITES.map((s) => s.p), SITES.map(radiusOf)));

const key = (p: Pt3): string => p.join(',');
const BY_KEY = new Map(SITES.map((s) => [key(s.p), s]));

/** The six axis neighbours, which are exactly the ions this one is bonded to. */
const neighboursOf = ({ p }: Site): Site[] =>
  [0, 1, 2].flatMap((d) => [-STEP, STEP].map((delta) => {
    const q = [...p] as Pt3;
    q[d] += delta;
    return BY_KEY.get(key(q));
  })).filter((s): s is Site => !!s);

const mid = (a: Pt, b: Pt): Pt => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];

const NA: Pt3 = [STEP, 0, 0];
const CL: Pt3 = [-STEP, STEP, STEP];

export const crystalLattice: Glyph = {
  width: W,
  height: H,
  aliases: ['nacl', 'sodium chloride', 'ionic lattice', 'salt crystal', 'giant ionic structure'],
  defaults: ['sodium_ion', 'chloride_ion', 'ionic_bond', 'unit_cell', 'lattice', 'ion'],
  anchors: {
    sodium_ion: screen(CAM, NA),
    chloride_ion: screen(CAM, CL),
    ion: screen(CAM, [0, -STEP, STEP]),
    ionic_bond: mid(screen(CAM, CL), screen(CAM, [0, STEP, STEP])),
    unit_cell: screen(CAM, [0, 0, STEP]),
    lattice: screen(CAM, [STEP, STEP, 0]),
  },
  build: () => {
    const depth = (s: Site): number => project(CAM, s.p)[2];
    const drawn = new Set<string>();
    return SITES
      .slice()
      .sort((a, b) => depth(a) - depth(b))
      .flatMap((s) => {
        const bonds = neighboursOf(s)
          .filter((n) => drawn.has(key(n.p)))
          .map((n) => line(screen(CAM, n.p), screen(CAM, s.p), R.muted, 1.3));
        drawn.add(key(s.p));
        return [
          ...bonds,
          ...paint3(ball3(CAM, s.p, radiusOf(s)), s.chloride ? R.plant : R.abstract,
            { strokeWidth: 1.5 }),
        ];
      });
  },
};
