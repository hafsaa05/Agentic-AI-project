import { describe, expect, it } from 'vitest';
import type { DrawCommand } from '../../types/lesson';
import { compileFigure } from '../diagrams/compileFigure';
import { runtimeGlyph } from '../glyphs/runtime';
import { specToGlyph, type GlyphSpec } from '../glyphs/spec';
import { posePoint } from './motion';
import { compileMotion, motionEscapes, partsFromShapes, validateMotion, type MotionSpec } from './motionSpec';
import { lookupRig } from './rigIndex';

/** A pendulum-and-wheel test glyph, written the way the synthesiser writes one. */
const SPEC: GlyphSpec = {
  name: 'test_clockwork',
  width: 300,
  height: 220,
  defaults: ['wheel', 'bob', 'frame'],
  anchors: { wheel: [80, 80], bob: [220, 170], frame: [20, 200], pipe: [150, 30] },
  shapes: [
    { op: 'rect', at: [10, 190], size: [280, 20], role: 'structure', fill: true },
    { op: 'circle', at: [80, 80], r: 40, role: 'process', fill: true, part: 'wheel' },
    { op: 'line', from: [80, 40], to: [80, 120], role: 'ink', part: 'wheel' },
    { op: 'line', from: [220, 40], to: [220, 150], role: 'ink', part: 'arm' },
    { op: 'circle', at: [220, 165], r: 14, role: 'heat', fill: true, part: 'arm' },
    { op: 'arrow', from: [120, 30], to: [180, 30], role: 'water', part: 'pipe' },
    { op: 'dot', at: [150, 120], r: 6, role: 'energy', part: 'lamp' },
  ],
  motion: {
    period: 3,
    states: [{ name: 'wind', aliases: ['winding'] }, { name: 'release' }],
    motions: [
      { part: 'wheel', type: 'rotate', pivot: [80, 80] },
      { part: 'arm', type: 'swing', pivot: [220, 40], amp: 18 },
      { part: 'pipe', type: 'flow', speed: 3 },
      { part: 'lamp', type: 'flash', states: ['release'] },
    ],
  },
};

const ctx = (parts: Record<string, number[]>) => ({
  width: 300, height: 220, itemCount: 7, parts, anchors: SPEC.anchors,
});

describe('validateMotion', () => {
  const parts = partsFromShapes(SPEC.shapes);

  it('accepts a well-formed spec', () => {
    expect(validateMotion(SPEC.motion!, ctx(parts))).toEqual([]);
  });

  it('names every mistake in words the writer can act on', () => {
    const bad: MotionSpec = {
      period: 40,
      states: [{ name: 'Only' }],
      motions: [
        { part: 'wheel', type: 'rotate' },
        { part: 'wheel', type: 'swing', pivot: [80, 80] },
        { part: 'ghost', type: 'pulse', pivot: [0, 0] },
        { part: 'arm', type: 'wobble' as never },
        { part: 'arm', type: 'slide', by: [500, 0] },
        { part: 'lamp', type: 'highlight' },
        { part: 'pipe', type: 'flow', speed: 2.5, states: ['nope'] },
      ],
    };
    const problems = validateMotion(bad, ctx(parts)).join('\n');
    expect(problems).toMatch(/period must be 1.5-12/);
    expect(problems).toMatch(/states must list 2-6/);
    expect(problems).toMatch(/rotate\): needs pivot/);
    expect(problems).toMatch(/part wheel has 2 geometry motions/);
    expect(problems).toMatch(/part "ghost" has no shapes/);
    expect(problems).toMatch(/unknown type "wobble"/);
    expect(problems).toMatch(/longer than the drawing allows/);
    expect(problems).toMatch(/highlight needs states/);
    expect(problems).toMatch(/flow speed must be a whole number/);
    expect(problems).toMatch(/state "nope" is not in the spec's states/);
  });

  it('refuses a glyph that does not move, and shapes claimed twice', () => {
    expect(validateMotion({ motions: [] }, ctx(parts))[0]).toMatch(/has to move/);
    const twice = validateMotion(
      { motions: [{ part: 'a', type: 'fade' }] },
      ctx({ a: [1, 2], b: [2], c: [9] }),
    ).join('\n');
    expect(twice).toMatch(/shape 2 is in both a and b/);
    expect(twice).toMatch(/shapes run 0-6/);
  });
});

