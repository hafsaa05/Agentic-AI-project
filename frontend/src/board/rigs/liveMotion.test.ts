import { describe, expect, it } from 'vitest';
import type { DiagramBlock, DrawCommand } from '../../types/lesson';
import { compileFigure } from '../diagrams/compileFigure';
import { posePoint } from './motion';
import { compileMotion, fitMotion, motionEscapes, repairMotion, validateMotion, type MotionSpec } from './motionSpec';
import { liveFigure } from './liveMotion';
import { lookupRig } from './rigIndex';

const line = (x1: number, y1: number, x2: number, y2: number, part?: string): DrawCommand =>
  ({ type: 'line', x1, y1, x2, y2, stroke: 'ink', strokeWidth: 2, ...(part ? { part } : {}) });
const circle = (cx: number, cy: number, r: number, part?: string): DrawCommand =>
  ({ type: 'circle', cx, cy, r, stroke: 'ink', fill: 'none', strokeWidth: 2, ...(part ? { part } : {}) });
const rect = (x: number, y: number, w: number, h: number, part?: string): DrawCommand =>
  ({ type: 'rect', x, y, w, h, stroke: 'ink', fill: 'none', strokeWidth: 2, ...(part ? { part } : {}) });

const BOX = { width: 300, height: 300, anchors: {} };

/** A crank, a piston and the rod between them: the engine in the promo video,
    written the way a lesson model would write it. */
const ENGINE_ITEMS: DrawCommand[] = [
  rect(110, 20, 80, 150),                 // 0 cylinder (frame)
  rect(114, 60, 72, 40, 'piston'),        // 1
  circle(150, 230, 40),                   // 2 crank circle (frame)
  circle(150, 200, 5, 'crank'),           // 3 crank pin, at the top of its circle
  line(150, 200, 150, 90, 'rod'),         // 4 pin -> piston
];
const ENGINE_MOTION: MotionSpec = {
  period: 4,
  motions: [
    { part: 'crank', type: 'rotate', pivot: [150, 230] },
    { part: 'piston', type: 'slide', by: [0, 60] },
    { part: 'rod', type: 'link', from: 'crank', to: 'piston' },
  ],
};
const partsOf = (items: DrawCommand[]) => {
  const out: Record<string, number[]> = {};
  items.forEach((it, i) => { if (it.part) (out[it.part] ??= []).push(i); });
  return out;
};

describe('travel', () => {
  const items = [circle(40, 200, 8, 'ball')];
  const spec = (path: [number, number][]): MotionSpec => ({
    parts: { ball: [0] }, motions: [{ part: 'ball', type: 'travel', path }],
  });

  it('carries the part along an open path, forwards only, fading at the ends', () => {
    const { rig } = compileMotion('t_open', items, spec([[40, 200], [150, 60], [260, 200]]), BOX);
    const at = (phase: number) => posePoint(rig.pose(phase).ball, 40, 200);
    expect(at(0)).toEqual([40, 200]);
    const mid = at(0.5);
    expect(mid[0]).toBeCloseTo(150, 0);
    expect(mid[1]).toBeLessThan(80);
    // Never runs backwards: x only grows across the cycle.
    let last = -Infinity;
    for (let k = 0; k < 40; k++) {
      const [x] = at(k / 40);
      expect(x).toBeGreaterThanOrEqual(last - 1e-6);
      last = x;
    }
    expect(rig.pose(0).ball.opacity).toBe(0);
    expect(rig.pose(0.5).ball.opacity).toBe(1);
    expect(rig.pose(0.999).ball.opacity).toBeLessThan(0.05);
  });

  it('loops a closed path with no seam and no fade', () => {
    const { rig } = compileMotion('t_loop', items, spec([[40, 200], [150, 60], [260, 200], [150, 280], [40, 200]]), BOX);
    const a = posePoint(rig.pose(0.999).ball, 40, 200);
    expect(Math.hypot(a[0] - 40, a[1] - 200)).toBeLessThan(3);
    expect(rig.pose(0).ball.opacity).toBeUndefined();
  });

  it('is rejected with a readable reason when the path is unusable', () => {
    const ctx = { width: 300, height: 300, itemCount: 1, parts: { ball: [0] }, anchors: {} };
    expect(validateMotion(spec([[40, 200]]), ctx).join(' ')).toMatch(/2-24 points/);
    expect(validateMotion(spec([[40, 200], [900, 200]]), ctx).join(' ')).toMatch(/leaves the/);
  });

  it('is dropped by fitMotion when it would carry the part out of the box', () => {
    // The path stays inside, but the ball is drawn far from path[0].
    const far = [circle(280, 280, 12, 'ball')];
    const fitted = fitMotion('t_far', far, spec([[40, 200], [150, 290], [290, 290]]), BOX);
    expect(fitted.spec.motions).toHaveLength(0);
  });
});

