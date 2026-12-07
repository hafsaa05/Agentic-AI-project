/* Dry runs on the board: a trace spec becomes a glyph whose rig plays the steps. */

import { describe, expect, it } from 'vitest';
import { compileFigure } from '../diagrams/compileFigure';
import { normalizeDirective } from '../rigs/directive';
import { advancePhase } from '../rigs/motion';
import { lookupRig } from '../rigs/rigIndex';
import { runtimeGlyph } from './runtime';
import { traceGlyph, type TraceSpec } from './trace';
import type { DiagramBlock } from '../../types/lesson';

const SPEC: TraceSpec = {
  kind: 'trace',
  name: 'live_swap',
  cols: 3,
  rows: 2,
  caption: 'Swap on 5, 2',
  items: [
    { id: 'a', text: '5', at: [0, 0], kind: 'cell' },
    { id: 'b', text: '2', at: [1, 0], kind: 'cell' },
    { id: 'n', text: '9', at: [2, 0], kind: 'node', hidden: true },
    { id: 'j', text: 'j', at: [0, 1], kind: 'pointer' },
  ],
  links: [{ from: 'b', to: 'n', arrow: true }],
  steps: [
    { say: 'Compare 5 and 2.', mark: { a: 'compare', b: 'compare' } },
    { say: '5 > 2, so they swap.', move: { a: [1, 0], b: [0, 0] }, mark: { a: 'plain', b: 'done' } },
    { say: 'A new node appears.', show: ['n'], set: { a: '6' } },
  ],
};

/** Phase at which step k (0 = the opening frame) has settled. */
function settled(glyph: NonNullable<ReturnType<typeof traceGlyph>>, k: number): number {
  return glyph.rig!.states[`step_${k}`].key;
}

