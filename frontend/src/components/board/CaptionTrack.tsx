/**
 * CaptionTrack — the narration caption, lit word by word as Sir Jee speaks.
 *
 * Three states run at once: words already spoken are full ink, the word being
 * spoken right now is brand orange, and the rest of the line sits faint but
 * legible so the learner can read ahead. Reading ahead is the point — it is
 * what makes a caption teach rather than merely transcribe.
 *
 * The box is a FIXED height: a rolling window of `lines` lines that scrolls to
 * keep the spoken word on top. It cannot grow, which is what stops it from ever
 * covering the board again — the caption this replaces had no cap and grew
 * straight through the lesson headline.
 *
 * Line breaks are read back from the browser (`offsetTop` per word) rather than
 * measured, so wrapping is exact in any script at any size.
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties, ReactNode } from 'react';
import { activeIndexAt, buildCaptionWords, type CaptionCue, type CaptionTurn } from '../../board/captionTrack';
import type { CaptionMetrics } from './captionLayout';
import { L } from '../../theme/lessonTokens';

const RTL_SCRIPT = /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]/; // Arabic / Urdu blocks

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false;
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return false;
  }
}

export interface CaptionTrackProps {
  /** Transcript deltas stamped on the audio timeline. Empty falls back to text. */
  cues: CaptionCue[];
  /** The audio this turn is spoken over. Pins the words to the voice — without
   *  it the caption is timed off the deltas alone, which arrive in bursts. */
  turn?: CaptionTurn | null;
  /** Seconds of narration audio heard so far. Sampled every frame. */
  getPlayedSec: () => number;
  /** Scripted narration, shown whole when there is no live timing to follow. */
  fallbackText?: string | null;
  /** Tiny label riding the card's bottom edge — scene title, status, etc. */
  statusLabel?: ReactNode;
  /** Left chip glyph. */
  icon?: string;
  /** Emphasise and pulse the chip — the tutor is actually speaking. */
  active?: boolean;
  /** Sizing, from captionLayout. The caller owns it so the board can reserve
   *  exactly the height this card occupies. */
  metrics: CaptionMetrics;
  /** Placement. The caller owns where the card sits. */
  style?: CSSProperties;
}

