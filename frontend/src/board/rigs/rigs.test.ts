import { readFileSync } from 'node:fs';

import { describe, expect, it } from 'vitest';
import type { DiagramBlock, DrawCommand, LessonStep } from '../../types/lesson';
import { compileFigure } from '../diagrams/compileFigure';
import { OFFERED, REGISTRY } from '../glyphs/registry';
import { normalizeDirective, resolveDirective } from './directive';
import {
  advancePhase, crankSlider, FOCUS_FAST, FOCUS_SLOW, posePoint, poseTransform, resolveState, stateAt, wrap01,
} from './motion';
import type { PartPose, Rig } from './types';
import { applyPose } from './useRigAnimator';
import { motionEscapes } from './motionSpec';
import { lookupRig } from './rigIndex';

const engine = REGISTRY.four_stroke_engine;
const rig = engine.rig as Rig;

/** Every glyph that moves — the generic checks below run on each. */
const RIGS = Object.entries(REGISTRY).filter(([, g]) => g.rig);

const SAMPLES = Array.from({ length: 721 }, (_, i) => i / 720);

describe('crankSlider', () => {
  const [cx, cy, r, l] = [110, 214, 22, 80];

  it('puts the piston at top dead centre at 0° and bottom dead centre at 180°', () => {
    expect(crankSlider(cx, cy, r, l, 0).wristY).toBeCloseTo(cy - (r + l), 9);
    expect(crankSlider(cx, cy, r, l, Math.PI).wristY).toBeCloseTo(cy - (l - r), 9);
    expect(crankSlider(cx, cy, r, l, 0).rodDeg).toBeCloseTo(0, 9);
  });

  it('never stretches the connecting rod', () => {
    for (const p of SAMPLES) {
      const k = crankSlider(cx, cy, r, l, p * 2 * Math.PI);
      expect(Math.hypot(k.pinX - cx, k.pinY - k.wristY)).toBeCloseTo(l, 9);
    }
  });

  it('turns clockwise on screen: the pin swings right first', () => {
    expect(crankSlider(cx, cy, r, l, 0.3).pinX).toBeGreaterThan(cx);
  });
});

describe('pose algebra', () => {
  it('builds no transform for the rest pose', () => {
    expect(poseTransform({})).toBe('');
    expect(poseTransform({ tx: 0, ty: 0, rot: 0, sx: 1, sy: 1 })).toBe('');
  });

  it('maps points the same way the SVG transform does (scale, then rotate, then translate)', () => {
    const p: PartPose = { tx: 5, ty: -3, rot: 90, ox: 10, oy: 10 };
    const [x, y] = posePoint(p, 20, 10); // 10 right of the pivot
    expect(x).toBeCloseTo(15, 9); // rotated to 10 below the pivot, then moved
    expect(y).toBeCloseTo(17, 9);
    expect(poseTransform(p)).toBe('translate(5 -3) rotate(90 10 10)');
  });

  it('scales about the origin it is given', () => {
    const [x, y] = posePoint({ sx: 1, sy: 3, ox: 0, oy: 70 }, 50, 80);
    expect(x).toBe(50);
    expect(y).toBe(100);
  });

  it('wraps phases into [0, 1)', () => {
    expect(wrap01(1)).toBe(0);
    expect(wrap01(-0.25)).toBeCloseTo(0.75, 12);
    expect(wrap01(2.5)).toBeCloseTo(0.5, 12);
  });
});

