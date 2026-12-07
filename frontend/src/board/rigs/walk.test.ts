/* Walks: a typed diagram lights the member the teacher is talking about. */

import { describe, expect, it } from 'vitest';
import { compileDiagram } from '../diagrams';
import { traceGlyph, type TraceSpec } from '../glyphs/trace';
import type { DiagramBlock, LessonStep } from '../../types/lesson';
import { resolveDirective } from './directive';
import { advancePhase } from './motion';
import { lookupRig } from './rigIndex';
import { memberSaid } from './walk';

const block = (kind: string, extra: Partial<DiagramBlock>): DiagramBlock => ({
  block: 'diagram', placement: 'full', width: 300, height: 220, items: [], kind, ...extra,
} as DiagramBlock);

const FLOW = block('flow', {
  stages: [{ text: 'Gather Needs' }, { text: 'Prototype' }, { text: 'Iterate' }, { text: 'Scale & Support' }],
  links: ['', 'feedback', ''],
});

const step = (narration: string, scene = 0, extra: Partial<LessonStep> = {}): LessonStep => ({
  narration, draws: [], scene, scene_title: 'Scene', ...extra,
});

function rigOf(b: DiagramBlock) {
  const compiled = compileDiagram(b)!;
  const tagged = compiled.items.filter((it) => it.anim);
  const rig = lookupRig(tagged[0].anim!.rig)!;
  return { compiled, tagged, rig };
}

