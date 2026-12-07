/* Traces — a dry run that plays on the board.

   A picture of an object (spec.ts) cannot show merge sort: nothing in an
   algorithm, a worked calculation or a data structure has an outline. What a
   teacher does instead is write VALUES in boxes and move them, one step at a
   time, saying what happened. That is a trace:

     items   boxes, nodes, pointers and notes, each holding text, on a grid
     links   lines between items (tree edges, list arrows) that follow them
     steps   each one says something and moves, marks, shows, hides or
             rewrites items

   The model supplies only that logic (backend/live_trace.py checks it); every
   coordinate, colour and timing is decided here. The result is an ordinary
   Glyph with a Rig, so the board draws, pauses and exports it like any other
   moving figure: one cycle of the rig is one full run through the steps. */

import type { DrawCommand } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import { INK, ROLES } from '../roles';
import { registerRig } from '../rigs/rigIndex';
import type { PartPose, Rig, RigPose, RigState } from '../rigs/types';
import type { Glyph } from './types';

export type TraceMark = 'plain' | 'compare' | 'active' | 'done' | 'wrong' | 'dim';
/** card: a box as wide as its words (an actor, a stage, a table entry in an explainer). */
export type TraceKind = 'cell' | 'node' | 'pointer' | 'note' | 'card';

export interface TraceItem {
  id: string;
  text: string;
  /** [column, row] on the grid; halves are allowed (a tree's centred parent). */
  at: [number, number];
  kind?: TraceKind;
  hidden?: boolean;
  mark?: TraceMark;
}

export interface TraceLink {
  from: string;
  to: string;
  arrow?: boolean;
  hidden?: boolean;
  /** Colour of the line itself (an edge looked at, taken into a tree, rejected). */
  mark?: TraceMark;
}

export interface TraceStep {
  say: string;
  move?: Record<string, [number, number]>;
  mark?: Record<string, TraceMark>;
  show?: string[];
  hide?: string[];
  set?: Record<string, string>;
  link?: [string, string][];
  unlink?: [string, string][];
  /** Recolour the lines between these items: [from, to, mark]. */
  tint?: [string, string, TraceMark][];
}

export interface TraceSpec {
  kind: 'trace';
  name: string;
  cols: number;
  rows: number;
  caption?: string;
  /** The lesson's teacher says each step aloud (one lesson step per step of
      the run, driven by a `play` directive). The board then does not write
      the sentence as well, and a step lasts only as long as its move: the
      voice, not the clock, decides when the next one starts. */
  narrated?: boolean;
  items: TraceItem[];
  links?: TraceLink[];
  steps: TraceStep[];
}

const MARGIN = 10;
const MAX_GRID_W = 600;
const MIN_W = 390;
const CAPTION_H = 50;
/** Room under a narrated run: only the step counter is written there. */
const COUNTER_H = 18;
/** Seconds a step of a narrated run takes: its move and a breath. */
const NARRATED_SECONDS = 1.25;
const NOTE_SIZE = 12.5;
const CARD_SIZE = 12.5;
/** Width of a card holding `text`: its words plus padding. */
const cardWidth = (text: string): number => measureTextWidth(text, CARD_SIZE, 600) + 22;
/** Height of a row of writing, as a share of a row of boxes. */
const NOTE_ROW = 0.56;
const PAPER = '#FFFDF7';
const MUTED = ROLES.muted.stroke;

/** stroke, fill of a box under each mark. */
const MARKS: Record<TraceMark, [string, string]> = {
  plain: [INK, PAPER],
  compare: [ROLES.energy.stroke, ROLES.energy.fill],
  active: [ROLES.water.stroke, ROLES.water.fill],
  done: [ROLES.plant.stroke, ROLES.plant.fill],
  wrong: [ROLES.heat.stroke, ROLES.heat.fill],
  dim: [MUTED, PAPER],
};
const DIM_OPACITY = 0.34;

/** Seconds: the opening frame, the moving part of a step, the fade at the end. */
const INTRO = 1.8;
const MOVE = 0.85;
const OUTRO = 0.35;

const isMark = (v: unknown): v is TraceMark => typeof v === 'string' && v in MARKS;
const num = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const slot = (v: unknown): v is [number, number] => Array.isArray(v) && v.length === 2 && v.every(num);
const r2 = (v: number) => Math.round(v * 100) / 100;

function hash(text: string): string {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(36);
}

