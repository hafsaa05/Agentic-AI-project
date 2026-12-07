/**
 * Replay voice session — the dev/cheap-mode (VITE_APP_MODE=dev) stand-in for
 * useVoiceSession. Instead of opening a WebSocket to the live LLM, it plays a
 * fixed pre-recorded lesson at ZERO AI cost:
 *
 *   • Real recording installed (public/demo-lesson/*) → the recorded audio is
 *     the master clock; a rAF loop maps audio.currentTime onto the recorded
 *     event timeline and drives the SAME board callbacks the live session does
 *     (onAdvanceStep) plus a passive quiz overlay (`replayQuiz`).
 *   • No recording yet → falls back to the built-in sample lesson, stepping on
 *     a timer and narrating with the browser's on-device speech synthesis.
 *
 * It exposes the same surface BoardPage reads off useVoiceSession, so the board
 * chrome is byte-identical to production; the live/replay choice happens in
 * useBoardVoice. Mic / chat / backend methods are inert no-ops here.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import type { QuizQuestion, QuizAnswer, Lesson } from '../types/lesson';
import type { QuizState } from './useQuiz';
import type { ServerQuizResults, UseVoiceSessionOptions, VoiceError, VoiceStatus } from './useVoiceSession';
import {
  activeQuizAt,
  buildTimeline,
  captionCuesForStep,
  captionTurnForStep,
  replayStateAt,
  type ReplayTimeline,
} from '../replay/replayMapper';
import { loadDemoRecording } from '../replay/demoRecording';
import { estimateSeconds, type CaptionCue, type CaptionTurn } from '../board/captionTrack';

/** Passive quiz overlay state, computed from the recorded timeline. */
export interface ReplayQuizView {
  quizState: QuizState;
  currentQuestionIndex: number;
  currentQuestions: QuizQuestion[];
  selectedOption: string | null;
  sceneAnswers: QuizAnswer[];
}

/** The subset of a voice session BoardPage consumes, plus replay-only extras. */
export interface BoardVoice {
  status: VoiceStatus;
  /** Set when a session ended badly; carries the resume point. Null otherwise. */
  lastError: VoiceError | null;
  currentNarrationStep: number;
  transcript: { role: string; text: string }[];
  liveTranscript: string;
  liveUserTranscript: string;
  /** Transcript deltas stamped on the narration audio timeline, for captions. */
  captionCues: CaptionCue[];
  /** The audio those deltas are spoken over, when it is known. Null means the
   *  cues already carry real word timing and must be used as they are. */
  captionTurn: CaptionTurn | null;
  /** Seconds of narration audio heard so far — the caption highlight's clock. */
  getPlayedSec: () => number;
  isMuted: boolean;
  isMicActive: boolean;
  isMicMuted: boolean;
  /**
   * Open a session. Resolves `false` when it refused to start (one is already
   * open, or the connection threw) — callers must not treat that as playing.
   * `startStep` resumes mid-lesson instead of narrating from the top.
   */
  startSession: (
    lesson: object,
    opts?: { language?: string; enableMic?: boolean; startStep?: number },
  ) => Promise<boolean>;
  stopSession: () => void;
  pauseAudio: () => void | Promise<void>;
  resumeAudio: () => void | Promise<void>;
  sendQuizAnswer: (scene: number, questionIndex: number, selected: string | null) => void;
  sendTextInput: (text: string) => void;
  startMic: () => void | Promise<void>;
  stopMic: () => void;
  toggleMicMute: () => void;
  /** True for the dev-mode replay adapter, false for the live session. */
  isReplay: boolean;
  /** Passive quiz overlay state during a recorded quiz (null otherwise). */
  replayQuiz: ReplayQuizView | null;
  /** Restart the replay from the beginning (no-op for the live session). */
  restart: (lesson: object) => void;
}

interface ReplayData {
  lesson: Lesson;
  isSynth: boolean;
  hasAudio: boolean;
  duration: number;
  timeline: ReplayTimeline | null;
  revealScenes: { t: number; scene: number }[];
}

// ── Pure helpers ──────────────────────────────────────────────────

