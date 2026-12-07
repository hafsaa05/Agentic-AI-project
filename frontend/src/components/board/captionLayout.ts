/**
 * Caption geometry, kept out of CaptionTrack.tsx so BoardPage can size the
 * board's drawing area against the exact height the caption occupies.
 *
 * The caption floats OVER the board, so the board keeps its full bezel on all
 * four sides. Nothing is drawn underneath it because the SVG's drawing box is
 * inset by `boardReserve` — the card, the control row and that inset all come
 * out of this one function, so they cannot drift apart.
 *
 * Every size here is a FRACTION OF THE VIEWPORT, never a fixed pixel count.
 * That is what keeps the caption in step with the board: the board's text is
 * an SVG fitted to the screen, so browser zoom leaves its physical size alone.
 * A caption measured in CSS pixels would shrink against it on every zoom-out —
 * which is exactly the bug this replaces. Both now scale together, and the
 * board's zoom control multiplies both by the same number.
 */
import { useEffect, useState } from 'react';

const LINE_RATIO = 1.45;

/** Caption text is this fraction of viewport height before zoom (≈16px at 900).
 *  Deliberately below the board's own body size: the board is the lesson and
 *  the caption is the subtitle under it, so the caption reading LARGER than the
 *  words being explained inverts the two. It still scales with everything else
 *  — it just stays the smaller of the pair at every zoom. */
const FS_RATIO = 1 / 55;
/** Low, so zooming OUT really does shrink the caption instead of parking it at
 *  a floor while the board keeps shrinking past it. */
const FS_MIN = 12;
const FS_MAX = 80;
/** The card may never eat more than this share of the screen. */
const MAX_BOX_SHARE = 0.28;
/** Zooming IN grows the caption a little slower than the board. Past ~1.3 the
 *  board is often cropped as far as its own content allows and stops growing,
 *  and a caption still climbing at full rate would overtake it. */
const ZOOM_IN_DAMPING = 0.8;
/** Line length ceiling, in characters-ish: the card widens with the type, not
 *  past it, so a bigger caption never becomes a wider one to read. */
const MAX_LINE_EMS = 42;

/* Bottom chrome, stacked upward from the board's lower edge. Every offset is
   derived from the one below it, so the disclaimer, the control row and the
   caption cannot drift onto each other or onto the board's dark frame. */

/** The AI disclaimer, on the board's cream screen rather than its frame. */
export const DISCLAIMER_BOTTOM = 26;
const DISCLAIMER_H = 15;
/** The play / restart pill: measured height, not the button's own 40px. */
export const CONTROLS_H = 58;
export const CONTROLS_BOTTOM = DISCLAIMER_BOTTOM + DISCLAIMER_H + 10;
/** Gap between the control row and the caption card above it. */
const CONTROLS_GAP = 10;
/** Clearance between the caption card and the lowest lesson content. */
const CAPTION_CLEARANCE = 12;

/**
 * Inset for floating chrome so it sits on the board's cream screen instead of
 * on its dark frame: 12px board margin + 10px bezel + a little breathing room.
 */
export const BOARD_CHROME_INSET = 30;

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));

export interface CaptionMetrics {
  fontSize: number;
  lines: number;
  padY: number;
  /** Horizontal padding inside the card, scaled with the type. */
  padX: number;
  linePx: number;
  /** The speaker chip on the card's left edge. */
  chipSize: number;
  /** Height of the caption card itself. */
  boxHeight: number;
  /** Width of the caption card. */
  boxWidth: number;
  /** Distance from the viewport bottom to the card. */
  cardBottom: number;
  /** Height the board must keep clear at the bottom of its drawing area. */
  boardReserve: number;
}

export function captionMetrics(viewportH: number, zoom = 1, viewportW = 1440): CaptionMetrics {
  const h = viewportH > 0 ? viewportH : 900;
  const w = viewportW > 0 ? viewportW : 1440;
  const z = Number.isFinite(zoom) && zoom > 0 ? zoom : 1;
  // Two lines is the readable default; a genuinely short window gets one rather
  // than two cramped ones.
  const lines = h < 620 ? 1 : 2;
  // The card is text plus its own padding, so a font ceiling is the only place
  // the share cap can be enforced once and stay true.
  const perFs = LINE_RATIO * lines + (lines === 1 ? 1.1 : 1.24);
  const cz = z > 1 ? 1 + (z - 1) * ZOOM_IN_DAMPING : z;
  const fontSize = Math.round(clamp(h * FS_RATIO * cz, FS_MIN, Math.min(FS_MAX, (h * MAX_BOX_SHARE) / perFs)));
  const padY = Math.round(fontSize * (lines === 1 ? 0.55 : 0.62));
  const padX = Math.round(fontSize * 0.95);
  const linePx = Math.round(fontSize * LINE_RATIO);
  const chipSize = Math.round(fontSize * 1.45);
  const boxHeight = linePx * lines + padY * 2;
  // Grows with the screen (so browser zoom cannot narrow it) and with the zoom
  // control, until it runs out of window.
  const boxWidth = Math.round(
    clamp(Math.min(Math.max(700, w * 0.56) * z, fontSize * MAX_LINE_EMS), 280, Math.max(280, w - 88)),
  );
  const cardBottom = CONTROLS_BOTTOM + CONTROLS_H + CONTROLS_GAP;
  return {
    fontSize,
    lines,
    padY,
    padX,
    linePx,
    chipSize,
    boxHeight,
    boxWidth,
    cardBottom,
    boardReserve: cardBottom + boxHeight + CAPTION_CLEARANCE,
  };
}

/**
 * Viewport size, tracked across resizes. Note this is a size signal, not a
 * timing one: the caption's highlight is driven by the narration audio clock,
 * so it runs identically on a 60 Hz and a 144 Hz display.
 */
export function useViewportSize(): { w: number; h: number } {
  const [size, setSize] = useState(() =>
    typeof window === 'undefined' ? { w: 1440, h: 900 } : { w: window.innerWidth, h: window.innerHeight },
  );
  useEffect(() => {
    const onResize = () =>
      setSize((prev) =>
        prev.w === window.innerWidth && prev.h === window.innerHeight
          ? prev
          : { w: window.innerWidth, h: window.innerHeight },
      );
    window.addEventListener('resize', onResize);
    onResize();
    return () => window.removeEventListener('resize', onResize);
  }, []);
  return size;
}
