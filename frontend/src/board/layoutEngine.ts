/* Deterministic board layout engine for v2 (semantic block) lessons.

   The LLM describes WHAT to teach (heading / para / bullet / diagram blocks);
   this module decides WHERE everything goes: cursor-flow text layout with real
   text measurement, bullet markers before the text, computed underlines and
   strikes, and diagrams confined to reserved regions. Output is plain
   positioned DrawCommands, so the animated SVG renderer is unchanged.

   Legacy (v1) steps with absolute-coordinate draws pass through verbatim. */

import type {
  DiagramBlock,
  DrawCommand,
  Lesson,
  LessonStep,
  TextBlock,
} from '../types/lesson';
import { measureTextWidth, BOARD_DISPLAY_STACK } from './measure';
import { compileDiagram } from './diagrams';

/* Board geometry — must match the 780×680 viewBox and the backend safe area. */
const BOARD_CX = 390;
const MARGIN_L = 60;
const MARGIN_R = 720;
const CONTENT_TOP = 84;
const CONTENT_BOTTOM = 620;

/* Right-diagram column. Text narrows to end before it while it's occupied. */
const RIGHT_COL_X = 440;
const COL_GUTTER = 18;

const CHALK = '#e8e4d9';        // body default (remapped to ink by the renderer)
const HEADING_INK = '#2A2320';  // espresso — every heading, for a consistent theme
const HEADING_RULE = '#E17C34'; // brand-orange swash under the heading (like the hero)
const CAPTION_COLOR = '#b9c4b9';

const BULLET_GAP = 22; // marker column width before bullet text
const INDENT_W = 26;
const MIN_LINE_W = 90; // never wrap into a sliver narrower than this
const MIN_DIAGRAM_SCALE = 0.4;
/* Diagrams are authored at board scale — scaling them UP inflates stroke
   weight and label sizes, so small diagrams render at their declared size. */
const MAX_UPSCALE = 1.0;
/** A dry run is the whole of what its scene teaches, written in small boxes:
    it may grow to fill the board's width, where a drawing is never upscaled. */
const RUN_UPSCALE = 1.5;

