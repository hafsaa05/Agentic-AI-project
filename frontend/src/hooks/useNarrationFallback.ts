/**
 * Pre-rendered narration fallback — keeps the lesson speaking when the Live
 * session dies.
 *
 * backend/narration_api.py serves each lesson step as stored WAV, synthesized
 * once by GEMINI_TTS_MODEL and cached forever after. It is a plain GET against
 * a different model, a different endpoint and a different quota from the Live
 * API, so the quota death or provider blip that just killed the session almost
 * never touches it — which is the whole point: the board went silent for a
 * failure that only ever affected one of the two ways this lesson can talk.
 *
 * What this path cannot do: answer the learner's questions, or run the quiz.
 * There is stored audio for lesson narration and nothing else. The choice it
 * makes is narration or silence, and narration is better.
 *
 * Last resort: when a line has no stored audio (TTS quota gone on every key),
 * the browser's own speech engine reads the step's narration text instead.
 * Free, offline, no quota, so the board is only silent when the browser has
 * no speech engine at all. Once one line falls back to it, the rest of the
 * lesson stays on it, so later steps do not each wait out a failing fetch.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { apiUrl } from '../config/api';

export type NarrationFallbackStatus =
  | 'idle'
  /** Fetching (and, on the very first request for a line, synthesizing) audio. */
  | 'loading'
  | 'playing'
  | 'paused'
  | 'complete'
  /** The stored-audio path failed too — the board really is silent now. */
  | 'unavailable';

interface Options {
  /** Content id of the lesson — `lesson_id` on the generate-lesson response. */
  lessonId?: string;
  /** `request_id` of this learner's lesson request. Sent along so the admin
   *  dashboard files narration cost under this session instead of one row per step. */
  requestId?: string;
  totalSteps: number;
  /** Fired when a step's audio actually starts, so the board draws in time with it. */
  onStep?: (step: number) => void;
  onComplete?: () => void;
  /** Narration text per step, read aloud by the browser when stored audio fails. */
  narrations?: string[];
  /** Lesson language: picks the browser voice for the speech fallback. */
  language?: string;
}

export interface NarrationFallback {
  status: NarrationFallbackStatus;
  currentStep: number;
  /** Start speaking at `fromStep` (the step a dead session got to, or 0). */
  start: (fromStep: number) => void;
  pause: () => void;
  resume: () => void;
  stop: () => void;
}

/** Wait before a retry so a synthesis that is merely rate-limited can recover. */
const RETRY_DELAY_MS = 800;

