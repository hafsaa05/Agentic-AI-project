/* Typed-diagram dispatcher. Returns null when a block has no usable typed
   payload — the layout engine then falls back to the freeform items path,
   so a half-broken typed diagram can never take the lesson down. */

import type { DiagramBlock } from '../../types/lesson';
import type { CompiledDiagram } from './contract';
import { auditDiagram, repairDiagram } from './audit';
import { compileAxes } from './compileAxes';
import { compileBars } from './compileBars';
import { compileCompare } from './compileCompare';
import { compileCycle } from './compileCycle';
import { compileEquation } from './compileEquation';
import { compileFigure } from './compileFigure';
import { compileFlow } from './compileFlow';
import { compileGroups } from './compileGroups';
import { compileMatrix } from './compileMatrix';
import { compilePicture } from './compilePicture';
import { registerIcons } from '../icons';
import { buildWalk } from '../rigs/walk';
import { attachAmbient } from '../rigs/ambient';
import { compileStack } from './compileStack';
import { compileTimeline } from './compileTimeline';
import { compileTree } from './compileTree';
import { compileVenn } from './compileVenn';

export type { CompiledDiagram } from './contract';

const COMPILERS: Record<string, (block: DiagramBlock) => CompiledDiagram | null> = {
  flow: compileFlow,
  cycle: compileCycle,
  axes: compileAxes,
  figure: compileFigure,
  compare: compileCompare,
  stack: compileStack,
  timeline: compileTimeline,
  tree: compileTree,
  matrix: compileMatrix,
  venn: compileVenn,
  bars: compileBars,
  equation: compileEquation,
  groups: compileGroups,
  picture: compilePicture,
};

export function compileDiagram(block: DiagramBlock): CompiledDiagram | null {
  if (!block.kind) return null;
  const compile = COMPILERS[block.kind];
  if (!compile) return null;
  try {
    registerIcons(block.icon_paths);
    const compiled = compile(block);
    return compiled ? alive(walked(enforceContract(compiled, block.kind), block.kind), block.kind) : null;
  } catch (err) {
    console.warn('[diagrams] compile failed — falling back to freeform items', err);
    return null;
  }
}

/* The rig is keyed by a hash of the diagram, so compiling the same block again
   registers the same rig under the same name. A figure brings its own rig
   and is left alone. */
function walked(compiled: CompiledDiagram, kind: string): CompiledDiagram {
  if (!compiled.walk || compiled.items.some((it) => it.anim)) return compiled;
  const walk = buildWalk({ kind, width: compiled.width, height: compiled.height, items: compiled.items, names: compiled.walk, focus: compiled.walkFocus });
  return walk ? { ...compiled, items: walk.items } : compiled;
}

/* Ambient motion after the walk, so it can ride on the walk's rig (or get a
   rig of its own when there is no walk). A figure moves by its own rig. */
function alive(compiled: CompiledDiagram, kind: string): CompiledDiagram {
  if (kind === 'figure' || !compiled.ambient) return compiled;
  const items = attachAmbient(kind, compiled.items, compiled.ambient, compiled.width, compiled.height);
  return items === compiled.items ? compiled : { ...compiled, items };
}

/* Audit → repair → re-audit. The typed compilers compute geometry from
   measured text, so a violation here means a compiler bug and the test suite
   fails on it. `figure` still carries model-authored primitives, so there this
   is a live guard: drop what escaped the box, keep the rest of the picture. */
function enforceContract(compiled: CompiledDiagram, kind: string): CompiledDiagram {
  const violations = auditDiagram(compiled);
  if (!violations.length) return compiled;

  const repaired = repairDiagram(compiled, violations);
  const left = auditDiagram(repaired);
  if (import.meta.env?.DEV) {
    console.warn(
      `[diagrams] audit: ${kind} broke the board contract`,
      violations.map((v) => `${v.code}: ${v.detail}`),
      left.length ? `${left.length} unrepairable` : 'repaired',
    );
  }
  return repaired.items.length ? repaired : compiled;
}