describe.each(RIGS)('rig %s', (name, glyph) => {
  const r = glyph.rig as Rig;
  const items = glyph.build();
  const tagged = new Set(items.filter((i) => i.anim).map((i) => i.anim!.part));

  it('is registered under its own name', () => {
    expect(r.name).toBe(name);
    for (const i of items) if (i.anim) expect(i.anim.rig).toBe(name);
  });

  it('tiles the cycle with its states, each key inside its own window', () => {
    const windows = Object.values(r.states).sort((a, b) => a.from - b.from);
    if (!windows.length) return; // a plain loop has no stages to tile
    expect(windows[0].from).toBe(0);
    expect(windows[windows.length - 1].to).toBe(1);
    for (let i = 1; i < windows.length; i++) expect(windows[i].from).toBe(windows[i - 1].to);
    for (const [s, w] of Object.entries(r.states)) {
      expect(w.key, s).toBeGreaterThanOrEqual(w.from);
      expect(w.key, s).toBeLessThan(w.to);
      expect(stateAt(r, w.key)).toBe(s);
    }
  });

  it('only aliases to states it has', () => {
    for (const target of Object.values(r.stateAliases ?? {})) expect(r.states[target]).toBeDefined();
  });

  it('poses exactly the parts it tags', () => {
    const posed = new Set(Object.keys(r.pose(0.3)));
    expect([...posed].sort()).toEqual([...tagged].sort());
  });

  it('starts from the picture it builds: phase 0 is the rest pose', () => {
    if (name !== 'four_stroke_engine') return; // declarative rigs may stagger by offset
    for (const [part, p] of Object.entries(r.pose(0))) {
      expect(posePoint(p, 37, 91)[0], part).toBeCloseTo(37, 6);
      expect(posePoint(p, 37, 91)[1], part).toBeCloseTo(91, 6);
    }
  });

  it('points every moving anchor at a real anchor and a real part', () => {
    for (const [anchor, part] of Object.entries(r.anchorParts)) {
      expect(glyph.anchors[anchor], anchor).toBeDefined();
      expect(tagged.has(part), `${anchor} → ${part}`).toBe(true);
    }
  });

  it('is registered in the rig index, so the board can find it by name', () => {
    expect(lookupRig(name)).toBe(r);
  });

  it('keeps every moving part inside its box at every phase', () => {
    expect(motionEscapes(glyph, 96).slice(0, 5)).toEqual([]);
  });

  it('produces finite numbers at every phase', () => {
    for (const phase of SAMPLES) {
      for (const [part, p] of Object.entries(r.pose(phase))) {
        for (const [k, v] of Object.entries(p)) {
          if (typeof v === 'number') expect(Number.isFinite(v), `${part}.${k} at ${phase}`).toBe(true);
        }
      }
    }
  });
});