export function useNarrationFallback({
  lessonId,
  requestId,
  totalSteps,
  onStep,
  onComplete,
  narrations,
  language,
}: Options): NarrationFallback {
  const [status, setStatus] = useState<NarrationFallbackStatus>('idle');
  const [currentStep, setCurrentStep] = useState(-1);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  // Blob URLs by step. Kept rather than re-fetched because the same step is
  // replayed when the learner pauses and resumes mid-line.
  const urlsRef = useRef(new Map<number, string>());
  const pendingRef = useRef(new Map<number, Promise<string | null>>());
  const abortRef = useRef<AbortController | null>(null);
  // Set by stop(); every async continuation checks it, so a teardown that lands
  // between an await and its .then() cannot start audio for a dead session.
  const stoppedRef = useRef(true);
  const stepRef = useRef(-1);
  // Pausing while a line is still downloading has to survive the fetch: without
  // this the request lands afterwards and starts speaking a step the learner
  // already paused.
  const pausedRef = useRef(false);
  const queuedStepRef = useRef<number | null>(null);

  const lessonIdRef = useRef(lessonId);
  const requestIdRef = useRef(requestId);
  const totalStepsRef = useRef(totalSteps);
  const onStepRef = useRef(onStep);
  const onCompleteRef = useRef(onComplete);
  const narrationsRef = useRef(narrations);
  const languageRef = useRef(language);
  // Browser-speech mode: set once stored audio fails, kept for the rest of the lesson.
  const speechModeRef = useRef(false);
  // Bumped on every stop/pause/new step so a stale utterance's onend is ignored.
  const speechTokenRef = useRef(0);

  /** Drop blob URLs the lesson has moved past. A whole lesson of WAV is tens of
   *  megabytes; the audio is served `immutable`, so a re-fetch is a cache read. */
  const releaseBefore = useCallback((step: number) => {
    for (const [s, url] of urlsRef.current) {
      if (s < step - 1) {
        URL.revokeObjectURL(url);
        urlsRef.current.delete(s);
      }
    }
  }, []);

  const fetchStep = useCallback((step: number): Promise<string | null> => {
    const id = lessonIdRef.current;
    if (!id || step < 0 || step >= totalStepsRef.current) return Promise.resolve(null);

    const cached = urlsRef.current.get(step);
    if (cached) return Promise.resolve(cached);
    const inflight = pendingRef.current.get(step);
    if (inflight) return inflight;

    const run = (async (): Promise<string | null> => {
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          const rid = requestIdRef.current;
          const query = rid ? `?rid=${encodeURIComponent(rid)}` : '';
          const res = await fetch(apiUrl(`/api/narration/${id}/${step}${query}`), {
            signal: abortRef.current?.signal,
          });
          if (res.ok) {
            const url = URL.createObjectURL(await res.blob());
            urlsRef.current.set(step, url);
            return url;
          }
          // 503 means synthesis failed on this request and a retry may well
          // succeed (backend/narration_api.py). 400/404 never will — the lesson
          // is not cached, or the step has no narration — so stop asking.
          if (res.status !== 503) return null;
        } catch {
          if (abortRef.current?.signal.aborted) return null;
        }
        if (attempt === 0) await new Promise((r) => setTimeout(r, RETRY_DELAY_MS));
      }
      return null;
    })();

    pendingRef.current.set(step, run);
    void run.finally(() => pendingRef.current.delete(step));
    return run;
  }, []);

  // playStep and the 'ended' listener call each other; a ref breaks the cycle.
  const playStepRef = useRef<(step: number) => Promise<void>>(async () => {});

  /** Read one step aloud with the browser's speech engine. False = cannot. */
  const speakStep = useCallback((step: number): boolean => {
    const synth = typeof window !== 'undefined' ? window.speechSynthesis : undefined;
    if (!synth || typeof SpeechSynthesisUtterance === 'undefined') return false;
    const text = (narrationsRef.current?.[step] ?? '').trim();
    const token = ++speechTokenRef.current;
    synth.cancel();
    stepRef.current = step;
    setCurrentStep(step);
    onStepRef.current?.(step);
    setStatus('playing');
    const next = () => {
      if (stoppedRef.current || pausedRef.current || token !== speechTokenRef.current) return;
      void playStepRef.current(step + 1);
    };
    if (!text) {
      // A step with nothing to say still has to advance the board.
      setTimeout(next, 1500);
      return true;
    }
    // Sentence-sized utterances: Chrome's network voices cut long ones off.
    const chunks = (text.match(/[^.!?\u06D4]+[.!?\u06D4]*/g) ?? [text])
      .map((c) => c.trim())
      .filter(Boolean);
    const voices = synth.getVoices();
    const wantUrdu = languageRef.current === 'urdu';
    const voice =
      (wantUrdu ? voices.find((v) => /^(ur|hi)/i.test(v.lang)) : undefined) ||
      voices.find((v) => /^en[-_](US|GB|IN)/i.test(v.lang) && v.localService) ||
      voices.find((v) => /^en/i.test(v.lang)) ||
      null;
    chunks.forEach((chunk, i) => {
      const u = new SpeechSynthesisUtterance(chunk);
      if (voice) {
        u.voice = voice;
        u.lang = voice.lang;
      }
      if (i === chunks.length - 1) {
        u.onend = next;
        // An engine error must not strand the lesson on this step.
        u.onerror = next;
      }
      synth.speak(u);
    });
    return true;
  }, []);

  const playStep = useCallback(
    async (step: number) => {
      if (stoppedRef.current) return;

      if (step >= totalStepsRef.current) {
        setStatus('complete');
        stepRef.current = step;
        onCompleteRef.current?.();
        return;
      }

      if (speechModeRef.current) {
        if (pausedRef.current) {
          queuedStepRef.current = step;
          setStatus('paused');
          return;
        }
        if (!speakStep(step)) setStatus('unavailable');
        return;
      }

      setStatus('loading');
      const url = await fetchStep(step);
      if (stoppedRef.current) return;
      if (!url) {
        // No stored audio for this line: switch to the browser's voice for the
        // rest of the lesson rather than going silent.
        speechModeRef.current = true;
        if (pausedRef.current) {
          queuedStepRef.current = step;
          setStatus('paused');
          return;
        }
        if (!speakStep(step)) setStatus('unavailable');
        return;
      }

      // Paused while this line was downloading. Hold the step — the blob is
      // cached, so resuming plays it with no second fetch.
      if (pausedRef.current) {
        queuedStepRef.current = step;
        setStatus('paused');
        return;
      }

      const audio = audioRef.current;
      if (!audio) return;
      audio.src = url;
      queuedStepRef.current = null;

      // Announce the step as its audio starts, not when it was queued: the board
      // draws off this, and drawing ahead of the voice is the bug this whole
      // fallback exists to avoid.
      stepRef.current = step;
      setCurrentStep(step);
      onStepRef.current?.(step);

      try {
        await audio.play();
      } catch (err) {
        // Autoplay policy, not a broken lesson: the Live session had a user
        // gesture behind it, this element does not. Park in 'paused' so the
        // Play button can start it from a real click instead of reporting a
        // failure the learner cannot act on.
        if ((err as DOMException)?.name === 'NotAllowedError') {
          setStatus('paused');
          return;
        }
        setStatus('unavailable');
        return;
      }
      if (stoppedRef.current) return;
      setStatus('playing');

      releaseBefore(step);
      // Warm the next line while this one speaks, so its first-ever request
      // (which has to synthesize) does not land as dead air between steps.
      void fetchStep(step + 1);
    },
    [fetchStep, releaseBefore, speakStep],
  );

  // Ref mirrors of the current props and of playStep. Synced in an effect rather
  // than during render because every reader — the 'ended' listener, the
  // transport methods — runs after commit, and this hook's effects are declared
  // before the caller's, so a start() fired from the caller's error effect
  // already sees this render's values.
  useEffect(() => {
    lessonIdRef.current = lessonId;
    requestIdRef.current = requestId;
    totalStepsRef.current = totalSteps;
    onStepRef.current = onStep;
    onCompleteRef.current = onComplete;
    narrationsRef.current = narrations;
    languageRef.current = language;
    playStepRef.current = playStep;
  });

  useEffect(() => {
    const audio = new Audio();
    audio.preload = 'auto';
    audioRef.current = audio;
    const urls = urlsRef.current;

    const onEnded = () => {
      if (stoppedRef.current) return;
      void playStepRef.current(stepRef.current + 1);
    };
    const onError = () => {
      if (!stoppedRef.current) setStatus('unavailable');
    };
    audio.addEventListener('ended', onEnded);
    audio.addEventListener('error', onError);

    return () => {
      stoppedRef.current = true;
      abortRef.current?.abort();
      audio.removeEventListener('ended', onEnded);
      audio.removeEventListener('error', onError);
      audio.pause();
      audio.removeAttribute('src');
      for (const url of urls.values()) URL.revokeObjectURL(url);
      urls.clear();
      speechTokenRef.current++;
      if (typeof window !== 'undefined') window.speechSynthesis?.cancel();
    };
  }, []);

  const start = useCallback((fromStep: number) => {
    abortRef.current?.abort();
    abortRef.current = new AbortController();
    pendingRef.current.clear();
    stoppedRef.current = false;
    pausedRef.current = false;
    queuedStepRef.current = null;
    void playStepRef.current(Math.max(0, fromStep));
  }, []);

  const pause = useCallback(() => {
    pausedRef.current = true;
    audioRef.current?.pause();
    if (speechModeRef.current && stepRef.current >= 0) {
      // Speech cannot be paused reliably mid-line across browsers: cancel it and
      // replay the whole step on resume.
      speechTokenRef.current++;
      window.speechSynthesis?.cancel();
      queuedStepRef.current = stepRef.current;
    }
    setStatus((s) => (s === 'playing' || s === 'loading' ? 'paused' : s));
  }, []);

  const resume = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;
    stoppedRef.current = false;
    pausedRef.current = false;

    if (speechModeRef.current) {
      const from = queuedStepRef.current ?? Math.max(0, stepRef.current);
      queuedStepRef.current = null;
      void playStepRef.current(from);
      return;
    }

    // A line finished downloading while paused, or the very first play was
    // blocked by autoplay policy before any source was attached. Either way this
    // click is the gesture that starts it.
    const queued = queuedStepRef.current;
    if (queued !== null || !audio.src) {
      void playStepRef.current(queued ?? Math.max(0, stepRef.current));
      return;
    }
    void audio
      .play()
      .then(() => setStatus('playing'))
      .catch(() => setStatus('paused'));
  }, []);

  const stop = useCallback(() => {
    stoppedRef.current = true;
    pausedRef.current = false;
    queuedStepRef.current = null;
    abortRef.current?.abort();
    abortRef.current = null;
    pendingRef.current.clear();
    const audio = audioRef.current;
    if (audio) {
      audio.pause();
      audio.removeAttribute('src');
    }
    speechTokenRef.current++;
    window.speechSynthesis?.cancel();
    stepRef.current = -1;
    setCurrentStep(-1);
    setStatus('idle');
  }, []);

  return { status, currentStep, start, pause, resume, stop };
}
