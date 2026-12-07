/**
 * Lesson notes as a PDF — one page per board frame, plus what was said over it.
 *
 * The board wipes itself between scenes: ChalkboardCanvas only renders draws
 * whose step shares the current step's `scene`, so everything a scene put up
 * disappears the moment the next one starts. A learner who wants to revise has
 * nothing to go back to. This captures each scene at its fullest — the state the
 * board was in immediately before that wipe — and stacks the frames into a
 * printable handout.
 *
 * Nothing here watches playback. The frames are re-derived from the lesson data
 * through the same layout engine the board uses, so the export is identical
 * whether it is taken at step 1 or after the lesson ends, and does not depend on
 * the learner having sat through the whole thing.
 *
 * Pages are rasterized rather than written as PDF text. jsPDF's built-in faces
 * are Latin-only, which would silently drop every Urdu lesson; drawing to a
 * canvas in the live document uses the real loaded typefaces and shapes Urdu
 * correctly. See board/canvasRenderer.ts for why the SVG is not reused.
 */
import type { DrawCommand, Lesson } from '../types/lesson';
import { layoutLesson } from '../board/layoutEngine';
import { BOARD_H, BOARD_W, renderBoardFrame, roundRectPath } from '../board/canvasRenderer';
import { BOARD_DISPLAY_STACK, BOARD_FONT_STACK } from '../board/measure';
import { L } from '../theme/lessonTokens';
import faceImg from '../assets/avatar/sirjee-face.png';

/** Resolves once the mascot art is decoded, so the cover page can drawImage it synchronously. */
function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('Sir Jee mascot art failed to load.'));
    img.src = src;
  });
}

/** One board wipe: everything a scene had drawn, at its final state. */
export interface SceneFrame {
  scene: number;
  title: string;
  draws: DrawCommand[];
  /** Each step's narration, in order — what was said while this frame was built. */
  narration: string[];
}

export interface LessonPdfMeta {
  topic: string;
  learnerName?: string;
  /** Defaults to now — injectable so the filename and cover are testable. */
  date?: Date;
}

/* ── Page geometry (PDF points, A4 portrait) ──────────── */

const PAGE_W = 595;
const PAGE_H = 842;
const MARGIN = 44;
const CONTENT_W = PAGE_W - MARGIN * 2;
const BOARD_PDF_H = (CONTENT_W * BOARD_H) / BOARD_W;
/** Canvas oversampling. 2.4x keeps board labels crisp at print size. */
const SCALE = 2.4;
const NARRATION_SIZE = 10.5;
const NARRATION_LEADING = 16.5;
const FOOTER_TOP = PAGE_H - 46;

/* ── Frame extraction (pure — the tested half) ────────── */

/**
 * The lesson's board frames, in the order the learner saw them.
 *
 * Grouped by scene number rather than by contiguous run: that is exactly what
 * ChalkboardCanvas shows, since it filters every step up to the current one by
 * scene equality.
 */
export function sceneFrames(lesson: Lesson): SceneFrame[] {
  const perStep = layoutLesson(lesson);
  const order: number[] = [];
  const byScene = new Map<number, SceneFrame>();

  lesson.steps.forEach((step, i) => {
    const key = step.scene ?? 0;
    let frame = byScene.get(key);
    if (!frame) {
      frame = { scene: key, title: step.scene_title || `Scene ${key}`, draws: [], narration: [] };
      byScene.set(key, frame);
      order.push(key);
    }
    frame.draws.push(...(perStep[i] ?? []));
    const said = (step.narration || '').trim();
    if (said) frame.narration.push(said);
  });

  return order.map((k) => byScene.get(k)!).filter((f) => f.draws.length > 0);
}

/** Greedy word wrap. A word wider than the column is broken rather than clipped. */
export function wrapText(
  text: string,
  maxWidth: number,
  measure: (s: string) => number,
): string[] {
  const words = text.split(/\s+/).filter(Boolean);
  const lines: string[] = [];
  let line = '';

  for (const word of words) {
    const next = line ? `${line} ${word}` : word;
    if (line && measure(next) > maxWidth) {
      lines.push(line);
      line = word;
    } else {
      line = next;
    }
    // Single unbreakable token (a long URL, a formula) — cut it to fit.
    while (measure(line) > maxWidth && line.length > 1) {
      let cut = line.length;
      while (cut > 1 && measure(line.slice(0, cut)) > maxWidth) cut--;
      lines.push(line.slice(0, cut));
      line = line.slice(cut);
    }
  }
  if (line) lines.push(line);
  return lines;
}