describe('four_stroke_engine mechanism', () => {
  /** Drawn scale over design units — the numbers below are design units. */
  const S = engine.width / 400;
  const items = engine.build();
  const rest = (part: string) => items.filter((i) => i.anim?.part === part);
  const pistonRect = rest('piston').find((i) => i.type === 'rect') as Extract<DrawCommand, { type: 'rect' }>;
  const rod = rest('rod')[0] as Extract<DrawCommand, { type: 'line' }>;
  const crankPin = rest('crank').find((i) => i.type === 'circle') as Extract<DrawCommand, { type: 'circle' }>;

  it('keeps the rod joined to the crank pin at every phase', () => {
    for (const phase of SAMPLES) {
      const pose = rig.pose(phase);
      const [rx, ry] = posePoint(pose.rod, rod.x2, rod.y2);
      const [cx, cy] = posePoint(pose.crank, crankPin.cx, crankPin.cy);
      expect(Math.hypot(rx - cx, ry - cy), `phase ${phase}`).toBeLessThan(1e-6);
    }
  });

  it('keeps the rod joined to the wrist pin, which rides with the piston', () => {
    for (const phase of SAMPLES) {
      const pose = rig.pose(phase);
      const [rx, ry] = posePoint(pose.rod, rod.x1, rod.y1);
      const [px, py] = posePoint(pose.piston, rod.x1, rod.y1);
      expect(Math.hypot(rx - px, ry - py)).toBeLessThan(1e-6);
    }
  });

  it('keeps the piston inside the cylinder and clear of open valves', () => {
    for (const phase of SAMPLES) {
      const pose = rig.pose(phase);
      const crown = pistonRect.y + (pose.piston.ty ?? 0);
      const skirt = crown + pistonRect.h;
      expect(crown).toBeGreaterThan(70 * S); // the head
      expect(skirt).toBeLessThanOrEqual(194 * S + 0.01); // the open end of the bore
      const valveHead = 68 * S + Math.max(pose.valve_in.ty ?? 0, pose.valve_ex.ty ?? 0);
      expect(valveHead, `phase ${phase}`).toBeLessThan(crown - 1);
    }
  });

  it('turns the crank twice per cycle and travels top-bottom-top-bottom-top', () => {
    expect(rig.pose(0.5).crank.rot).toBeCloseTo(360, 6);
    const ty = (p: number) => rig.pose(p).piston.ty ?? 0;
    expect(ty(0)).toBeCloseTo(0, 6);
    expect(ty(0.25)).toBeCloseTo(44 * S, 6); // stroke = 2 × crank radius
    expect(ty(0.5)).toBeCloseTo(0, 6);
    expect(ty(0.75)).toBeCloseTo(44 * S, 6);
  });

  it('opens each valve on its own stroke only, and fires on power', () => {
    const at = (p: number) => rig.pose(p);
    expect(at(0.125).valve_in.ty).toBeGreaterThan(5);
    expect(at(0.125).valve_ex.ty).toBe(0);
    expect(at(0.875).valve_ex.ty).toBeGreaterThan(5);
    expect(at(0.875).valve_in.ty).toBe(0);
    for (const p of [0.3, 0.45]) {
      expect(at(p).valve_in.ty).toBe(0);
      expect(at(p).valve_ex.ty).toBe(0);
    }
    expect(at(0.51).spark.opacity).toBeGreaterThan(0.5);
    expect(at(0.2).spark.opacity).toBe(0);
    expect(at(0.7).spark.opacity).toBe(0);
  });

  it('lights the stroke it is on and reads out the crank angle', () => {
    const p = rig.pose(rig.states.power.key);
    expect(p.stroke_2.opacity).toBe(1);
    expect(p.stroke_0.opacity).toBeLessThan(1);
    expect(p.selector.ty).toBeCloseTo(72 * S, 9);
    expect(rig.pose(0.25).readout.text).toBe('180°');
  });

  it('labels its moving parts with leaders that follow them', () => {
    const block: DiagramBlock = {
      block: 'diagram', placement: 'full', width: 0, height: 0, items: [], kind: 'figure',
      glyph: 'four_stroke_engine', labels: [{ text: 'Piston', part: 'piston' }, { text: 'Spark plug', part: 'spark_plug' }],
    };
    const compiled = compileFigure(block)!;
    const leaders = compiled.items.filter((i) => i.type === 'line' && i.strokeWidth === 1.25);
    const piston = leaders.find((i) => i.anim?.part === 'piston');
    expect(piston?.anim).toEqual({ rig: 'four_stroke_engine', part: 'piston', follow: 'end' });
    // The spark plug does not move, so its leader is plain.
    expect(leaders.filter((i) => !i.anim)).toHaveLength(1);
    const dots = compiled.items.filter((i) => i.type === 'circle' && i.r === 2 && i.anim);
    expect(dots.map((d) => d.anim!.part)).toEqual(['piston']);
  });
});

describe('state names', () => {
  it('accepts the names and phrasings a model writes', () => {
    expect(resolveState(rig, 'power')).toBe('power');
    expect(resolveState(rig, 'Power Stroke')).toBe('power');
    expect(resolveState(rig, 'compression-stroke')).toBe('compression');
    expect(resolveState(rig, 'ignition')).toBe('power');
    expect(resolveState(rig, 'suction')).toBe('intake');
  });

  it('refuses what it does not know', () => {
    expect(resolveState(rig, 'warp')).toBeNull();
    expect(resolveState(rig, '')).toBeNull();
    expect(resolveState(rig, 'stroke')).toBeNull();
    expect(resolveState(rig, 7)).toBeNull();
  });
});

