/* A cube in three-quarter view, with the three edges that meet at one vertex
   picked out.

   Faces, edges and vertices are countable only if the drawing is honest about
   which of them you can see. `box3` culls on real 3D normals, so exactly the
   three visible faces are drawn and the hidden ones are absent rather than
   drawn faintly — which means "6 faces, 12 edges, 8 vertices" is something a
   student works out from the picture instead of reading off it.

   Length, width and height are highlighted as the three edges meeting at the
   near corner, because that is what makes volume = l x w x h a statement about
   this object rather than a formula beside it. */

import { box3, extentsOf, fitCamera, screen, type Pt3 } from './kit3';
import { R, line, paint3, shadowPass } from './paint';
import type { Glyph } from './types';

const S = 70; // half-edge
const CORNERS: Pt3[] = [-S, S].flatMap((x) =>
  [-S, S].flatMap((y) => [-S, S].map((z): Pt3 => [x, y, z])));

const CAM = fitCamera(30, 22, [300, 280], 34, extentsOf(CORNERS, 0));

const NEAR: Pt3 = [S, S, S];

export const cube: Glyph = {
  width: 300,
  height: 280,
  aliases: ['cube volume', 'faces edges vertices', 'cuboid', 'square prism'],
  defaults: ['face', 'edge', 'vertex', 'length', 'width', 'height'],
  anchors: {
    face: screen(CAM, [0, -S, 0]),
    front_face: screen(CAM, [0, 0, S]),
    edge: screen(CAM, [0, -S, S]),
    vertex: screen(CAM, [S, -S, S]),
    length: screen(CAM, [0, S, S]),
    width: screen(CAM, [S, S, 0]),
    height: screen(CAM, [S, 0, S]),
    diagonal: screen(CAM, [0, 0, 0]),
  },
  build: () => shadowPass([
    ...paint3(box3(CAM, [-S, -S, -S], [2 * S, 2 * S, 2 * S]), R.structure, { strokeWidth: 2 }),

    // The space diagonal, dashed because most of it is inside the solid.
    line(screen(CAM, [-S, -S, -S]), screen(CAM, NEAR), R.muted, 1.3, true),

    line(screen(CAM, [-S, S, S]), screen(CAM, NEAR), R.highlight, 3),
    line(screen(CAM, [S, S, -S]), screen(CAM, NEAR), R.highlight, 3),
    line(screen(CAM, [S, -S, S]), screen(CAM, NEAR), R.highlight, 3),
  ]),
};