describe('walk rig', () => {
  it('gives a flow one state per stage plus the whole picture', () => {
    const { compiled, tagged, rig } = rigOf(FLOW);
    expect(Object.keys(rig.states)).toEqual(['step_1', 'step_2', 'step_3', 'step_4', 'all']);
    // Every box, its words and every arrow follow the rig; one rig per diagram.
    expect(new Set(tagged.map((it) => it.anim!.rig)).size).toBe(1);
    expect(tagged.filter((it) => it.type === 'rect').map((it) => it.anim!.part)).toEqual(['m0', 'm1', 'm2', 'm3']);
    expect(tagged.filter((it) => it.type === 'arrow').map((it) => it.anim!.part)).toEqual(['c1', 'c2', 'c3']);
    // The label on an arrow lights with the arrow.
    const label = compiled.items.find((it) => it.type === 'text' && it.content === 'feedback')!;
    expect(label.anim!.part).toBe('c2');
  });

  it('rests on the diagram exactly as compiled', () => {
    const { rig } = rigOf(FLOW);
    for (const part of Object.values(rig.pose(0))) {
      expect(part.opacity).toBe(1);
      expect(part.sx).toBeUndefined();
    }
    const whole = rig.pose(rig.states.all.key);
    expect(Object.values(whole).every((p) => p.opacity === 1 && p.sx === undefined)).toBe(true);
  });

  it('lifts the member being talked about and steps the others back', () => {
    const { rig } = rigOf(FLOW);
    const pose = rig.pose(rig.states.step_2.key);
    expect(pose.m1.opacity).toBe(1);
    expect(pose.m1.sx).toBeGreaterThan(1.03);
    expect(pose.c1.opacity).toBe(1);                 // the arrow INTO it
    expect(pose.m0.opacity).toBeLessThan(0.5);
    expect(pose.m3.opacity).toBeLessThan(0.5);
    expect(pose.c2.opacity).toBeLessThan(0.5);
    expect(pose.m0.sx).toBeUndefined();
    // It scales about its own middle, so it lifts in place.
    const { compiled } = rigOf(FLOW);
    const box = compiled.items.find((it) => it.type === 'rect' && it.anim?.part === 'm1') as { x: number; w: number };
    expect(pose.m1.ox).toBeCloseTo(box.x + box.w / 2, 0);
  });

  it('follows the narration: the step that names a stage lights it', () => {
    const { rig } = rigOf(FLOW);
    const steps = [
      step('Here is how the work goes round.'),
      step('First they gather the needs of the customer.'),
      step('Then comes prototyping: a rough version, built fast.'),
      step('This matters in every company.'),
      step('Finally they scale the product and support it.'),
      step('A new scene.', 1),
    ];
    // While it is being introduced it walks every stage on its own.
    expect(resolveDirective(steps, 0, 0, rig)).toEqual({ mode: 'cycle', state: null });
    expect(resolveDirective(steps, 0, 1, rig)).toEqual({ mode: 'play', state: 'step_1' });
    expect(resolveDirective(steps, 0, 2, rig)).toEqual({ mode: 'play', state: 'step_2' });
    // A later sentence about none of them shows the whole picture again.
    expect(resolveDirective(steps, 0, 3, rig)).toEqual({ mode: 'play', state: 'all' });
    expect(resolveDirective(steps, 0, 4, rig)).toEqual({ mode: 'play', state: 'step_4' });
  });

  it('does not let a directive written for another figure freeze it', () => {
    const { rig } = rigOf(FLOW);
    const steps = [
      step('The cycle.'),
      step('Now the prototype stage.', 0, { animate: { mode: 'hold', state: 'power' } }),
      step('Iterate on it.', 0, { animate: { mode: 'play', state: 'step_1' } }),
    ];
    expect(resolveDirective(steps, 0, 1, rig)).toEqual({ mode: 'play', state: 'step_2' });
    // One that names a state of THIS rig is obeyed.
    expect(resolveDirective(steps, 0, 2, rig)).toEqual({ mode: 'play', state: 'step_1' });
  });

  it('goes straight to an earlier member instead of round the whole cycle', () => {
    const { rig } = rigOf(FLOW);
    const back = { mode: 'play' as const, state: 'step_1' };
    let p = rig.states.step_3.key;
    const next = advancePhase(rig, p, 1 / 60, back, false);
    expect(next).toBeLessThan(p);
    for (let i = 0; i < 240; i++) p = advancePhase(rig, p, 1 / 60, back, false);
    expect(p).toBeCloseTo(rig.states.step_1.key, 6);
    expect(advancePhase(rig, p, 1, back, false)).toBe(p);
    // From the whole picture the first member is just across the seam: it
    // goes forward, not back through every other member.
    let q = rig.states.all.key;
    const lit: string[] = [];
    for (let i = 0; i < 240; i++) {
      q = advancePhase(rig, q, 1 / 60, back, false);
      const pose = rig.pose(q);
      for (const m of ['m1', 'm2', 'm3']) if ((pose[m].sx ?? 1) > 1.01) lit.push(m);
    }
    expect(q).toBeCloseTo(rig.states.step_1.key, 6);
    expect(lit).toEqual([]);
  });

  it('reads an overview sentence as being about no single member', () => {
    const names = ['Gather Needs', 'Prototype', 'Iterate', 'Scale & Support'];
    expect(memberSaid(names, 'They gather needs, prototype, iterate and then scale.')).toBe(-1);
    expect(memberSaid(names, 'Prototypes are thrown away often.')).toBe(1);
    expect(memberSaid(names, 'Nothing here.')).toBe(-1);
    // A word every member shares picks nobody; the part that differs does.
    const phases = ['Prophase', 'Metaphase', 'Anaphase'];
    expect(memberSaid(phases, 'In metaphase the chromosomes line up.')).toBe(1);
    expect(memberSaid(['Light reactions', 'Dark reactions'], 'These reactions need water.')).toBe(-1);
  });

  it('keeps the light on "you are here" in a roadmap, whatever is being said', () => {
    const { rig } = rigOf(block('tree', {
      root: { text: 'FDE' },
      branches: [{ text: 'Overview' }, { text: 'Skills', role: 'highlight' }, { text: 'Example' }],
    }));
    const steps = [step('Here is the plan.'), step('The overview comes first, then an example.'), step('Anything.')];
    for (const i of [0, 1, 2]) expect(resolveDirective(steps, 0, i, rig)).toEqual({ mode: 'play', state: 'step_2' });
    const pose = rig.pose(rig.states.step_2.key);
    expect(pose.m1.opacity).toBe(1);
    expect(pose.m0.opacity).toBeLessThan(0.5);
    // The same roadmap drawn again in a later scene, with another branch
    // marked, is another rig: the first must keep ITS place lit.
    const later = rigOf(block('tree', {
      root: { text: 'FDE' },
      branches: [{ text: 'Overview' }, { text: 'Skills' }, { text: 'Example', role: 'highlight' }],
    })).rig;
    expect(later.name).not.toBe(rig.name);
    expect(resolveDirective(steps, 0, 1, later).state).toBe('step_3');
    expect(resolveDirective(steps, 0, 1, rig).state).toBe('step_2');
  });

  it('starts while the last boxes are still being drawn, so a short sentence is not over first', () => {
    const { rig } = rigOf(FLOW);
    expect(rig.startsAt).toBeGreaterThan(0.4);
    expect(rig.startsAt).toBeLessThan(0.9);
  });

  it('lights each numbered step of a worked example as the teacher reaches it', () => {
    const { rig } = rigOf(block('flow', { stages: [{ text: 'Diagnose' }, { text: 'Prototype' }, { text: 'Iterate' }, { text: 'Deploy' }] }));
    const steps = [
      step('A concrete example: an FDE helping a retail client.'),
      step('Step 1 – Diagnose: The FDE instruments the point-of-sale system.'),
      step('Step 2 – Prototype: In a few hours the engineer writes a cache layer.'),
      step('Step 3 – Iterate: The client requests a fallback.'),
      step('Step 4 – Deploy: The feature becomes part of the roadmap.'),
    ];
    expect([1, 2, 3, 4].map((i) => resolveDirective(steps, 0, i, rig).state)).toEqual(['step_1', 'step_2', 'step_3', 'step_4']);
  });

  it.each([
    ['cycle', { nodes: [{ text: 'Evaporation' }, { text: 'Condensation' }, { text: 'Rain' }] }, 3],
    ['timeline', { events: [{ text: 'Seed', at: '1' }, { text: 'Sprout', at: '2' }, { text: 'Tree', at: '3' }] }, 3],
    ['compare', { columns: [{ header: 'Plant cell', rows: ['wall'] }, { header: 'Animal cell', rows: ['no wall'] }] }, 2],
    ['tree', { root: { text: 'Matter' }, branches: [{ text: 'Solid' }, { text: 'Liquid' }, { text: 'Gas' }] }, 3],
    ['stack', { layers: [{ text: 'Crust' }, { text: 'Mantle' }, { text: 'Core' }] }, 3],
    ['picture', { tiles: [{ text: 'Laptop' }, { text: 'Cloud' }, { text: 'Manual' }], linked: true }, 3],
    ['bars', { bars: [{ text: 'Nitrogen', value: 78 }, { text: 'Oxygen', value: 21 }] }, 2],
    ['bars', { bars: [{ text: 'Nitrogen', value: 78 }, { text: 'Oxygen', value: 21 }, { text: 'Argon', value: 1 }], total: 100 }, 3],
    ['venn', { sets: [{ text: 'Plants', items: ['wall'] }, { text: 'Animals', items: ['centriole'] }], overlap: ['nucleus'] }, 2],
    ['venn', { sets: [{ text: 'Solid' }, { text: 'Liquid' }, { text: 'Gas' }] }, 3],
    ['equation', { expr: 'F = m × a', terms: [{ sym: 'F', text: 'net force' }, { sym: 'm', text: 'mass' }, { sym: 'a', text: 'acceleration' }] }, 3],
    ['axes', { x: 'time', y: 'speed', curves: [{ label: 'Car', shape: 'linear-up' }, { label: 'Bike', shape: 'flat' }] }, 2],
  ])('%s walks its members too', (kind, extra, members) => {
    const { rig, tagged } = rigOf(block(kind, extra as Partial<DiagramBlock>));
    expect(Object.keys(rig.states)).toHaveLength(members + 1);
    const parts = new Set(tagged.map((it) => it.anim!.part).filter((p) => p.startsWith('m')));
    expect(parts.size).toBe(members);
  });
});

