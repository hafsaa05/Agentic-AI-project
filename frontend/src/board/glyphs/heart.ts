/* The human heart, viewer's perspective (patient's right on the left).

   Colour follows OXYGENATION, not vessel type, because that is the concept the
   picture has to teach: `water` = deoxygenated, `heat` = oxygenated. So the
   pulmonary artery is blue and the pulmonary veins are red — the two facts a
   student most often has backwards.

   Construction: a myocardium outline, then four chambers sized to sit ~10px
   inside it. The body-coloured gaps left between the chambers ARE the septa and
   the AV groove, so the walls cost no extra strokes and can never drift out of
   register with the chambers they separate. The ventricles are authored as
   tapered outlines rather than lobes because the heart narrows toward the apex
   and a symmetric blob would burst through the wall down there.

   Draw order carries the depth:
   - aorta and pulmonary artery go down FIRST, so the chambers hide their roots
     and each vessel emerges cleanly from behind the atria;
   - the veins that must visibly connect (venae cavae, pulmonary veins) go last,
     over the chamber wall they enter.
   Where two vessels cross, the anterior one is drawn second — SVC over the
   aortic arch, pulmonary artery over the aortic root — which is the real
   anatomy as well as the clearer picture. */

import type { DrawCommand } from '../../types/lesson';
import { ROLES } from '../roles';
import type { RoleColors } from '../roles';
import { lobe, smoothClosed, type Pt } from './kit';
import { camera, type Pt3, sweep3 } from './kit3';
import { paint3, shadowPass } from './paint';
import type { Glyph } from './types';

const INK = ROLES.ink.stroke;
const BODY = ROLES.ink.fill;
const RED = ROLES.heat;
const BLUE = ROLES.water;

const TRICUSPID: Pt = [140, 182];
const MITRAL: Pt = [206, 180];
const APEX: Pt = [168, 292];

const MYOCARDIUM: Pt[] = [
  [168, 74], [214, 82], [250, 116], [262, 174], [246, 228],
  [208, 268], APEX, [128, 266], [100, 214], [86, 152], [100, 100], [134, 78],
];

/** Ventricles taper toward the apex; atria are round enough to be lobes. */
const RIGHT_VENTRICLE: Pt[] = [
  [108, 202], [144, 190], [170, 202], [170, 240], [154, 264], [128, 252], [110, 226],
];
const LEFT_VENTRICLE: Pt[] = [
  [178, 194], [208, 186], [236, 200], [238, 230], [212, 256], [188, 268], [176, 234],
];

/** Two leaflets hanging open — reads as a valve at board scale. */
function valve([cx, cy]: Pt, half: number): DrawCommand {
  return {
    type: 'path',
    d: `M ${cx - half} ${cy} Q ${cx - half / 2} ${cy + 10} ${cx} ${cy - 1} Q ${cx + half / 2} ${cy + 10} ${cx + half} ${cy - 2}`,
    stroke: INK,
    fill: 'none',
    strokeWidth: 1.7,
  };
}

const shape = (d: string, role: typeof RED): DrawCommand =>
  ({ type: 'path', d, stroke: role.stroke, fill: role.fill, strokeWidth: 1.7 });

/* ── Vessels with depth ───────────────────────────────────────────────────
   The great vessels are the one part of this picture where the third dimension
   pays for itself: a tube drawn flat is a noodle, and the aortic arch heading
   away behind the heart is a fact a flat loop cannot state.

   The chambers and the myocardium stay exactly as they were. A full 3D rebuild
   of this glyph was tried and lost to it — the outline here was DESIGNED as a
   heart, and a swept solid, which is what the 3D kit builds from, cannot
   express that silhouette however carefully it is tuned.

   `at()` is what makes the swap free: it takes the flat glyph's own x and y
   plus a depth, and returns the world point whose projection lands on exactly
   that x and y. So the composition is unchanged to the pixel and the only
   difference is that the vessels now know where they are in space. */

const PITCH_DEG = 10;
const CAM = camera(0, PITCH_DEG, 1, [0, 0]);
const SIN_P = Math.sin((PITCH_DEG * Math.PI) / 180);
const COS_P = Math.cos((PITCH_DEG * Math.PI) / 180);

