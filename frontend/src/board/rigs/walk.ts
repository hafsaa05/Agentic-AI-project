/* Walks — a typed diagram that the teacher talks through.

   A flow, a cycle, a timeline or a comparison is drawn in one go and then
   narrated for several steps. Standing still, it leaves the learner to find
   for themselves which box the voice is on. A walk lights the members of the
   diagram one at a time: the one being talked about lifts and stays bright,
   the rest step back, and the connector leading into it lights with it.

   Nothing here asks a model for anything. The compilers tag what they draw
   (`walk: "m2"` on the primitives of the third member, `"c2"` on the connector
   into it) and name the members; the rig is built from that, and which member
   a step is about is read off the step's own narration (`follow`). So every
   typed diagram in every lesson, old or new, moves with the voice.

   One cycle of the rig is: each member in turn, then the whole picture. Phase
   0 is the whole picture, so everything static (bounds, the audit, the PDF)
   sees the diagram exactly as it was compiled. */

import type { DrawCommand, LessonStep } from '../../types/lesson';
import { itemBBox } from '../diagrams/audit';
import type { ResolvedDirective } from './motion';
import { registerRig } from './rigIndex';
import type { PartPose, Rig, RigPose, RigState } from './types';

/** Seconds a member holds the light when the walk runs on its own. */
const MEMBER_SECONDS = 1.3;
/** Seconds the whole picture shows before the walk goes round again. */
const ALL_SECONDS = 1.5;
/** Share of a window spent changing over; the rest of it stands still. */
const CHANGE = 0.4;
/** How far the members not being talked about step back. */
const DIM = 0.3;
/** How much the member being talked about grows. */
const LIFT = 0.06;
const MOST_MEMBERS = 8;

const ease = (u: number) => (u <= 0 ? 0 : u >= 1 ? 1 : u * u * (3 - 2 * u));
const r3 = (v: number) => Math.round(v * 1000) / 1000;

function hash(text: string): string {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(36);
}

/* ── Which member is a sentence about? ─────────────────────────────────── */

const COMMON = new Set(
  ('this that with from have they their there them then than what when which while into also '
    + 'will would about your more most some such each very just like make made over only other these those were been '
    + 'being does done here step steps first next last same and the for are but not you all can has had its our out '
    + 'one two how why who').split(' '),
);

/** The words of a label or a sentence that carry meaning, crudely stemmed so
    "prototyping" meets "Prototype" and "needs" meets "Need". */
export function walkWords(text: string): string[] {
  const out: string[] = [];
  for (const raw of text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []) {
    if (raw.length < 3 || COMMON.has(raw)) continue;
    out.push(raw.length > 5 ? raw.slice(0, 5) : raw.replace(/s$/, ''));
  }
  return out;
}

/** Index of the one member `said` is about, or -1 when it is about none of
    them or about several at once (an overview sentence). */
export function memberSaid(names: readonly string[], said: string): number {
  const heard = new Set(walkWords(said));
  if (!heard.size) return -1;
  // A word every member shares ("phase" in Prophase, Metaphase...) picks nobody.
  const counts = new Map<string, number>();
  const words = names.map((n) => [...new Set(walkWords(n))]);
  for (const ws of words) for (const w of ws) counts.set(w, (counts.get(w) ?? 0) + 1);
  let best = -1;
  let bestScore = 0;
  let tied = false;
  words.forEach((ws, i) => {
    const own = ws.filter((w) => (counts.get(w) ?? 0) === 1);
    if (!own.length) return;
    const score = own.filter((w) => heard.has(w)).length / own.length;
    if (score > bestScore + 1e-9) { best = i; bestScore = score; tied = false; }
    else if (score > 0 && Math.abs(score - bestScore) < 1e-9) tied = true;
  });
  return bestScore >= 0.5 && !tied ? best : -1;
}

/* ── The rig ───────────────────────────────────────────────────────────── */

export interface WalkInput {
  kind: string;
  width: number;
  height: number;
  items: DrawCommand[];
  /** Member names in teaching order; member i is tagged `walk: "m<i>"`. */
  names: readonly string[];
  /** A roadmap: the light stays on this member ("you are here") whatever is
      being said, instead of following the narration. */
  focus?: number;
}

export interface Walk {
  items: DrawCommand[];
  rig: Rig;
}

/**
 * The diagram's items with a walk rig stamped on the tagged ones, or null
 * when there is nothing to walk (fewer than two members drawn).
 */
