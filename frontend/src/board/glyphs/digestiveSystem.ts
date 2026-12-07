/* The digestive tract, anterior view — so the liver sits on the viewer's left.

   The large intestine is drawn as the FRAME it really is: up the right, across
   the top, down the left, then the sigmoid. The small intestine coils inside
   that frame. Getting this the wrong way round is the commonest error in a
   hand-drawn gut and it costs the lesson everything — the frame is what makes
   ascending, transverse and descending colon nameable at all.

   Order is back to front, which here is also proximal to distal: the colon goes
   down first so the coils of small bowel sit in front of it, as they do in the
   body. The small bowel is ONE self-crossing tube rather than several loops,
   because a single path fills as a single body and its crossings then read as
   coils instead of as a heap of separate sausages. */

import { lobe, smoothClosed, tube, type Pt } from './kit';
import { R, shadowPass, solid } from './paint';
import type { Glyph } from './types';

const COLON: Pt[] = [
  [222, 292], [232, 244], [228, 202], [186, 190], [128, 186],
  [80, 194], [70, 236], [76, 282], [110, 302], [138, 314],
];

const SMALL_BOWEL: Pt[] = [
  [190, 210], [150, 206], [116, 218], [124, 236], [166, 240], [196, 250],
  [168, 264], [120, 262], [108, 278], [146, 290], [186, 284],
];

export const digestiveSystem: Glyph = {
  width: 300,
  height: 340,
  aliases: ['digestion', 'gut', 'alimentary canal', 'gastrointestinal tract'],
  defaults: [
    'esophagus', 'stomach', 'liver', 'gallbladder', 'pancreas',
    'small_intestine', 'large_intestine', 'rectum',
  ],
  anchors: {
    esophagus: [150, 44],
    stomach: [164, 124],
    liver: [80, 106],
    gallbladder: [76, 148],
    pancreas: [160, 178],
    duodenum: [194, 180],
    small_intestine: [148, 248],
    large_intestine: [228, 232],
    appendix: [212, 304],
    rectum: [136, 310],
  },
  build: () => shadowPass([
    solid(tube([[150, 18], [150, 50], [152, 78]] as Pt[], 18), R.process, 1.8),

    solid(tube(COLON, 30), R.process, 1.9),
    // The appendix: a blind stub off the cecum, drawn before the coils so the
    // small bowel in front of it does not have to dodge round it.
    solid(tube([[220, 292], [208, 312]] as Pt[], 11), R.process, 1.6),
    solid(tube(SMALL_BOWEL, 17), R.energy, 1.8),

    solid(smoothClosed([
      [154, 80], [186, 88], [204, 116], [196, 150], [168, 170],
      [136, 164], [120, 138], [130, 110], [140, 88],
    ]), R.heat, 2),

    solid(smoothClosed([
      [132, 78], [86, 72], [46, 88], [36, 116], [56, 138], [102, 142], [130, 122],
    ]), R.structure, 2),
    solid(lobe(76, 148, 12, 13, 15, 12), R.plant, 1.6),

    solid(tube([[126, 178], [162, 186], [196, 178]] as Pt[], 20), R.abstract, 1.7),
  ]),
};
