/**
 * DrawCommand -> canvas 2D, drawn at full progress.
 *
 * The live board renders to SVG (components/board/DrawCommand.tsx). The PDF
 * export needs the same picture as pixels, and rasterizing that SVG through an
 * <img> — the obvious short path — loses every label: an SVG loaded as an image
 * renders in secure static mode with no access to the document's @font-face
 * rules, and Sora / Plus Jakarta come from Google Fonts. Text would fall back to
 * a system face at widths the layout engine never measured, so it would collide
 * and overflow. Drawing into a canvas that lives in the real document uses the
 * fonts already loaded, and gets Urdu shaping for free.
 *
 * Every branch below mirrors DrawCommand.tsx at progress = 1 — same defaults,
 * same arrowhead geometry, same annotation box. Change one, change the other.
 */
import type {
  DrawAnnotation,
  DrawArrow,
  DrawBrace,
  DrawCircle,
  DrawCommand,
  DrawEllipse,
  DrawLine,
  DrawPath,
  DrawRect,
  DrawText,
} from '../types/lesson';
import { resolveFill, resolveStroke, resolveText } from './roles';
import { BOARD_DISPLAY_STACK, BOARD_FONT_STACK, measureTextWidth } from './measure';
import { L } from '../theme/lessonTokens';

/** The board's SVG viewBox — every draw command is in these units. */
export const BOARD_W = 780;
export const BOARD_H = 680;
/** Ruled-paper spacing, matching the CSS tile ChalkboardCanvas lays over the screen. */
const GRID_STEP = 26;

const strokeC = (c?: string) => resolveStroke(c || '#e8e4d9');
const fillC = (f?: string) => (f && f !== 'none' ? resolveFill(f) : 'none');

/** `letterSpacing` is settable on the 2D context in current browsers and a
 *  harmless no-op where it is not — worth having, since the display face is
 *  measured with it applied. */
type TextCtx = CanvasRenderingContext2D & { letterSpacing?: string };

function setFont(
  ctx: CanvasRenderingContext2D,
  weight: number,
  size: number,
  stack: string,
  spacingPx = 0,
) {
  ctx.font = `${weight} ${size}px ${stack}`;
  (ctx as TextCtx).letterSpacing = `${spacingPx}px`;
}

/** The layout engine emits exactly one shape: `translate(x y) scale(s)`. */
function applyTransform(ctx: CanvasRenderingContext2D, t: string) {
  const m = /translate\(([-\d.]+)[ ,]([-\d.]+)\)(?:\s*scale\(([-\d.]+)\))?/.exec(t);
  if (!m) return;
  ctx.translate(Number(m[1]), Number(m[2]));
  if (m[3]) ctx.scale(Number(m[3]), Number(m[3]));
}

export function roundRectPath(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
) {
  const rr = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.lineTo(x + w - rr, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rr);
  ctx.lineTo(x + w, y + h - rr);
  ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
  ctx.lineTo(x + rr, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - rr);
  ctx.lineTo(x, y + rr);
  ctx.quadraticCurveTo(x, y, x + rr, y);
  ctx.closePath();
}

function fillAndStroke(
  ctx: CanvasRenderingContext2D,
  fill: string,
  stroke: string,
  width: number,
) {
  if (fill !== 'none') {
    ctx.fillStyle = fill;
    ctx.fill();
  }
  ctx.strokeStyle = stroke;
  ctx.lineWidth = width;
  ctx.stroke();
}

/* ── Primitives ───────────────────────────────────────── */

function drawPath(ctx: CanvasRenderingContext2D, cmd: DrawPath) {
  if (!cmd.d) return;
  const p = new Path2D(cmd.d);
  const fill = fillC(cmd.fill);
  if (fill !== 'none') {
    ctx.fillStyle = fill;
    ctx.fill(p);
  }
  ctx.strokeStyle = strokeC(cmd.stroke);
  ctx.lineWidth = cmd.strokeWidth || 2;
  ctx.stroke(p);
}

function drawLine(ctx: CanvasRenderingContext2D, cmd: DrawLine) {
  ctx.setLineDash(cmd.dash ? [6, 4] : []);
  ctx.beginPath();
  ctx.moveTo(cmd.x1, cmd.y1);
  ctx.lineTo(cmd.x2, cmd.y2);
  ctx.strokeStyle = strokeC(cmd.stroke);
  ctx.lineWidth = cmd.strokeWidth || 2;
  ctx.stroke();
  ctx.setLineDash([]);
}

function drawArrow(ctx: CanvasRenderingContext2D, cmd: DrawArrow) {
  const { x1, y1, x2, y2 } = cmd;
  const angle = Math.atan2(y2 - y1, x2 - x1);
  const hs = 9;
  ctx.strokeStyle = strokeC(cmd.stroke);
  ctx.lineWidth = cmd.strokeWidth || 2;

  ctx.setLineDash(cmd.dash ? [6, 4] : []);
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();

  // The head is never dashed, however the shaft was drawn.
  ctx.setLineDash([]);
  ctx.beginPath();
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - hs * Math.cos(angle - 0.4), y2 - hs * Math.sin(angle - 0.4));
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - hs * Math.cos(angle + 0.4), y2 - hs * Math.sin(angle + 0.4));
  ctx.stroke();
}

function drawCircle(ctx: CanvasRenderingContext2D, cmd: DrawCircle) {
  ctx.beginPath();
  ctx.arc(cmd.cx, cmd.cy, Math.abs(cmd.r), 0, Math.PI * 2);
  fillAndStroke(ctx, fillC(cmd.fill), strokeC(cmd.stroke), cmd.strokeWidth || 2);
}