function lerpColor(a: string, b: string, u: number): string {
  if (u <= 0 || a === b) return a;
  if (u >= 1) return b;
  const pa = parseInt(a.slice(1), 16);
  const pb = parseInt(b.slice(1), 16);
  const ch = (shift: number) => {
    const x = (pa >> shift) & 255;
    const y = (pb >> shift) & 255;
    return Math.round(x + (y - x) * u);
  };
  return `#${((1 << 24) | (ch(16) << 16) | (ch(8) << 8) | ch(0)).toString(16).slice(1)}`;
}

const ease = (u: number) => (u <= 0 ? 0 : u >= 1 ? 1 : u * u * (3 - 2 * u));

/** How long a step stays up: long enough to read what it says. */
export function stepSeconds(say: string): number {
  return Math.min(5.5, Math.max(2.3, 1.5 + say.length * 0.04));
}

/** Break a sentence into at most two lines that fit `width`. */
function wrap2(text: string, width: number, size: number): [string, string] {
  const words = text.split(/\s+/).filter(Boolean);
  const wide = (s: string) => measureTextWidth(s, size, 600);
  if (wide(words.join(' ')) <= width) return [words.join(' '), ''];
  // Two lines of about the same length read better than a line and an orphan.
  let even: [string, string] | null = null;
  let evenWidth = Infinity;
  for (let cut = 1; cut < words.length; cut++) {
    const a = words.slice(0, cut).join(' ');
    const b = words.slice(cut).join(' ');
    const w = Math.max(wide(a), wide(b));
    if (w <= width && w < evenWidth) { even = [a, b]; evenWidth = w; }
  }
  if (even) return even;
  let first = '';
  let i = 0;
  for (; i < words.length; i++) {
    const next = first ? `${first} ${words[i]}` : words[i];
    if (first && measureTextWidth(next, size, 600) > width) break;
    first = next;
  }
  let second = words.slice(i).join(' ');
  while (second && measureTextWidth(second, size, 600) > width && second.length > 4) {
    second = `${second.slice(0, -2).trimEnd()}…`.replace(/…+$/, '…');
  }
  return [first, second];
}

/** The largest caption size at which every sentence fits two lines whole.
 *  One size for the whole run: a caption that changes size per step jumps. */
function captionSize(texts: string[], width: number): number {
  const whole = (text: string, size: number) => {
    const [a, b] = wrap2(text, width, size);
    return `${a} ${b}`.trim() === text.split(/\s+/).filter(Boolean).join(' ');
  };
  for (const size of [13, 12.5, 12, 11.5, 11]) {
    if (texts.every((t) => whole(t, size))) return size;
  }
  return 11;
}

/** One item's state after a frame. */
interface ItemState {
  x: number;
  y: number;
  on: boolean;
  mark: TraceMark;
  text: string;
}

interface Frame {
  say: [string, string];
  seconds: number;
  items: ItemState[];
  links: boolean[];
  tints: TraceMark[];
}

/** A line's colour under a mark: grey when plain or out of play. */
const linkInk = (m: TraceMark): string => (m === 'plain' || m === 'dim' ? MUTED : MARKS[m][0]);

