/* A molar in section, sitting in gum and jawbone.

   The socket is not decoration. A tooth drawn floating teaches that a tooth is
   a lump of enamel; a tooth drawn with two thirds of itself below the gum line
   teaches why a root canal is a canal and why decay that reaches the pulp
   hurts. So the jawbone and gum go down first and the tooth is placed into
   them.

   Enamel and dentin come from ONE crown outline — the dentin is that outline
   pushed 14px inward — so the enamel is the band left between them and cannot
   end up thicker on one side than the other. */

import { expandRing, lobe, smoothClosed, tube, type Pt } from './kit';
import { R, box, shadowPass, solid } from './paint';
import type { Glyph } from './types';

const CROWN: Pt[] = [
  [80, 44], [118, 32], [152, 38], [178, 60], [180, 98],
  [168, 126], [152, 150], [106, 150], [86, 126], [74, 96], [72, 66],
];

const ROOT_MESIAL: Pt[] = [[98, 144], [120, 148], [114, 206], [106, 252], [94, 258], [86, 208], [88, 160]];
const ROOT_DISTAL: Pt[] = [[136, 148], [158, 144], [166, 162], [164, 208], [156, 258], [144, 252], [136, 206]];

export const tooth: Glyph = {
  width: 260,
  height: 310,
  aliases: ['teeth', 'molar', 'tooth structure', 'dental anatomy'],
  defaults: ['enamel', 'dentin', 'pulp', 'crown', 'root', 'root_canal', 'gum', 'jawbone'],
  anchors: {
    enamel: [92, 64],
    dentin: [126, 84],
    pulp: [126, 112],
    crown: [126, 50],
    neck: [126, 150],
    root: [100, 214],
    root_canal: [110, 180],
    cementum: [156, 230],
    gum: [214, 168],
    jawbone: [214, 250],
  },
  build: () => shadowPass([
    box(10, 190, 240, 108, R.structure, 4, 2),
    // Points along the bottom edge too, not just at its ends: a 220px hop
    // throws a Catmull-Rom control point ~37px past the corner, and the gum
    // escaped the box on both sides before these existed.
    solid(smoothClosed([
      [24, 152], [80, 144], [176, 144], [236, 152],
      [238, 192], [180, 196], [100, 196], [26, 192],
    ]), R.heat, 1.9),

    solid(smoothClosed(ROOT_MESIAL), R.muted, 2),
    solid(smoothClosed(ROOT_DISTAL), R.muted, 2),

    solid(smoothClosed(CROWN), R.ink, 2.2),
    solid(smoothClosed(expandRing(CROWN, -14)), R.energy, 1.7),

    // Pulp: one chamber in the crown and a canal down each root, drawn last so
    // the nerve supply reads as continuous from tip to jaw.
    solid(lobe(126, 112, 20, 14, 26, 14), R.heat, 1.7),
    solid(tube([[118, 132], [110, 180], [102, 238]] as Pt[], 8), R.heat, 1.5),
    solid(tube([[142, 132], [148, 180], [154, 238]] as Pt[], 8), R.heat, 1.5),
  ]),
};