/** Times (recording clock) at which each scene's quiz results were revealed. */
function scanRevealScenes(events: { t: number; type: string; data?: Record<string, unknown> }[]): { t: number; scene: number }[] {
  const out: { t: number; scene: number }[] = [];
  for (const ev of events) {
    if (ev.type === 'quiz_results') out.push({ t: ev.t, scene: Number(ev.data?.scene ?? 0) });
  }
  return out;
}

/** The passive quiz overlay state at recording time `t`, or null. */
function computeReplayQuiz(
  timeline: ReplayTimeline,
  revealScenes: { t: number; scene: number }[],
  lesson: Lesson,
  t: number,
): ReplayQuizView | null {
  const active = activeQuizAt(timeline, t);
  if (!active) return null;
  const questions = lesson.quizzes?.find((q) => q.scene === active.scene)?.questions ?? [];
  if (!questions.length) return null;

  const currentQuestionIndex = active.questionIndex ?? 0;
  const revealed = revealScenes.some((r) => r.scene === active.scene && r.t <= t);

  if (revealed) {
    const answers = timeline.quizAnswers.filter((a) => a.scene === active.scene);
    const sceneAnswers: QuizAnswer[] = questions.map((q, idx) => {
      const a = answers.find((x) => x.questionIndex === idx);
      const selected = a ? a.selected : null;
      return { scene: active.scene, questionIndex: idx, selected, correct: q.correct, isCorrect: selected === q.correct };
    });
    return { quizState: 'reveal', currentQuestionIndex, currentQuestions: questions, selectedOption: null, sceneAnswers };
  }

  return {
    quizState: 'reading',
    currentQuestionIndex,
    currentQuestions: questions,
    selectedOption: active.selected,
    sceneAnswers: [],
  };
}

/** Final score for the completion slide, from recorded answers vs lesson keys. */
function computeFinalResults(timeline: ReplayTimeline, lesson: Lesson): ServerQuizResults | undefined {
  if (!lesson.quizzes?.length || !timeline.quizAnswers.length) return undefined;
  const answers: ServerQuizResults['answers'] = [];
  const perScene = new Map<number, { scene: number; scene_title: string; correct: number; total: number }>();

  for (const quiz of lesson.quizzes) {
    quiz.questions.forEach((q, idx) => {
      const a = timeline.quizAnswers.find((x) => x.scene === quiz.scene && x.questionIndex === idx);
      if (!a) return;
      const is_correct = a.selected === q.correct;
      answers.push({ scene: quiz.scene, question_index: idx, selected: a.selected, correct: q.correct, is_correct });
      const row = perScene.get(quiz.scene) ?? { scene: quiz.scene, scene_title: quiz.scene_title, correct: 0, total: 0 };
      row.total += 1;
      if (is_correct) row.correct += 1;
      perScene.set(quiz.scene, row);
    });
  }

  if (!answers.length) return undefined;
  const total = answers.length;
  const correct = answers.filter((a) => a.is_correct).length;
  const score = Math.round((correct / total) * 100);
  return { total_questions: total, correct_count: correct, score, passed: score >= 70, per_scene: [...perScene.values()], answers };
}

/**
 * How long to wait for a spoken line before moving on regardless.
 *
 * With a voice, `onend` is the real signal and this is only a safety net, so it
 * is deliberately generous - Chrome is known to drop `onend` on long
 * utterances, and a lesson that stops advancing is worse than one that advances
 * early. It used to be the ONLY signal, clamped to 11 seconds, which cut every
 * long line off mid-sentence and left the board a step ahead of the voice.
 *
 * With no voice at all it is the pacing itself, so the reading rate is used.
 */
function synthStepMs(narration: string, spoken: boolean): number {
  const estimate = estimateSeconds(narration) * 1000;
  if (!spoken) return Math.max(3500, Math.min(11000, Math.round(estimate)));
  return Math.max(10000, Math.round(estimate * 2 + 6000));
}

interface SpeakHandlers {
  /** The first sound has actually been produced. */
  onStart?: () => void;
  /** A word has started, at `charIndex` into the text. */
  onWord?: (charIndex: number) => void;
  /** The line has finished being spoken. */
  onEnd?: () => void;
}