/** Compile a checked trace into a glyph whose rig plays the steps, or null. */
export function traceGlyph(raw: unknown): Glyph | null {
  const spec = raw as TraceSpec;
  if (!spec || spec.kind !== 'trace' || !Array.isArray(spec.items) || !Array.isArray(spec.steps)) return null;
  const items = spec.items.filter((it) => it && typeof it.id === 'string' && slot(it.at) && typeof it.text === 'string');
  const steps = spec.steps.filter((s) => s && typeof s === 'object');
  if (!items.length || !steps.length) return null;
  const index = new Map(items.map((it, i) => [it.id, i]));
  const links = (spec.links ?? []).filter((l) => l && index.has(l.from) && index.has(l.to) && l.from !== l.to);
  const linkAt = (a: string, b: string) => links.findIndex((l) => (l.from === a && l.to === b) || (l.from === b && l.to === a));

  /* ── Geometry ── */
  let cols = 1;
  let rows = 1;
  const reach = (at: [number, number]) => {
    cols = Math.max(cols, at[0] + 1);
    rows = Math.max(rows, at[1] + 1);
  };
  items.forEach((it) => reach(it.at));
  steps.forEach((s) => Object.values(s.move ?? {}).forEach((at) => { if (slot(at)) reach(at); }));
  cols = Math.min(cols, 24);
  rows = Math.min(rows, 14);

  const pitchX = Math.max(26, Math.min(58, MAX_GRID_W / cols));
  const cellW = pitchX - 8;
  const cellH = Math.min(38, Math.max(24, cellW * 0.9));
  const pitchY = cellH + 20;
  const gridW = cols * pitchX;
  // A note is centred on its slot and as wide as its text, so a long one in
  // an edge column would run off the board: the margins grow to hold it.
  let padL = MARGIN;
  let padR = MARGIN;
  {
    const where = new Map(items.map((it) => [it.id, it.at[0]]));
    const wide = (id: string, text: unknown) => {
      const it = items[index.get(id)!];
      if ((it.kind !== 'note' && it.kind !== 'card') || typeof text !== 'string') return;
      const half = it.kind === 'card' ? cardWidth(text) / 2 + 4 : measureTextWidth(text, NOTE_SIZE, 600) / 2 + 6;
      const x = (where.get(id)! + 0.5) * pitchX;
      padL = Math.max(padL, half - x);
      padR = Math.max(padR, x + half - gridW);
    };
    items.forEach((it) => wide(it.id, it.text));
    for (const s of steps) {
      for (const [id, at] of Object.entries(s.move ?? {})) if (index.has(id) && slot(at)) where.set(id, at[0]);
      for (const id of Object.keys(s.move ?? {})) if (index.has(id)) wide(id, items[index.get(id)!].text);
      for (const [id, text] of Object.entries(s.set ?? {})) if (index.has(id)) wide(id, text);
    }
  }
  const width = Math.max(MIN_W, gridW + padL + padR);
  const left = padL + (width - gridW - padL - padR) / 2;
  // A row that only ever holds lines of writing needs a line's height, not a
  // box's: worked maths is mostly such rows, and at full pitch it sprawls.
  const bands = Math.max(1, Math.ceil(rows - 1e-6));
  const boxed = new Array<boolean>(bands).fill(false);
  {
    const touch = (id: string, at: [number, number]) => {
      if (items[index.get(id)!].kind === 'note') return;
      for (let i = 0; i < bands; i++) if (Math.abs(at[1] - i) < 0.75) boxed[i] = true;
    };
    items.forEach((it) => touch(it.id, it.at));
    for (const s of steps) {
      for (const [id, at] of Object.entries(s.move ?? {})) if (index.has(id) && slot(at)) touch(id, at);
    }
  }
  const centres: number[] = [];
  let gridH = 0;
  for (let i = 0; i < bands; i++) {
    const h = boxed[i] ? pitchY : pitchY * NOTE_ROW;
    centres.push(gridH + h / 2);
    gridH += h;
  }
  const narrated = spec.narrated === true;
  const captionH = narrated ? COUNTER_H : CAPTION_H;
  const height = MARGIN + gridH + captionH;
  const px = (c: number) => left + (c + 0.5) * pitchX;
  const py = (r: number) => {
    const i = Math.min(bands - 1, Math.max(0, Math.floor(r)));
    const next = Math.min(bands - 1, i + 1);
    return MARGIN + centres[i] + (centres[next] - centres[i]) * Math.min(1, Math.max(0, r - i));
  };

  /* ── Frames: the state of everything after each step ── */
  const sayWidth = width - 24;
  const saySize = captionSize([spec.caption || 'Start', ...steps.map((s) => String(s.say ?? ''))], sayWidth);
  const state: ItemState[] = items.map((it) => ({
    x: px(it.at[0]), y: py(it.at[1]), on: !it.hidden, mark: isMark(it.mark) ? it.mark : 'plain', text: it.text,
  }));
  const linkOn = links.map((l) => !l.hidden);
  const linkTint = links.map((l): TraceMark => (isMark(l.mark) ? l.mark : 'plain'));
  const snapshot = (say: string, seconds: number): Frame => ({
    say: wrap2(say, sayWidth, saySize), seconds, items: state.map((s) => ({ ...s })), links: linkOn.slice(),
    tints: linkTint.slice(),
  });
  const frames: Frame[] = [snapshot(spec.caption || 'Start', INTRO)];
  for (const step of steps) {
    for (const [id, at] of Object.entries(step.move ?? {})) {
      const i = index.get(id);
      if (i !== undefined && slot(at)) { state[i].x = px(at[0]); state[i].y = py(at[1]); }
    }
    for (const [id, mark] of Object.entries(step.mark ?? {})) {
      const i = index.get(id);
      if (i !== undefined && isMark(mark)) state[i].mark = mark;
    }
    for (const [id, text] of Object.entries(step.set ?? {})) {
      const i = index.get(id);
      if (i !== undefined && typeof text === 'string') state[i].text = text;
    }
    for (const id of step.show ?? []) { const i = index.get(id); if (i !== undefined) state[i].on = true; }
    for (const id of step.hide ?? []) { const i = index.get(id); if (i !== undefined) state[i].on = false; }
    for (const pair of step.link ?? []) { const i = Array.isArray(pair) ? linkAt(pair[0], pair[1]) : -1; if (i >= 0) linkOn[i] = true; }
    for (const pair of step.unlink ?? []) { const i = Array.isArray(pair) ? linkAt(pair[0], pair[1]) : -1; if (i >= 0) linkOn[i] = false; }
    for (const t of step.tint ?? []) {
      const i = Array.isArray(t) && isMark(t[2]) ? linkAt(t[0], t[1]) : -1;
      if (i >= 0) linkTint[i] = t[2];
    }
    const say = typeof step.say === 'string' ? step.say : '';
    frames.push(snapshot(say, narrated ? NARRATED_SECONDS : stepSeconds(say)));
  }
  // The finished state stays up a little longer before the run starts again.
  frames[frames.length - 1].seconds += 1.6;
  if (narrated) frames[0].seconds = Math.min(frames[0].seconds, NARRATED_SECONDS);

  const period = frames.reduce((sum, f) => sum + f.seconds, 0);
  const starts: number[] = [];
  frames.reduce((t, f) => { starts.push(t); return t + f.seconds; }, 0);

  /* ── The picture at rest: frame 0 ── */
  const name = `trace_${hash(JSON.stringify(spec))}`;
  const cmds: DrawCommand[] = [];
  const anim = (part: string) => ({ rig: name, part });
  const kindOf = (i: number): TraceKind => items[i].kind ?? 'cell';
  const radius = Math.min(cellW, cellH) / 2;

  /* A note is a word ("NULL"): an arrow to it stops at the word's edge, not
     in the middle of its letters. */
  const noteHalf = items.map((it) => (it.kind === 'note' ? measureTextWidth(it.text, NOTE_SIZE, 600) / 2 + 4 : 0));
  /* A card is as wide as the longest text it will ever hold, and never
     narrower than a cell. */
  const cardW = items.map((it, i) => (it.kind === 'card'
    ? Math.max(cellW, ...frames.map((f) => cardWidth(f.items[i].text)))
    : 0));

  /** Half-extent of item i's outline along a direction, so links stop at it. */
  const inset = (i: number, dx: number, dy: number): number => {
    const k = kindOf(i);
    if (k === 'node') return radius + 1;
    const len = Math.hypot(dx, dy) || 1;
    const ux = Math.abs(dx / len);
    const uy = Math.abs(dy / len);
    const box = (w: number, h: number) => Math.min(ux > 1e-6 ? w / ux : Infinity, uy > 1e-6 ? h / uy : Infinity);
    if (k === 'note') return box(noteHalf[i], NOTE_SIZE * 0.7);
    if (k === 'card') return box(cardW[i] / 2, cellH / 2) + 1;
    if (k !== 'cell') return 9;
    return box(cellW / 2, cellH / 2) + 1;
  };
  const linkEnds = (l: TraceLink, at: (i: number) => [number, number]): [number, number, number, number] => {
    const a = index.get(l.from)!;
    const b = index.get(l.to)!;
    const [ax, ay] = at(a);
    const [bx, by] = at(b);
    const dx = bx - ax;
    const dy = by - ay;
    const len = Math.hypot(dx, dy);
    if (len < 1e-6) return [ax, ay, bx, by];
    const ia = Math.min(inset(a, dx, dy), len / 2);
    const ib = Math.min(inset(b, dx, dy) + (l.arrow ? 2 : 0), len / 2);
    return [ax + (dx / len) * ia, ay + (dy / len) * ia, bx - (dx / len) * ib, by - (dy / len) * ib];
  };

  const rest = frames[0];
  const restAt = (i: number): [number, number] => [rest.items[i].x, rest.items[i].y];
  const restLinks = links.map((l) => linkEnds(l, restAt));
  // A run that colours its edges (a spanning tree, shortest paths) draws them
  // a little heavier, so the colour reads.
  const tinted = frames.some((f) => f.tints.some((t) => t !== 'plain'));
  links.forEach((l, li) => {
    const [x1, y1, x2, y2] = restLinks[li];
    const ink = linkInk(rest.tints[li]);
    cmds.push({
      type: 'line', x1: r2(x1), y1: r2(y1), x2: r2(x2), y2: r2(y2), stroke: ink, strokeWidth: tinted ? 2.6 : 1.6,
      anim: anim(`link${li}`),
    });
    if (l.arrow) {
      // Drawn pointing right with its tip at the far end; the pose turns it.
      cmds.push({
        type: 'path', d: `M${r2(x2)} ${r2(y2)} L${r2(x2 - 8)} ${r2(y2 - 4)} L${r2(x2 - 8)} ${r2(y2 + 4)} Z`,
        stroke: ink, fill: ink, strokeWidth: 1, anim: anim(`head${li}`),
      });
    }
  });

  /* A box's text is sized once, for the longest value it will ever hold. */
  const longest = items.map((it, i) => frames.reduce((best, f) => (f.items[i].text.length > best.length ? f.items[i].text : best), it.text));
  const fontOf = (i: number): number => {
    const k = kindOf(i);
    if (k === 'note') return NOTE_SIZE;
    if (k === 'card') return CARD_SIZE;
    if (k === 'pointer') return 11.5;
    let size = Math.min(17, cellW * 0.44);
    const room = (k === 'node' ? radius * 2 : cellW) - 13;
    while (size > 8 && measureTextWidth(longest[i], size, 600) > room) size -= 0.5;
    return size;
  };

  items.forEach((it, i) => {
    const { x, y } = rest.items[i];
    const k = kindOf(i);
    const [stroke, fill] = MARKS[rest.items[i].mark];
    const size = fontOf(i);
    if (k === 'cell' || k === 'card') {
      const w = k === 'card' ? cardW[i] : cellW;
      cmds.push({
        type: 'rect', x: r2(x - w / 2), y: r2(y - cellH / 2), w: r2(w), h: r2(cellH), rx: k === 'card' ? 9 : 6,
        stroke, fill, strokeWidth: 1.8, anim: anim(`i:${it.id}`),
      });
    } else if (k === 'node') {
      cmds.push({ type: 'circle', cx: r2(x), cy: r2(y), r: r2(radius), stroke, fill, strokeWidth: 1.8, anim: anim(`i:${it.id}`) });
    } else if (k === 'pointer') {
      const top = y - cellH / 2 - 4;
      cmds.push({
        type: 'path', d: `M${r2(x)} ${r2(top)} L${r2(x - 6)} ${r2(top + 10)} L${r2(x + 6)} ${r2(top + 10)} Z`,
        stroke: ROLES.highlight.stroke, fill: ROLES.highlight.stroke, strokeWidth: 1, anim: anim(`i:${it.id}~p`),
      });
    }
    cmds.push({
      type: 'text', x: r2(x), y: r2(k === 'pointer' ? y - cellH / 2 + 20 : y + size * 0.36),
      content: rest.items[i].text, color: k === 'pointer' ? ROLES.highlight.stroke : INK, fontSize: size, anchor: 'middle',
      anim: anim(`i:${it.id}~t`),
    });
  });

  const sayY = height - CAPTION_H + 22;
  if (!narrated) {
    cmds.push(
      { type: 'text', x: r2(width / 2), y: r2(sayY), content: rest.say[0], color: INK, fontSize: saySize, anchor: 'middle', anim: anim('say1') },
      { type: 'text', x: r2(width / 2), y: r2(sayY + 17), content: rest.say[1], color: INK, fontSize: saySize, anchor: 'middle', anim: anim('say2') },
    );
  }
  cmds.push(
    { type: 'text', x: r2(width - 8), y: r2(height - 4), content: `0 / ${steps.length}`, color: MUTED, fontSize: 9.5, anchor: 'end', anim: anim('count') },
  );

  /* ── The rig: phase -> pose of every part ── */
  const pose = (phase: number): RigPose => {
    const t = (phase - Math.floor(phase)) * period;
    let k = frames.length - 1;
    while (k > 0 && starts[k] > t) k -= 1;
    const cur = frames[k];
    const prev = frames[Math.max(0, k - 1)];
    const u = ease((t - starts[k]) / MOVE);
    // Fade out before the run wraps, so nothing teleports home in full view.
    const fade = Math.min(1, Math.max(0, (period - t) / OUTRO));
    const out: RigPose = {};
    const at: [number, number][] = [];
    const shown: number[] = [];

    items.forEach((it, i) => {
      const a = prev.items[i];
      const b = cur.items[i];
      const x = a.x + (b.x - a.x) * u;
      let y = a.y + (b.y - a.y) * u;
      // Two boxes trading places in one row pass over and under each other.
      if (Math.abs(b.y - a.y) < 0.5 && Math.abs(b.x - a.x) > 1) {
        y += Math.sin(Math.PI * u) * pitchY * 0.3 * (b.x > a.x ? -1 : 1);
      }
      at.push([x, y]);
      const dimA = a.mark === 'dim' ? DIM_OPACITY : 1;
      const dimB = b.mark === 'dim' ? DIM_OPACITY : 1;
      const visible = ((a.on ? 1 : 0) + ((b.on ? 1 : 0) - (a.on ? 1 : 0)) * u);
      shown.push(visible);
      const opacity = visible * (dimA + (dimB - dimA) * u) * fade;
      const tx = r2(x - rest.items[i].x);
      const ty = r2(y - rest.items[i].y);
      const k2 = kindOf(i);
      const [s0, f0] = MARKS[a.mark];
      const [s1, f1] = MARKS[b.mark];
      if (k2 === 'cell' || k2 === 'node' || k2 === 'card') {
        out[`i:${it.id}`] = { tx, ty, opacity, stroke: lerpColor(s0, s1, u), fill: lerpColor(f0, f1, u) };
        out[`i:${it.id}~t`] = { tx, ty, opacity, text: u < 0.5 ? a.text : b.text };
      } else if (k2 === 'pointer') {
        out[`i:${it.id}~p`] = { tx, ty, opacity };
        out[`i:${it.id}~t`] = { tx, ty, opacity, text: u < 0.5 ? a.text : b.text };
      } else {
        const ink = (m: TraceMark) => (m === 'plain' || m === 'dim' ? INK : MARKS[m][0]);
        out[`i:${it.id}~t`] = { tx, ty, opacity, text: u < 0.5 ? a.text : b.text, fill: lerpColor(ink(a.mark), ink(b.mark), u) };
      }
    });

    links.forEach((l, li) => {
      const ends = linkEnds(l, (i) => at[i]);
      const on = (prev.links[li] ? 1 : 0) + ((cur.links[li] ? 1 : 0) - (prev.links[li] ? 1 : 0)) * u;
      const dimA = prev.tints[li] === 'dim' ? DIM_OPACITY : 1;
      const dimB = cur.tints[li] === 'dim' ? DIM_OPACITY : 1;
      const opacity = on * Math.min(shown[index.get(l.from)!], shown[index.get(l.to)!]) * fade * (dimA + (dimB - dimA) * u);
      const stroke = lerpColor(linkInk(prev.tints[li]), linkInk(cur.tints[li]), u);
      out[`link${li}`] = { line: [r2(ends[0]), r2(ends[1]), r2(ends[2]), r2(ends[3])], opacity, stroke };
      if (l.arrow) {
        const r0 = restLinks[li];
        out[`head${li}`] = {
          tx: r2(ends[2] - r0[2]), ty: r2(ends[3] - r0[3]),
          rot: r2((Math.atan2(ends[3] - ends[1], ends[2] - ends[0]) * 180) / Math.PI),
          ox: r2(r0[2]), oy: r2(r0[3]), opacity, stroke, fill: stroke,
        };
      }
    });

    const said: PartPose = { opacity: Math.min(1, 0.15 + u * 1.2) * fade };
    out.say1 = { ...said, text: cur.say[0] };
    out.say2 = { ...said, text: cur.say[1] };
    out.count = { text: `${k} / ${steps.length}`, opacity: fade };
    return out;
  };

  const states: Record<string, RigState> = {};
  frames.forEach((_frame, k) => {
    const from = starts[k] / period;
    const to = k === frames.length - 1 ? 1 : starts[k + 1] / period;
    // A narrated run waits at its key frame for the voice, so the key sits
    // just after the move: the next step then starts moving almost at once.
    const key = narrated ? Math.min(from + (to - from) * 0.9, from + (MOVE + 0.1) / period) : from + (to - from) * 0.6;
    states[`step_${k}`] = { from, to, key };
  });

  // A narrated run must never trail the voice: it starts almost at once, and
  // more than a step behind (a line shorter than its move) it skips ahead.
  const rig: Rig = narrated
    ? { name, period, states, pose, anchorParts: {}, poseAtRest: true, startsAt: 0.12, playFarSeconds: 1.6 }
    : { name, period, states, pose, anchorParts: {}, poseAtRest: true };
  registerRig(rig);
  return { width: r2(width), height: r2(height), anchors: {}, defaults: [], rig, build: () => cmds.slice() };
}
