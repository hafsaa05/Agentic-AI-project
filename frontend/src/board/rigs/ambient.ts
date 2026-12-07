/* Ambient motion — conceptual pictures that stay alive after they are drawn.

   A walk (walk.ts) lights the member the teacher is talking about, then rests.
   That leaves a picture of a vaccine, a crowd or a cycle standing still for
   the rest of the scene. Ambient motion is the layer under it: each icon moves
   the way the thing it shows moves (a gear turns, a heart beats, a plant
   sways in the wind, a rocket lifts, a flame flickers, a virus wobbles), a
   crowd breathes, and dashes run along every arrow of a flow, a cycle, a tree
   or a story of pictures, so the direction of the idea is something the
   learner watches, not something they read.

   The compilers only DECLARE it: they tag a primitive with `amb: "a3"` and
   describe slot a3 (kind and pivot) in `CompiledDiagram.ambient`. Here that
   becomes a pure function of time on the diagram's rig, which the board's
   clock (useRigAnimator) writes onto an inner wrapper, so it composes with the
   walk's own lift and dimming instead of fighting it. Static consumers (the
   audit, bounds, the PDF) ignore it and see the diagram exactly as compiled.

   Amplitudes are small on purpose: a moving part never leaves its own disc,
   bubble or line, so nothing a compiler laid out can collide while it moves. */

import type { DrawCommand } from '../../types/lesson';
import type { ResolvedDirective } from './motion';
import { lookupRig, registerRig } from './rigIndex';
import type { PartPose, Rig, RigPose } from './types';

export type AmbientKind =
  | 'bob' | 'spin' | 'beat' | 'sway' | 'rise' | 'flicker' | 'wobble' | 'drift' | 'flip' | 'drip'
  | 'flow' | 'blink' | 'breathe';

export interface AmbientSlot {
  kind: AmbientKind;
  /** Pivot / centre of the moving thing, in the diagram's local units. */
  ox?: number;
  oy?: number;
  /** Size of the moving thing; amplitudes scale with it. */
  size?: number;
  /** Seconds the slot runs behind the first one, so a row of icons ripples. */
  delay?: number;
  /** With `blink`: seconds between this slot's turns (one cycle of the row). */
  every?: number;
}

const TAU = Math.PI * 2;
const r3 = (v: number) => Math.round(v * 1000) / 1000;

/* Which motion an icon gets, from the words in its name. Material names are
   descriptive ("local_fire_department", "rocket_launch", "monitor_heart"), so
   a handful of stems covers most of what a lesson draws; anything else bobs. */
const BY_WORD: [AmbientKind, string[]][] = [
  ['beat', ['heart', 'favorite', 'cardio', 'pulse', 'love', 'pump']],
  ['wobble', ['virus', 'corona', 'bug', 'bacteri', 'microb', 'germ', 'pest', 'cell', 'amoeba', 'pill', 'medic', 'vaccin', 'syringe']],
  ['spin', ['setting', 'gear', 'cog', 'sun', 'sunny', 'fan', 'cyclone', 'storm', 'tornado', 'autorenew', 'sync', 'refresh',
    'loop', 'recycl', 'atom', 'wheel', 'motor', 'engine', 'turbine', 'cached', 'replay', 'brightness', 'flare', 'radar', 'compass', 'galaxy']],
  ['sway', ['tree', 'park', 'forest', 'plant', 'leaf', 'eco', 'grass', 'florist', 'spa', 'agricult', 'grain', 'wheat',
    'seed', 'yard', 'nature', 'crop', 'flower', 'palm', 'bamboo', 'flag', 'grow']],
  ['rise', ['rocket', 'takeoff', 'balloon', 'cloud', 'smoke', 'steam', 'air', 'upload', 'trending', 'upward',
    'bubble', 'satellite', 'launch', 'growth', 'gas', 'heat', 'thermostat', 'hot']],
  ['flicker', ['fire', 'flame', 'whatshot', 'candle', 'lightbulb', 'bolt', 'flash', 'electric', 'power', 'spark',
    'star', 'light', 'lamp', 'energy', 'battery', 'idea', 'tips', 'explos', 'volcano', 'campaign', 'notification', 'alarm']],
  ['drift', ['car', 'bus', 'truck', 'train', 'ship', 'boat', 'sailing', 'bike', 'plane', 'flight', 'airplane', 'fish',
    'directions', 'shipping', 'delivery', 'transport', 'tram', 'subway', 'scooter', 'pets', 'bird', 'swim', 'walk', 'run', 'hiking']],
  ['flip', ['money', 'payment', 'coin', 'dollar', 'euro', 'currency', 'savings', 'paid', 'cash', 'bank', 'price', 'wallet', 'sell', 'shopping']],
  ['drip', ['water', 'drop', 'rain', 'shower', 'wave', 'ocean', 'sea', 'pool', 'liquid', 'ice', 'snow', 'tsunami', 'flood']],
  ['breathe', ['person', 'people', 'group', 'face', 'child', 'man', 'woman', 'family', 'doctor', 'teacher', 'soldier',
    'farmer', 'school', 'brain', 'psychology', 'lungs', 'globe', 'public', 'earth', 'planet', 'language', 'world']],
];