describe('traceGlyph', () => {
  it('builds a rig with one state per step plus the opening frame', () => {
    const glyph = traceGlyph(SPEC)!;
    expect(glyph).not.toBeNull();
    expect(Object.keys(glyph.rig!.states)).toEqual(['step_0', 'step_1', 'step_2', 'step_3']);
    const windows = Object.values(glyph.rig!.states);
    expect(windows[0].from).toBe(0);
    expect(windows[windows.length - 1].to).toBe(1);
    expect(lookupRig(glyph.rig!.name)).toBe(glyph.rig);
  });

  it('rests on the opening frame, with hidden items invisible', () => {
    const glyph = traceGlyph(SPEC)!;
    const pose = glyph.rig!.pose(0);
    expect(pose['i:a']).toMatchObject({ tx: 0, ty: 0, opacity: 1 });
    expect(pose['i:n'].opacity).toBe(0);
    expect(pose.say1.text).toBe('Swap on 5, 2');
  });

  it('moves, marks, rewrites and reveals items step by step', () => {
    const glyph = traceGlyph(SPEC)!;
    const rig = glyph.rig!;
    const compare = rig.pose(settled(glyph, 1));
    expect(compare['i:a'].tx).toBe(0);
    expect(compare['i:a'].stroke).not.toBe(rig.pose(0)['i:a'].stroke);

    const swapped = rig.pose(settled(glyph, 2));
    expect(swapped['i:a'].tx).toBeGreaterThan(20);
    expect(swapped['i:b'].tx).toBe(-swapped['i:a'].tx!);
    expect(swapped.say1.text).toBe('5 > 2, so they swap.');
    expect(swapped.count.text).toBe('2 / 3');

    const shown = rig.pose(settled(glyph, 3));
    expect(shown['i:n'].opacity).toBe(1);
    expect(shown['i:a~t'].text).toBe('6');
    expect(shown.link0.opacity).toBe(1);
    expect(shown.link0.line).toHaveLength(4);
  });

  it('reaches the board through the same door as any runtime glyph', () => {
    expect(runtimeGlyph(SPEC)).not.toBeNull();
    const block: DiagramBlock = {
      block: 'diagram', placement: 'full', width: 0, height: 0, items: [], kind: 'figure', glyph_spec: SPEC,
    };
    const compiled = compileFigure(block)!;
    expect(compiled.items.some((it) => it.type === 'text' && it.content === '5')).toBe(true);
    expect(compiled.items.every((it) => !it.anim || it.anim.rig.startsWith('trace_'))).toBe(true);
  });

  it('shrinks the caption for the whole run rather than cut a long sentence', () => {
    const long = 'The first unvisited neighbour of A is B: go there. Visit B: write it in the order and push it on the stack.';
    const glyph = traceGlyph({ ...SPEC, name: 'live_long_say', steps: [...SPEC.steps, { say: long, mark: { a: 'done' } }] })!;
    const sizes = glyph.build().filter((it) => it.type === 'text' && it.anim?.part.startsWith('say'))
      .map((it) => (it.type === 'text' ? it.fontSize : 0));
    expect(sizes[0]).toBeLessThan(13);
    expect(new Set(sizes).size).toBe(1);
    const last = glyph.rig!.pose(settled(glyph, 4));
    expect(`${last.say1.text} ${last.say2.text}`).toBe(long);
    // A short run keeps the full size.
    const short = traceGlyph(SPEC)!.build().find((it) => it.type === 'text' && it.anim?.part === 'say1');
    expect(short && short.type === 'text' && short.fontSize).toBe(13);
  });

  it('colours an edge as the run takes it, and heavier when edges carry colour', () => {
    const spec: TraceSpec = {
      ...SPEC,
      items: SPEC.items.map((it) => ({ ...it, hidden: false })),
      steps: [
        { say: 'Look at the edge b–n.', tint: [['b', 'n', 'compare']] },
        { say: 'Take it into the tree.', tint: [['n', 'b', 'done']] },
      ],
    };
    const glyph = traceGlyph(spec)!;
    const rig = glyph.rig!;
    const rest = rig.pose(settled(glyph, 0)).link0.stroke;
    const looked = rig.pose(settled(glyph, 1)).link0.stroke;
    const taken = rig.pose(settled(glyph, 2));
    expect(looked).not.toBe(rest);
    expect(taken.link0.stroke).not.toBe(looked);
    expect(taken.head0.fill).toBe(taken.link0.stroke);          // the arrowhead follows its line
    const line = glyph.build().find((c) => c.type === 'line') as { strokeWidth: number };
    expect(line.strokeWidth).toBeGreaterThan(2);
    const plain = traceGlyph(SPEC)!.build().find((c) => c.type === 'line') as { strokeWidth: number };
    expect(plain.strokeWidth).toBeLessThan(2);
  });

  it('sizes a card to the longest words it ever holds', () => {
    const spec: TraceSpec = {
      kind: 'trace', name: 'live_concept', cols: 12, rows: 3,
      items: [
        { id: 'a', text: 'Users', at: [2, 1], kind: 'card' },
        { id: 'b', text: 'Forward Deployed Engineer', at: [8, 1], kind: 'card' },
      ],
      steps: [
        { say: 'Two sides.', mark: { a: 'active' } },
        { say: 'The short card grows.', set: { a: 'Customer team leads' } },
      ],
    };
    const glyph = traceGlyph(spec)!;
    const rects = glyph.build().filter((c) => c.type === 'rect') as { w: number; anim?: { part: string } }[];
    const width = (id: string) => rects.find((r) => r.anim?.part === `i:${id}`)!.w;
    expect(width('b')).toBeGreaterThan(150);                    // wider than a cell: the words fit
    expect(width('a')).toBeGreaterThan(110);                    // sized for "Customer team leads", its later text
    const text = glyph.rig!.pose(settled(glyph, 2))['i:a~t'];
    expect(text.text).toBe('Customer team leads');
  });

  it('plays into the narrated step at its own pace and waits there', () => {
    const glyph = traceGlyph(SPEC)!;
    const rig = glyph.rig!;
    const play = normalizeDirective(rig, { mode: 'play', state: 'step_2' });
    expect(play).toEqual({ mode: 'play', state: 'step_2' });
    // From step 1, one frame of time moves no faster than the run itself.
    const from = settled(glyph, 1);
    const next = advancePhase(rig, from, 0.5, play, false);
    expect(next - from).toBeCloseTo(0.5 / rig.period, 6);
    // Given long enough it arrives and stays.
    let p = from;
    for (let i = 0; i < 400; i++) p = advancePhase(rig, p, 1 / 60, play, false);
    expect(p).toBeCloseTo(settled(glyph, 2), 6);
    expect(advancePhase(rig, p, 1, play, false)).toBe(p);
    // A learner who skips ahead does not sit through every step between.
    const far = traceGlyph({ ...SPEC, name: 'live_far', steps: [...SPEC.steps, ...SPEC.steps, ...SPEC.steps] })!;
    const jump = normalizeDirective(far.rig!, { mode: 'play', state: 'step_9' });
    const moved = advancePhase(far.rig!, 0, 0.1, jump, false);
    expect(moved).toBeGreaterThan((0.1 / far.rig!.period) * 4);
    // Without a state, play degrades to the whole cycle like focus does.
    expect(normalizeDirective(rig, { mode: 'play' }).mode).toBe('cycle');
  });

  it('returns null for anything that is not a usable trace', () => {
    expect(traceGlyph(null)).toBeNull();
    expect(traceGlyph({ kind: 'trace', items: [], steps: [] })).toBeNull();
    expect(runtimeGlyph({ kind: 'trace', items: 'x' })).toBeNull();
  });
});