const at = (x: number, y: number, z: number): Pt3 => [x, (y + z * SIN_P) / COS_P, z];

/** A great vessel: same centreline as before, now carrying depth. Cross-
    contours appear where it genuinely turns toward or away from the viewer,
    and a longitudinal form line carries the stretches that run across the
    page, where the cross-sections are edge-on and correctly invisible. */
const vessel3 = (spine: Pt3[], width: number, role: RoleColors, contours = 4): DrawCommand[] =>
  paint3(sweep3(CAM, spine, width / 2, { contours, form: true, minContour: 1.1 }),
    role, { lineWidth: 0.85, lineRole: role });

export const heart: Glyph = {
  width: 300,
  height: 320,
  aliases: ['human heart', 'cardiac', 'heart anatomy', 'the heart'],
  defaults: [
    'superior_vena_cava', 'aorta', 'pulmonary_artery', 'pulmonary_veins',
    'right_atrium', 'left_atrium', 'right_ventricle', 'left_ventricle',
  ],
  anchors: {
    right_atrium: [132, 130],
    left_atrium: [204, 132],
    right_ventricle: [140, 224],
    left_ventricle: [206, 222],
    aorta: [136, 50],
    pulmonary_artery: [228, 68],
    superior_vena_cava: [120, 32],
    inferior_vena_cava: [86, 268],
    pulmonary_veins: [268, 106],
    tricuspid_valve: TRICUSPID,
    mitral_valve: MITRAL,
    septum: [173, 224],
    apex: APEX,
  },
  build: () => [
    ...shadowPass([
      { type: 'path', d: smoothClosed(MYOCARDIUM), stroke: INK, fill: BODY, strokeWidth: 2.2 },

      // Outflow tracts, laid down first so the atria hide their roots. The
      // aorta runs POSTERIOR as it arches (z falls away to −40); the pulmonary
      // trunk stays ANTERIOR across the crossing. Their order here still
      // decides who covers whom, but the depths now say why.
      ...vessel3([
        at(188, 150, -8), at(184, 110, -12), at(176, 78, -18),
        at(156, 56, -26), at(128, 50, -34), at(104, 62, -40),
      ], 24, RED, 3),
      ...vessel3([
        at(158, 208, 18), at(162, 168, 24), at(168, 122, 30), at(180, 90, 30),
        at(202, 70, 26), at(230, 68, 18), at(246, 86, 10),
      ], 22, BLUE, 5),

      shape(lobe(134, 132, 38, 34, 42, 30), BLUE),
      shape(lobe(204, 134, 34, 32, 40, 32), RED),
      shape(smoothClosed(RIGHT_VENTRICLE), BLUE),
      shape(smoothClosed(LEFT_VENTRICLE), RED),

      // Inflow, drawn over the chamber wall each one enters.
      ...vessel3([at(120, 22, 12), at(122, 56, 10), at(127, 84, 8), at(130, 100, 6)], 22, BLUE, 3),
      ...vessel3([
        at(82, 294, -10), at(86, 254, -8), at(94, 212, -5), at(104, 180, -2), at(114, 150, 2),
      ], 19, BLUE, 4),
      ...vessel3([at(278, 102, -30), at(256, 110, -24), at(240, 120, -18)], 12, RED, 2),
      ...vessel3([at(278, 152, -30), at(256, 152, -24), at(240, 146, -18)], 12, RED, 2),
    ]),

    valve(TRICUSPID, 18),
    valve(MITRAL, 17),

    // Flow: deoxygenated in through the right heart, oxygenated out the left.
    { type: 'arrow', x1: 120, y1: 44, x2: 126, y2: 82, stroke: BLUE.stroke, strokeWidth: 1.6 },
    { type: 'arrow', x1: 136, y1: 158, x2: 140, y2: 202, stroke: BLUE.stroke, strokeWidth: 1.6 },
    { type: 'arrow', x1: 236, y1: 130, x2: 218, y2: 128, stroke: RED.stroke, strokeWidth: 1.6 },
    { type: 'arrow', x1: 202, y1: 156, x2: 204, y2: 198, stroke: RED.stroke, strokeWidth: 1.6 },
  ],
};
