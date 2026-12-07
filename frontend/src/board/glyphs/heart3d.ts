/* The human heart in three dimensions — anterior view, patient's right on our
   left, exactly like the flat `heart` glyph so the two compare directly.

   Colour still follows OXYGENATION, not vessel type: `water` = deoxygenated,
   `heat` = oxygenated. The pulmonary artery is blue and the pulmonary veins are
   red, which are the two facts students most often have backwards.

   ── What the third dimension is FOR ───────────────────────────────────────

   Depth is not decoration here. Three things a flat drawing cannot state, and
   this one does, because the anatomy is laid out in real 3D and the camera
   works them out:

   - The pulmonary trunk passes IN FRONT of the aortic root. In the flat glyph
     that is a draw-order convention the author has to remember; here the trunk
     is simply anterior (+z) and the crossing comes out right on its own.
   - The aortic arch turns BACKWARDS as it goes over. Flat, it reads as a loop
     in the plane of the page. Here its cross-contours foreshorten as it heads
     away, which is what tells you the descending aorta runs behind the heart.
   - The left atrium is a POSTERIOR chamber, and the ventricular mass is a cone
     whose apex points down, forward and to our left — at the viewer.

   ── Construction ──────────────────────────────────────────────────────────

   ONE sphere-sweep is the whole organ: a broad rounded base tapering to a point
   at the apex. That matters more than it sounds. The first version built the
   muscle from several overlapping solids, which is anatomically tidier and
   reads as a heap of blobs, because every overlap draws its own outline through
   the middle of the shape. A heart has ONE silhouette, so it gets one solid,
   and the atria are the widest part of its base rather than lumps stuck on top.

   The four chambers are a CUTAWAY: the anterior wall is notionally removed, so
   they are drawn over the mass regardless of their own depth (`after: true`).
   Without that the left atrium and left ventricle would sort behind the muscle
   and vanish — anatomically honest, and useless as a teaching picture. Every
   other solid sorts by real camera depth.

   The camera's scale and offset are SOLVED against the box, never typed. Move a
   vessel and the fit follows; hand-fitting is a loop with no end whose failure
   mode is an audit violation rather than anything visible in the source.

   Anchors are 3D points put through the same camera, so a leader line lands on
   the part wherever the camera happens to put it. */

import { ROLES } from '../roles';
import type { DrawCommand } from '../../types/lesson';
import { smoothOpen, type Pt } from './kit';
import {
  ball3, curve3, ellipsoidOutline, type Extent, extentsOf, fitCamera, project,
  spline3, sweep3, taper, type Pt3,
} from './kit3';
import { scene3 } from './paint';
import type { Glyph } from './types';

const INK = ROLES.ink;
const RED = ROLES.heat;
const BLUE = ROLES.water;
const MUTED = ROLES.muted;

const W = 300;
const H = 320;

/* World axes: +x is OUR RIGHT (the patient's left), +y is DOWN, +z is toward
   the viewer. The long axis runs from a broad base up-and-back to an apex
   down-forward-and-left, which is what makes the apex read as pointing at you. */

const APEX: Pt3 = [-18, 90, 34];

/** The whole organ as one solid: a base wide enough to contain both atria, then
    a hard taper to a real point. The taper has to ACCELERATE — a linear one
    gives a carrot, and a heart without a pointed apex is not a heart. */
const MASS_WAYPOINTS: Array<[Pt3, number]> = [
  [[8, -84, -16], 40],
  [[2, -52, -6], 70],
  [[-4, -10, 8], 72],
  [[-10, 26, 20], 57],
  [[-13, 52, 26], 38],
  [[-16, 72, 31], 20],
  [APEX, 4],
];
const MASS = spline3(MASS_WAYPOINTS.map(([p]) => p), 34);

/** Spread control radii over every sample, eased so the taper has no kinks. */
function resample(values: number[], count: number): number[] {
  const segs = values.length - 1;
  return Array.from({ length: count }, (_, i) => {
    const g = (i / (count - 1)) * segs;
    const lo = Math.min(segs - 1, Math.floor(g));
    const t = g - lo;
    return values[lo] + (values[lo + 1] - values[lo]) * (t * t * (3 - 2 * t));
  });
}
const MASS_R = resample(MASS_WAYPOINTS.map(([, r]) => r), MASS.length);

/** The anterior interventricular groove — the surface landmark that separates
    the two ventricles, running from the base down to just short of the apex.
    It is most of what turns a cone into a recognisable heart. */
const GROOVE = spline3([
  [-2, -32, 60], [-4, 4, 64], [-10, 42, 52], [-16, 74, 34],
], 18);

/* ── Great vessels ────────────────────────────────────────────────────────*/

