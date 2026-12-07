/**
 * Pure timeline math for the admin replay player.
 *
 * Recording clock: event `t` values are AudioContext.currentTime SECONDS,
 * frozen during pauses — the same clock as the recorded audio, so
 * `audio.currentTime` maps 1:1 onto event timestamps.
 */
import type { ReplayEvent } from './types';

/** Must mirror STEP_DURATION in usePlayback.ts (4500 ms draw ramp per step). */
export const STEP_RAMP_SECONDS = 4.5;

export interface StepEvent {
  t: number;
  step: number;
  /**
   * Where this step's narration starts in the AUDIO stream, in seconds. A
   * second clock: `t` counts everything including silence, `at` counts only
   * narration the tutor actually streamed. Absent on recordings made before
   * the recorder started writing it.
   */
  at?: number;
}

export interface Utterance {
  t: number;
  role: string;
  text: string;
}

export interface QuizSpan {
  start: number;
  end: number;
  scene: number;
}

/** One recorded transcript delta, kept at full resolution for karaoke captions. */
export interface CaptionEvent {
  /** Recording clock — the same one the recorded audio and every other event use. */
  t: number;
  /**
   * Audio-stream position the server stamped this delta with, when the
   * recording has it. NOT interchangeable with `t`: this counts narration
   * audio only, `t` counts wall time, and the two drift apart by every pause,
   * quiz and thinking gap in the lesson. Storing `at` in `t` is what made
   * replay captions show a later step's words several seconds early.
   */
  at?: number;
  text: string;
}

export interface ReplayTimeline {
  stepEvents: StepEvent[];
  /** Scene index per step event — for heavier scene ticks on the scrub bar. */
  sceneStarts: StepEvent[];
  quizSpans: QuizSpan[];
  quizQuestions: { t: number; scene: number; questionIndex: number }[];
  quizAnswers: { t: number; scene: number; questionIndex: number; selected: string | null }[];
  pauseMarks: number[];
  interruptMarks: number[];
  chats: { t: number; text: string }[];
  utterances: Utterance[];
  /**
   * Model transcript deltas, NOT merged. `utterances` collapses a turn into one
   * block for the transcript tab; captions need the individual stamps to know
   * when each word was spoken.
   */
  captionCues: CaptionEvent[];
  /** Last event timestamp — the timeline length when there is no audio. */
  duration: number;
}

