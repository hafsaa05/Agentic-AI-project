import { describe, expect, it } from 'vitest';
import {
  WORDS_PER_SEC,
  activeIndexAt,
  buildCaptionWords,
  estimateCues,
  estimateSeconds,
  type CaptionCue,
} from './captionTrack';

const cue = (text: string, at: number): CaptionCue => ({ text, at });

/** Words must never overlap and never run backwards. */
function assertMonotonic(words: { start: number; end: number }[]) {
  for (let i = 0; i < words.length; i++) {
    expect(words[i].end).toBeGreaterThanOrEqual(words[i].start);
    if (i > 0) expect(words[i].start).toBeGreaterThanOrEqual(words[i - 1].end - 1e-9);
  }
}

describe('buildCaptionWords', () => {
  it('returns nothing for an empty turn', () => {
    expect(buildCaptionWords([])).toEqual([]);
    expect(buildCaptionWords(undefined as unknown as CaptionCue[])).toEqual([]);
    expect(buildCaptionWords([cue('', 1)])).toEqual([]);
  });

  it('splits a turn into words with monotonic non-overlapping spans', () => {
    const words = buildCaptionWords([
      cue('Bahut se ', 1),
      cue('log ghalat ', 2),
      cue('fehmi ka shikar', 3),
    ]);
    expect(words.map((w) => w.text)).toEqual(['Bahut', 'se', 'log', 'ghalat', 'fehmi', 'ka', 'shikar']);
    assertMonotonic(words);
    // The last word ends where the last stamp says the audio had reached.
    expect(words[words.length - 1].end).toBeCloseTo(3, 5);
  });

  it('rejoins a word the model split across two deltas', () => {
    const words = buildCaptionWords([cue('Linked', 1), cue('In sirf', 2)]);
    expect(words.map((w) => w.text)).toEqual(['LinkedIn', 'sirf']);
  });

  it('preserves leading whitespace so a rejoin is lossless', () => {
    const cues = [cue('  Bahut se ', 1), cue('log', 2)];
    const words = buildCaptionWords(cues);
    expect(words.map((w) => w.lead + w.text).join('')).toBe('  Bahut se log');
  });

  it('spreads words evenly when several deltas share one stamp', () => {
    // Three deltas arrived between the same two audio chunks — without the
    // collapse they would all light up on the same instant.
    const words = buildCaptionWords([
      cue('one ', 2),
      cue('two ', 2),
      cue('three', 2),
    ]);
    assertMonotonic(words);
    expect(new Set(words.map((w) => w.start)).size).toBe(3);
  });

  it('falls back to the reading rate when stamps never advance', () => {
    // An un-upgraded backend sends no `at` at all: everything arrives as 0.
    const words = buildCaptionWords([cue('ek do ', 0), cue('teen chaar', 0)]);
    assertMonotonic(words);
    expect(words[words.length - 1].end).toBeGreaterThan(words[0].start);
  });

  it('never starts before zero', () => {
    const words = buildCaptionWords([cue('a very long opening line indeed', 0.2)]);
    expect(words[0].start).toBeGreaterThanOrEqual(0);
  });

  it('sweeps a whole turn that arrived as a single delta', () => {
    const words = buildCaptionWords([cue('ek do teen chaar paanch', 4)]);
    assertMonotonic(words);
    expect(words[0].start).toBeLessThan(words[words.length - 1].start);
  });

  it('handles a stamp that goes backwards without breaking order', () => {
    const words = buildCaptionWords([cue('one ', 3), cue('two ', 1), cue('three', 5)]);
    assertMonotonic(words);
  });
});

