/* The glyph registry — the single list of what art exists.

   Two sources, one map:
   - hand-authored glyphs are TypeScript modules, for art with real construction
     logic (the heart derives its myocardium from its chamber ring);
   - accepted synthesised glyphs are JSON specs under `specs/`, interpreted by
     spec.ts. Promoting a reviewed draft is a file move — no code edit — which
     is deliberate: the fewer steps between "the picture is right" and "the
     board can draw it", the fewer chances to ship a half-registered glyph.

   App code reaches glyphs only through resolveGlyph() in index.ts, which
   normalizes names and never returns a guess. Dev sheets and tests import this
   map directly because they need to iterate every glyph. */

import { airfoil } from './airfoil';
import { animalCell } from './animalCell';
import { atom } from './atom';
import { bacterium } from './bacterium';
import { battery } from './battery';
import { benzene } from './benzene';
import { brain } from './brain';
import { chloroplast } from './chloroplast';
import { circleParts } from './circleParts';
import { circuit } from './circuit';
import { crystalLattice } from './crystalLattice';
import { cube } from './cube';
import { digestiveSystem } from './digestiveSystem';
import { dna } from './dna';
import { ear } from './ear';
import { earth } from './earth';
import { earthLayers } from './earthLayers';
import { eye } from './eye';
import { flower } from './flower';
import { fourStrokeEngine } from './fourStrokeEngine';
import { gearTrain } from './gearTrain';
import { heart } from './heart';
import { heart3d } from './heart3d';
import { kidney } from './kidney';
import { leaf } from './leaf';
import { lens } from './lens';
import { lever } from './lever';
import { lungs } from './lungs';
import { magnet } from './magnet';
import { methane } from './methane';
import { microscope } from './microscope';
import { mitochondrion } from './mitochondrion';
import { moonPhases } from './moonPhases';
import { motor } from './motor';
import { neuron } from './neuron';
import { pendulum } from './pendulum';
import { plantCell } from './plantCell';
import { plateTectonics } from './plateTectonics';
import { prism } from './prism';
import { pulley } from './pulley';
import { rightTriangle } from './rightTriangle';
import { rocket } from './rocket';
import { skin } from './skin';
import { solarSystem } from './solarSystem';
import { spring } from './spring';
import { tooth } from './tooth';
import { transformer } from './transformer';
import { virus } from './virus';
import { volcano } from './volcano';
import { waterCycle } from './waterCycle';
import { waterMolecule } from './waterMolecule';
import { wave } from './wave';
import { specToGlyph, type GlyphSpec } from './spec';
import { compileMotion, type MotionSpec } from '../rigs/motionSpec';
import { registerRig } from '../rigs/rigIndex';
import type { Glyph } from './types';

/* Alphabetical by KEY, because that is the order the prompt advertises them in
   and the order the sync test compares against. Grouping by subject reads
   better here and diffs worse everywhere else. */
const CODE_GLYPHS: Record<string, Glyph> = {
  airfoil,
  animal_cell: animalCell,
  atom,
  bacterium,
  battery,
  benzene,
  brain,
  chloroplast,
  circle_parts: circleParts,
  circuit,
  crystal_lattice: crystalLattice,
  cube,
  digestive_system: digestiveSystem,
  dna,
  ear,
  earth,
  earth_layers: earthLayers,
  eye,
  flower,
  four_stroke_engine: fourStrokeEngine,
  gear_train: gearTrain,
  heart,
  kidney,
  leaf,
  lens,
  lever,
  lungs,
  magnet,
  methane,
  microscope,
  mitochondrion,
  moon_phases: moonPhases,
  motor,
  neuron,
  pendulum,
  plant_cell: plantCell,
  plate_tectonics: plateTectonics,
  prism,
  pulley,
  right_triangle: rightTriangle,
  rocket,
  skin,
  solar_system: solarSystem,
  spring,
  tooth,
  transformer,
  virus,
  volcano,
  water_cycle: waterCycle,
  water_molecule: waterMolecule,
  wave,
};