describe('advancePhase', () => {
  const cycle = { mode: 'cycle' as const, state: null };

  it('runs one full cycle per period', () => {
    expect(advancePhase(rig, 0, rig.period / 4, cycle, false)).toBeCloseTo(0.25, 9);
    expect(advancePhase(rig, 0.9, rig.period / 5, cycle, false)).toBeCloseTo(0.1, 9);
  });

  it('lingers on the focused state and hurries through the rest', () => {
    const d = { mode: 'focus' as const, state: 'power' };
    const inside = advancePhase(rig, 0.6, 0.1, d, false) - 0.6;
    const outside = advancePhase(rig, 0.1, 0.1, d, false) - 0.1;
    expect(inside).toBeCloseTo((0.1 / rig.period) * FOCUS_SLOW, 9);
    expect(outside).toBeCloseTo((0.1 / rig.period) * FOCUS_FAST, 9);
  });

  it('holds by going FORWARD to the key frame, then stays there', () => {
    const d = { mode: 'hold' as const, state: 'intake' }; // key 0.125, behind 0.6
    let p = 0.6;
    let travelled = 0;
    for (let i = 0; i < 400; i++) {
      const next = advancePhase(rig, p, 1 / 60, d, false);
      travelled += wrap01(next - p);
      p = next;
    }
    expect(p).toBeCloseTo(0.125, 9);
    expect(travelled).toBeCloseTo(0.525, 6); // forward through the wrap, never back
    expect(advancePhase(rig, p, 1, d, false)).toBeCloseTo(0.125, 9);
  });

  it('freezes on hold without a state, and when no time passed', () => {
    expect(advancePhase(rig, 0.4, 1, { mode: 'hold', state: null }, false)).toBe(0.4);
    expect(advancePhase(rig, 0.4, 0, cycle, false)).toBe(0.4);
  });

  it('snaps to the key frame under reduced motion and otherwise stands still', () => {
    expect(advancePhase(rig, 0.1, 0.016, { mode: 'focus', state: 'exhaust' }, true)).toBe(0.875);
    expect(advancePhase(rig, 0.1, 0.016, cycle, true)).toBe(0.1);
  });
});

describe('directives', () => {
  const step = (scene: number, animate?: LessonStep['animate']): LessonStep => ({
    narration: '', draws: [], blocks: [], scene, scene_title: '', animate,
  });

  it('defaults to the whole cycle', () => {
    expect(normalizeDirective(rig, null)).toEqual({ mode: 'cycle', state: null });
    expect(normalizeDirective(rig, {})).toEqual({ mode: 'cycle', state: null });
  });

  it('focuses a named state unless told to hold', () => {
    expect(normalizeDirective(rig, { state: 'power' })).toEqual({ mode: 'focus', state: 'power' });
    expect(normalizeDirective(rig, { state: 'power', mode: 'hold' })).toEqual({ mode: 'hold', state: 'power' });
    expect(normalizeDirective(rig, { state: 'Power', mode: 'HOLD' as never })).toEqual({ mode: 'hold', state: 'power' });
  });

  it('degrades junk to the cycle rather than to stillness', () => {
    expect(normalizeDirective(rig, { state: 'warp' })).toEqual({ mode: 'cycle', state: null });
    expect(normalizeDirective(rig, { state: 'power', mode: 'spin' as never })).toEqual({ mode: 'focus', state: 'power' });
    expect(normalizeDirective(rig, { mode: 'focus' })).toEqual({ mode: 'cycle', state: null });
  });

  it('is sticky across steps, and the latest one wins', () => {
    const steps = [step(0), step(0, { state: 'intake' }), step(0), step(0, { state: 'power' }), step(0)];
    expect(resolveDirective(steps, 0, 0, rig)).toEqual({ mode: 'cycle', state: null });
    expect(resolveDirective(steps, 0, 2, rig)).toEqual({ mode: 'focus', state: 'intake' });
    expect(resolveDirective(steps, 0, 4, rig)).toEqual({ mode: 'focus', state: 'power' });
  });

  it('applies on the step that draws the figure', () => {
    const steps = [step(0, { state: 'compression', mode: 'hold' })];
    expect(resolveDirective(steps, 0, 0, rig)).toEqual({ mode: 'hold', state: 'compression' });
  });

  it('ignores steps from before the figure, and stops at the scene boundary', () => {
    const steps = [step(0, { state: 'exhaust' }), step(0), step(1, { state: 'power' })];
    expect(resolveDirective(steps, 1, 1, rig)).toEqual({ mode: 'cycle', state: null });
    expect(resolveDirective(steps, 1, 2, rig)).toEqual({ mode: 'cycle', state: null });
  });

  it('only obeys directives aimed at this rig', () => {
    const steps = [step(0, { glyph: 'heart', state: 'power' }), step(0, { glyph: 'petrol engine', state: 'exhaust' })];
    expect(resolveDirective(steps, 0, 0, rig)).toEqual({ mode: 'cycle', state: null });
    expect(resolveDirective(steps, 0, 1, rig)).toEqual({ mode: 'focus', state: 'exhaust' });
  });
});