/** Ascending aorta, arch, and the start of the descending limb.

    It rises just to the patient's RIGHT of the pulmonary trunk — our left —
    then arches to the patient's LEFT and dives backwards, which is why the
    descending limb ends deep in −z. That backward turn is the point: flat, an
    arch is a loop in the plane of the page and says nothing about where the
    aorta goes next. The first pass had this mirrored, which put the arch on top
    of the superior vena cava, a vessel that is nowhere near it. */
const AORTA = spline3([
  [-6, -56, -14], [-2, -96, -12], [8, -128, -18], [40, -136, -34], [64, -120, -50],
], 22);

/** Pulmonary trunk. Leaves the right ventricle ANTERIOR to the aorta and stays
    in front of it across the crossing — no draw-order trick involved. */
const PULM_TRUNK = spline3([
  [-28, -34, 32], [-18, -74, 36], [4, -100, 32], [38, -108, 22], [66, -102, 6],
], 22);

const SVC = spline3([[-52, -128, 10], [-50, -98, 12], [-48, -68, 16]], 12);
const IVC = spline3([[-42, 72, -24], [-46, 34, -16], [-47, -6, -2], [-44, -34, 10]], 16);

const PV_UPPER = spline3([[86, -62, -46], [62, -60, -34], [40, -58, -18]], 10);
const PV_LOWER = spline3([[88, -28, -42], [64, -34, -32], [42, -42, -16]], 10);

/* ── Chambers (cutaway) ───────────────────────────────────────────────────*/

const RA: Pt3 = [-34, -48, 16];
const LA: Pt3 = [30, -50, -12];
const RV: Pt3 = [-28, 14, 24];
const LV: Pt3 = [20, 14, -2];

const RA_R: Pt3 = [31, 26, 24];
const LA_R: Pt3 = [30, 24, 23];
const RV_R: Pt3 = [31, 40, 24];
const LV_R: Pt3 = [29, 41, 24];

const TRICUSPID: Pt3 = [-32, -16, 26];
const MITRAL: Pt3 = [21, -14, 6];

/* ── Camera ───────────────────────────────────────────────────────────────
   A MODEST turn, not the hard three-quarter a first pass reaches for. At 24° of
   yaw the chambers foreshorten into each other and the picture gets worse than
   the flat one it is meant to beat — which is the cognitive-load trap the plan
   flagged, arriving exactly where it said it would. Depth here comes from form
   lines and from vessels that genuinely travel in z, not from swinging the
   camera until the anatomy is hard to read. */
const CLOUD: Extent[] = [
  ...extentsOf(MASS, MASS_R),
  ...extentsOf(AORTA, 15),
  ...extentsOf(PULM_TRUNK, 14),
  ...extentsOf(SVC, 12),
  ...extentsOf(IVC, 11),
  ...extentsOf(PV_UPPER, 7),
  ...extentsOf(PV_LOWER, 7),
  { at: RA, r: Math.max(...RA_R) }, { at: LA, r: Math.max(...LA_R) },
  { at: RV, r: Math.max(...RV_R) }, { at: LV, r: Math.max(...LV_R) },
];

const CAM = fitCamera(13, 7, [W, H], 13, CLOUD);

function screenOf(p: Pt3): Pt {
  const q = project(CAM, p);
  return [Math.round(q[0] * 10) / 10, Math.round(q[1] * 10) / 10];
}

/** A valve: two leaflets hanging open, drawn flat at the projected point. It is
    a symbol rather than geometry — at board scale a modelled cusp is three
    pixels of mud, and the flat glyph settled the same way. */
function valve(at3: Pt3, half: number): DrawCommand {
  const [cx, cy] = screenOf(at3);
  return {
    type: 'path',
    d: `M ${cx - half} ${cy} Q ${cx - half / 2} ${cy + 9} ${cx} ${cy - 1} `
      + `Q ${cx + half / 2} ${cy + 9} ${cx + half} ${cy - 2}`,
    stroke: INK.stroke,
    fill: 'none',
    strokeWidth: 1.6,
  };
}

/** A cavity's inner shading arc — a crescent inside the chamber's own outline,
    hugging its upper-left.

    A cutaway needs its chambers to read as HOLLOWS. Left as plain filled
    ellipses they read as discs sitting on the muscle, which is fine in a flat
    drawing where everything is flat, and incoherent next to a shaded solid: the
    picture ends up half 3D. One arc on the lit side is the whole convention,
    and it is the same one an illustrator inks by hand.

    Sampled rather than emitted as an SVG arc because it is a partial ellipse at
    an arbitrary angle, where the sweep and large-arc flags are easy to get
    backwards and the failure is a crescent bulging out of the wrong side. */