export function buildWalk(input: WalkInput): Walk | null {
  const names = input.names.slice(0, MOST_MEMBERS);
  const n = names.length;
  if (n < 2) return null;

  // Centre of each member, from what was actually drawn for it.
  const boxes: ({ x0: number; y0: number; x1: number; y1: number } | null)[] = names.map(() => null);
  for (const item of input.items) {
    const tag = item.walk;
    if (!tag || tag[0] !== 'm') continue;
    const i = Number(tag.slice(1));
    if (!Number.isInteger(i) || i < 0 || i >= n) continue;
    const b = itemBBox(item);
    if (!b) continue;
    const have = boxes[i];
    boxes[i] = have
      ? { x0: Math.min(have.x0, b.x0), y0: Math.min(have.y0, b.y0), x1: Math.max(have.x1, b.x1), y1: Math.max(have.y1, b.y1) }
      : { ...b };
  }
  const centres = boxes.map((b): [number, number] | null => (b ? [r3((b.x0 + b.x1) / 2), r3((b.y0 + b.y1) / 2)] : null));
  if (centres.filter(Boolean).length < 2) return null;

  const name = `walk_${hash(JSON.stringify([input.kind, names, input.width, input.height, input.items.length, input.focus ?? -1]))}`;
  const period = n * MEMBER_SECONDS + ALL_SECONDS;
  const starts = names.map((_n, i) => (i * MEMBER_SECONDS) / period);
  starts.push((n * MEMBER_SECONDS) / period);       // the "all" window

  const states: Record<string, RigState> = {};
  names.forEach((_n, i) => {
    const from = starts[i];
    const to = starts[i + 1];
    states[`step_${i + 1}`] = { from, to, key: from + (to - from) * 0.6 };
  });
  states.all = { from: starts[n], to: 1, key: starts[n] + (1 - starts[n]) * 0.6 };

  /** How lit member j is once window w has settled (w === n: everything). */
  const lit = (w: number, j: number) => (w === n || w === j ? 1 : 0);
  const dim = (w: number) => (w === n ? 0 : 1);
  const on = (w: number, j: number) => (w === j ? 1 : 0);

  const pose = (phase: number): RigPose => {
    const p = phase - Math.floor(phase);
    let w = n;
    while (w > 0 && starts[w] > p) w -= 1;
    const end = w === n ? 1 : starts[w + 1];
    const t = (p - starts[w]) / (end - starts[w]);
    const u = ease(t / CHANGE);
    const before = w === 0 ? n : w - 1;
    const dimmed = dim(before) + (dim(w) - dim(before)) * u;
    const out: RigPose = {};
    for (let j = 0; j < n; j++) {
      const l = lit(before, j) + (lit(w, j) - lit(before, j)) * u;
      const opacity = r3(1 - dimmed * (1 - l) * (1 - DIM));
      // Only the member the light is ON grows; with everything lit nothing does.
      const lifted = on(before, j) + (on(w, j) - on(before, j)) * u;
      const bump = w === j ? 0.04 * Math.sin(Math.PI * Math.min(1, t / 0.45)) : 0;
      const scale = r3(1 + LIFT * lifted + bump);
      const c = centres[j];
      const part: PartPose = { opacity };
      if (c && scale !== 1) { part.sx = scale; part.sy = scale; part.ox = c[0]; part.oy = c[1]; }
      out[`m${j}`] = part;
      out[`c${j}`] = { opacity };
    }
    return out;
  };

  /** A step's narration picks the member; the step that draws the diagram
      walks all of them while the teacher introduces it. */
  const focus = input.focus;
  const follow = (steps: readonly LessonStep[], rigStep: number, current: number): ResolvedDirective => {
    if (focus !== undefined && focus >= 0 && focus < n && centres[focus]) return { mode: 'play', state: `step_${focus + 1}` };
    const said = String(steps[current]?.narration ?? '');
    const i = memberSaid(names, said);
    if (i >= 0 && centres[i]) return { mode: 'play', state: `step_${i + 1}` };
    return current <= rigStep ? { mode: 'cycle', state: null } : { mode: 'play', state: 'all' };
  };

  // The members are drawn in one after another; by two thirds of the ramp
  // most stand, and the teacher's sentence about them is already half said.
  const rig: Rig = { name, period, states, pose, anchorParts: {}, follow, reversible: true, playFarSeconds: 1.6, startsAt: 0.65 };
  registerRig(rig);

  const items = input.items.map((item): DrawCommand => {
    const tag = item.walk;
    if (!tag) return item;
    const i = Number(tag.slice(1));
    if ((tag[0] !== 'm' && tag[0] !== 'c') || !Number.isInteger(i) || i < 0 || i >= n) return item;
    return { ...item, anim: { rig: name, part: tag } };
  });
  return { items, rig };
}