/** Index of the last element with `t <= target`, or -1. */
export function lastIndexAtOrBefore<T extends { t: number }>(items: T[], target: number): number {
  let lo = 0;
  let hi = items.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (items[mid].t <= target) {
      ans = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return ans;
}

export function buildTimeline(rawEvents: ReplayEvent[]): ReplayTimeline {
  const events = [...(rawEvents ?? [])].sort((a, b) => a.t - b.t);

  const stepEvents: StepEvent[] = [];
  const quizSpans: QuizSpan[] = [];
  const quizQuestions: ReplayTimeline['quizQuestions'] = [];
  const quizAnswers: ReplayTimeline['quizAnswers'] = [];
  const pauseMarks: number[] = [];
  const interruptMarks: number[] = [];
  const chats: ReplayTimeline['chats'] = [];
  const utterances: Utterance[] = [];
  const captionCues: CaptionEvent[] = [];

  let openQuiz: QuizSpan | null = null;
  // Model transcript arrives as deltas; merge them into one utterance per turn,
  // flushed on step advance / user speech — mirroring the live transcript UI.
  let modelText = '';
  let modelT = 0;
  const flushModel = () => {
    if (modelText.trim()) utterances.push({ t: modelT, role: 'model', text: modelText.trim() });
    modelText = '';
  };

  for (const ev of events) {
    const d = (ev.data ?? {}) as Record<string, unknown>;
    switch (ev.type) {
      case 'step': {
        flushModel();
        const step = Number(d.step);
        const stepAt = Number(d.at);
        if (Number.isFinite(step)) {
          stepEvents.push({
            t: ev.t,
            step,
            ...(Number.isFinite(stepAt) ? { at: stepAt } : {}),
          });
        }
        if (openQuiz) {
          openQuiz.end = ev.t;
          openQuiz = null;
        }
        break;
      }
      case 'transcript': {
        const role = String(d.role ?? 'model');
        const text = String(d.text ?? '');
        if (role === 'model') {
          if (!modelText) modelT = ev.t;
          modelText += text;
          const at = Number(d.at);
          if (text) {
            captionCues.push({ t: ev.t, ...(Number.isFinite(at) ? { at } : {}), text });
          }
        } else {
          flushModel();
          utterances.push({ t: ev.t, role, text });
        }
        break;
      }
      case 'quiz_start': {
        flushModel();
        if (openQuiz) openQuiz.end = ev.t;
        openQuiz = { start: ev.t, end: ev.t, scene: Number(d.scene ?? 0) };
        quizSpans.push(openQuiz);
        break;
      }
      case 'quiz_question':
        quizQuestions.push({
          t: ev.t,
          scene: Number(d.scene ?? 0),
          questionIndex: Number(d.question_index ?? 0),
        });
        break;
      case 'quiz_answer':
        quizAnswers.push({
          t: ev.t,
          scene: Number(d.scene ?? 0),
          questionIndex: Number(d.questionIndex ?? d.question_index ?? 0),
          selected: (d.selected as string | null) ?? null,
        });
        break;
      case 'pause':
        pauseMarks.push(ev.t);
        break;
      case 'interrupted':
        interruptMarks.push(ev.t);
        break;
      case 'chat':
        chats.push({ t: ev.t, text: String(d.text ?? '') });
        break;
      case 'complete':
      case 'finalize':
        flushModel();
        if (openQuiz) {
          openQuiz.end = ev.t;
          openQuiz = null;
        }
        break;
      default:
        break;
    }
  }
  flushModel();

  const duration = events.length ? events[events.length - 1].t : 0;
  if (openQuiz) openQuiz.end = duration;

  return {
    stepEvents,
    sceneStarts: [], // filled by the caller, which knows the lesson's scenes
    quizSpans,
    quizQuestions,
    quizAnswers,
    pauseMarks,
    interruptMarks,
    chats,
    utterances,
    captionCues,
    duration,
  };
}

/**
 * The stretch of RECORDED AUDIO one step's narration occupies — the span
 * CaptionTrack lays that step's words out inside. `null` end means the step is
 * the last one and runs to the end of the recording.
 */
export function captionTurnForStep(
  timeline: ReplayTimeline,
  step: number,
): { start: number; end: number | null } | null {
  const idx = timeline.stepEvents.findIndex((e) => e.step === step);
  if (idx < 0) return null;
  const start = timeline.stepEvents[idx].t;
  const next = timeline.stepEvents[idx + 1];
  if (next) return { start, end: next.t };
  // Last step: the recording itself ends it. Null only if the timeline has no
  // length to give, in which case the caption falls back to the reading rate.
  return { start, end: timeline.duration > start ? timeline.duration : null };
}

/**
 * The recorded transcript deltas belonging to one step, on the RECORDING clock
 * — so they drop straight into CaptionTrack alongside audio.currentTime.
 *
 * Which deltas belong to the step is decided on the audio clock when the
 * recording carries one, because that is the clock the server stamped both the
 * deltas and the step boundaries with. Grouping them by arrival time instead
 * put a delta in whichever step happened to be on screen when it landed, which
 * — generation running ahead of playback — was routinely the wrong one.
 *
 * The chosen deltas are then mapped back onto the recording clock by stretching
 * the step's audio span onto its recorded span, so one clock reaches the
 * caption renderer.
 */
export function captionCuesForStep(
  timeline: ReplayTimeline,
  step: number,
): { text: string; at: number }[] {
  const idx = timeline.stepEvents.findIndex((e) => e.step === step);
  if (idx < 0) return [];
  const cur = timeline.stepEvents[idx];
  const next = timeline.stepEvents[idx + 1];

  // Pre-`at` recording: arrival time is all there is, and it is at least the
  // same clock everything else in the timeline uses.
  if (cur.at === undefined) {
    const end = next ? next.t : Infinity;
    return timeline.captionCues
      .filter((c) => c.t >= cur.t && c.t < end)
      .map((c) => ({ text: c.text, at: c.t }));
  }

  const audioEnd = next?.at;
  const recEnd = next?.t;
  // Audio seconds and recorded seconds run 1:1 while the voice is speaking, so
  // that is the fallback slope for the final step, which has no closing anchor.
  const scale =
    audioEnd !== undefined && recEnd !== undefined && audioEnd > cur.at
      ? (recEnd - cur.t) / (audioEnd - cur.at)
      : 1;

  return timeline.captionCues
    .filter((c) => c.at !== undefined && c.at >= cur.at! && (audioEnd === undefined || c.at < audioEnd))
    .map((c) => ({ text: c.text, at: cur.t + (c.at! - cur.at!) * scale }));
}

export interface ReplayState {
  step: number;
  stepProgress: number;
}

/**
 * Canvas state at time `t` — feed straight into ChalkboardCanvas.
 * step = last advance ≤ t; progress ramps over the same 4.5 s the live
 * board uses, then holds at 1 until the next step.
 */
export function replayStateAt(timeline: ReplayTimeline, t: number): ReplayState {
  const idx = lastIndexAtOrBefore(timeline.stepEvents, t);
  if (idx < 0) return { step: -1, stepProgress: 0 };
  const ev = timeline.stepEvents[idx];
  const progress = Math.max(0, Math.min(1, (t - ev.t) / STEP_RAMP_SECONDS));
  return { step: ev.step, stepProgress: progress };
}

export interface ActiveQuiz {
  scene: number;
  questionIndex: number | null;
  selected: string | null;
}

/** The quiz overlay state at time `t`, or null when no quiz is showing. */
export function activeQuizAt(timeline: ReplayTimeline, t: number): ActiveQuiz | null {
  const span = timeline.quizSpans.find((s) => t >= s.start && t < s.end);
  if (!span) return null;
  const qIdx = lastIndexAtOrBefore(timeline.quizQuestions, t);
  const q = qIdx >= 0 ? timeline.quizQuestions[qIdx] : null;
  const question = q && q.t >= span.start ? q.questionIndex : null;
  const aIdx = lastIndexAtOrBefore(timeline.quizAnswers, t);
  const a = aIdx >= 0 ? timeline.quizAnswers[aIdx] : null;
  const selected = a && a.t >= span.start && a.questionIndex === question ? a.selected : null;
  return { scene: span.scene, questionIndex: question, selected };
}
