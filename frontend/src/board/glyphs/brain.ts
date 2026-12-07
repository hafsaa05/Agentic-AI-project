/* The brain in left profile, face toward the viewer's left.

   Three masses, not one: the cerebrum's folded ovoid, the cerebellum tucked
   under its back corner, and the stem running down between them to the cord.
   Drawing it as a single outline is what makes a brain read as a walnut — the
   cerebellum's much finer folia against the cerebrum's broad gyri is the
   contrast that says "two different tissues" before any label is read.

   The four lobes have no drawn borders of their own, because they have none in
   life either; they are named regions of one surface. So they are anchors on
   the cerebrum, and the two sulci that DO separate them (central, lateral) are
   drawn heavier than the gyri — which is exactly the distinction a lesson has
   to make. */

import { lobe, smoothClosed, smoothOpen, tube, type Pt } from './kit';
import { R, shadowPass, solid, stroke } from './paint';
import type { Glyph } from './types';

const CEREBRUM: Pt[] = [
  [148, 30], [198, 38], [234, 62], [250, 100], [244, 140],
  [216, 164], [184, 176], [148, 186], [114, 188], [86, 174],
  [66, 148], [46, 116], [50, 78], [88, 44],
];

/** Broad folds. Kept short, so the spline cannot throw one past the outline. */
const GYRI: Pt[][] = [
  [[96, 62], [122, 78], [106, 100]],
  [[138, 48], [164, 62], [150, 86]],
  [[196, 54], [218, 74], [200, 92]],
  [[228, 104], [206, 118], [224, 136]],
  [[82, 108], [108, 122], [92, 142]],
  [[150, 162], [174, 150], [190, 162]],
];

/** Cerebellar folia: many fine, near-parallel lines. That texture against the
    cerebrum's broad gyri is what tells the two tissues apart at a glance. */
const FOLIA: Pt[][] = [
  [[190, 186], [216, 180], [240, 186]],
  [[188, 198], [214, 192], [242, 198]],
  [[190, 210], [214, 204], [240, 210]],
  [[196, 220], [216, 216], [234, 220]],
];

export const brain: Glyph = {
  width: 300,
  height: 260,
  aliases: ['human brain', 'cerebrum', 'nervous system', 'the brain'],
  defaults: [
    'frontal_lobe', 'parietal_lobe', 'occipital_lobe', 'temporal_lobe',
    'cerebellum', 'brain_stem', 'corpus_callosum',
  ],
  anchors: {
    cerebrum: [150, 92],
    frontal_lobe: [80, 88],
    parietal_lobe: [180, 56],
    occipital_lobe: [236, 116],
    temporal_lobe: [124, 168],
    cerebellum: [214, 200],
    brain_stem: [178, 212],
    medulla: [174, 228],
    spinal_cord: [172, 240],
    corpus_callosum: [148, 116],
    central_sulcus: [140, 74],
    cortex: [110, 50],
  },
  build: () => shadowPass([
    // Stem first: the cerebrum and cerebellum then cover where it joins them,
    // so it emerges from under the brain instead of being stuck on the front.
    solid(tube([[184, 168], [178, 202], [172, 232]] as Pt[], 26), R.structure, 2),

    solid(lobe(214, 198, 26, 36, 30, 32), R.abstract, 2),
    ...FOLIA.map((f) => stroke(smoothOpen(f), R.abstract, 1.2)),

    solid(smoothClosed(CEREBRUM), R.biology, 2.2),
    ...GYRI.map((g) => stroke(smoothOpen(g), R.biology, 1.5)),

    // The two sulci that really are lobe borders, drawn heavier than the gyri.
    stroke(smoothOpen([[152, 34], [142, 76], [124, 112]] as Pt[]), R.biology, 2.1),
    stroke(smoothOpen([[86, 130], [126, 150], [172, 148]] as Pt[]), R.biology, 2.1),

    // Corpus callosum — the arch of fibres joining the hemispheres.
    stroke(smoothOpen([[110, 138], [122, 114], [150, 104], [180, 112], [196, 132]] as Pt[]),
      R.structure, 2.4),
  ]),
};
