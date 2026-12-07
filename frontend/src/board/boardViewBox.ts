/* The board's viewBox: how much of the 780×680 frame is on screen.
 *
 * At zoom 1 this is the classic framing — the whole frame, letterboxed to the
 * screen exactly as `preserveAspectRatio="xMidYMid meet"` would do it. Zooming
 * in trims the frame toward the content, so the words grow into the margin the
 * board was not using; zooming out grows the frame past it, so they shrink.
 *
 * The one rule the maths must never break: the returned box always CONTAINS
 * the content box. A zoom can eat empty board, never a word — which is why the
 * requested zoom is a ceiling rather than a promise. A dense scene simply
 * stops enlarging early instead of cropping its own last line.
 */
import type { Bounds } from './contentBounds';

/** Authoring frame. Must match ChalkboardCanvas's viewBox and the layout engine. */
export const BOARD_W = 780;
export const BOARD_H = 680;

/** Board units of breathing room kept around the content when zoomed in. */
const PAD = 26;
/** More above it: the title and control pills float over the board's top edge,
 *  and a heading that climbs behind them is worse than one that zooms less. A
 *  scene too tall to afford this simply stops enlarging sooner. */
const PAD_TOP = 46;

export interface ViewBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

const r2 = (n: number) => Math.round(n * 100) / 100;

/**
 * @param content Box the scene inks, or null when it could not be measured.
 * @param aspect  Width / height of the element the SVG renders into.
 * @param zoom    1 = classic framing. >1 enlarges (up to what the content
 *                allows), <1 shrinks.
 */
export function boardViewBox(content: Bounds | null, aspect: number, zoom: number): ViewBox {
  const a = Number.isFinite(aspect) && aspect > 0 ? aspect : BOARD_W / BOARD_H;
  const z = Number.isFinite(zoom) && zoom > 0 ? zoom : 1;

  // The classic box: the whole frame, widened (or heightened) to the screen's
  // shape so its fitted scale is identical to plain `meet` on 0 0 780 680.
  const classicW = Math.max(BOARD_W, BOARD_H * a);
  const classicH = classicW / a;
  const classic: ViewBox = {
    x: BOARD_W / 2 - classicW / 2,
    y: BOARD_H / 2 - classicH / 2,
    w: classicW,
    h: classicH,
  };
  if (!content) {
    const w = classicW / z;
    return {
      x: r2(BOARD_W / 2 - w / 2),
      y: r2(BOARD_H / 2 - w / a / 2),
      w: r2(w),
      h: r2(w / a),
    };
  }

  // Padded content, and the tightest legal box around it: same shape as the
  // screen, so nothing is letterboxed away, and never smaller than the words.
  const padded: Bounds = {
    x0: content.x0 - PAD,
    y0: content.y0 - PAD_TOP,
    x1: content.x1 + PAD,
    y1: content.y1 + PAD,
  };
  const padW = Math.max(1, padded.x1 - padded.x0);
  const padH = Math.max(1, padded.y1 - padded.y0);
  const floorW = Math.max(padW, padH * a);

  // Zoom is a ceiling on magnification, floored by what the content needs.
  const w = Math.max(classicW / z, Math.min(floorW, classicW));
  const h = w / a;

  // Slide the frame from the board's centre toward the content's, in step with
  // how far the crop has actually gone — so 101% does not jump the framing.
  const span = classicW - floorW;
  const t = span > 0.5 ? Math.min(1, Math.max(0, (classicW - w) / span)) : 0;
  const cx = (classic.x + classicW / 2) * (1 - t) + ((padded.x0 + padded.x1) / 2) * t;
  const cy = (classic.y + classicH / 2) * (1 - t) + ((padded.y0 + padded.y1) / 2) * t;

  // Then nudge it back until every inked pixel is inside. w ≥ padW and
  // h ≥ padH whenever the crop bit, so these two clamps can never fight.
  let x = cx - w / 2;
  let y = cy - h / 2;
  if (w >= padW) x = Math.min(Math.max(x, padded.x1 - w), padded.x0);
  if (h >= padH) y = Math.min(Math.max(y, padded.y1 - h), padded.y0);

  return { x: r2(x), y: r2(y), w: r2(w), h: r2(h) };
}

/** `viewBox` attribute string for an SVG. */
export function viewBoxAttr(v: ViewBox): string {
  return `${v.x} ${v.y} ${v.w} ${v.h}`;
}
