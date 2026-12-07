/* Shared contract + helpers for typed-diagram compilers.

   A compiler turns a typed DiagramBlock (semantic content only) into plain
   DrawCommands in a LOCAL coordinate space it sizes itself. The layout engine
   then places/scales that box exactly like a freeform diagram, so everything
   below layoutLesson (renderer, animation, replay) is untouched. */

import type { DrawCommand, RoleName } from '../../types/lesson';
import { ROLES, isRole, type RoleColors } from '../roles';
import { measureTextWidth } from '../measure';
import type { AmbientSlot } from '../rigs/ambient';

export interface CompiledDiagram {
  /** Intrinsic local size, designed at board scale (never needs upscaling). */
  width: number;
  height: number;
  /** Local-coordinate primitives with explicit colors, in animation order. */
  items: DrawCommand[];
  /** Whether this diagram works in the narrow right column. */
  rightEligible: boolean;
  /** Added to the layout translate — lets left-gutter labels use negative x. */
  originX?: number;
  /** Names of the members the teacher can talk through, in order. Member i's
      primitives carry `walk: "m<i>"` (see tagWalk and board/rigs/walk.ts). */
  walk?: string[];
  /** With `walk`: the one member the light should rest on (a roadmap's "you
      are here"), instead of following the narration. */
  walkFocus?: number;
  /** Ambient motion slots, by the `amb` tag on the primitives that move
      (see board/rigs/ambient.ts). */
  ambient?: Record<string, AmbientSlot>;
}

/** Tag every primitive pushed since index `from` as walk part `part`
    ("m2": the third member; "c2": the connector leading into it). */
export function tagWalk(items: DrawCommand[], from: number, part: string): void {
  for (let k = from; k < items.length; k++) if (!items[k].walk) items[k].walk = part;
}

/** Tag every primitive pushed since index `from` with ambient slot `slot`,
    and declare what that slot does. */
export function tagAmb(
  items: DrawCommand[], from: number, ambient: Record<string, AmbientSlot>, slot: string, spec: AmbientSlot,
): void {
  if (from >= items.length) return;
  for (let k = from; k < items.length; k++) items[k].amb = slot;
  ambient[slot] = spec;
}

export const r1 = (n: number) => Math.round(n * 10) / 10;

export const INK_STROKE = ROLES.ink.stroke;
export const MUTED_STROKE = ROLES.muted.stroke;

/** Resolve a role name (or junk) to its color triple, with a default role. */
export function roleColors(role: string | null | undefined, fallback: RoleName): RoleColors {
  const key = typeof role === 'string' ? role.trim().toLowerCase() : role;
  return isRole(key) ? ROLES[key] : ROLES[fallback];
}

export function clamp(n: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, n));
}

export function asNumber(v: unknown, fallback: number): number {
  const n = typeof v === 'number' ? v : Number(v);
  return Number.isFinite(n) ? n : fallback;
}

/* ── Text fitting ──────────────────────────────────────────────────────────
   Two caps, both ellipsizing on a WORD boundary. A hard `.slice(n)` cuts
   mid-token and leaves things like "Expected Credit Loss (" on the board, so
   no compiler should ever slice a label itself. */

/** Trim a trailing partial word plus any dangling punctuation, then ellipsize. */
function ellipsize(head: string, full: string): string {
  const space = head.lastIndexOf(' ');
  // Only honor a word break that keeps most of what we were given.
  const cut = space >= head.length / 2 ? head.slice(0, space) : head;
  const trimmed = cut.replace(/[\s\-–—,:;(]+$/, '');
  return trimmed ? `${trimmed}…` : `${full.slice(0, 1)}…`;
}

/** Cap a label at `limit` CHARACTERS. Mirrors `_word_truncate` in the backend. */
export function fitLabel(text: string, limit: number): string {
  const t = text.trim();
  if (t.length <= limit) return t;
  return ellipsize(t.slice(0, Math.max(1, limit - 1)), t);
}

/** Cap a label at `maxW` PIXELS, measured in the font it will be drawn in.
 *  600 is not a preference: it is the weight ChalkboardCanvas stamps on every
 *  text command it renders, and the weight audit.ts measures back. A default of
 *  500 here quietly under-measured, so a label sized to exactly fit its box was
 *  drawn a few percent wider than the box it was fitted to. */
export function fitText(text: string, fontSize: number, maxW: number, weight = 600): string {
  const t = text.trim();
  if (measureTextWidth(t, fontSize, weight) <= maxW) return t;
  let head = t;
  while (head.length > 1 && measureTextWidth(`${head}…`, fontSize, weight) > maxW) {
    head = head.slice(0, -1);
  }
  return ellipsize(head, t);
}
