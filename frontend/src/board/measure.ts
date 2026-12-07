/* Text measurement for the board layout engine.
   Uses a shared offscreen canvas with the same font stack the SVG renderer
   draws with, so measured widths match what actually lands on the board.
   Falls back to a width estimate when canvas 2D is unavailable (tests). */

// The board now uses the same typefaces as the landing page: Plus Jakarta Sans
// for body text, Sora for headings. Measurement uses the same stacks the SVG
// renderer draws with, so widths match what lands on the board.
export const BOARD_FONT_STACK = "'Plus Jakarta Sans', system-ui, sans-serif";
export const BOARD_DISPLAY_STACK = "'Sora', system-ui, sans-serif";

/** Average sans glyph width as a fraction of fontSize — fallback only. */
const FALLBACK_CHAR_W = 0.52;

let sharedCtx: CanvasRenderingContext2D | null | undefined;

function getCtx(): CanvasRenderingContext2D | null {
  if (sharedCtx === undefined) {
    try {
      sharedCtx =
        typeof document !== 'undefined'
          ? document.createElement('canvas').getContext('2d')
          : null;
    } catch {
      sharedCtx = null;
    }
  }
  return sharedCtx ?? null;
}

export function measureTextWidth(
  text: string,
  fontSize: number,
  fontWeight = 600,
  fontStack: string = BOARD_FONT_STACK,
): number {
  const ctx = getCtx();
  if (!ctx) return text.length * fontSize * FALLBACK_CHAR_W;
  ctx.font = `${fontWeight} ${fontSize}px ${fontStack}`;
  const w = ctx.measureText(text).width;
  // jsdom's stub context reports 0 for everything — fall back to the estimate.
  return w > 0 ? w : text.length * fontSize * FALLBACK_CHAR_W;
}
