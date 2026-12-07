import { describe, expect, it } from 'vitest';
import {
  STEP_RAMP_SECONDS,
  activeQuizAt,
  buildTimeline,
  captionCuesForStep,
  captionTurnForStep,
  lastIndexAtOrBefore,
  replayStateAt,
} from './replayMapper';
import type { ReplayEvent } from './types';

const ev = (t: number, type: string, data?: Record<string, unknown>): ReplayEvent => ({
  t,
  wt: 0,
  type,
  ...(data ? { data } : {}),
});

describe('lastIndexAtOrBefore', () => {
  const items = [{ t: 1 }, { t: 5 }, { t: 9 }];
  it('returns -1 before the first item', () => {
    expect(lastIndexAtOrBefore(items, 0.5)).toBe(-1);
  });
  it('matches exact timestamps', () => {
    expect(lastIndexAtOrBefore(items, 5)).toBe(1);
  });
  it('returns the last index past the end', () => {
    expect(lastIndexAtOrBefore(items, 100)).toBe(2);
  });
  it('handles empty arrays', () => {
    expect(lastIndexAtOrBefore([], 3)).toBe(-1);
  });
});

describe('replayStateAt', () => {
  const timeline = buildTimeline([
    ev(0.2, 'step', { step: 0 }),
    ev(10, 'step', { step: 1 }),
    ev(30, 'step', { step: 2 }),
  ]);

  it('is the empty board before the first step', () => {
    expect(replayStateAt(timeline, 0)).toEqual({ step: -1, stepProgress: 0 });
  });

  it('ramps draw progress over the same 4.5s the live board uses', () => {
    const halfway = replayStateAt(timeline, 10 + STEP_RAMP_SECONDS / 2);
    expect(halfway.step).toBe(1);
    expect(halfway.stepProgress).toBeCloseTo(0.5, 5);
  });

  it('holds at full progress until the next step', () => {
    expect(replayStateAt(timeline, 29.9)).toEqual({ step: 1, stepProgress: 1 });
  });

  it('selects the right step when seeking far forward', () => {
    expect(replayStateAt(timeline, 500).step).toBe(2);
  });
});

describe('buildTimeline', () => {
  it('merges model transcript deltas into one utterance, flushed on step advance', () => {
    const tl = buildTimeline([
      ev(0, 'step', { step: 0 }),
      ev(1, 'transcript', { role: 'model', text: 'Photo' }),
      ev(1.5, 'transcript', { role: 'model', text: 'synthesis is' }),
      ev(2, 'transcript', { role: 'model', text: ' key.' }),
      ev(6, 'step', { step: 1 }),
      ev(7, 'transcript', { role: 'model', text: 'Next idea.' }),
    ]);
    expect(tl.utterances).toEqual([
      { t: 1, role: 'model', text: 'Photosynthesis is key.' },
      { t: 7, role: 'model', text: 'Next idea.' },
    ]);
  });

  it('flushes the model utterance when the student speaks', () => {
    const tl = buildTimeline([
      ev(1, 'transcript', { role: 'model', text: 'As I was saying' }),
      ev(2, 'transcript', { role: 'user', text: 'wait, what is ATP?' }),
      ev(3, 'transcript', { role: 'model', text: 'Great question.' }),
    ]);
    expect(tl.utterances.map((u) => u.role)).toEqual(['model', 'user', 'model']);
    expect(tl.utterances[1].text).toBe('wait, what is ATP?');
  });

  it('closes a quiz span at the next step advance', () => {
    const tl = buildTimeline([
      ev(0, 'step', { step: 0 }),
      ev(10, 'quiz_start', { scene: 0 }),
      ev(12, 'quiz_question', { scene: 0, question_index: 0 }),
      ev(20, 'step', { step: 1 }),
    ]);
    expect(tl.quizSpans).toEqual([{ start: 10, end: 20, scene: 0 }]);
  });

  it('closes an unfinished quiz span at the recording end', () => {
    const tl = buildTimeline([
      ev(0, 'step', { step: 0 }),
      ev(10, 'quiz_start', { scene: 1 }),
      ev(14, 'quiz_question', { scene: 1, question_index: 0 }),
    ]);
    expect(tl.quizSpans[0].end).toBe(14);
    expect(tl.duration).toBe(14);
  });

  it('collects pause, interrupt, chat and answer events', () => {
    const tl = buildTimeline([
      ev(3, 'pause'),
      ev(3.001, 'resume'),
      ev(5, 'interrupted'),
      ev(6, 'chat', { text: 'explain again' }),
      ev(8, 'quiz_answer', { scene: 0, questionIndex: 1, selected: 'B' }),
    ]);
    expect(tl.pauseMarks).toEqual([3]);
    expect(tl.interruptMarks).toEqual([5]);
    expect(tl.chats).toEqual([{ t: 6, text: 'explain again' }]);
    expect(tl.quizAnswers).toEqual([{ t: 8, scene: 0, questionIndex: 1, selected: 'B' }]);
  });

  it('sorts unordered events defensively', () => {
    const tl = buildTimeline([ev(10, 'step', { step: 1 }), ev(1, 'step', { step: 0 })]);
    expect(tl.stepEvents.map((s) => s.step)).toEqual([0, 1]);
  });
});

