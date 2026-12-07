/* Drawing DSL types — matches the JSON schema from Gemini */

export interface DrawPath {
  type: 'path';
  d: string;
  stroke?: string;
  fill?: string;
  strokeWidth?: number;
}

export interface DrawLine {
  type: 'line';
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  stroke?: string;
  strokeWidth?: number;
  dash?: boolean;
}

export interface DrawArrow {
  type: 'arrow';
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  stroke?: string;
  strokeWidth?: number;
  dash?: boolean;
}

export interface DrawCircle {
  type: 'circle';
  cx: number;
  cy: number;
  r: number;
  stroke?: string;
  fill?: string;
  strokeWidth?: number;
}

export interface DrawEllipse {
  type: 'ellipse';
  cx: number;
  cy: number;
  rx: number;
  ry: number;
  stroke?: string;
  fill?: string;
  strokeWidth?: number;
}

export interface DrawRect {
  type: 'rect';
  x: number;
  y: number;
  w: number;
  h: number;
  stroke?: string;
  fill?: string;
  strokeWidth?: number;
  rx?: number;
}

export interface DrawText {
  type: 'text';
  x: number;
  y: number;
  content: string;
  color?: string;
  fontSize?: number;
  /** 'start' = x is the left edge (layout-engine text); 'middle' (default) = x is the center; 'end' = x is the right edge (diagram gutter labels). */
  anchor?: 'start' | 'middle' | 'end';
  /** Which board typeface to render with: 'display' = Sora (headings), 'body' = Plus Jakarta (default). */
  font?: 'display' | 'body';
}

export interface DrawAnnotation {
  type: 'annotation';
  x: number;
  y: number;
  content: string;
  color?: string;
  fontSize?: number;
}

export interface DrawBrace {
  type: 'brace';
  x: number;
  y: number;
  height: number;
  side: 'left' | 'right';
  label?: string;
  color?: string;
}

export type DrawCommand = (
  | DrawPath
  | DrawLine
  | DrawArrow
  | DrawCircle
  | DrawEllipse
  | DrawRect
  | DrawText
  | DrawAnnotation
  | DrawBrace
) & {
  /** SVG transform applied by the renderer — used by the layout engine to place scaled diagram items. */
  transform?: string;
  /** Marks a primitive as a moving part of an animated glyph (a rig). Static
      consumers (bounds, audit, PDF) ignore it and draw the rest pose. */
  anim?: DrawAnim;
  /** On a model-drawn figure item: the moving part it belongs to. Turned into
      `anim` by board/rigs/liveMotion.ts when the block's `motion` compiles. */
  part?: string;
  /** On a typed diagram's primitive: the member it belongs to ("m2") or the
      connector leading into that member ("c2"). board/rigs/walk.ts turns
      these into a rig that lights the members as the teacher names them. */
  walk?: string;
  /** On a typed diagram's primitive: its ambient motion slot ("a3"), so an
      icon keeps moving after it is drawn (board/rigs/ambient.ts). */
  amb?: string;
};

/** Which rig part a primitive belongs to. See board/rigs/types.ts. */
export interface DrawAnim {
  /** Rig name — the glyph name, e.g. "four_stroke_engine". */
  rig: string;
  /** Part of that rig whose pose this primitive follows. */
  part: string;
  /** "end": a leader line whose far end (x2,y2) rides on the part while the
      label end stays put. Absent: the whole primitive moves with the part. */
  follow?: 'end';
  /** Ambient slot: an inner wrapper the board's clock moves on its own
      (a spinning gear, a beating heart, dashes running along an arrow). */
  amb?: string;
}

/** How an animated figure should move while a step is narrated. */
export type AnimateMode = 'cycle' | 'focus' | 'hold' | 'play';

export interface AnimateDirective {
  /** Glyph to drive; omitted = the animated figure already on the board. */
  glyph?: string | null;
  /** A named stage of the rig ("power"); omitted = the whole cycle. */
  state?: string | null;
  /** cycle: run the whole cycle. focus: run it, lingering on `state`.
      hold: stop on `state`'s key frame. play: walk forward to `state` at the
      normal speed and stop there (a dry run narrated one step at a time).
      Default: focus with a state, else cycle. */
  mode?: AnimateMode | null;
}

/* ── v2 semantic blocks (positions computed by the layout engine) ── */

export type BlockEmphasis = 'none' | 'underline' | 'strike';

export interface TextBlock {
  block: 'heading' | 'para' | 'bullet';
  text: string;
  color?: string | null;
  emphasis?: BlockEmphasis;
  indent?: number;
}

/* ── Typed diagram kinds (compiled to primitives by board/diagrams/) ── */