/* Accepted synthesised specs. Keyed by filename, so dropping cvt.json into
   specs/ registers `cvt` — nothing else to remember. A spec that fails
   validation throws HERE, at import, rather than rendering a broken picture
   in a lesson. */
const SPEC_FILES = import.meta.glob<GlyphSpec>('./specs/*.json', { eager: true, import: 'default' });

const SPEC_GLYPHS: Record<string, Glyph> = Object.fromEntries(
  Object.entries(SPEC_FILES).map(([path, spec]) => [
    path.replace(/^.*\//, '').replace(/\.json$/, ''),
    specToGlyph(spec),
  ]),
);

/* Art that EXISTS but is not offered to the model yet.

   The gap between "the picture renders" and "a lesson may pick it" is a real
   state, not a formality. `heart_3d` is a full 3D rebuild of the heart that
   renders cleanly, passes the contract and loses to the flat `heart` it was
   meant to replace: its outline is derived from a swept solid, and a sweep
   cannot express a heart's asymmetric double bulge however carefully it is
   tuned. Shipping it anyway would let the model pick, at random, the worse of
   two hearts — a regression with no upside.

   Drafts stay in REGISTRY so the sheets and tests still render them, and stay
   out of the offered set, which is what the backend's GLYPH_NAMES mirrors.
   Promotion is moving one line up. This is also the gate synthesised glyphs
   will land in. */
const DRAFT_GLYPHS: Record<string, Glyph> = {
  heart_3d: heart3d,
};

/* Motion overlays: `motions/<name>.json` makes an existing glyph move, by
   naming its primitives by index (see rigs/motionSpec.ts). Overlays are how
   art that predates motion — TypeScript glyphs and shipped specs alike — gets
   animated without touching the drawing. Like specs, a broken overlay throws
   at import, so it fails the build instead of a lesson. */
const MOTION_FILES = import.meta.glob<MotionSpec>('./motions/*.json', { eager: true, import: 'default' });

function withMotion(name: string, glyph: Glyph, spec: MotionSpec): Glyph {
  if (glyph.rig) throw new Error(`motions/${name}.json: ${name} already moves; one rig per glyph`);
  const { items, rig } = compileMotion(name, glyph.build(), spec, glyph);
  // A copy per call, for the same reason specToGlyph returns one: compileFigure
  // appends labels to whatever array build() hands back.
  return { ...glyph, rig, build: () => items.slice() };
}

function animate(glyphs: Record<string, Glyph>): Record<string, Glyph> {
  return Object.fromEntries(Object.entries(glyphs).map(([name, glyph]) => {
    const spec = MOTION_FILES[`./motions/${name}.json`];
    const out = spec ? withMotion(name, glyph, spec) : glyph;
    if (out.rig) registerRig(out.rig);
    return [name, out];
  }));
}

for (const path of Object.keys(MOTION_FILES)) {
  const name = path.replace(/^.*\//, '').replace(/\.json$/, '');
  if (!(name in CODE_GLYPHS) && !(name in SPEC_GLYPHS) && !(name in DRAFT_GLYPHS)) {
    throw new Error(`motions/${name}.json animates a glyph that does not exist`);
  }
}

/** Every glyph BEFORE overlays — what a motion author draws motion onto. */
export const BASE_REGISTRY: Record<string, Glyph> = { ...CODE_GLYPHS, ...SPEC_GLYPHS, ...DRAFT_GLYPHS };

const ANIMATED_CODE = animate(CODE_GLYPHS);
const ANIMATED_SPECS = animate(SPEC_GLYPHS);
const ANIMATED_DRAFTS = animate(DRAFT_GLYPHS);

/** Everything the board can draw, drafts included — for sheets and tests. */
export const REGISTRY: Record<string, Glyph> = {
  ...ANIMATED_CODE, ...ANIMATED_SPECS, ...ANIMATED_DRAFTS,
};

/** What the prompt is allowed to offer. Mirrored by backend GLYPH_NAMES. */
export const OFFERED: Record<string, Glyph> = { ...ANIMATED_CODE, ...ANIMATED_SPECS };
