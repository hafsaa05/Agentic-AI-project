/* Diagram gallery lesson — one scene per typed diagram kind, used in PREVIEW
   mode (topic containing "gallery") to eyeball every compiler on the real
   board without burning tokens. Complements mockLesson.ts, which deliberately
   keeps exercising the legacy freeform + dark-palette remap path. */

import type { Lesson, LessonBlock, LessonStep } from '../types/lesson';

function step(scene: number, sceneTitle: string, narration: string, blocks: LessonBlock[]): LessonStep {
  return { narration, draws: [], blocks, scene, scene_title: sceneTitle };
}

export function buildDiagramGalleryLesson(name = 'Student'): Lesson {
  const steps: LessonStep[] = [
    // ── Scene 0: flow ────────────────────────────────────────────────
    step(0, 'Flow', `Let's warm up, ${name} — a process drawn as a flow.`, [
      { block: 'heading', text: 'Photosynthesis as a Flow' },
      { block: 'para', text: 'Each stage feeds the next — follow the arrows.', color: 'ink' },
    ]),
    step(0, 'Flow', 'Sunlight in, glucose and oxygen out.', [
      {
        block: 'diagram',
        kind: 'flow',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        caption: 'From light to sugar',
        stages: [
          { text: 'Sunlight', role: 'energy' },
          { text: 'Chloroplast', role: 'plant' },
          { text: 'Glucose', role: 'plant', note: 'C6H12O6' },
          { text: 'Oxygen', role: 'water' },
        ],
        links: ['absorbed', 'light rxn', 'released'],
      },
    ]),

    // ── Scene 1: cycle ───────────────────────────────────────────────
    step(1, 'Cycle', 'Now a loop that never stops — your heartbeat.', [
      { block: 'heading', text: 'The Cardiac Cycle' },
      { block: 'para', text: 'One full beat takes about 0.8 seconds.', color: 'ink' },
    ]),
    step(1, 'Cycle', 'Three phases, round and round.', [
      {
        block: 'diagram',
        kind: 'cycle',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        title: 'One Beat',
        nodes: [
          { text: 'Atrial systole', role: 'heat' },
          { text: 'Ventricular systole', role: 'heat' },
          { text: 'Diastole', role: 'water' },
        ],
        links: ['0.1 s', '0.3 s', '0.4 s'],
      },
    ]),

    // ── Scene 2: axes ────────────────────────────────────────────────
    step(2, 'Axes', 'Physics time — reading motion off a graph.', [
      { block: 'heading', text: 'Velocity-Time Graphs' },
      { block: 'para', text: 'The slope of a v-t graph is the acceleration.', color: 'ink', emphasis: 'underline' },
    ]),
    step(2, 'Axes', 'A rising line means constant acceleration.', [
      {
        block: 'diagram',
        kind: 'axes',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        caption: 'Slope = acceleration',
        x: 'time (s)',
        y: 'velocity (m/s)',
        curves: [
          { label: 'a > 0', shape: 'linear-up', role: 'water' },
          { label: 'a = 0', shape: 'flat', role: 'heat' },
        ],
        marks: [{ x: 0.6, label: 'brakes' }],
      },
    ]),

    // ── Scene 3: figure ──────────────────────────────────────────────
    step(3, 'Figure', 'A labeled structure — the four chambers.', [
      { block: 'heading', text: 'Chambers of the Heart' },
    ]),
    step(3, 'Figure', 'Labels sit outside, leader lines point in.', [
      {
        block: 'diagram',
        kind: 'figure',
        placement: 'full',
        width: 300,
        height: 240,
        items: [
          { type: 'ellipse', cx: 150, cy: 125, rx: 95, ry: 105, stroke: 'heat', fill: 'heat', strokeWidth: 2 },
          { type: 'line', x1: 150, y1: 25, x2: 150, y2: 225, stroke: 'heat', strokeWidth: 1.5 },
          { type: 'line', x1: 60, y1: 115, x2: 240, y2: 115, stroke: 'heat', strokeWidth: 1.5 },
        ],
        caption: 'Four chambers',
        labels: [
          { text: 'Right atrium', x: 100, y: 75 },
          { text: 'Right ventricle', x: 100, y: 170 },
          { text: 'Left atrium', x: 200, y: 75, side: 'right' },
          { text: 'Left ventricle', x: 200, y: 170, side: 'right' },
        ],
      },
    ]),

    // ── Scene 3b: figure via stock glyph ─────────────────────────────
    step(3, 'Glyph', 'The same organ, drawn by code instead of the model.', [
      { block: 'heading', text: 'How the Heart Works' },
    ]),
    step(3, 'Glyph', 'The AI names the glyph and the parts; nothing else.', [
      {
        block: 'diagram',
        kind: 'figure',
        glyph: 'heart',
        placement: 'full',
        width: 0,
        height: 0,
        items: [],
        caption: 'The heart is a dual pump',
        labels: [
          { text: 'Superior vena cava', part: 'superior_vena_cava' },
          { text: 'Aorta', part: 'aorta' },
          { text: 'Pulmonary artery', part: 'pulmonary_artery' },
          { text: 'Pulmonary veins', part: 'pulmonary_veins' },
          { text: 'Right atrium', part: 'right_atrium' },
          { text: 'Left atrium', part: 'left_atrium' },
          { text: 'Right ventricle', part: 'right_ventricle' },
          { text: 'Left ventricle', part: 'left_ventricle' },
          { text: 'Inferior vena cava', part: 'inferior_vena_cava' },
        ],
      },
    ]),

    // ── Scene 4: compare ─────────────────────────────────────────────
    step(4, 'Compare', 'Finally, two bond types side by side.', [
      { block: 'heading', text: 'Ionic vs Covalent Bonds' },
    ]),
    step(4, 'Compare', 'Same atoms, very different behavior.', [
      {
        block: 'diagram',
        kind: 'compare',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        caption: 'Know the difference',
        columns: [
          { header: 'Ionic', role: 'water', rows: ['electron transfer', 'metal + non-metal', 'high melting point'] },
          { header: 'Covalent', role: 'heat', rows: ['electron sharing', 'non-metals only', 'low melting point'] },
        ],
      },
    ]),

    // ── Scene 5: stack ───────────────────────────────────────────────
    step(5, 'Stack', 'Some ideas are levels resting on each other.', [
      { block: 'heading', text: "Maslow's Hierarchy" },
    ]),
    step(5, 'Stack', 'The base has to be met before the tip matters.', [
      {
        block: 'diagram',
        kind: 'stack',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        shape: 'pyramid',
        caption: 'Needs, bottom up',
        layers: [
          { text: 'Self-actualization', role: 'highlight', note: 'purpose' },
          { text: 'Esteem', role: 'energy' },
          { text: 'Belonging', role: 'biology' },
          { text: 'Safety', role: 'water' },
          { text: 'Physiological', role: 'structure', note: 'food, sleep' },
        ],
      },
    ]),

    // ── Scene 6: timeline ────────────────────────────────────────────
    step(6, 'Timeline', 'When something changed matters as much as what.', [
      { block: 'heading', text: 'How Credit-Loss Rules Changed' },
    ]),
    step(6, 'Timeline', 'One crisis rewrote the whole accounting standard.', [
      {
        block: 'diagram',
        kind: 'timeline',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        caption: 'Reactive became proactive',
        events: [
          { at: 'pre-2008', text: 'IAS 39: incurred loss', role: 'heat' },
          { at: '2008', text: 'Financial crisis', role: 'highlight' },
          { at: '2014', text: 'IFRS 9 published', role: 'water' },
          { at: '2018', text: 'Expected credit loss', role: 'plant' },
        ],
      },
    ]),

    // ── Scene 7: tree ────────────────────────────────────────────────
    step(7, 'Tree', 'Classification is a shape you can see.', [
      { block: 'heading', text: 'Classifying Vertebrates' },
    ]),
    step(7, 'Tree', 'One root, branches, then the examples.', [
      {
        block: 'diagram',
        kind: 'tree',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        caption: 'Five classes, three shown',
        root: { text: 'Vertebrates', role: 'biology' },
        branches: [
          { text: 'Mammals', role: 'heat', children: ['Primates', 'Whales'] },
          { text: 'Birds', role: 'energy', children: ['Raptors', 'Penguins'] },
          { text: 'Reptiles', role: 'plant', children: ['Snakes'] },
        ],
      },
    ]),

    // ── Scene 8: matrix ──────────────────────────────────────────────
    step(8, 'Matrix', 'Two factors at once need two axes.', [
      { block: 'heading', text: 'The Eisenhower Matrix' },
    ]),
    step(8, 'Matrix', 'Urgent and important are not the same thing.', [
      {
        block: 'diagram',
        kind: 'matrix',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        caption: 'Decide what to do first',
        x: 'Urgency',
        y: 'Importance',
        quadrants: [
          { text: 'Schedule', role: 'water', note: 'important, not urgent' },
          { text: 'Do now', role: 'heat', note: 'important and urgent' },
          { text: 'Drop', role: 'muted', note: 'neither' },
          { text: 'Delegate', role: 'energy', note: 'urgent, not important' },
        ],
      },
    ]),

    // ── Scene 9: venn ────────────────────────────────────────────────
    step(9, 'Venn', 'What two groups share is often the lesson.', [
      { block: 'heading', text: 'Prokaryotes vs Eukaryotes' },
    ]),
    step(9, 'Venn', 'Both are cells — only one has a nucleus.', [
      {
        block: 'diagram',
        kind: 'venn',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        caption: 'Shared machinery, different plan',
        sets: [
          { text: 'Prokaryote', role: 'water', items: ['No nucleus', 'Circular DNA'] },
          { text: 'Eukaryote', role: 'plant', items: ['Nucleus', 'Organelles'] },
        ],
        overlap: ['Ribosomes', 'Membrane', 'DNA'],
      },
    ]),

    // ── Scene 10: bars ───────────────────────────────────────────────
    step(10, 'Bars', 'Numbers land harder as lengths than as words.', [
      { block: 'heading', text: 'What Air Is Made Of' },
    ]),
    step(10, 'Bars', 'Nitrogen dominates by a huge margin.', [
      {
        block: 'diagram',
        kind: 'bars',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        caption: 'Dry air by volume',
        unit: '%',
        bars: [
          { text: 'Nitrogen', value: 78, role: 'water' },
          { text: 'Oxygen', value: 21, role: 'plant' },
          { text: 'Argon', value: 0.9, role: 'energy' },
          { text: 'CO₂', value: 0.04, role: 'heat' },
        ],
      },
    ]),

    // ── Scene 11: equation ───────────────────────────────────────────
    step(11, 'Equation', 'A formula is useless until its letters mean something.', [
      { block: 'heading', text: 'Newton’s Second Law' },
    ]),
    step(11, 'Equation', 'Every symbol gets a name.', [
      {
        block: 'diagram',
        kind: 'equation',
        placement: 'full',
        width: 300,
        height: 220,
        items: [],
        caption: 'Force, mass, acceleration',
        expr: 'F = m × a',
        terms: [
          { sym: 'F', text: 'force (N)', role: 'heat' },
          { sym: 'm', text: 'mass (kg)', role: 'structure' },
          { sym: 'a', text: 'acceleration (m/s²)', role: 'energy' },
        ],
      },
    ]),
    // ── Scene 12: animated glyph (rig) driven by step directives ──────
    ...engineSteps(12),
  ];

  return {
    title: 'Diagram Gallery',
    steps,
    scene_count: 13,
    quizzes: [],
    dsl_version: 2,
  };
}