/**
 * Speak a line with the on-device voice, reporting when it starts, where it is
 * and when it ends. Returns false when there is no speech synthesis to use.
 *
 * `onWord(charIndex)` fires as each word starts - real word timing, free, and
 * more accurate than anything the live path can get. The spec puts
 * `elapsedTime` in seconds but browsers have shipped milliseconds, so the
 * caller's own clock is used instead of trusting the event.
 *
 * `onStart` matters as much as the boundaries: speechSynthesis takes anywhere
 * from a couple hundred milliseconds to over a second to produce its first
 * sound (voice list loading, engine warm-up). Running the caption clock from
 * the speak() call instead is what had the transcript sweeping through a line
 * before a word of it had been said.
 */
function speak(text: string, lang: string, handlers: SpeakHandlers = {}): boolean {
  if (typeof window === 'undefined' || !window.speechSynthesis) return false;
  try {
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.rate = 1;
    u.lang = lang === 'urdu' ? 'ur-PK' : 'en-US';
    const guard = (fn?: () => void) => () => {
      try {
        fn?.();
      } catch {
        /* narration must survive a broken listener */
      }
    };
    u.onstart = guard(handlers.onStart);
    u.onend = guard(handlers.onEnd);
    // A voice that fails mid-line must not strand the lesson on that step.
    u.onerror = guard(handlers.onEnd);
    if (handlers.onWord) {
      u.onboundary = (e: SpeechSynthesisEvent) => {
        try {
          if (e.name && e.name !== 'word') return;
          handlers.onWord?.(e.charIndex);
        } catch {
          /* boundary reporting must never break narration */
        }
      };
    }
    window.speechSynthesis.speak(u);
    return true;
  } catch {
    /* speech is best-effort */
    return false;
  }
}

// ── Hook ──────────────────────────────────────────────────────────