function recess(centre: Pt3, radii: Pt3): DrawCommand {
  const { at, major, minor, tilt } = ellipsoidOutline(CAM, centre, radii);
  const t = (tilt * Math.PI) / 180;
  const ct = Math.cos(t);
  const st = Math.sin(t);
  const k = 0.74;
  const pts: Pt[] = [];
  for (let i = 0; i <= 14; i++) {
    const th = Math.PI * 0.62 + (i / 14) * Math.PI * 1.05;
    const u = k * minor * Math.cos(th);
    const v = k * major * Math.sin(th);
    pts.push([
      Math.round((at[0] + u * ct - v * st) * 10) / 10,
      Math.round((at[1] + u * st + v * ct) * 10) / 10,
    ]);
  }
  return {
    type: 'path',
    d: smoothOpen(pts),
    stroke: MUTED.stroke,
    fill: 'none',
    strokeWidth: 0.85,
  };
}

/** Flow arrow between two 3D points, projected. */
function flow(from: Pt3, to: Pt3, role: typeof RED): DrawCommand {
  const [x1, y1] = screenOf(from);
  const [x2, y2] = screenOf(to);
  return { type: 'arrow', x1, y1, x2, y2, stroke: role.stroke, strokeWidth: 1.5 };
}

export const heart3d: Glyph = {
  width: W,
  height: H,
  aliases: ['heart 3d', '3d heart', 'heart solid', 'heart in 3d'],
  defaults: [
    'superior_vena_cava', 'aorta', 'pulmonary_artery', 'pulmonary_veins',
    'right_atrium', 'left_atrium', 'right_ventricle', 'left_ventricle',
  ],
  anchors: {
    right_atrium: screenOf([-40, -50, 24]),
    left_atrium: screenOf([36, -52, -10]),
    right_ventricle: screenOf([-32, 22, 32]),
    left_ventricle: screenOf([22, 24, 4]),
    aorta: screenOf([22, -134, -26]),
    pulmonary_artery: screenOf([44, -108, 20]),
    superior_vena_cava: screenOf([-52, -122, 10]),
    inferior_vena_cava: screenOf([-42, 68, -24]),
    pulmonary_veins: screenOf([84, -30, -44]),
    tricuspid_valve: screenOf(TRICUSPID),
    mitral_valve: screenOf(MITRAL),
    septum: screenOf([-2, 16, 22]),
    apex: screenOf(APEX),
  },
  build: () => [
    ...scene3([
      // Muscle first; the vessels then sort against it by real camera depth, so
      // the aortic root lands behind it and the pulmonary trunk in front.
      {
        solid: sweep3(CAM, MASS, MASS_R, { contours: 6, minContour: 1.4 }),
        role: INK, strokeWidth: 2.1, lineWidth: 0.9, lineRole: MUTED,
      },
      { solid: sweep3(CAM, AORTA, taper(AORTA.length, 15, 12), { contours: 5 }),
        role: RED, lineWidth: 0.85 },
      { solid: sweep3(CAM, PULM_TRUNK, taper(PULM_TRUNK.length, 14, 11), { contours: 5 }),
        role: BLUE, lineWidth: 0.85 },
      { solid: sweep3(CAM, SVC, 12, { contours: 3 }), role: BLUE, lineWidth: 0.85 },
      { solid: sweep3(CAM, IVC, taper(IVC.length, 11, 10), { contours: 4 }),
        role: BLUE, lineWidth: 0.85 },
      { solid: sweep3(CAM, PV_UPPER, 7), role: RED, lineWidth: 0.8 },
      { solid: sweep3(CAM, PV_LOWER, 7), role: RED, lineWidth: 0.8 },

      // The cutaway. `after` pins these in front of the muscle whatever their
      // depth — the left atrium and left ventricle are genuinely behind it, and
      // a picture that honoured that would teach nothing.
      { solid: ball3(CAM, RA, RA_R), role: BLUE, after: true },
      { solid: ball3(CAM, LA, LA_R), role: RED, after: true },
      { solid: ball3(CAM, RV, RV_R), role: BLUE, after: true },
      { solid: ball3(CAM, LV, LV_R), role: RED, after: true },
    ]),

    // Each cavity gets its crescent, so the cutaway reads as hollow rather
    // than as four discs laid on the muscle.
    recess(RA, RA_R), recess(LA, LA_R), recess(RV, RV_R), recess(LV, LV_R),

    // Surface landmark, over everything: the groove between the ventricles.
    { type: 'path', d: curve3(CAM, GROOVE), stroke: MUTED.stroke, fill: 'none', strokeWidth: 1.1 },

    valve(TRICUSPID, 15),
    valve(MITRAL, 14),

    // Deoxygenated in through the right heart, oxygenated out through the left.
    flow([-50, -92, 12], [-46, -66, 16], BLUE),
    flow([-34, -26, 26], [-30, 6, 26], BLUE),
    flow([50, -56, -26], [36, -52, -14], RED),
    flow([20, -24, 4], [20, 2, 0], RED),
  ],
};