/** Does one word of an icon name match a stem? Short stems ("car", "sun")
    must match a whole word, so "business" is not a bus and "flight" is not a
    light; longer ones match a word's start ("lightbulb", "coronavirus"). */
function matches(word: string, stem: string): boolean {
  return word === stem || (stem.length >= 4 && word.startsWith(stem));
}

function motionOf(text: string | null | undefined): AmbientKind | null {
  const words = String(text ?? '').toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  for (const [kind, stems] of BY_WORD) {
    if (words.some((w) => stems.some((stem) => matches(w, stem)))) return kind;
  }
  return null;
}

/** The motion an icon should make: from its own name first, then from the
    words the model wrote for it (an icon the board could not resolve still
    moves like the thing it was meant to show), and otherwise a gentle bob. */
export function iconMotion(...names: (string | null | undefined)[]): AmbientKind {
  for (const name of names) {
    const kind = motionOf(name);
    if (kind) return kind;
  }
  return 'bob';
}

/** One slot's pose at `t` seconds. Pure, and the identity at t = 0 for every
    transform-based kind, so motion starts from the picture just drawn. */
export function ambientPose(slot: AmbientSlot, t: number): PartPose {
  const ox = slot.ox ?? 0;
  const oy = slot.oy ?? 0;
  const size = slot.size ?? 60;
  const tt = Math.max(0, t - (slot.delay ?? 0));
  const ease = Math.min(1, tt / 0.6);           // fade the motion in, never snap
  const wave = (period: number) => Math.sin((TAU * tt) / period);
  switch (slot.kind) {
    case 'spin':
      return { rot: r3(((tt * 360) / 7) % 360), ox, oy };
    case 'beat': {
      // lub-dub: two quick swells, then a rest.
      const u = (tt % 1.1) / 1.1;
      const bump = (c: number, w: number) => Math.max(0, 1 - Math.abs(u - c) / w);
      const s = 1 + ease * (0.12 * bump(0.12, 0.1) + 0.07 * bump(0.34, 0.1));
      return { sx: r3(s), sy: r3(s), ox, oy };
    }
    case 'sway':
      return { rot: r3(ease * 7 * wave(3.2)), ox, oy: oy + size * 0.45 };
    case 'rise':
      return { ty: r3(-ease * size * 0.07 * (1 + wave(2.4)) / 2), tx: r3(ease * 0.8 * wave(0.37)), ox, oy };
    case 'flicker': {
      const f = 0.5 * wave(0.53) + 0.3 * wave(0.29) + 0.2 * wave(0.83);
      return { sx: r3(1 + ease * 0.03 * f), sy: r3(1 + ease * 0.08 * f), ox, oy: oy + size * 0.45, opacity: r3(1 - ease * 0.12 * (1 - f) / 2) };
    }
    case 'wobble':
      return { rot: r3(ease * 9 * wave(1.7)), sx: r3(1 + ease * 0.04 * wave(0.85)), sy: r3(1 - ease * 0.04 * wave(0.85)), ox, oy };
    case 'drift':
      return { tx: r3(ease * size * 0.08 * wave(3)), ty: r3(ease * 1.2 * wave(0.75)), ox, oy };
    case 'flip': {
      const c = Math.cos((TAU * tt) / 3.6);
      return { sx: r3(1 - ease * (1 - (0.25 + 0.75 * Math.abs(c)))), ox, oy };
    }
    case 'drip':
      return { ty: r3(ease * size * 0.05 * wave(1.9)), sy: r3(1 - ease * 0.04 * wave(1.9)), ox, oy };
    case 'breathe': {
      const s = 1 + ease * 0.035 * wave(3.4);
      return { sx: r3(s), sy: r3(s), ox, oy: oy + size * 0.45 };
    }
    case 'flow':
      // Dashes march from the start of the stroke to its end.
      return { dash: '9 7', dashOffset: r3(-((tt * 24) % 16)) };
    case 'blink': {
      const every = slot.every ?? 3;
      const u = (tt % every) / 0.9;
      const s = u < 1 ? 1 + 0.45 * Math.sin(Math.PI * u) : 1;
      return { sx: r3(s), sy: r3(s), ox, oy };
    }
    case 'bob':
    default:
      return { ty: r3(-ease * Math.max(2, size * 0.05) * wave(2.6)), ox, oy };
  }
}