describe('link', () => {
  it('keeps both ends of the rod pinned to the parts they ride on', () => {
    const { rig } = compileMotion('l_engine', ENGINE_ITEMS, { ...ENGINE_MOTION, parts: partsOf(ENGINE_ITEMS) }, BOX);
    for (const phase of [0, 0.13, 0.25, 0.5, 0.77]) {
      const pose = rig.pose(phase);
      const pin = posePoint(pose.crank, 150, 200);
      const wrist = posePoint(pose.piston, 150, 90);
      const a = posePoint(pose.rod, 150, 200);
      const b = posePoint(pose.rod, 150, 90);
      expect(Math.hypot(a[0] - pin[0], a[1] - pin[1])).toBeLessThan(0.01);
      expect(Math.hypot(b[0] - wrist[0], b[1] - wrist[1])).toBeLessThan(0.01);
    }
    // At rest the rod is exactly as drawn.
    const rest = rig.pose(0).rod;
    expect(posePoint(rest, 150, 145)).toEqual([150, 145]);
  });

  it('takes its ends from its own line, so a model need not repeat them', () => {
    const repaired = repairMotion(ENGINE_MOTION, ENGINE_ITEMS, partsOf(ENGINE_ITEMS));
    const link = repaired.spec.motions.find((m) => m.type === 'link');
    expect(link?.a).toEqual([150, 200]);
    expect(link?.b).toEqual([150, 90]);
  });

  it('stretches a spring along its axis only, with one end on the frame', () => {
    const items = [line(20, 100, 120, 100, 'spring'), rect(120, 80, 40, 40, 'block')];
    const { rig } = compileMotion('l_spring', items, {
      parts: partsOf(items),
      motions: [
        { part: 'block', type: 'slide', by: [60, 0] },
        { part: 'spring', type: 'link', to: 'block' },
      ],
    }, BOX);
    const pose = rig.pose(0.5).spring;
    expect(pose.sx).toBeCloseTo(1.6, 5);
    expect(pose.sy).toBe(1);
    expect(posePoint(pose, 20, 100)).toEqual([20, 100]);
    expect(posePoint(pose, 120, 100)[0]).toBeCloseTo(180, 5);
  });

  it('cannot be pinned to itself, to nothing, or to another link', () => {
    const ctx = { width: 300, height: 300, itemCount: 5, parts: partsOf(ENGINE_ITEMS), anchors: {} };
    const ends = { a: [150, 200] as [number, number], b: [150, 90] as [number, number] };
    const bad = (m: MotionSpec['motions']) => validateMotion({ motions: m }, ctx).join(' ');
    expect(bad([{ part: 'rod', type: 'link', ...ends }])).toMatch(/needs from and\/or to/);
    expect(bad([{ part: 'rod', type: 'link', from: 'rod', ...ends }])).toMatch(/pinned to itself/);
    expect(bad([
      { part: 'rod', type: 'link', from: 'crank', ...ends },
      { part: 'crank', type: 'link', from: 'piston', ...ends },
    ])).toMatch(/itself a link/);
  });

  it('is dropped by repair when the parts it follows do not move', () => {
    const repaired = repairMotion(
      { motions: [{ part: 'rod', type: 'link', from: 'crank', to: 'piston' }] },
      ENGINE_ITEMS, partsOf(ENGINE_ITEMS),
    );
    expect(repaired.spec.motions).toHaveLength(0);
  });
});

describe('a figure the lesson model drew itself', () => {
  const block = (motion: unknown, items = ENGINE_ITEMS): DiagramBlock => ({
    block: 'diagram', kind: 'figure', placement: 'full', width: 300, height: 300,
    items: items.map((it) => ({ ...it })),
    labels: [{ text: 'Piston', x: 150, y: 80 }, { text: 'Cylinder', x: 112, y: 30 }],
    motion,
  });

  it('moves: its parts are tagged for a rig the animator can find', () => {
    const compiled = compileFigure(block(ENGINE_MOTION))!;
    const moving = compiled.items.filter((it) => it.anim && !it.anim.follow);
    const rigName = moving[0].anim!.rig;
    expect(rigName).toMatch(/^live_/);
    expect(new Set(moving.map((it) => it.anim!.part))).toEqual(new Set(['piston', 'crank', 'rod', 'piston']));
    const rig = lookupRig(rigName)!;
    expect(rig.period).toBe(4);
    expect(motionEscapes({ width: 300, height: 300, build: () => compiled.items.filter((it) => it.type !== 'text'), rig })).toEqual([]);
  });

  it('lets a label on a moving part follow it', () => {
    const compiled = compileFigure(block(ENGINE_MOTION))!;
    const leaders = compiled.items.filter((it) => it.anim?.follow === 'end');
    expect(leaders).toHaveLength(1);
    expect(leaders[0].anim!.part).toBe('piston');
  });

  it('gives the same figure the same rig on every render, and one copy of its labels', () => {
    const b = block(ENGINE_MOTION);
    const first = compileFigure(b)!;
    const second = compileFigure(b)!;
    expect(second.items).toHaveLength(first.items.length);
    expect(second.items.find((it) => it.anim)!.anim!.rig).toBe(first.items.find((it) => it.anim)!.anim!.rig);
  });

  it('shrinks an over-eager motion instead of losing it', () => {
    const live = liveFigure(block({ motions: [{ part: 'piston', type: 'slide', by: [0, 130] }] }), {})!;
    expect(motionEscapes({ width: 300, height: 300, build: () => live.items, rig: live.rig })).toEqual([]);
    expect(Math.abs(posePoint(live.rig.pose(0.5).piston, 150, 80)[1] - 80)).toBeGreaterThan(10);
  });

  it.each([
    ['nonsense', 'spin it'],
    ['no motions', { motions: [] }],
    ['unknown part', { motions: [{ part: 'ghost', type: 'rotate', pivot: [10, 10] }] }],
    ['unknown type', { motions: [{ part: 'piston', type: 'explode' }] }],
    ['missing numbers', { motions: [{ part: 'piston', type: 'slide' }] }],
  ])('stays a still figure when the motion is unusable: %s', (_name, motion) => {
    const compiled = compileFigure(block(motion))!;
    expect(compiled.items.some((it) => it.anim)).toBe(false);
    expect(compiled.items.filter((it) => it.type !== 'text').length).toBeGreaterThanOrEqual(ENGINE_ITEMS.length);
  });

  it('never moves a stock glyph with motion from the wire', () => {
    const b = { ...block(ENGINE_MOTION), glyph: 'pendulum' };
    const compiled = compileFigure(b)!;
    expect(compiled.items.some((it) => it.anim?.rig.startsWith('live_'))).toBe(false);
  });
});