describe('activeQuizAt', () => {
  const tl = buildTimeline([
    ev(0, 'step', { step: 0 }),
    ev(10, 'quiz_start', { scene: 0 }),
    ev(12, 'quiz_question', { scene: 0, question_index: 0 }),
    ev(15, 'quiz_answer', { scene: 0, questionIndex: 0, selected: 'C' }),
    ev(16, 'quiz_question', { scene: 0, question_index: 1 }),
    ev(25, 'step', { step: 1 }),
  ]);

  it('is null outside the quiz span', () => {
    expect(activeQuizAt(tl, 5)).toBeNull();
    expect(activeQuizAt(tl, 26)).toBeNull();
  });

  it('exposes the current question and pick inside the span', () => {
    expect(activeQuizAt(tl, 13)).toEqual({ scene: 0, questionIndex: 0, selected: null });
    expect(activeQuizAt(tl, 15.5)).toEqual({ scene: 0, questionIndex: 0, selected: 'C' });
  });

  it('clears the pick when the next question starts', () => {
    expect(activeQuizAt(tl, 17)).toEqual({ scene: 0, questionIndex: 1, selected: null });
  });
});


describe('caption cues', () => {
  const tl = buildTimeline([
    ev(0, 'step', { step: 0 }),
    ev(1, 'transcript', { role: 'model', text: 'Bahut se ', at: 1.2 }),
    ev(2, 'transcript', { role: 'model', text: 'log ghalat', at: 2.4 }),
    ev(3, 'transcript', { role: 'user', text: 'sir ek sawal' }),
    ev(10, 'step', { step: 1 }),
    ev(11, 'transcript', { role: 'model', text: 'Dusra point', at: 11.5 }),
    ev(20, 'finalize'),
  ]);

  it('keeps every model delta instead of merging them', () => {
    expect(tl.captionCues.map((c) => c.text)).toEqual([
      'Bahut se ',
      'log ghalat',
      'Dusra point',
    ]);
  });

  it('keeps the recording clock and the audio clock apart', () => {
    // `t` is when the delta arrived, on the same clock as the recorded audio.
    // `at` is how much narration audio had been streamed by then. Storing the
    // second in the first is what made replay captions run seconds early.
    expect(tl.captionCues[0].t).toBe(1);
    expect(tl.captionCues[0].at).toBe(1.2);
    expect(tl.captionCues[1].t).toBe(2);
    expect(tl.captionCues[1].at).toBe(2.4);
  });

  it('still merges utterances for the transcript tab', () => {
    const model = tl.utterances.filter((u) => u.role === 'model');
    expect(model[0].text).toBe('Bahut se log ghalat');
  });

  it('leaves user speech out of the caption track', () => {
    expect(tl.captionCues.some((c) => c.text.includes('sawal'))).toBe(false);
  });

  it('falls back to arrival time for recordings made before `at` existed', () => {
    const old = buildTimeline([
      ev(0, 'step', { step: 0 }),
      ev(4, 'transcript', { role: 'model', text: 'purana' }),
    ]);
    expect(old.captionCues[0].t).toBe(4);
  });

  describe('captionCuesForStep', () => {
    it('returns only the deltas inside that step', () => {
      expect(captionCuesForStep(tl, 0).map((c) => c.text)).toEqual(['Bahut se ', 'log ghalat']);
      expect(captionCuesForStep(tl, 1).map((c) => c.text)).toEqual(['Dusra point']);
    });

    it('is empty for a step that was never reached', () => {
      expect(captionCuesForStep(tl, 7)).toEqual([]);
    });
  });
});

describe('caption cues on a recording that carries the audio clock', () => {
  // Generation runs ahead of playback: the third delta belongs to step 1 (its
  // audio position is past step 1's boundary) but ARRIVED while step 0 was
  // still being heard. Grouping by arrival time put it on step 0.
  const tl = buildTimeline([
    ev(0, 'step', { step: 0, at: 0 }),
    ev(1, 'transcript', { role: 'model', text: 'ek ', at: 0.5 }),
    ev(2, 'transcript', { role: 'model', text: 'do ', at: 1 }),
    ev(3, 'transcript', { role: 'model', text: 'teen', at: 9 }),
    ev(10, 'step', { step: 1, at: 8 }),
    ev(20, 'finalize'),
  ]);

  it('records the step boundary in audio seconds too', () => {
    expect(tl.stepEvents.map((e) => e.at)).toEqual([0, 8]);
  });

  it('groups deltas by the audio clock, not by when they landed', () => {
    expect(captionCuesForStep(tl, 0).map((c) => c.text)).toEqual(['ek ', 'do ']);
    expect(captionCuesForStep(tl, 1).map((c) => c.text)).toEqual(['teen']);
  });

  it('returns them on the recording clock so the audio can play them', () => {
    // Step 0 covers 8 s of narration audio across 10 s of recording, so the
    // stamps stretch by 10/8.
    expect(captionCuesForStep(tl, 0).map((c) => c.at)).toEqual([0.625, 1.25]);
  });

  it('spans a step from its own start to the next one', () => {
    expect(captionTurnForStep(tl, 0)).toEqual({ start: 0, end: 10 });
  });

  it('runs the last step to the end of the recording', () => {
    expect(captionTurnForStep(tl, 1)).toEqual({ start: 10, end: 20 });
  });

  it('has no span for a step that was never reached', () => {
    expect(captionTurnForStep(tl, 7)).toBeNull();
  });
});