describe('a spec with inline motion', () => {
  const glyph = specToGlyph(SPEC);
  const rig = glyph.rig!;
  const items = glyph.build();

  it('compiles to a rig the board can find by name', () => {
    expect(rig.name).toBe('test_clockwork');
    expect(lookupRig('test_clockwork')).toBe(rig);
    expect(rig.period).toBe(3);
    expect(rig.states).toEqual({
      wind: { from: 0, to: 0.5, key: 0.25 },
      release: { from: 0.5, to: 1, key: 0.75 },
    });
    expect(rig.stateAliases).toEqual({ winding: 'wind' });
  });

  it('tags only the parts something moves, and leaves the frame alone', () => {
    expect(items[0].anim).toBeUndefined();
    expect(items.filter((i) => i.anim).map((i) => i.anim!.part)).toEqual(['wheel', 'wheel', 'arm', 'arm', 'pipe', 'lamp']);
  });

  it('loops without a seam', () => {
    const a = rig.pose(0);
    const b = rig.pose(0.99999);
    for (const part of ['wheel', 'arm']) {
      const [ax, ay] = posePoint(a[part], 100, 100);
      const [bx, by] = posePoint(b[part], 100, 100);
      expect(Math.hypot(ax - bx, ay - by), part).toBeLessThan(0.05);
    }
  });

  it('turns, swings and flows the way each motion says', () => {
    expect(rig.pose(0.25).wheel.rot).toBeCloseTo(90, 6);
    expect(rig.pose(0.25).arm.rot).toBeCloseTo(18, 6);
    expect(rig.pose(0.75).arm.rot).toBeCloseTo(-18, 6);
    expect(rig.pose(0.5).pipe.dash).toBe('5 7');
    expect(rig.pose(0.5).pipe.dashOffset).toBeCloseTo(-18, 6); // 12 × speed 3 × half a cycle
  });

  it('runs a staged motion only inside its stage', () => {
    expect(rig.pose(0.25).lamp.opacity).toBe(0);
    expect(rig.pose(0.75).lamp.opacity).toBeCloseTo(1, 6);
  });

  it('lets labels follow moving parts it can infer from geometry', () => {
    expect(rig.anchorParts.wheel).toBe('wheel');
    expect(rig.anchorParts.bob).toBe('arm');
    expect(rig.anchorParts.frame).toBeUndefined(); // static
    const compiled = compileFigure({
      block: 'diagram', placement: 'full', width: 0, height: 0, items: [], kind: 'figure',
      glyph: null, glyph_spec: SPEC, labels: [{ text: 'Bob', part: 'bob' }],
    })!;
    const leader = compiled.items.find((i) => i.type === 'line' && i.strokeWidth === 1.25);
    expect(leader?.anim).toEqual({ rig: 'test_clockwork', part: 'arm', follow: 'end' });
  });

  it('stays inside its box at every phase', () => {
    expect(motionEscapes(glyph)).toEqual([]);
  });

  it('reports a part that swings out of the box', () => {
    const wild = specToGlyph({
      ...SPEC,
      name: 'test_wild',
      motion: { motions: [{ part: 'arm', type: 'swing', pivot: [220, 40], amp: 60 }] },
    });
    expect(motionEscapes(wild)[0]).toMatch(/part arm .* leaves the box/);
  });
});

describe('an overlay on existing art', () => {
  const items: DrawCommand[] = [
    { type: 'rect', x: 0, y: 0, w: 100, h: 100, stroke: '#000' },
    { type: 'circle', cx: 50, cy: 50, r: 10, stroke: '#000' },
  ];

  it('tags primitives by index', () => {
    const { items: tagged, rig } = compileMotion('test_overlay', items, {
      parts: { core: [1] },
      motions: [{ part: 'core', type: 'pulse', pivot: [50, 50], amp: 0.1 }],
    }, { width: 100, height: 100, anchors: {} });
    expect(tagged[0].anim).toBeUndefined();
    expect(tagged[1].anim).toEqual({ rig: 'test_overlay', part: 'core' });
    expect(rig.pose(0.5).core.sx).toBeCloseTo(1.1, 9);
    expect(items[1].anim).toBeUndefined(); // the source art is not mutated
  });

  it('throws with every problem listed', () => {
    expect(() => compileMotion('test_bad', items, { parts: { core: [5] }, motions: [{ part: 'core', type: 'fade' }] },
      { width: 100, height: 100, anchors: {} })).toThrow(/shapes run 0-1/);
  });
});

describe('runtime glyphs with motion', () => {
  it('animate when the motion is good', () => {
    const g = runtimeGlyph({ ...SPEC, name: 'test_runtime_ok' });
    expect(g?.rig?.name).toBe('test_runtime_ok');
  });

  it('still draw, just stand still, when the motion is bad', () => {
    const g = runtimeGlyph({
      ...SPEC,
      name: 'test_runtime_bad',
      motion: { motions: [{ part: 'nothing', type: 'rotate', pivot: [0, 0] }] },
    });
    expect(g).not.toBeNull();
    expect(g!.rig).toBeUndefined();
    expect(g!.build().length).toBe(SPEC.shapes.length);
  });
});