export type DiagramKind =
  | 'flow'
  | 'cycle'
  | 'axes'
  | 'figure'
  | 'compare'
  | 'stack'
  | 'timeline'
  | 'tree'
  | 'matrix'
  | 'venn'
  | 'bars'
  | 'equation'
  | 'groups'
  | 'picture';

/** Semantic color role — resolved to cream-board hexes in board/roles.ts. */
export type RoleName =
  | 'ink'
  | 'muted'
  | 'highlight'
  | 'energy'
  | 'heat'
  | 'water'
  | 'plant'
  | 'biology'
  | 'process'
  | 'abstract'
  | 'structure';

export type CurveShape =
  | 'linear-up'
  | 'linear-down'
  | 'flat'
  | 'exp-up'
  | 'exp-down'
  | 'saturating'
  | 'parabola-up'
  | 'parabola-down'
  | 's-curve'
  | 'sine'
  | 'step'
  | 'peak'
  | 'u-curve';

export interface FlowStage {
  text: string;
  note?: string | null;
  role?: RoleName | null;
}

export interface CycleNode {
  text: string;
  role?: RoleName | null;
}

export interface AxesCurve {
  label?: string | null;
  shape?: CurveShape | null;
  /** Normalized [x, y] samples, 0..1 with y UP; wins over `shape`. */
  points?: [number, number][] | null;
  role?: RoleName | null;
}

export interface AxesMark {
  x: number;
  label?: string | null;
}

export interface FigureLabel {
  text: string;
  /** Named anchor on a stock glyph ("left_ventricle"). Wins over x/y. */
  part?: string | null;
  /** Anchor point ON the figure, in local coordinates. Optional only because a
      glyph label locates itself by `part`; a freeform figure must supply both. */
  x?: number;
  y?: number;
  side?: 'left' | 'right' | null;
  role?: RoleName | null;
}

export interface CompareColumn {
  header: string;
  rows: string[];
  role?: RoleName | null;
}

/** `shape` is kind-scoped: stack uses the first three, bars the last two. */
export type DiagramShape = 'layers' | 'pyramid' | 'funnel' | 'grouped' | 'stacked';

export interface StackLayer {
  text: string;
  note?: string | null;
  role?: RoleName | null;
}

export interface TimelineEvent {
  /** Short when-marker drawn on the spine: "1789", "Day 3", "pre-2008". */
  at?: string | null;
  text: string;
  role?: RoleName | null;
}

export interface TreeNode {
  text: string;
  role?: RoleName | null;
}

export interface TreeBranch extends TreeNode {
  children?: string[] | null;
}

export interface MatrixQuadrant {
  text: string;
  note?: string | null;
  role?: RoleName | null;
}

export interface VennSet {
  text: string;
  items?: string[] | null;
  role?: RoleName | null;
}

export interface BarItem {
  text: string;
  value: number;
  role?: RoleName | null;
}

export interface EquationTerm {
  /** Must appear verbatim in `expr` — the compiler locates it to anchor the leader. */
  sym: string;
  text: string;
  role?: RoleName | null;
}

export interface GroupEntry {
  /** The group's name, drawn under its crowd ("Democrats"). */
  text: string;
  /** Icon library name shown in the group's speech bubble (board/icons). */
  icon?: string | null;
  /** Up to 3 short lines of what this group stands for. */
  points?: string[] | null;
  role?: RoleName | null;
}

export interface PictureTile {
  /** What the tile shows, drawn under its icon ("Weakened virus"). */
  text: string;
  /** Icon name: bundled (board/icons) or one whose paths came in `icon_paths`. */
  icon?: string | null;
  /** Short line under the label; a timeline's date lands here. */
  note?: string | null;
  role?: RoleName | null;
}