describe('buildCaptionWords inside a known turn', () => {
  it('drops deltas that belong to the next turn', () => {
    // The next step's transcript arrives while this one is still being HEARD.
    // Rendering it put words on screen that had not been said yet.
    const words = buildCaptionWords(
      [cue('abhi ', 1), cue('yeh ', 2), cue('agla step', 12)],
      { start: 0, end: 10 },
    );
    expect(words.map((w) => w.text)).toEqual(['abhi', 'yeh']);
  });

  it('pins the words to both ends of the audio the turn occupies', () => {
    const words = buildCaptionWords([cue('ek ', 12), cue('do ', 15), cue('teen', 18)], {
      start: 10,
      end: 20,
    });
    assertMonotonic(words);
    expect(words[0].start).toBeCloseTo(10, 5);
    expect(words[words.length - 1].end).toBeCloseTo(20, 5);
  });

  it('spreads a turn whose deltas all landed on one instant', () => {
    // Gemini flushed the whole turn's transcription between two audio chunks.
    // Taken at face value every word lights up at once and the caption then
    // sits finished while the voice talks for another ten seconds.
    const words = buildCaptionWords(
      [cue('ek ', 4), cue('do ', 4), cue('teen chaar paanch', 4)],
      { start: 0, end: 10 },
    );
    assertMonotonic(words);
    expect(words[0].start).toBeCloseTo(0, 5);
    expect(words[words.length - 1].end).toBeCloseTo(10, 5);
    // Every word gets its own slice of the ten seconds.
    expect(new Set(words.map((w) => w.start)).size).toBe(words.length);
  });

  it('rescues a turn whose deltas trail the audio they describe', () => {
    // Transcription only caught up at the very end of the turn: the stamps
    // bunch into the last two seconds of ten seconds of speech, so the caption
    // sat blank while the voice talked and then flashed the whole line.
    const words = buildCaptionWords([cue('ek ', 18), cue('do ', 19), cue('teen', 19.5)], {
      start: 10,
      end: 20,
    });
    assertMonotonic(words);
    expect(words[0].start).toBeCloseTo(10, 5);
    expect(words[words.length - 1].end).toBeCloseTo(20, 5);
  });

  it('falls back to the reading rate while the turn is still generating', () => {
    const words = buildCaptionWords([cue('ek do teen chaar', 5)], { start: 4, end: null });
    assertMonotonic(words);
    expect(words[0].start).toBeCloseTo(4, 5);
    expect(words[words.length - 1].end).toBeCloseTo(4 + 4 / WORDS_PER_SEC, 5);
  });

  it('renders nothing when no delta belongs to the turn yet', () => {
    expect(buildCaptionWords([cue('purana', 1)], { start: 40, end: null })).toEqual([]);
  });
});

describe('activeIndexAt', () => {
  const words = buildCaptionWords([cue('one ', 1), cue('two ', 2), cue('three', 3)]);

  it('returns -1 before the first word', () => {
    expect(activeIndexAt(words, -5)).toBe(-1);
  });
  it('advances through the turn', () => {
    expect(activeIndexAt(words, words[1].start)).toBe(1);
    expect(activeIndexAt(words, words[2].start + 0.01)).toBe(2);
  });
  it('holds on the last word past the end', () => {
    expect(activeIndexAt(words, 999)).toBe(words.length - 1);
  });
  it('handles an empty track', () => {
    expect(activeIndexAt([], 3)).toBe(-1);
  });
});

describe('estimateSeconds / estimateCues', () => {
  it('scales with word count', () => {
    expect(estimateSeconds('ek do teen')).toBeCloseTo(3 / WORDS_PER_SEC, 5);
    expect(estimateSeconds('   ')).toBe(0);
  });

  it('builds a sweepable track from untimed text', () => {
    const words = buildCaptionWords(estimateCues('ek do teen chaar'));
    expect(words.map((w) => w.text)).toEqual(['ek', 'do', 'teen', 'chaar']);
    assertMonotonic(words);
  });

  it('offsets estimated cues by the start time', () => {
    const cues = estimateCues('ek do', 10);
    expect(cues[0].at).toBeGreaterThan(10);
  });
});