function hash(text: string): string {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(36);
}

const STILL: ResolvedDirective = { mode: 'cycle', state: null };

/**
 * Put the declared ambient slots onto the items' rig. Items that already
 * belong to a rig (a walk) keep it and gain an inner `amb` wrapper; the rest
 * join a small rig of their own that only has ambient motion. Returns the
 * items unchanged when nothing is declared.
 */
export function attachAmbient(
  kind: string, items: DrawCommand[], slots: Record<string, AmbientSlot> | undefined,
  width: number, height: number,
): DrawCommand[] {
  if (!slots || !Object.keys(slots).length || !items.some((it) => it.amb && slots[it.amb])) return items;
  const ambient = (t: number): RigPose => {
    const out: RigPose = {};
    for (const [slot, spec] of Object.entries(slots)) out[slot] = ambientPose(spec, t);
    return out;
  };
  const owners = new Set(items.map((it) => it.anim?.rig).filter((n): n is string => !!n));
  // The latest compile wins: a rig name is a hash of what it draws.
  for (const name of owners) {
    const rig = lookupRig(name);
    if (rig) rig.ambient = ambient;
  }
  // Primitives outside the walk (a timeline's spine) ride on the walk's rig
  // too, as a part it never poses; only a diagram with no rig gets its own.
  const host = [...owners].find((n) => lookupRig(n));
  const own = host ?? `amb_${hash(JSON.stringify([kind, width, height, items.length, slots]))}`;
  let needOwn = false;
  const out = items.map((it): DrawCommand => {
    if (!it.amb || !slots[it.amb]) return it;
    if (it.anim) {
      if (!lookupRig(it.anim.rig)) return it;
      return { ...it, anim: { ...it.anim, amb: it.amb } };
    }
    if (!host) needOwn = true;
    return { ...it, anim: { rig: own, part: '_', amb: it.amb } };
  });
  if (needOwn) {
    const rig: Rig = {
      name: own, period: 4, states: {}, pose: () => ({}), anchorParts: {},
      follow: () => STILL, startsAt: 0.9, ambient,
    };
    registerRig(rig);
  }
  return out;
}
