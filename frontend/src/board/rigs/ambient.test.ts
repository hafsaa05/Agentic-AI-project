/* Ambient motion: conceptual pictures keep moving after they are drawn. */

import { describe, expect, it } from 'vitest';
import { compileDiagram } from '../diagrams';
import { itemBBox } from '../diagrams/audit';
import type { DiagramBlock } from '../../types/lesson';
import { ambientPose, iconMotion, type AmbientKind } from './ambient';
import { posePoint } from './motion';
import { lookupRig } from './rigIndex';
import { applyAmbient } from './useRigAnimator';

const block = (kind: string, extra: Partial<DiagramBlock>): DiagramBlock => ({
  block: 'diagram', placement: 'full', width: 300, height: 220, items: [], kind, ...extra,
} as DiagramBlock);

const PICTURE = block('picture', {
  linked: true,
  tiles: [
    { text: 'Weakened virus', icon: 'virus' },
    { text: 'Vaccine', icon: 'vaccines' },
    { text: 'Antibodies', icon: 'shield' },
    { text: 'Healthy heart', icon: 'favorite' },
  ],
});

describe('iconMotion', () => {
  it.each<[string, AmbientKind]>([
    ['favorite', 'beat'],
    ['monitor_heart', 'beat'],
    ['settings', 'spin'],
    ['wb_sunny', 'spin'],
    ['eco', 'sway'],
    ['park', 'sway'],
    ['rocket_launch', 'rise'],
    ['cloud', 'rise'],
    ['local_fire_department', 'flicker'],
    ['lightbulb', 'flicker'],
    ['coronavirus', 'wobble'],
    ['directions_car', 'drift'],
    ['flight', 'drift'],
    ['attach_money', 'flip'],
    ['water_drop', 'drip'],
    ['public', 'breathe'],
    ['shield', 'bob'],
    ['business', 'bob'],
  ])('%s moves as %s', (icon, kind) => {
    expect(iconMotion(icon)).toBe(kind);
  });

  it('bobs when there is no icon', () => {
    expect(iconMotion(null)).toBe('bob');
    expect(iconMotion('')).toBe('bob');
  });
});

describe('ambientPose', () => {
  const kinds: AmbientKind[] = ['bob', 'spin', 'beat', 'sway', 'rise', 'flicker', 'wobble', 'drift', 'flip', 'drip', 'breathe', 'blink'];

  it.each(kinds)('%s starts from the picture just drawn', (kind) => {
    const p = ambientPose({ kind, ox: 50, oy: 50, size: 60 }, 0);
    expect(p.tx ?? 0).toBeCloseTo(0, 3);
    expect(p.ty ?? 0).toBeCloseTo(0, 3);
    expect(p.rot ?? 0).toBeCloseTo(0, 3);
    expect(p.sx ?? 1).toBeCloseTo(1, 2);
    expect(p.sy ?? 1).toBeCloseTo(1, 2);
  });

  it.each(kinds.filter((k) => k !== 'spin'))('%s stays small: a thing never leaves its own disc', (kind) => {
    for (let t = 0; t < 12; t += 0.07) {
      const p = ambientPose({ kind, ox: 50, oy: 50, size: 60 }, t);
      expect(Math.abs(p.tx ?? 0)).toBeLessThanOrEqual(6);
      expect(Math.abs(p.ty ?? 0)).toBeLessThanOrEqual(6);
      expect(Math.abs(p.rot ?? 0)).toBeLessThanOrEqual(10);
      expect(Math.abs((p.sx ?? 1) - 1)).toBeLessThanOrEqual(kind === 'flip' ? 0.76 : 0.46);
    }
  });

  it('runs dashes forward along a flow, forever', () => {
    const a = ambientPose({ kind: 'flow' }, 0.1);
    const b = ambientPose({ kind: 'flow' }, 0.2);
    expect(a.dash).toBe('9 7');
    expect(b.dashOffset!).toBeLessThan(a.dashOffset!);
  });

  it('holds a slot still until its delay has passed, so a row ripples', () => {
    const p = ambientPose({ kind: 'bob', ox: 0, oy: 0, size: 60, delay: 1 }, 0.9);
    expect(p.ty ?? 0).toBeCloseTo(0, 6);
  });
});