describe('a figure with no moving parts', () => {
  it('lifts the label of the part the teacher names', () => {
    const figure = block('figure', {
      items: [
        { type: 'circle', cx: 100, cy: 80, r: 50, stroke: '#333' },
        { type: 'circle', cx: 100, cy: 80, r: 14, stroke: '#333' },
      ],
      labels: [{ text: 'Cell membrane', x: 60, y: 50 }, { text: 'Nucleus', x: 100, y: 80 }, { text: 'Cytoplasm', x: 130, y: 100 }],
    } as Partial<DiagramBlock>);
    const { compiled, rig } = rigOf(figure);
    const names = compiled.items.filter((it) => it.type === 'text' && it.anim).map((it) => (it as { content: string }).content);
    expect(names.sort()).toEqual(['Cell membrane', 'Cytoplasm', 'Nucleus']);
    const nucleus = compiled.items.find((it) => it.type === 'text' && (it as { content: string }).content === 'Nucleus')!;
    const k = Number(nucleus.anim!.part.slice(1));
    const steps = [step('Here is a cell.'), step('The nucleus holds the DNA.'), step('It is alive.')];
    expect(resolveDirective(steps, 0, 1, rig)).toEqual({ mode: 'play', state: `step_${k + 1}` });
    const pose = rig.pose(rig.states[`step_${k + 1}`].key);
    expect(pose[`m${k}`].opacity).toBe(1);
    expect(pose[`c${k}`].opacity).toBe(1);                       // its leader and dot
    expect(pose[`m${(k + 1) % 3}`].opacity).toBeLessThan(0.5);
    // The drawing itself is never dimmed.
    expect(compiled.items.filter((it) => it.type === 'circle' && (it as { r: number }).r > 5).every((it) => !it.anim)).toBe(true);
  });
});

