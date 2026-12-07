/* Caption timing — turns Gemini's untimed transcript deltas into per-word spans
   on the narration audio timeline.

   The backend stamps every delta with `at`: how many seconds of PCM it had
   already streamed when that delta appeared. The playback worklet reports how
   many of those seconds have actually been HEARD. Both numbers live in the same
   coordinate space — seconds of audio in the stream — so a word lights up when
   the voice reaches it and freezes with it on pause. Neither side needs a wall
   clock, which is what makes this survive buffering, pauses and interrupts.

   Deltas are not word-accurate: the model generates faster than it speaks, one
   delta is a few words wide, and several deltas often land between two audio
   chunks. So the span between two stamps is split across its characters. That
   is the same approximation karaoke subtitle tools make — close enough that the
   seam is invisible at reading speed.

   The stamps alone are NOT enough, though, and trusting them was the caption
   drift bug. Gemini flushes transcription in bursts that are decoupled from the
   audio: a whole turn can arrive on one stamp (every word lights at once, then
   the caption sits finished while the voice talks for another fifteen seconds)
   or arrive seconds behind the audio it describes (the voice runs ahead of the
   text). The turn's SPAN, by contrast, is exact — both ends are positions in
   the audio stream the server itself announced at a step boundary. So a caller
   that knows the span passes it in, and the stamps are then used only for their
   shape, stretched onto the audio the voice actually occupies. */

/** Fallback speech rate. The only speech-rate constant in the codebase. */
export const WORDS_PER_SEC = 2.6;

export interface CaptionCue {
  /** Delta text exactly as the model emitted it, leading space and all. */
  text: string;
  /** Seconds of narration audio already streamed when this delta appeared. */
  at: number;
}

/** The stretch of narration audio one caption turn occupies. */
export interface CaptionTurn {
  /** Audio-timeline second the turn's speech starts at. */
  start: number;
  /** Where it ends, or null while the turn is still being generated. */
  end: number | null;
}

export interface CaptionWord {
  text: string;
  /** Whitespace that preceded this word, so re-joining is lossless. */
  lead: string;
  start: number;
  end: number;
}

/** Seconds a chunk of text takes to say at the fallback rate. */
export function estimateSeconds(text: string): number {
  const words = text.trim().split(/\s+/).filter(Boolean).length;
  return words / WORDS_PER_SEC;
}

const stampOf = (c: CaptionCue): number => (Number.isFinite(c.at) ? c.at : 0);

interface Segment {
  char0: number;
  char1: number;
  t0: number;
  t1: number;
}

/**
 * Below this share of the real span the stamps carry no usable shape — they are
 * all bunched on one instant — and the words are spread by their own length.
 */
const SHAPE_MIN_FRACTION = 0.5;

/** A turn with no end yet still needs some width to lay words out in. */
const MIN_SPAN_SEC = 0.4;

/**
 * Re-lay a turn's words inside the audio it actually occupies.
 *
 * The stamps are kept for their shape only: rescaled so the first word starts
 * where the turn's audio starts and the last ends where it ends. That is what
 * makes the caption unable to drift — it is pinned at both ends to positions
 * the server announced, not to a guess about when a delta arrived.
 */
function fitToSpan(words: CaptionWord[], full: string, turn: CaptionTurn): CaptionWord[] {
  const start = turn.start;
  // Still generating: the reading rate is the best available guess at the end,
  // and it is replaced by the exact value the moment the next boundary lands.
  const end = turn.end ?? start + Math.max(estimateSeconds(full), MIN_SPAN_SEC);
  const width = end - start;
  if (!(width > 0) || !words.length) return words;

  const rawStart = words[0].start;
  const rawWidth = words[words.length - 1].end - rawStart;

  if (rawWidth >= width * SHAPE_MIN_FRACTION) {
    const k = width / rawWidth;
    return words.map((w) => ({
      ...w,
      start: start + (w.start - rawStart) * k,
      end: start + (w.end - rawStart) * k,
    }));
  }

  // No shape to keep. Longer words take longer to say, so weight by length.
  const totalChars = words.reduce((n, w) => n + w.text.length, 0) || 1;
  let acc = 0;
  return words.map((w) => {
    const s = start + (acc / totalChars) * width;
    acc += w.text.length;
    return { ...w, start: s, end: start + (acc / totalChars) * width };
  });
}

