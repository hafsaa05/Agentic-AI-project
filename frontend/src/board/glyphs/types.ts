/* A glyph is a hand-authored picture of a real object.

   The contract mirrors the typed diagram compilers: the AI supplies SEMANTICS
   (which object, which parts to name) and code owns every coordinate. That is
   why glyphs cannot break the board the way model-authored primitives can. */

import type { DrawCommand } from '../../types/lesson';
import type { Pt } from './kit';
import type { Rig } from '../rigs/types';

export interface Glyph {
  /** Intrinsic local size, designed at board scale. */
  width: number;
  height: number;
  /** Points ON the drawing that a label may be attached to, by part name. */
  anchors: Record<string, Pt>;
  /** Primitives in local coordinates, in animation order (back to front). */
  build: () => DrawCommand[];
  /** Parts labelled when the AI names none — keeps a bare glyph useful. */
  defaults: string[];
  /** Extra names that resolve here ("cardiac" → heart). */
  aliases?: string[];
  /** Other names for an anchor a lesson writes (normalised key -> anchor).
      The first word of a label is tried too: "a = 3" finds `a`. */
  partAliases?: Record<string, string>;
  /** Present when the glyph's parts move. See board/rigs/types.ts. */
  rig?: Rig;
}