export default function CaptionTrack({
  cues,
  turn = null,
  getPlayedSec,
  fallbackText,
  statusLabel,
  icon = '🔊',
  active = false,
  metrics,
  style,
}: CaptionTrackProps) {
  const { fontSize, lines, padY, padX, linePx, chipSize } = metrics;

  const words = useMemo(() => buildCaptionWords(cues, turn), [cues, turn]);

  // With no timing, every word reads as already spoken: the scripted narration
  // is not a live transcript, so pretending to sync it would be a lie.
  const fallbackWords = useMemo(
    () => (words.length ? [] : (fallbackText ?? '').trim().split(/\s+/).filter(Boolean)),
    [words.length, fallbackText],
  );
  const rendered = useMemo(
    () => (words.length ? words.map((w) => w.text) : fallbackWords),
    [words, fallbackWords],
  );

  // The highlight is the only React state: it changes how the words look.
  // Line positions and the scroll offset are refs written straight to the node.
  const [trackedIdx, setTrackedIdx] = useState(-1);
  const activeIdx = words.length ? trackedIdx : -1;

  const [boxW, setBoxW] = useState(0);
  const activeIdxRef = useRef(-1);
  const lineOfRef = useRef<number[]>([]);
  const totalLinesRef = useRef(1);
  const innerRef = useRef<HTMLDivElement>(null);
  const viewportRef = useRef<HTMLDivElement>(null);

  const reduced = prefersReducedMotion();

  // Scroll the window so the spoken word sits on the top visible line, without
  // ever running past the end of the text.
  const applyOffset = useCallback(() => {
    const el = innerRef.current;
    if (!el) return;
    const lineOf = lineOfRef.current;
    const i = activeIdxRef.current;
    const line = i >= 0 && i < lineOf.length ? lineOf[i] : 0;
    const offset = Math.max(0, Math.min(line, totalLinesRef.current - lines));
    el.style.transform = `translateY(${-offset * linePx}px)`;
  }, [linePx, lines]);

  // Sample the audio clock every frame; re-render only when the highlight moves
  // on to a new word, and scroll the window from within the same frame.
  useEffect(() => {
    if (!words.length) {
      activeIdxRef.current = -1;
      applyOffset();
      return;
    }
    let raf = 0;
    const tick = () => {
      const i = activeIndexAt(words, getPlayedSec());
      if (i !== activeIdxRef.current) {
        activeIdxRef.current = i;
        setTrackedIdx(i);
        applyOffset();
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [words, getPlayedSec, applyOffset]);

  useEffect(() => {
    const el = viewportRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    // Fires once on observe, which is also how the first width arrives.
    const ro = new ResizeObserver(() => setBoxW(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Which line each word landed on, read straight from layout.
  useLayoutEffect(() => {
    const el = innerRef.current;
    if (!el) return;
    const spans = el.querySelectorAll<HTMLElement>('[data-cw]');
    if (!spans.length) {
      lineOfRef.current = [];
      totalLinesRef.current = 1;
    } else {
      const base = spans[0].offsetTop;
      const next: number[] = [];
      spans.forEach((sp) => next.push(Math.max(0, Math.round((sp.offsetTop - base) / linePx))));
      lineOfRef.current = next;
      totalLinesRef.current = next[next.length - 1] + 1;
    }
    applyOffset();
  }, [rendered, linePx, boxW, applyOffset]);
  const rtl = RTL_SCRIPT.test(rendered.join(' '));

  if (!rendered.length && !statusLabel) return null;

  return (
    <div style={{ position: 'relative', boxSizing: 'border-box', ...style }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: Math.round(chipSize * 0.38) }}>
        {/* Left chip — sized off the type, so it can never push the box taller. */}
        <div
          style={{
            width: chipSize,
            height: chipSize,
            marginTop: Math.max(0, Math.round((linePx - chipSize) / 2)),
            borderRadius: '50%',
            flexShrink: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: Math.round(chipSize * 0.44),
            background: active ? L.warm.tint : L.chalk.tint,
            border: `1px solid ${active ? L.warm.border : L.rule.line}`,
            boxShadow: active ? `0 0 14px ${L.warm.soft}` : 'none',
            transition: 'background 0.3s, border-color 0.3s, box-shadow 0.3s',
          }}
        >
          <span style={{ animation: active && !reduced ? 'pulse 1.5s ease-in-out infinite' : 'none' }}>
            {icon}
          </span>
        </div>

        {/* Fixed-height window. Everything inside scrolls; the box never moves. */}
        <div
          ref={viewportRef}
          style={{
            flex: 1,
            minWidth: 0,
            height: linePx * lines,
            overflow: 'hidden',
            direction: rtl ? 'rtl' : 'ltr',
            textAlign: rtl ? 'right' : 'left',
          }}
        >
          <div
            ref={innerRef}
            style={{
              transition: reduced ? 'none' : 'transform 260ms cubic-bezier(.22,.61,.36,1)',
              fontFamily: L.font.body,
              fontSize,
              lineHeight: `${linePx}px`,
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
          >
            {rendered.map((text, i) => {
              const spoken = !words.length || i < activeIdx;
              const now = words.length > 0 && i === activeIdx;
              return (
                <span key={i}>
                  {i > 0 ? ' ' : ''}
                  <span
                    data-cw=""
                    style={{
                      display: 'inline-block',
                      color: now ? L.warm.main : spoken ? L.ink.strong : L.ink.faint,
                      opacity: now || spoken ? 1 : 0.5,
                      fontWeight: now ? 700 : 500,
                      transform: now && !reduced ? 'translateY(-1px)' : 'none',
                      transition: reduced
                        ? 'none'
                        : 'color 160ms ease, opacity 160ms ease, transform 160ms ease',
                    }}
                  >
                    {text}
                  </span>
                </span>
              );
            })}
          </div>
        </div>
      </div>

      {/* Rides the bottom padding — decorative, never part of the box height. */}
      {statusLabel && (
        <div
          style={{
            position: 'absolute',
            bottom: Math.max(2, Math.round(padY * 0.34)),
            right: padX,
            fontSize: Math.max(9, Math.round(fontSize * 0.48)),
            fontFamily: L.font.mono,
            color: L.ink.faint,
            whiteSpace: 'nowrap',
            maxWidth: '60%',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            pointerEvents: 'none',
          }}
        >
          {statusLabel}
        </div>
      )}
    </div>
  );
}