/** Narration paragraphs as display lines, one blank line between paragraphs. */
export function narrationLines(
  paragraphs: string[],
  maxWidth: number,
  measure: (s: string) => number,
): string[] {
  const out: string[] = [];
  for (const para of paragraphs) {
    const lines = wrapText(para, maxWidth, measure);
    if (!lines.length) continue;
    if (out.length) out.push('');
    out.push(...lines);
  }
  return out;
}

/**
 * Split lines across pages. The first page holds the board frame so it takes
 * fewer lines than the continuation pages that follow it.
 */
export function paginateLines(lines: string[], firstMax: number, restMax: number): string[][] {
  const first = Math.max(1, Math.floor(firstMax));
  const rest = Math.max(1, Math.floor(restMax));
  const pages: string[][] = [lines.slice(0, first)];

  let i = first;
  while (i < lines.length) {
    // A page never opens on the blank line that separated two paragraphs.
    if (lines[i] === '') i++;
    if (i >= lines.length) break;
    pages.push(lines.slice(i, i + rest));
    i += rest;
  }
  return pages;
}

/** Vertical budget of a scene page, given where its wrapped title ended.
 *  Pure so the one thing that silently ruins a page — a board or a paragraph
 *  running under the footer — is checked without a canvas. */
export function scenePageBudget(headEnd: number) {
  const boardTop = headEnd + 26;
  const boardBottom = boardTop + BOARD_PDF_H;
  const notesTop = boardBottom + 26;
  return {
    boardTop,
    boardBottom,
    notesTop,
    footerTop: FOOTER_TOP,
    /** Narration lines that fit under the board frame. */
    firstMax: Math.floor((FOOTER_TOP - notesTop - 20) / NARRATION_LEADING),
    /** Narration lines on a continuation page, which carries no board. */
    restMax: Math.floor((FOOTER_TOP - (MARGIN + 46)) / NARRATION_LEADING),
  };
}

export function pdfFileName(lessonTitle: string, topic: string, date = new Date()): string {
  const slug = (lessonTitle || topic || 'lesson')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48);
  const stamp = date.toISOString().slice(0, 10);
  return `${slug || 'lesson'}-notes-${stamp}.pdf`;
}

/* ── Canvas page painting ─────────────────────────────── */

type TextCtx = CanvasRenderingContext2D & { letterSpacing?: string };

/** Urdu lessons carry Arabic-script text; canvas needs the base direction set
 *  or trailing punctuation and digits land on the wrong end of the line. */
const isRtl = (s: string) => /[\u0600-\u06FF\u0750-\u077F]/.test(s);

function font(
  ctx: CanvasRenderingContext2D,
  weight: number,
  size: number,
  stack = BOARD_FONT_STACK,
  spacing = 0,
  style = '',
) {
  ctx.font = `${style} ${weight} ${size}px ${stack}`.trim();
  (ctx as TextCtx).letterSpacing = `${spacing}px`;
}

/** Draw one line inside [x, x + width], flipping to right-aligned for RTL text. */
function line(ctx: CanvasRenderingContext2D, text: string, x: number, width: number, baseline: number) {
  const rtl = isRtl(text);
  ctx.direction = rtl ? 'rtl' : 'ltr';
  ctx.textAlign = rtl ? 'right' : 'left';
  ctx.fillText(text, rtl ? x + width : x, baseline);
  ctx.direction = 'ltr';
  ctx.textAlign = 'left';
}

/** Small uppercase mono label — the section markers running down every page. */
function kicker(ctx: CanvasRenderingContext2D, text: string, x: number, baseline: number, color: string = L.ink.faint) {
  font(ctx, 700, 8.5, L.font.mono, 1.3);
  ctx.fillStyle = color;
  ctx.textAlign = 'left';
  ctx.fillText(text.toUpperCase(), x, baseline);
}

function rule(ctx: CanvasRenderingContext2D, y: number, color: string = L.rule.line) {
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(MARGIN, y);
  ctx.lineTo(PAGE_W - MARGIN, y);
  ctx.stroke();
}