/* applyPose against a hand-rolled DOM: no jsdom in this project, and the
   function only touches a handful of element APIs. */
describe('applyPose', () => {
  class El {
    attrs = new Map<string, string>();
    style: Record<string, string> = {};
    dataset: Record<string, string>;
    textContent = '';
    tagName: string;
    children: El[];
    constructor(tagName: string, data: Record<string, string> = {}, children: El[] = []) {
      this.tagName = tagName;
      this.dataset = data;
      this.children = children;
    }
    setAttribute(k: string, v: string) { this.attrs.set(k, v); }
    removeAttribute(k: string) { this.attrs.delete(k); }
    querySelector(sel: string) { return this.children.find((c) => c.tagName === sel) ?? null; }
    querySelectorAll(sel: string) {
      const tags = sel.split(',');
      return this.children.filter((c) => tags.includes(c.tagName));
    }
  }

  it('poses parts, stretches leaders, recolours, dashes and rewrites readouts', () => {
    const piston = new El('g', { part: 'piston' }, [new El('rect')]);
    const leader = new El('g', { part: 'piston', follow: 'end', x2: '80', y2: '120' }, [new El('line')]);
    const flow = new El('g', { part: 'flow_in' }, [new El('path')]);
    const readout = new El('g', { part: 'readout' }, [new El('text')]);
    const unknown = new El('g', { part: 'nope' }, [new El('rect')]);
    const all = [piston, leader, flow, readout, unknown];
    const root = { querySelectorAll: (sel: string) => (sel.includes('data-rig-inst="3:four_stroke_engine"') ? all : []) };

    const pose = rig.pose(0.1);
    applyPose(root as unknown as ParentNode, '3:four_stroke_engine', pose);

    expect(piston.attrs.get('transform')).toBe(poseTransform(pose.piston));
    expect(Number(leader.children[0].attrs.get('y2'))).toBeCloseTo(120 + (pose.piston.ty ?? 0), 2);
    expect(leader.children[0].attrs.get('x2')).toBe('80.00');
    expect(leader.attrs.has('transform')).toBe(false); // the label end never moves
    expect(flow.children[0].style.strokeDasharray).toBe('3 7');
    expect(Number(flow.style.opacity)).toBeGreaterThan(0);
    expect(readout.children[0].textContent).toBe(pose.readout.text);
    expect(unknown.attrs.size).toBe(0);
  });
});

/* The backend mirrors every rig's state names into the prompt, via this
   manifest (backend/tests/test_rigs.py checks the Python side against it). A
   state the prompt offers that the board lacks is silently ignored here, so
   drift has to fail a test instead. */
describe('rig manifest', () => {
  const manifest = JSON.parse(readFileSync(new URL('./manifest.json', import.meta.url), 'utf-8')) as Record<
    string, { states: string[]; aliases: Record<string, string> }
  >;

  // Only offered glyphs with named stages are in the manifest: a plain loop
  // has nothing for the prompt to point at.
  const STAGED = RIGS.filter(([n, g]) => n in OFFERED && Object.keys(g.rig!.states).length);

  it('lists exactly the staged rigs the board offers (regenerate: npm run glyphs:manifest)', () => {
    expect(Object.keys(manifest).sort()).toEqual(STAGED.map(([n]) => n).sort());
  });

  it.each(STAGED)('matches %s state for state, in cycle order', (name, glyph) => {
    const r = glyph.rig as Rig;
    const order = Object.entries(r.states).sort((a, b) => a[1].from - b[1].from).map(([s]) => s);
    expect(manifest[name].states).toEqual(order);
    expect(manifest[name].aliases).toEqual(r.stateAliases ?? {});
  });
});