describe('labels a lesson writes its own way', () => {
  it('finds the sides of a right triangle named a, b and c with values', () => {
    const figure = block('figure', {
      glyph: 'right_triangle',
      labels: [{ text: 'a = 3', part: 'a = 3', x: 0, y: 0 }, { text: 'b = 4', part: 'b = 4', x: 0, y: 0 }, { text: 'c = ?', part: 'c = ?', x: 0, y: 0 }],
    } as Partial<DiagramBlock>);
    const compiled = compileDiagram(figure)!;
    const texts = compiled.items.filter((it) => it.type === 'text').map((it) => (it as { content: string }).content);
    expect(texts).toEqual(expect.arrayContaining(['a = 3', 'b = 4', 'c = ?']));
  });
});

describe('a narrated dry run', () => {
  const SPEC: TraceSpec = {
    kind: 'trace', name: 'live_told', cols: 3, rows: 1,
    items: [{ id: 'a', text: '5', at: [0, 0] }, { id: 'b', text: '2', at: [1, 0] }],
    steps: [
      { say: 'Compare 5 and 2, the first two values in the list.', mark: { a: 'compare', b: 'compare' } },
      { say: '5 is larger, so they swap.', move: { a: [1, 0], b: [0, 0] } },
    ],
  };

  it('leaves the sentence to the voice and keeps the board for the run', () => {
    const shown = traceGlyph(SPEC)!;
    const told = traceGlyph({ ...SPEC, name: 'live_told2', narrated: true })!;
    const parts = (g: typeof shown) => g.build().map((c) => c.anim?.part);
    expect(parts(shown)).toContain('say1');
    expect(parts(told)).not.toContain('say1');
    expect(parts(told)).toContain('count');
    expect(told.height).toBeLessThan(shown.height - 20);
  });

  it('is ready for the next line as soon as its move is done', () => {
    const told = traceGlyph({ ...SPEC, name: 'live_told3', narrated: true })!.rig!;
    const shown = traceGlyph(SPEC)!.rig!;
    const gap = (rig: typeof told) => (rig.states.step_2.key - rig.states.step_1.key) * rig.period;
    expect(gap(told)).toBeLessThan(1.5);
    expect(gap(shown)).toBeGreaterThan(2);
    // At its key frame the step has fully happened.
    const pose = told.pose(told.states.step_2.key);
    expect(pose['i:a'].tx).toBeCloseTo(-pose['i:b'].tx!, 3);
    expect(pose['i:a'].tx).toBeGreaterThan(20);
  });
});
