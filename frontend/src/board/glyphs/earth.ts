/* The Earth with its axis tilted 23.5 degrees, and the circles that tilt draws.

   Every latitude line here is a real 3D circle projected, not an ellipse drawn
   by eye — so the equator, the tropics and the polar circles all share one
   axis, all foreshorten by the same rule, and only their FRONT halves are
   drawn. That last part is what stops a globe looking like a wireframe balloon.

   The tilt is the whole subject. The tropics sit at 23.5 degrees because that is
   the tilt, and the polar circles at 66.5 because that is 90 minus the tilt —
   both fall out of the same constant, so the picture cannot state a tilt its own
   latitude lines contradict. Seasons, midnight sun and the tropics are all this
   one angle. */

import { arc } from './kit';
import { camera, cross3, projectCircle, scale3, screen, unit, type Pt3 } from './kit3';
import { R, dot, line, pip, shadowPass, stroke } from './paint';
import type { Glyph } from './types';

const CAM = camera(0, 12, 1, [150, 150]);
const RADIUS = 110;
const TILT = 23.5;

const rad = (deg: number): number => (deg * Math.PI) / 180;

/** Axis of rotation. World +y is DOWN, so the north end is -y. */
const AXIS: Pt3 = [Math.sin(rad(TILT)), -Math.cos(rad(TILT)), 0];

/** The near-side point at a latitude — on the circle AND facing the viewer, so
    an anchor put here always lands on the arc that is actually drawn. */
const onGlobe = (latDeg: number): Pt3 => {
  const k = scale3(AXIS, RADIUS * Math.sin(rad(latDeg)));
  return [k[0], k[1], k[2] + RADIUS * Math.cos(rad(latDeg))];
};

const parallel = (latDeg: number): string => {
  const c = projectCircle(CAM, scale3(AXIS, RADIUS * Math.sin(rad(latDeg))),
    RADIUS * Math.cos(rad(latDeg)), AXIS);
  return c.front ?? c.full;
};

export const earth: Glyph = {
  width: 300,
  height: 300,
  aliases: ['the earth', 'globe', 'axial tilt', 'earth tilt', 'seasons'],
  defaults: ['north_pole', 'south_pole', 'equator', 'axial_tilt', 'tropic_of_cancer', 'tropic_of_capricorn'],
  anchors: {
    north_pole: screen(CAM, scale3(AXIS, RADIUS)),
    south_pole: screen(CAM, scale3(AXIS, -RADIUS)),
    axis: screen(CAM, scale3(AXIS, 124)),
    axial_tilt: [186, 20],
    equator: screen(CAM, onGlobe(0)),
    tropic_of_cancer: screen(CAM, onGlobe(TILT)),
    tropic_of_capricorn: screen(CAM, onGlobe(-TILT)),
    arctic_circle: screen(CAM, onGlobe(90 - TILT)),
    antarctic_circle: screen(CAM, onGlobe(TILT - 90)),
    prime_meridian: screen(CAM, onGlobe(45)),
  },
  build: () => shadowPass([
    line([150, 14], [150, 286], R.muted, 1.1, true),
    stroke(arc(150, 150, 140, 0, 24), R.muted, 1.4),
    line(screen(CAM, scale3(AXIS, -132)), screen(CAM, scale3(AXIS, 132)), R.ink, 2, true),

    dot(150, 150, RADIUS, R.water, 2.4),

    stroke(parallel(0), R.ink, 2.2),
    ...[TILT, -TILT].map((lat) => stroke(parallel(lat), R.energy, 1.6)),
    ...[90 - TILT, TILT - 90].map((lat) => stroke(parallel(lat), R.abstract, 1.6)),

    // One meridian, in the plane that holds the axis — enough to read the globe
    // as a sphere rather than as a stack of hoops.
    stroke(projectCircle(CAM, [0, 0, 0], RADIUS, unit(cross3(AXIS, [0, 0, 1]))).front ?? '',
      R.muted, 1.4),

    pip(...screen(CAM, scale3(AXIS, RADIUS)), 4, R.ink),
    pip(...screen(CAM, scale3(AXIS, -RADIUS)), 4, R.ink),
  ]),
};