function drawEllipse(ctx: CanvasRenderingContext2D, cmd: DrawEllipse) {
  ctx.beginPath();
  ctx.ellipse(cmd.cx, cmd.cy, Math.abs(cmd.rx), Math.abs(cmd.ry), 0, 0, Math.PI * 2);
  fillAndStroke(ctx, fillC(cmd.fill), strokeC(cmd.stroke), cmd.strokeWidth || 2);
}

function drawRect(ctx: CanvasRenderingContext2D, cmd: DrawRect) {
  roundRectPath(ctx, cmd.x, cmd.y, cmd.w, cmd.h, cmd.rx || 0);
  fillAndStroke(ctx, fillC(cmd.fill), strokeC(cmd.stroke), cmd.strokeWidth || 1);
}

function drawTextCmd(ctx: CanvasRenderingContext2D, cmd: DrawText) {
  const content = cmd.content || '';
  if (!content) return;
  const isDisplay = cmd.font === 'display';
  const fs = cmd.fontSize || 20;
  setFont(
    ctx,
    isDisplay ? 700 : 500,
    fs,
    isDisplay ? BOARD_DISPLAY_STACK : BOARD_FONT_STACK,
    isDisplay ? -0.01 * fs : 0,
  );
  // SVG text-anchor is direction-relative, but the board renders left-to-right
  // even for Urdu content, so start/end are the left/right edges.
  ctx.textAlign = cmd.anchor === 'start' ? 'left' : cmd.anchor === 'end' ? 'right' : 'center';
  ctx.textBaseline = 'alphabetic'; // SVG y is the baseline
  ctx.fillStyle = resolveText(cmd.color || '#e8e4d9');
  ctx.fillText(content, cmd.x, cmd.y);
}

function drawAnnotation(ctx: CanvasRenderingContext2D, cmd: DrawAnnotation) {
  const content = cmd.content || '';
  const c = resolveText(cmd.color || '#e8e4d9');
  const fs = cmd.fontSize || 18;
  const pad = 9;
  const bw = measureTextWidth(content, fs, 600) + pad * 2;
  const bh = fs + pad * 2;

  roundRectPath(ctx, cmd.x - bw / 2, cmd.y - bh / 2, bw, bh, 7);
  ctx.fillStyle = '#FFF7EA';
  ctx.fill();
  ctx.save();
  ctx.globalAlpha = 0.55;
  ctx.strokeStyle = c;
  ctx.lineWidth = 1.25;
  ctx.stroke();
  ctx.restore();

  setFont(ctx, 600, fs, BOARD_FONT_STACK);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'alphabetic';
  ctx.fillStyle = c;
  ctx.fillText(content, cmd.x, cmd.y + fs * 0.35);
}

function drawBrace(ctx: CanvasRenderingContext2D, cmd: DrawBrace) {
  const { x, y, height, side, label } = cmd;
  const c = resolveText(cmd.color || '#e8e4d9');
  const dir = side === 'left' ? -1 : 1;
  const mid = y + height / 2;

  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.bezierCurveTo(x + 12 * dir, y, x + 12 * dir, mid - 8, x + 18 * dir, mid);
  ctx.bezierCurveTo(x + 12 * dir, mid + 8, x + 12 * dir, y + height, x, y + height);
  ctx.strokeStyle = c;
  ctx.lineWidth = 1.5;
  ctx.stroke();

  if (!label) return;
  setFont(ctx, 600, 16, BOARD_FONT_STACK);
  ctx.textAlign = side === 'left' ? 'right' : 'left';
  ctx.textBaseline = 'alphabetic';
  ctx.fillStyle = c;
  ctx.fillText(label, x + 24 * dir, mid + 5);
}

/* ── Dispatcher ───────────────────────────────────────── */

export function drawCommandToCanvas(ctx: CanvasRenderingContext2D, cmd: DrawCommand) {
  if (!cmd || !cmd.type) return;
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  if (cmd.transform) applyTransform(ctx, cmd.transform);
  switch (cmd.type) {
    case 'path': drawPath(ctx, cmd); break;
    case 'line': drawLine(ctx, cmd); break;
    case 'arrow': drawArrow(ctx, cmd); break;
    case 'circle': drawCircle(ctx, cmd); break;
    case 'ellipse': drawEllipse(ctx, cmd); break;
    case 'rect': drawRect(ctx, cmd); break;
    case 'text': drawTextCmd(ctx, cmd); break;
    case 'annotation': drawAnnotation(ctx, cmd); break;
    case 'brace': drawBrace(ctx, cmd); break;
  }
  ctx.restore();
}

/**
 * Paint one board frame — cream surface, ruled grid, then every command — into
 * the 780x680 box at the context's current origin. Callers translate/scale/clip
 * first, so the same routine serves any output size.
 */
export function renderBoardFrame(
  ctx: CanvasRenderingContext2D,
  draws: DrawCommand[],
  { grid = true }: { grid?: boolean } = {},
) {
  ctx.save();
  ctx.fillStyle = L.board.surface;
  ctx.fillRect(0, 0, BOARD_W, BOARD_H);

  if (grid) {
    ctx.strokeStyle = L.board.grid;
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x = 0; x <= BOARD_W; x += GRID_STEP) {
      ctx.moveTo(x, 0);
      ctx.lineTo(x, BOARD_H);
    }
    for (let y = 0; y <= BOARD_H; y += GRID_STEP) {
      ctx.moveTo(0, y);
      ctx.lineTo(BOARD_W, y);
    }
    ctx.stroke();
  }

  for (const cmd of draws) drawCommandToCanvas(ctx, cmd);
  ctx.restore();
}
