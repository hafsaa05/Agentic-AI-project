/* Every rig the board can drive, by name.

   Shipped rigs are reachable through the glyph registry, but a glyph that was
   synthesised after the deploy arrives inside a lesson (`glyph_spec`) and is
   compiled on the client — it is in no registry. compileMotion() and the
   hand-written rigs register here as they are built, so the animator can
   find any rig from the name stamped on its primitives. */

import type { Rig } from './types';

const RIGS = new Map<string, Rig>();

export function registerRig(rig: Rig): void {
  RIGS.set(rig.name, rig);
}

export function lookupRig(name: string): Rig | undefined {
  return RIGS.get(name);
}