describe('typed diagrams come alive', () => {
  it('gives every picture icon its own motion and runs dashes along the story arrows', () => {
    const compiled = compileDiagram(PICTURE)!;
    const slots = compiled.ambient!;
    expect(slots.a0.kind).toBe('wobble');
    expect(slots.a3.kind).toBe('beat');
    expect(['f0', 'f1', 'f2'].map((f) => slots[f].kind)).toEqual(['flow', 'flow', 'flow']);
    // The icon rides on the walk's rig (it still lifts when named) with an
    // ambient wrapper of its own.
    const icon = compiled.items.find((it) => it.amb === 'a0')!;
    expect(icon.anim?.part).toBe('m0');
    expect(icon.anim?.amb).toBe('a0');
    const rig = lookupRig(icon.anim!.rig)!;
    expect(rig.ambient).toBeTypeOf('function');
    expect(Object.keys(rig.ambient!(1.3))).toEqual(expect.arrayContaining(['a0', 'a3', 'f0']));
    // Labels do not move: only the drawing does (a one-letter stand-in for an
    // icon the board lacks is the drawing, and moves).
    const labels = compiled.items.filter((it) => it.type === 'text' && it.content.length > 1);
    expect(labels.length).toBe(4);
    expect(labels.every((it) => !it.amb)).toBe(true);
  });

  it('keeps every moving icon inside the diagram box', () => {
    const compiled = compileDiagram(PICTURE)!;
    for (const item of compiled.items.filter((it) => it.amb && compiled.ambient![it.amb].kind !== 'flow')) {
      const b = itemBBox(item)!;
      for (let t = 0; t < 8; t += 0.1) {
        const p = ambientPose(compiled.ambient![item.amb!], t);
        for (const [x, y] of [[b.x0, b.y0], [b.x1, b.y0], [b.x0, b.y1], [b.x1, b.y1]]) {
          const [px, py] = posePoint(p, x, y);
          expect(px).toBeGreaterThanOrEqual(-4);
          expect(py).toBeGreaterThanOrEqual(-4);
          expect(px).toBeLessThanOrEqual(compiled.width + 4);
          expect(py).toBeLessThanOrEqual(compiled.height + 4);
        }
      }
    }
  });

  it.each([
    ['flow', { stages: [{ text: 'Mouth' }, { text: 'Stomach' }, { text: 'Intestine' }] }, 'flow'],
    ['cycle', { nodes: [{ text: 'Evaporation' }, { text: 'Condensation' }, { text: 'Rain' }] }, 'flow'],
    ['tree', { root: { text: 'Matter' }, branches: [{ text: 'Solid' }, { text: 'Liquid' }, { text: 'Gas' }] }, 'flow'],
    ['timeline', { events: [{ text: 'Seed', at: '1' }, { text: 'Sprout', at: '2' }, { text: 'Tree', at: '3' }] }, 'blink'],
    ['groups', { groups: [{ text: 'Democrats', icon: 'donkey' }, { text: 'Republicans', icon: 'elephant' }] }, 'breathe'],
  ])('%s moves on its own after it is drawn', (kind, extra, expected) => {
    const compiled = compileDiagram(block(kind, extra as Partial<DiagramBlock>))!;
    const kinds = Object.values(compiled.ambient ?? {}).map((s) => s.kind);
    expect(kinds).toContain(expected);
    const moving = compiled.items.filter((it) => it.anim?.amb);
    expect(moving.length).toBeGreaterThan(0);
    // One rig per diagram: the walk carries the ambient motion too.
    expect(new Set(compiled.items.filter((it) => it.anim).map((it) => it.anim!.rig)).size).toBe(1);
    expect(lookupRig(moving[0].anim!.rig)!.ambient).toBeTypeOf('function');
  });

  it('leaves a figure to its own rig', () => {
    const compiled = compileDiagram(block('figure', { glyph: 'heart', labels: [] }))!;
    expect(compiled.items.some((it) => it.anim?.amb)).toBe(false);
  });
});

describe('applyAmbient', () => {
  it('writes the pose on the inner ambient wrappers of that rig instance only', () => {
    const attrs: Record<string, string> = {};
    const inner = {
      dataset: { amb: 'a0' } as Record<string, string>,
      style: {} as Record<string, string>,
      setAttribute: (k: string, v: string) => { attrs[k] = v; },
      removeAttribute: (k: string) => { delete attrs[k]; },
      querySelector: () => null,
      querySelectorAll: () => [],
    };
    let asked = '';
    const root = { querySelectorAll: (sel: string) => { asked = sel; return [inner]; } } as unknown as ParentNode;
    applyAmbient(root, '0:r', { a0: { rot: 30, ox: 5, oy: 5 } });
    expect(asked).toBe('g[data-rig-inst="0:r"] g[data-amb]');
    expect(attrs.transform).toBe('rotate(30 5 5)');
  });
});