/** The animated engine: drawn once, then each stroke narrated with an
    `animate` directive — the shape a real lesson takes. */
function engineSteps(scene: number): LessonStep[] {
  return [
    step(scene, 'Four-Stroke Engine', 'This engine runs on the board — watch the crank turn twice per cycle.', [
      { block: 'heading', text: 'The Four-Stroke Engine' },
      {
        block: 'diagram',
        kind: 'figure',
        glyph: 'four_stroke_engine',
        placement: 'full',
        width: 0,
        height: 0,
        items: [],
        caption: 'One cylinder, four strokes, two turns of the crank',
        labels: [
          { text: 'Inlet valve', part: 'inlet_valve' },
          { text: 'Exhaust valve', part: 'exhaust_valve' },
          { text: 'Spark plug', part: 'spark_plug' },
          { text: 'Piston', part: 'piston' },
          { text: 'Connecting rod', part: 'connecting_rod' },
          { text: 'Crankshaft', part: 'crankshaft' },
        ],
      },
    ]),
    { ...step(scene, 'Four-Stroke Engine', 'Intake: the inlet valve opens and the falling piston draws in fuel and air.', []), animate: { state: 'intake' } },
    { ...step(scene, 'Four-Stroke Engine', 'Compression: both valves shut and the piston squeezes the mixture.', []), animate: { state: 'compression' } },
    { ...step(scene, 'Four-Stroke Engine', 'Power: the spark fires and the burning gas drives the piston down.', []), animate: { state: 'power' } },
    { ...step(scene, 'Four-Stroke Engine', 'Exhaust: the exhaust valve opens and the rising piston pushes the burnt gas out.', []), animate: { state: 'exhaust', mode: 'hold' } },
  ];
}

/** Engine-only lesson for PREVIEW mode (topic containing "engine") — the
    animated rig without walking through the whole gallery first. */
export function buildEngineDemoLesson(): Lesson {
  return { title: 'Four-Stroke Engine', steps: engineSteps(0), scene_count: 1, quizzes: [], dsl_version: 2 };
}