function footer(ctx: CanvasRenderingContext2D, left: string, right: string) {
  rule(ctx, PAGE_H - 40, L.rule.soft);
  font(ctx, 500, 8.5, L.font.mono, 0.4);
  ctx.fillStyle = L.ink.faint;
  ctx.textAlign = 'left';
  ctx.fillText(left.slice(0, 70), MARGIN, PAGE_H - 26);
  ctx.textAlign = 'right';
  ctx.fillText(right, PAGE_W - MARGIN, PAGE_H - 26);
  ctx.textAlign = 'left';
}

/** Title block. Returns the y the page body may continue from. */
function heading(ctx: CanvasRenderingContext2D, text: string, top: number, size: number, maxLines: number): number {
  font(ctx, 700, size, BOARD_DISPLAY_STACK, -0.01 * size);
  ctx.fillStyle = L.ink.strong;
  const leading = size * 1.26;
  const lines = wrapText(text, CONTENT_W, (s) => ctx.measureText(s).width).slice(0, maxLines);
  lines.forEach((t, i) => line(ctx, t, MARGIN, CONTENT_W, top + leading * (i + 1) - size * 0.28));
  return top + leading * Math.max(1, lines.length);
}

function drawBoard(ctx: CanvasRenderingContext2D, draws: DrawCommand[], top: number) {
  // Rounded cream screen, the shape of the board without its bezel.
  const screen = () => roundRectPath(ctx, MARGIN, top, CONTENT_W, BOARD_PDF_H, 10);

  ctx.save();
  screen();
  ctx.clip();
  ctx.translate(MARGIN, top);
  ctx.scale(CONTENT_W / BOARD_W, CONTENT_W / BOARD_W);
  renderBoardFrame(ctx, draws);
  ctx.restore();

  // save/restore does not carry the current path back, and the frame just left
  // its own behind — rebuild the outline before drawing it.
  screen();
  ctx.strokeStyle = L.rule.line;
  ctx.lineWidth = 1;
  ctx.stroke();
}

/* ── Assembly ─────────────────────────────────────────── */

function newCanvas(): { canvas: HTMLCanvasElement; ctx: CanvasRenderingContext2D } {
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(PAGE_W * SCALE);
  canvas.height = Math.round(PAGE_H * SCALE);
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('This browser would not give the page a canvas to draw on.');
  return { canvas, ctx };
}

function startPage(ctx: CanvasRenderingContext2D) {
  ctx.setTransform(SCALE, 0, 0, SCALE, 0, 0);
  ctx.clearRect(0, 0, PAGE_W, PAGE_H);
  ctx.fillStyle = L.paper.raised;
  ctx.fillRect(0, 0, PAGE_W, PAGE_H);
  ctx.textBaseline = 'alphabetic';
  ctx.direction = 'ltr';
  ctx.textAlign = 'left';
  ctx.globalAlpha = 1;
  ctx.setLineDash([]);
}

/**
 * Build the notes PDF and hand it to the browser as a download.
 * Returns the number of pages written.
 */