/**
 * Per-word spans for one narration turn, in audio-stream seconds.
 * Returns [] for an empty turn — callers render their scripted fallback then.
 *
 * `turn` is the stretch of audio this turn is spoken over, in the same clock as
 * the cue stamps. Given one, cues outside it are dropped — the next step's
 * deltas arrive while the current one is still being HEARD, and rendering them
 * put words on screen that had not been said — and the rest are laid out inside
 * it. Without one the stamps are taken at face value, which is right for tracks
 * that carry real word timing (on-device speech, estimateCues) and for history.
 */
export function buildCaptionWords(cues: CaptionCue[], turn?: CaptionTurn | null): CaptionWord[] {
  let clean = (cues ?? []).filter((c) => c && typeof c.text === 'string' && c.text.length > 0);
  if (turn) {
    clean = clean.filter((c) => {
      const at = stampOf(c);
      return at >= turn.start && (turn.end === null || at < turn.end);
    });
  }
  if (!clean.length) return [];

  // A delta can cut a word in half ("Linked" + "In"), so words are sliced out of
  // the joined text rather than per delta. charEnd[i] is where cue i ends in it.
  const full = clean.map((c) => c.text).join('');
  const charEnd: number[] = [];
  let acc = 0;
  for (const c of clean) {
    acc += c.text.length;
    charEnd.push(acc);
  }

  // Deltas that arrived between the same two audio chunks share one stamp.
  // Collapsing them spreads their words across the whole span instead of
  // flashing them all on at one instant.
  const segs: Segment[] = [];
  let char0 = 0;
  let cursor = Math.max(0, stampOf(clean[0]) - estimateSeconds(clean[0].text));
  for (let i = 0; i < clean.length; i++) {
    if (i + 1 < clean.length && stampOf(clean[i + 1]) <= stampOf(clean[i])) continue;
    const char1 = charEnd[i];
    let t1 = stampOf(clean[i]);
    // A stamp that never advances (backend too old to send `at`, or a stalled
    // stream) would freeze the whole turn on one instant. Fall back to the rate.
    if (t1 <= cursor) t1 = cursor + estimateSeconds(full.slice(char0, char1));
    segs.push({ char0, char1, t0: cursor, t1 });
    cursor = t1;
    char0 = char1;
  }

  const timeAt = (idx: number): number => {
    let lo = 0;
    let hi = segs.length - 1;
    let seg = segs[0];
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (segs[mid].char0 <= idx) {
        seg = segs[mid];
        lo = mid + 1;
      } else {
        hi = mid - 1;
      }
    }
    const width = seg.char1 - seg.char0;
    if (width <= 0) return seg.t1;
    const frac = Math.min(1, Math.max(0, (idx - seg.char0) / width));
    return seg.t0 + frac * (seg.t1 - seg.t0);
  };

  const words: CaptionWord[] = [];
  const re = /(\s*)(\S+)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(full)) !== null) {
    const start = m.index + m[1].length;
    words.push({
      lead: m[1],
      text: m[2],
      start: timeAt(start),
      end: timeAt(start + m[2].length),
    });
  }
  return turn ? fitToSpan(words, full, turn) : words;
}

/** Index of the last word whose speech has started by time `t`, or -1. */
export function activeIndexAt(words: CaptionWord[], t: number): number {
  let lo = 0;
  let hi = words.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (words[mid].start <= t) {
      ans = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return ans;
}

/**
 * Cues for text with no timing data at all (silent fallback, history view).
 * One cue per word at the fallback rate, so the same renderer still sweeps.
 */
export function estimateCues(text: string, startAt = 0): CaptionCue[] {
  const re = /(\s*)(\S+)/g;
  const cues: CaptionCue[] = [];
  let m: RegExpExecArray | null;
  let t = startAt;
  while ((m = re.exec(text)) !== null) {
    t += 1 / WORDS_PER_SEC;
    cues.push({ text: m[1] + m[2], at: t });
  }
  return cues;
}
