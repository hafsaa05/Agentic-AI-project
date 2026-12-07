/* Write the rig manifest: which glyphs have named stages, and what they are.

   Run:  npm run glyphs:manifest

   The lesson prompt offers the model a glyph's STAGES ("power", "systole") so
   it can say which one each step is about. Stages now come from motion
   overlays as well as hand-written rigs, so the list is generated, never
   typed, into two identical files:
     frontend/src/board/rigs/manifest.json   (checked against the registry by rigs.test.ts)
     backend/models/rig_manifest.json        (loaded by backend/models/rigs.py)
   The backend keeps its own copy because it deploys without the frontend
   tree; backend/tests/test_rigs.py fails if the two differ. */

import { describe, it } from 'vitest';
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { GLYPH_NAMES } from '../src/board/glyphs';
import { REGISTRY } from '../src/board/glyphs/registry';

export function buildManifest(): Record<string, { states: string[]; aliases: Record<string, string> }> {
  const out: Record<string, { states: string[]; aliases: Record<string, string> }> = {};
  for (const name of GLYPH_NAMES) {
    const rig = REGISTRY[name].rig;
    if (!rig || !Object.keys(rig.states).length) continue;
    const states = Object.entries(rig.states).sort((a, b) => a[1].from - b[1].from).map(([s]) => s);
    out[name] = { states, aliases: rig.stateAliases ?? {} };
  }
  return out;
}

describe('rig manifest', () => {
  it('writes the stage list for both runtimes', () => {
    const body = `${JSON.stringify(buildManifest(), null, 2)}\n`;
    writeFileSync(resolve(process.cwd(), 'src/board/rigs/manifest.json'), body, 'utf8');
    writeFileSync(resolve(process.cwd(), '../backend/models/rig_manifest.json'), body, 'utf8');
  });
});