export async function downloadLessonPdf(lesson: Lesson, meta: LessonPdfMeta): Promise<number> {
  const frames = sceneFrames(lesson);
  if (!frames.length) throw new Error('Nothing has been drawn on the board yet.');

  // Text is wrapped against measured widths, so the board's typefaces have to be
  // live first — otherwise a cold export wraps against a fallback face and every
  // line lands short.
  if (typeof document !== 'undefined' && document.fonts?.ready) await document.fonts.ready;

  const [{ default: JsPDF }, logoImg] = await Promise.all([import('jspdf'), loadImage(faceImg)]);
  const date = meta.date ?? new Date();
  const title = lesson.title || meta.topic;
  const { canvas, ctx } = newCanvas();

  const pdf = new JsPDF({ orientation: 'portrait', unit: 'pt', format: [PAGE_W, PAGE_H] });
  pdf.setProperties({
    title: `${title} — lesson notes`,
    subject: meta.topic,
    author: 'Sir Jee AI',
    creator: 'Sir Jee AI',
  });

  let pageCount = 0;
  const commit = () => {
    if (pageCount) pdf.addPage([PAGE_W, PAGE_H], 'portrait');
    pdf.addImage(canvas.toDataURL('image/jpeg', 0.92), 'JPEG', 0, 0, PAGE_W, PAGE_H);
    pageCount++;
  };
  // The whole build is synchronous canvas work; yielding between pages keeps a
  // twelve-scene lesson from freezing the tab.
  const breathe = () => new Promise((r) => setTimeout(r, 0));

  /* Cover */
  startPage(ctx);
  ctx.save();
  roundRectPath(ctx, MARGIN, 92, 26, 26, 13);
  ctx.clip();
  ctx.drawImage(logoImg, MARGIN, 92, 26, 26);
  ctx.restore();
  kicker(ctx, 'Sir Jee AI', MARGIN + 36, 110, L.ink.muted);

  kicker(ctx, 'Lesson notes', MARGIN, 168, L.warm.dark);
  let y = heading(ctx, title, 178, 29, 4);

  font(ctx, 500, 13, BOARD_FONT_STACK, 0, 'italic');
  ctx.fillStyle = L.ink.muted;
  line(ctx, `"${meta.topic}"`, MARGIN, CONTENT_W, y + 22);
  y += 44;

  font(ctx, 500, 10, L.font.mono, 0.3);
  ctx.fillStyle = L.ink.faint;
  const who = meta.learnerName ? `${meta.learnerName}  ·  ` : '';
  ctx.fillText(`${who}${date.toLocaleDateString()}  ·  ${frames.length} board frames`, MARGIN, y);
  y += 26;
  rule(ctx, y);
  y += 28;

  kicker(ctx, 'In this lesson', MARGIN, y);
  y += 22;
  const listLeading = Math.min(23, Math.max(15, (FOOTER_TOP - y) / Math.max(1, frames.length)));
  frames.forEach((frame, i) => {
    const baseline = y + listLeading * i + 11;
    if (baseline > FOOTER_TOP) return;
    font(ctx, 700, 9.5, L.font.mono, 0.6);
    ctx.fillStyle = L.ink.faint;
    ctx.textAlign = 'left';
    ctx.fillText(String(i + 1).padStart(2, '0'), MARGIN, baseline);
    font(ctx, 500, 12, BOARD_FONT_STACK);
    ctx.fillStyle = L.ink.body;
    const [head] = wrapText(frame.title, CONTENT_W - 30, (s) => ctx.measureText(s).width);
    line(ctx, head ?? frame.title, MARGIN + 30, CONTENT_W - 30, baseline);
  });
  footer(ctx, title, 'Cover');
  commit();

  /* One page per board frame, continuing onto extra pages when a scene was talky */
  for (let i = 0; i < frames.length; i++) {
    const frame = frames[i];

    font(ctx, 500, NARRATION_SIZE, BOARD_FONT_STACK);
    const lines = narrationLines(frame.narration, CONTENT_W, (s) => ctx.measureText(s).width);

    // How much room the narration gets depends on how far the title wrapped, so
    // open the page and paint its header first — heading() reports where it ended.
    startPage(ctx);
    kicker(ctx, `Scene ${i + 1} of ${frames.length}`, MARGIN, MARGIN + 9);
    const headEnd = heading(ctx, frame.title, MARGIN + 20, 19, 2);
    const { boardTop, notesTop, firstMax, restMax } = scenePageBudget(headEnd);
    const pages = paginateLines(lines, firstMax, restMax);

    for (let p = 0; p < pages.length; p++) {
      if (p > 0) startPage(ctx);
      const isFirst = p === 0;

      if (isFirst) {
        rule(ctx, headEnd + 12);
        drawBoard(ctx, frame.draws, boardTop);
        if (pages[0].length) kicker(ctx, 'What Sir Jee said', MARGIN, notesTop + 9);
      } else {
        kicker(ctx, `Scene ${i + 1} of ${frames.length} — continued`, MARGIN, MARGIN + 9);
        rule(ctx, MARGIN + 20);
      }

      const top = isFirst ? notesTop + 20 : MARGIN + 34;
      font(ctx, 500, NARRATION_SIZE, BOARD_FONT_STACK);
      ctx.fillStyle = L.ink.body;
      pages[p].forEach((text, n) => {
        if (text) line(ctx, text, MARGIN, CONTENT_W, top + NARRATION_LEADING * (n + 1));
      });

      footer(ctx, title, `Scene ${i + 1}${pages.length > 1 ? ` · ${p + 1}/${pages.length}` : ''}`);
      commit();
      await breathe();
    }
  }

  pdf.save(pdfFileName(title, meta.topic, date));
  return pageCount;
}