export interface DiagramBlock {
  block: 'diagram';
  placement: 'right' | 'full' | 'center';
  width: number;
  height: number;
  caption?: string | null;
  /** Primitives in LOCAL coordinates (0..width × 0..height). */
  items: DrawCommand[];
  /** Typed diagram kind; absent/null = freeform items. */
  kind?: DiagramKind | null;
  /** Stock glyph name (figure only). Code owns its geometry; `items` is ignored. */
  glyph?: string | null;
  /** Geometry for a glyph that is NOT in this build — synthesised after it was
      cut, stored server-side and sent with the lesson. Shipped glyphs never set
      this; they are already compiled in. See board/glyphs/runtime.ts. */
  glyph_spec?: unknown;
  /** How a model-drawn figure's parts move (figure only, no glyph): a
      MotionSpec whose parts are the `part` tags on `items`. Untrusted; checked
      on the board. See board/rigs/liveMotion.ts. */
  motion?: unknown;
  stages?: FlowStage[] | null; // flow
  nodes?: CycleNode[] | null; // cycle
  links?: string[] | null; // flow/cycle arrow labels
  x?: string | null; // axes: x-axis name
  y?: string | null; // axes: y-axis name
  curves?: AxesCurve[] | null; // axes
  marks?: AxesMark[] | null; // axes
  labels?: FigureLabel[] | null; // figure
  columns?: CompareColumn[] | null; // compare
  title?: string | null; // cycle hub title
  shape?: DiagramShape | null; // stack | bars
  layers?: StackLayer[] | null; // stack
  events?: TimelineEvent[] | null; // timeline
  root?: TreeNode | null; // tree
  branches?: TreeBranch[] | null; // tree
  quadrants?: MatrixQuadrant[] | null; // matrix (reuses x / y for the axis names)
  sets?: VennSet[] | null; // venn
  overlap?: string[] | null; // venn
  bars?: BarItem[] | null; // bars
  unit?: string | null; // bars
  expr?: string | null; // equation
  terms?: EquationTerm[] | null; // equation
  groups?: GroupEntry[] | null; // groups
  tiles?: PictureTile[] | null; // picture
  linked?: boolean | null; // picture: arrows tile to tile
  /** SVG paths (24x24 box) for icons outside the bundled set, resolved by the
      backend from the full Material set and sent with the lesson. */
  icon_paths?: Record<string, string[]> | null;
}

export type LessonBlock = TextBlock | DiagramBlock;

export interface LessonStep {
  narration: string;
  draws: DrawCommand[];
  /** v2 lessons carry semantic blocks; `draws` stays empty until laid out. */
  blocks?: LessonBlock[];
  scene: number;
  scene_title: string;
  /** Drives an animated figure in this scene from this step on (sticky until a
      later step changes it). */
  animate?: AnimateDirective | null;
}

export interface Lesson {
  title: string;
  steps: LessonStep[];
  scene_count: number;
  quizzes?: SceneQuiz[];
  /** False = the learner asked for a teaching-only lesson. Distinguishes an
   *  intentional opt-out from quiz generation having failed — both leave
   *  `quizzes` empty. */
  include_quiz?: boolean;
  /** 1 = legacy absolute coordinates, 2 = semantic blocks. */
  dsl_version?: number;
  /** Links this lesson to its usage_events rows on the admin dashboard. */
  request_id?: string;
  /** Stable content id (the lesson cache key). Addresses this lesson's
   *  pre-rendered narration audio at /api/narration/{lesson_id}/{step}.
   *  Absent when the lesson cache is off — narration audio is stored there. */
  lesson_id?: string;
}

export interface LessonParams {
  topic: string;
  name: string;
  ageGroup: string;
  difficulty: string;
  recaptchaToken: string;
  language?: 'english' | 'urdu';
  length?: LessonLength;
  /** Defaults to true. False = skip the quiz, spend that budget on teaching. */
  includeQuiz?: boolean;
  /** Defaults to FALSE — search is opt-in. True = run the grounded research pass
   *  (web search, ~150k research tokens) and move the whole request to the
   *  premium Claude model, which is the only tier the search tool runs on. */
  webSearch?: boolean;
}

/** How much lesson to generate.

    The first three are BREADTH — how much ground gets covered. `max` is a
    different axis: same breadth as `detailed`, but the board spends its extra
    budget on FIDELITY (3D glyphs, a third diagram per scene, more labelled
    parts). Defined once here because it has to agree with the backend's
    `Literal` in models/requests.py, and three separate copies of the union is
    exactly how one of them gets missed. */
export type LessonLength = 'micro' | 'short' | 'detailed' | 'max';

/* ── Quiz types ────────────────────────────────────── */

export interface QuizOption {
  label: string;
  text: string;
}

export interface QuizQuestion {
  question: string;
  options: QuizOption[];
  correct: string;
  difficulty: 'easy' | 'medium' | 'hard';
  explanation: string;
}

export interface SceneQuiz {
  scene: number;
  scene_title: string;
  questions: QuizQuestion[];
}

export interface QuizAnswer {
  scene: number;
  questionIndex: number;
  selected: string | null;
  correct: string;
  isCorrect: boolean;
}

export interface QuizResults {
  totalQuestions: number;
  correctCount: number;
  score: number; // 0-100
  passed: boolean; // score >= 70
  perScene: {
    scene: number;
    sceneTitle: string;
    correct: number;
    total: number;
  }[];
  answers: QuizAnswer[];
}