interface Rect {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

interface LayoutParams {
  bodyFs: number;
  lineH: number;
  blockGap: number;
  headGap: number;
  diagramScale: number;
}

/* Tried in order until the scene fits vertically — compress spacing first,
   then shrink diagrams, then drop the body font a step.

   The ladder starts at 20 rather than 18: board type is read from across a
   room or through a compressed video player, and a scene that cannot afford
   20 simply falls to the next rung. The old top rung is still in here, so no
   scene renders SMALLER than it used to — only the roomy ones grow. */
const PARAM_LADDER: LayoutParams[] = [
  { bodyFs: 20, lineH: 1.42, blockGap: 14, headGap: 16, diagramScale: 1 },
  { bodyFs: 20, lineH: 1.32, blockGap: 11, headGap: 13, diagramScale: 1 },
  { bodyFs: 19, lineH: 1.3, blockGap: 10, headGap: 12, diagramScale: 0.95 },
  { bodyFs: 18, lineH: 1.42, blockGap: 13, headGap: 15, diagramScale: 1 },
  { bodyFs: 18, lineH: 1.3, blockGap: 10, headGap: 12, diagramScale: 1 },
  { bodyFs: 18, lineH: 1.26, blockGap: 9, headGap: 11, diagramScale: 0.85 },
  { bodyFs: 16, lineH: 1.24, blockGap: 8, headGap: 10, diagramScale: 0.82 },
  /* Last rung, for a scene carrying TWO diagrams and a full page of text —
     which `length=max` makes reachable, since it raises the per-scene diagram
     budget to three. Without it such a scene ran 20-odd units off the bottom
     edge of the board: the engine warned and drew it anyway, which on a
     recorded lesson is a bullet with its descenders cut off. */
  { bodyFs: 15, lineH: 1.22, blockGap: 7, headGap: 9, diagramScale: 0.7 },
];

const r1 = (n: number) => Math.round(n * 10) / 10;

/** Right edge available for text in the vertical band [y0, y1]. */
function availRight(y0: number, y1: number, reserved: Rect[]): number {
  let edge = MARGIN_R;
  for (const r of reserved) {
    if (r.y0 < y1 && y0 < r.y1) edge = Math.min(edge, r.x0 - COL_GUTTER);
  }
  return edge;
}

/** Greedy word wrap: longest prefix of `words` that fits in maxW. */
function takeLine(
  words: string[],
  fontSize: number,
  maxW: number,
  fontStack?: string,
  fontWeight = 600,
): { line: string; rest: string[] } {
  let count = 1;
  let line = words[0];
  while (count < words.length) {
    const candidate = `${line} ${words[count]}`;
    if (measureTextWidth(candidate, fontSize, fontWeight, fontStack) > maxW) break;
    line = candidate;
    count += 1;
  }
  return { line, rest: words.slice(count) };
}

interface SceneState {
  cursor: number;
  reserved: Rect[];
  firstHeading: boolean;
  overflow: boolean;
}

function placeHeading(block: TextBlock, state: SceneState, p: LayoutParams, out: DrawCommand[]): void {
  // Ratios chosen so the 18 rung still yields exactly the old 24 / 20.
  const fs = Math.round(p.bodyFs * (state.firstHeading ? 1.34 : 1.12));
  const color = HEADING_INK;
  const words = block.text.trim().split(/\s+/);
  let remaining = words.length ? words : [''];
  let lastWidth = 0;
  while (remaining.length && remaining[0] !== '') {
    const y0 = state.cursor;
    const rightEdge = availRight(y0, y0 + fs * p.lineH, state.reserved);
    const cx = (MARGIN_L + rightEdge) / 2 || BOARD_CX;
    const { line, rest } = takeLine(remaining, fs, Math.max(MIN_LINE_W, rightEdge - MARGIN_L), BOARD_DISPLAY_STACK, 700);
    remaining = rest;
    const baseline = state.cursor + fs * 0.8;
    out.push({ type: 'text', x: r1(cx), y: r1(baseline), content: line, color, fontSize: fs, anchor: 'middle', font: 'display' });
    lastWidth = measureTextWidth(line, fs, 700, BOARD_DISPLAY_STACK);
    state.cursor += fs * p.lineH;
    if (remaining.length === 0) {
      // Brand-orange swash beneath the (last line of the) heading — like the hero.
      const half = lastWidth / 2 + 10;
      out.push({
        type: 'line',
        x1: r1(cx - half), y1: r1(state.cursor - 1),
        x2: r1(cx + half), y2: r1(state.cursor - 1),
        stroke: HEADING_RULE, strokeWidth: 2.5,
      });
    }
  }
  state.cursor += p.headGap;
  state.firstHeading = false;
}

function placeFlowText(block: TextBlock, state: SceneState, p: LayoutParams, out: DrawCommand[]): void {
  const fs = p.bodyFs;
  const isBullet = block.block === 'bullet';
  const indentX = block.indent ? INDENT_W : 0;
  const markerX = MARGIN_L + indentX + 8;
  const textLeft = MARGIN_L + indentX + (isBullet ? BULLET_GAP : 0);
  const color = block.color || CHALK;
  const lineHpx = fs * p.lineH;

  let remaining = block.text.trim().split(/\s+/).filter(Boolean);
  if (!remaining.length) return;
  let first = true;
  while (remaining.length) {
    const rightEdge = availRight(state.cursor, state.cursor + lineHpx, state.reserved);
    const maxW = Math.max(MIN_LINE_W, rightEdge - textLeft);
    const { line, rest } = takeLine(remaining, fs, maxW);
    remaining = rest;
    const baseline = state.cursor + fs * 0.8;

    if (first && isBullet) {
      out.push({
        type: 'circle',
        cx: r1(markerX), cy: r1(baseline - fs * 0.28), r: 3.5,
        stroke: color, fill: color, strokeWidth: 1,
      });
    }
    out.push({ type: 'text', x: r1(textLeft), y: r1(baseline), content: line, color, fontSize: fs, anchor: 'start' });

    const w = measureTextWidth(line, fs);
    if (block.emphasis === 'underline') {
      out.push({
        type: 'line',
        x1: r1(textLeft), y1: r1(baseline + fs * 0.18),
        x2: r1(textLeft + w), y2: r1(baseline + fs * 0.18),
        stroke: color, strokeWidth: 1.5,
      });
    } else if (block.emphasis === 'strike') {
      out.push({
        type: 'line',
        x1: r1(textLeft - 3), y1: r1(baseline - fs * 0.28),
        x2: r1(textLeft + w + 3), y2: r1(baseline - fs * 0.28),
        stroke: color, strokeWidth: 1.5,
      });
    }
    state.cursor += lineHpx;
    first = false;
  }
  state.cursor += p.blockGap;
}

/** Emit diagram items translated+scaled into board space via one shared transform. */
function emitDiagramItems(items: DrawCommand[], x0: number, y0: number, scale: number, out: DrawCommand[]): void {
  const transform = `translate(${r1(x0)} ${r1(y0)}) scale(${Math.round(scale * 1000) / 1000})`;
  for (const item of items) {
    out.push({ ...item, transform });
  }
}

/** Scale a diagram to its region: fit width (never upscale), then fit the
    available height. Below MIN_DIAGRAM_SCALE the scene is flagged so the
    param ladder retries, but the diagram keeps a FITTING scale — at worst a
    ~60px spill past the content bottom, never a float over later content. */
function fitDiagramScale(dW: number, dH: number, regionW: number, availH: number, state: SceneState, p: LayoutParams, maxUp = MAX_UPSCALE): number {
  let scale = Math.min(regionW / dW, maxUp) * p.diagramScale;
  if (dH * scale > availH) {
    scale = availH / dH;
  }
  if (scale < MIN_DIAGRAM_SCALE) {
    state.overflow = true;
    scale = Math.max(scale, Math.max(availH, 60) / dH);
  }
  return scale;
}

function placeDiagram(block: DiagramBlock, state: SceneState, p: LayoutParams, out: DrawCommand[]): void {
  // Typed kinds compile to primitives with an intrinsic size; freeform blocks
  // use their declared box. A failed compile falls back to freeform items.
  const compiled = block.kind ? compileDiagram(block) : null;
  const items = compiled ? compiled.items : block.items;
  if (!items?.length) return;
  const dW = compiled ? compiled.width : block.width;
  const dH = compiled ? compiled.height : block.height;
  const originX = compiled?.originX ?? 0;

  const captionH = block.caption ? 24 : 0;
  const maxUp = (block.glyph_spec as { kind?: unknown } | null | undefined)?.kind === 'trace' ? RUN_UPSCALE : MAX_UPSCALE;
  const asRight = block.placement === 'right' && (compiled ? compiled.rightEligible : block.width <= 320);

  if (asRight) {
    const regionW = MARGIN_R - RIGHT_COL_X;
    // Stack below any other right-column reservation.
    let top = state.cursor;
    for (const r of state.reserved) {
      if (r.x1 > RIGHT_COL_X && r.y1 + 10 > top) top = r.y1 + 10;
    }
    const scale = fitDiagramScale(dW, dH, regionW, CONTENT_BOTTOM - top - captionH, state, p, maxUp);
    const w = dW * scale;
    const h = dH * scale;
    const x0 = RIGHT_COL_X + (regionW - w) / 2;
    emitDiagramItems(items, x0 + originX * scale, top, scale, out);
    if (block.caption) {
      out.push({
        type: 'text',
        x: r1(RIGHT_COL_X + regionW / 2), y: r1(top + h + 18),
        content: block.caption, color: CAPTION_COLOR, fontSize: 15, anchor: 'middle',
      });
    }
    state.reserved.push({ x0: RIGHT_COL_X, y0: top - 6, x1: MARGIN_R, y1: top + h + captionH + 8 });
    // Text keeps flowing at the current cursor, narrowed beside the region.
    return;
  }

  // full / center: a dedicated full-width band. A full band always spans the
  // right column, so it must start below any live reservation there — not at
  // the flow cursor, which keeps running beside a right diagram.
  let top = state.cursor;
  for (const r of state.reserved) {
    if (r.y1 + 10 > top) top = r.y1 + 10;
  }
  const regionW = MARGIN_R - MARGIN_L;
  const scale = fitDiagramScale(dW, dH, regionW, CONTENT_BOTTOM - top - captionH, state, p, maxUp);
  const w = dW * scale;
  const h = dH * scale;
  const x0 = MARGIN_L + (regionW - w) / 2;
  emitDiagramItems(items, x0 + originX * scale, top, scale, out);
  let bottom = top + h;
  if (block.caption) {
    out.push({
      type: 'text',
      x: BOARD_CX, y: r1(bottom + 18),
      content: block.caption, color: CAPTION_COLOR, fontSize: 15, anchor: 'middle',
    });
    bottom += captionH;
  }
  state.cursor = bottom + p.blockGap;
}

function layoutSceneSteps(steps: LessonStep[], p: LayoutParams): { perStep: DrawCommand[][]; overflow: boolean } {
  const state: SceneState = {
    cursor: CONTENT_TOP,
    reserved: [],
    firstHeading: true,
    overflow: false,
  };
  const perStep: DrawCommand[][] = [];

  for (const step of steps) {
    const out: DrawCommand[] = [];
    if (step.blocks?.length) {
      for (const block of step.blocks) {
        if (block.block === 'diagram') placeDiagram(block, state, p, out);
        else if (block.block === 'heading') placeHeading(block, state, p, out);
        else placeFlowText(block, state, p, out);
        if (state.cursor > CONTENT_BOTTOM + 1) state.overflow = true;
      }
    } else if (step.draws?.length) {
      // Mixed/legacy step inside a v2 scene — render its draws verbatim.
      out.push(...step.draws);
    }
    perStep.push(out);
  }

  for (const r of state.reserved) {
    if (r.y1 > CONTENT_BOTTOM + 2) state.overflow = true;
  }
  return { perStep, overflow: state.overflow };
}

/** Positioned draw commands for every step of the lesson (indexed like lesson.steps).
    v2 scenes are laid out; legacy scenes pass through their absolute draws. */
export function layoutLesson(lesson: Lesson): DrawCommand[][] {
  const out: DrawCommand[][] = lesson.steps.map((s) => s.draws ?? []);

  const sceneIndices = new Map<number, number[]>();
  lesson.steps.forEach((step, i) => {
    const key = step.scene ?? 0;
    const list = sceneIndices.get(key);
    if (list) list.push(i);
    else sceneIndices.set(key, [i]);
  });

  for (const idxs of sceneIndices.values()) {
    const steps = idxs.map((i) => lesson.steps[i]);
    if (!steps.some((s) => s.blocks && s.blocks.length > 0)) continue; // legacy scene

    let result = layoutSceneSteps(steps, PARAM_LADDER[0]);
    for (let i = 1; i < PARAM_LADDER.length && result.overflow; i++) {
      result = layoutSceneSteps(steps, PARAM_LADDER[i]);
    }
    if (result.overflow) {
      console.warn('[layoutEngine] scene still overflows after compression — content over budget');
    }
    idxs.forEach((globalIdx, k) => {
      out[globalIdx] = result.perStep[k];
    });
  }
  return out;
}