export function useReplayVoiceSession(options: UseVoiceSessionOptions = {}): BoardVoice {
  const [status, setStatus] = useState<VoiceStatus>('idle');
  const [transcript, setTranscript] = useState<{ role: string; text: string }[]>([]);
  const [liveTranscript, setLiveTranscript] = useState('');
  const [captionCues, setCaptionCues] = useState<CaptionCue[]>([]);
  const [captionTurn, setCaptionTurn] = useState<CaptionTurn | null>(null);
  const [replayQuiz, setReplayQuiz] = useState<ReplayQuizView | null>(null);

  const optionsRef = useRef(options);
  optionsRef.current = options;

  const dataRef = useRef<ReplayData | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const rafRef = useRef<number | null>(null);
  const playingRef = useRef(false);
  const startedRef = useRef(false);
  const completedRef = useRef(false);
  const lastStepRef = useRef(-1);
  const lastQuizSigRef = useRef('');
  const virtualElapsedRef = useRef(0);
  const lastTsRef = useRef(0);
  const langRef = useRef('english');
  const synthTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // One token per spoken line. `onend`, `onerror` and the watchdog all race to
  // advance the step; the token makes exactly the first of them win.
  const synthTokenRef = useRef(0);
  /** Advance out of the line currently being spoken. Re-armed on resume. */
  const synthNextRef = useRef<(() => void) | null>(null);
  /** The line finished while paused - advance as soon as we are playing again. */
  const synthPendingRef = useRef(false);
  // runSynthStep schedules the next call to itself; a ref breaks the cycle.
  const runSynthStepRef = useRef<(index: number) => void>(() => {});

  // Caption clock. A recording rides its audio element; the synth path has no
  // media clock at all, so it counts wall time while speaking and freezes on
  // pause exactly the way the audio does.
  const synthClockRef = useRef({ base: 0, startedAt: 0, running: false });
  const synthClockNow = useCallback(() => {
    const c = synthClockRef.current;
    return c.base + (c.running ? (performance.now() - c.startedAt) / 1000 : 0);
  }, []);
  const startSynthClock = useCallback(() => {
    synthClockRef.current = { base: 0, startedAt: performance.now(), running: true };
  }, []);
  /** Park the clock at zero: nothing has been said yet, so nothing lights up. */
  const resetSynthClock = useCallback(() => {
    synthClockRef.current = { base: 0, startedAt: 0, running: false };
  }, []);
  const setSynthClockRunning = useCallback((running: boolean) => {
    const c = synthClockRef.current;
    if (running === c.running) return;
    if (running) c.startedAt = performance.now();
    else c.base += (performance.now() - c.startedAt) / 1000;
    c.running = running;
  }, []);

  const getPlayedSec = useCallback(() => {
    const data = dataRef.current;
    if (data && !data.isSynth) {
      if (data.hasAudio && audioRef.current) return audioRef.current.currentTime;
      return virtualElapsedRef.current;
    }
    return synthClockNow();
  }, [synthClockNow]);

  const cancelRaf = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
  }, []);

  const clearSynthTimer = useCallback(() => {
    if (synthTimerRef.current !== null) {
      clearTimeout(synthTimerRef.current);
      synthTimerRef.current = null;
    }
  }, []);

  const advanceStep = useCallback((step: number, lesson: Lesson) => {
    if (step === lastStepRef.current) return;
    lastStepRef.current = step;
    optionsRef.current.onAdvanceStep?.(step);
    const narration = lesson.steps[step]?.narration ?? '';
    setLiveTranscript(narration);
    // A recording carries the tutor's real transcript deltas; the synth path
    // has none yet, so runSynthStep fills them in from word boundaries.
    const timeline = dataRef.current?.timeline;
    if (timeline) {
      setCaptionCues(captionCuesForStep(timeline, step));
      // Pin the words to the stretch of recorded audio this step is spoken
      // over. Delta arrival order alone drifts; the span cannot.
      setCaptionTurn(captionTurnForStep(timeline, step));
    }
    if (narration) setTranscript((prev) => [...prev, { role: 'model', text: narration }]);
  }, []);

  const finishComplete = useCallback(() => {
    if (completedRef.current) return;
    completedRef.current = true;
    playingRef.current = false;
    startedRef.current = false; // allow Play to replay from the top
    cancelRaf();
    clearSynthTimer();
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      try { window.speechSynthesis.cancel(); } catch { /* ignore */ }
    }
    setReplayQuiz(null);
    setLiveTranscript('');
    setCaptionCues([]);
    setCaptionTurn(null);
    setStatus('complete');
    const data = dataRef.current;
    const results = data?.timeline ? computeFinalResults(data.timeline, data.lesson) : undefined;
    optionsRef.current.onNarrationComplete?.(results);
  }, [cancelRaf, clearSynthTimer]);

  // ── Real-recording playback: audio (or virtual) clock → board ──
  const applyAt = useCallback((t: number) => {
    const data = dataRef.current;
    if (!data || !data.timeline) return;
    const { step } = replayStateAt(data.timeline, t);
    if (step >= 0) advanceStep(step, data.lesson);

    const quiz = computeReplayQuiz(data.timeline, data.revealScenes, data.lesson, t);
    const sig = quiz ? `${quiz.quizState}:${quiz.currentQuestionIndex}:${quiz.selectedOption}` : '';
    if (sig !== lastQuizSigRef.current) {
      lastQuizSigRef.current = sig;
      setReplayQuiz(quiz);
    }
  }, [advanceStep]);

  const runEventsLoop = useCallback(() => {
    cancelRaf();
    lastTsRef.current = performance.now();
    const tick = (now: number) => {
      if (!playingRef.current) return;
      const data = dataRef.current;
      if (!data) return;
      let t: number;
      if (data.hasAudio && audioRef.current) {
        t = audioRef.current.currentTime;
      } else {
        virtualElapsedRef.current += (now - lastTsRef.current) / 1000;
        t = virtualElapsedRef.current;
      }
      lastTsRef.current = now;
      applyAt(t);
      if (!data.hasAudio && data.duration > 0 && t >= data.duration) {
        finishComplete();
        return;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  }, [applyAt, cancelRaf, finishComplete]);

  // ── Synth fallback: on-device speech drives the step ──
  const runSynthStep = useCallback((index: number) => {
    const data = dataRef.current;
    if (!data || !playingRef.current) return;
    if (index >= data.lesson.steps.length) {
      finishComplete();
      return;
    }
    advanceStep(index, data.lesson);
    // The word boundaries below are REAL timing, so there is no span to fit
    // them into - the live path's anchoring would only blur them.
    setCaptionTurn(null);
    const narration = data.lesson.steps[index].narration;

    const token = ++synthTokenRef.current;
    /** Move to the next line. Whoever gets here first wins; the rest are stale. */
    const goNext = () => {
      if (token !== synthTokenRef.current) return;
      // Paused mid-line, or the utterance ended while paused. Hold the advance
      // rather than dropping it, or the lesson stops dead on resume.
      if (!playingRef.current) {
        synthPendingRef.current = true;
        return;
      }
      synthTokenRef.current += 1;
      clearSynthTimer();
      runSynthStepRef.current(index + 1);
    };
    synthNextRef.current = goNext;
    synthPendingRef.current = false;

    // The caption clock stays parked at zero until the voice actually starts,
    // so no word lights up before it has been said.
    resetSynthClock();
    // Seed the whole line at the estimated rate so it is readable immediately,
    // then let real word boundaries overwrite the timing as they arrive. The
    // trailing "rest of the line" cue is what keeps the unspoken words on
    // screen to read ahead instead of popping in one at a time.
    const settled: CaptionCue[] = [];
    let cursor = 0;
    setCaptionCues(narration ? [{ text: narration, at: estimateSeconds(narration) }] : []);

    const spoken = narration
      ? speak(narration, langRef.current, {
          onStart: () => {
            if (token === synthTokenRef.current) startSynthClock();
          },
          onWord: (charIndex) => {
            if (charIndex <= cursor || charIndex > narration.length) return;
            const now = synthClockNow();
            settled.push({ text: narration.slice(cursor, charIndex), at: now });
            cursor = charIndex;
            const rest = narration.slice(cursor);
            setCaptionCues(
              rest ? [...settled, { text: rest, at: now + estimateSeconds(rest) }] : [...settled],
            );
          },
          onEnd: goNext,
        })
      : false;

    // Nothing will speak this line: run the caption at the reading rate and let
    // the timer below do the pacing on its own.
    if (!spoken) startSynthClock();

    clearSynthTimer();
    synthTimerRef.current = setTimeout(goNext, synthStepMs(narration, spoken));
  }, [
    advanceStep,
    clearSynthTimer,
    finishComplete,
    resetSynthClock,
    startSynthClock,
    synthClockNow,
  ]);
  // After commit, like every other ref mirror here: goNext only ever fires from
  // a speech event or a timer, both of which run long after this.
  useEffect(() => {
    runSynthStepRef.current = runSynthStep;
  }, [runSynthStep]);

  const startSession = useCallback(async (
    lesson: object,
    // startStep is accepted for contract parity and ignored: a recording is a
    // fixed timeline, so it always plays from its own beginning.
    opts: { language?: string; enableMic?: boolean; startStep?: number } = {},
  ): Promise<boolean> => {
    if (startedRef.current) return false;
    startedRef.current = true; // claim synchronously so a concurrent Play can't double-start
    completedRef.current = false;
    langRef.current = opts.language ?? 'english';
    setStatus('connecting');

    const rec = await loadDemoRecording();
    const lessonObj = (rec?.doc.lesson ?? (lesson as Lesson));

    if (rec?.doc) {
      const timeline = buildTimeline(rec.doc.events);
      dataRef.current = {
        lesson: lessonObj,
        isSynth: false,
        hasAudio: !!rec.audioUrl,
        duration: rec.doc.duration || timeline.duration,
        timeline,
        revealScenes: scanRevealScenes(rec.doc.events),
      };
      if (rec.audioUrl) {
        const audio = new Audio(rec.audioUrl);
        audio.preload = 'auto';
        audio.onended = () => finishComplete();
        audioRef.current = audio;
      }
    } else {
      dataRef.current = {
        lesson: lessonObj,
        isSynth: true,
        hasAudio: false,
        duration: 0,
        timeline: null,
        revealScenes: [],
      };
    }

    playingRef.current = true;
    lastStepRef.current = -1;
    lastQuizSigRef.current = '';
    virtualElapsedRef.current = 0;
    setTranscript([]);
    setLiveTranscript('');
    setCaptionCues([]);
    setCaptionTurn(null);
    setReplayQuiz(null);
    synthTokenRef.current += 1;
    synthNextRef.current = null;
    synthPendingRef.current = false;
    setStatus('narrating');

    if (dataRef.current.isSynth) {
      runSynthStep(0);
    } else {
      if (audioRef.current) {
        try { await audioRef.current.play(); } catch { /* autoplay blocked → silent, clock still runs */ }
      }
      runEventsLoop();
    }
    return true;
  }, [finishComplete, runEventsLoop, runSynthStep]);

  const pauseAudio = useCallback(() => {
    playingRef.current = false;
    setSynthClockRunning(false);
    cancelRaf();
    clearSynthTimer();
    if (audioRef.current) { try { audioRef.current.pause(); } catch { /* ignore */ } }
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      try { window.speechSynthesis.pause(); } catch { /* ignore */ }
    }
  }, [cancelRaf, clearSynthTimer, setSynthClockRunning]);

  const resumeAudio = useCallback(() => {
    const data = dataRef.current;
    if (!data || completedRef.current || playingRef.current) return;
    playingRef.current = true;
    setSynthClockRunning(true);
    if (data.isSynth) {
      if (typeof window !== 'undefined' && window.speechSynthesis) {
        try { window.speechSynthesis.resume(); } catch { /* ignore */ }
      }
      // The line that was interrupted keeps going; it used to be abandoned and
      // the NEXT step started 1.5 s later, which threw the voice and the board
      // a whole step apart for the rest of the lesson.
      const advance = synthNextRef.current;
      if (synthPendingRef.current && advance) {
        synthPendingRef.current = false;
        advance();
      } else {
        clearSynthTimer();
        const narration = data.lesson.steps[lastStepRef.current]?.narration ?? '';
        synthTimerRef.current = setTimeout(
          () => (synthNextRef.current ?? (() => runSynthStepRef.current(lastStepRef.current + 1)))(),
          synthStepMs(narration, true),
        );
      }
    } else {
      if (audioRef.current) { try { audioRef.current.play().catch(() => {}); } catch { /* ignore */ } }
      runEventsLoop();
    }
  }, [clearSynthTimer, runEventsLoop, setSynthClockRunning]);

  const stopSession = useCallback(() => {
    playingRef.current = false;
    startedRef.current = false;
    completedRef.current = false;
    cancelRaf();
    clearSynthTimer();
    if (audioRef.current) {
      try { audioRef.current.pause(); } catch { /* ignore */ }
      audioRef.current = null;
    }
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      try { window.speechSynthesis.cancel(); } catch { /* ignore */ }
    }
    lastStepRef.current = -1;
    lastQuizSigRef.current = '';
    virtualElapsedRef.current = 0;
    synthClockRef.current = { base: 0, startedAt: 0, running: false };
    synthTokenRef.current += 1;
    synthNextRef.current = null;
    synthPendingRef.current = false;
    setStatus('idle');
    setLiveTranscript('');
    setCaptionCues([]);
    setCaptionTurn(null);
    setReplayQuiz(null);
  }, [cancelRaf, clearSynthTimer]);

  const restart = useCallback((lesson: object) => {
    stopSession();
    // Let stopSession's state settle, then start fresh.
    setTimeout(() => { void startSession(lesson, { language: langRef.current }); }, 60);
  }, [startSession, stopSession]);

  // Clean up timers / audio on unmount.
  useEffect(() => stopSession, [stopSession]);

  const noop = useCallback(() => {}, []);

  return {
    status,
    // The replay adapter plays a bundled recording — there is no session to lose.
    lastError: null,
    currentNarrationStep: lastStepRef.current,
    transcript,
    liveTranscript,
    liveUserTranscript: '',
    captionCues,
    captionTurn,
    getPlayedSec,
    isMuted: false,
    isMicActive: false,
    isMicMuted: false,
    startSession,
    stopSession,
    pauseAudio,
    resumeAudio,
    sendQuizAnswer: noop,
    sendTextInput: noop,
    startMic: noop,
    stopMic: noop,
    toggleMicMute: noop,
    isReplay: true,
    replayQuiz,
    restart,
  };
}
