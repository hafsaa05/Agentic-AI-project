import { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import type { CSSProperties } from 'react';
import { useParams, useNavigate, useLocation } from 'react-router-dom';
import { useLesson } from '../hooks/useLesson';
import type { CachedLesson } from '../hooks/useCachedLesson';
import type { LessonLength } from '../types/lesson';
import { usePlayback } from '../hooks/usePlayback';
import { useBoardVoice } from '../hooks/useBoardVoice';
import { useNarrationFallback } from '../hooks/useNarrationFallback';
import { useQuiz } from '../hooks/useQuiz';
import type { ServerQuizResults } from '../hooks/useVoiceSession';
import type { Lesson, QuizQuestion, QuizResults } from '../types/lesson';
import { toast } from 'sonner';
import { trackEvent } from '../utils/analytics';
import ChalkboardCanvas from '../components/board/ChalkboardCanvas';
import LessonPrepScreen from '../components/board/LessonPrepScreen';
import UsageLimitScreen from '../components/board/UsageLimitScreen';
import CaptionTrack from '../components/board/CaptionTrack';
import {
  BOARD_CHROME_INSET,
  CONTROLS_BOTTOM,
  DISCLAIMER_BOTTOM,
  captionMetrics,
  useViewportSize,
} from '../components/board/captionLayout';
import type { CaptionCue } from '../board/captionTrack';
import QuizOverlay from '../components/quiz/QuizOverlay';
import ScoreSlide from '../components/score/ScoreSlide';
import LessonCompleteSlide from '../components/complete/LessonCompleteSlide';
import { L } from '../theme/lessonTokens';
import { useAuth } from '../contexts/AuthContext';
import { IS_PREVIEW } from '../config/appMode';
import { buildMockServerResults } from '../board/mockLesson';
import { createSessionRecorder } from '../replay/sessionRecorder';
import type { SessionRecorder } from '../replay/sessionRecorder';
import { apiUrl } from '../config/api';
import { downloadLessonPdf } from '../export/lessonPdf';

// ── Floating-overlay style helpers ────────────────────────────────
// The board is now full-bleed; every control floats above it as a
// translucent "glass" pill so the drawing shows through around them.
const GLASS: CSSProperties = {
  background: 'rgba(255,253,250,0.92)',
  border: `1px solid ${L.rule.line}`,
  backdropFilter: 'blur(8px)',
  WebkitBackdropFilter: 'blur(8px)',
  boxShadow: L.shadow.card,
};

/** Stable identity, so an idle caption never rebuilds its word track. */
const NO_CUES: CaptionCue[] = [];

/* ── Board zoom ───────────────────────────────────────────────────
   One number scales the lesson and its caption together. 1 is the classic
   framing; above it the board trims its own unused margin (never a word) and
   the caption grows by the same factor, so the two never drift apart — which
   is the whole reason this is one control instead of two. */
const ZOOM_STEPS = [0.7, 0.8, 0.9, 1, 1.15, 1.3, 1.45];
const DEFAULT_ZOOM = 1.15;
const ZOOM_KEY = 'sirjee.boardZoom';

function storedZoom(): number {
  try {
    const n = Number(localStorage.getItem(ZOOM_KEY));
    return ZOOM_STEPS.includes(n) ? n : DEFAULT_ZOOM;
  } catch {
    return DEFAULT_ZOOM;
  }
}

const playbackBtn = (bg: string): CSSProperties => ({
  display: 'flex',
  alignItems: 'center',
  gap: 8,
  padding: '10px 20px',
  borderRadius: 999,
  background: bg,
  color: '#FDFBF6',
  border: 'none',
  cursor: 'pointer',
  fontSize: 14,
  fontWeight: 700,
  fontFamily: L.font.display,
  letterSpacing: '-0.01em',
});

/** One step of the zoom stepper. Dim = already at the end of the range. */
const zoomBtn = (dim: boolean): CSSProperties => ({
  width: 24,
  height: 22,
  padding: 0,
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  borderRadius: 6,
  background: 'transparent',
  border: 'none',
  color: L.ink.muted,
  cursor: dim ? 'not-allowed' : 'pointer',
  opacity: dim ? 0.35 : 1,
  fontSize: 15,
  lineHeight: 1,
  fontFamily: L.font.mono,
});

// ── Save chat history to backend ──────────────────────────────────
async function saveHistory(payload: {
  sessionId: string;
  topic: string;
  language: string;
  transcript: { role: string; text: string }[];
  quizResults?: QuizResults | null;
  canvasSteps?: { scene: number; sceneTitle: string; stepIndex: number; narration: string }[];
}, token?: string) {
  try {
    await fetch(apiUrl('/api/history/save'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({
        session_id: payload.sessionId,
        topic: payload.topic,
        language: payload.language,
        transcript: payload.transcript,
        quiz_results: payload.quizResults ?? null,
        canvas_steps: payload.canvasSteps ?? [],
      }),
    });
  } catch (e) {
    console.warn('[History] Failed to save:', e);
  }
}

export default function BoardPage({ cachedLesson }: { cachedLesson?: CachedLesson } = {}) {
  const { topic: rawTopic } = useParams<{ topic: string }>();
  const topic = cachedLesson?.meta?.topic ?? decodeURIComponent(rawTopic || '');
  const navigate = useNavigate();
  const location = useLocation();
  const { user } = useAuth();

  const routerState = (location.state || {}) as {
    name?: string;
    ageGroup?: string;
    difficulty?: string;
    recaptchaToken?: string;
    language?: 'english' | 'urdu';
    length?: LessonLength;
    includeQuiz?: boolean;
    webSearch?: boolean;
  };
  const learnerName = routerState.name || 'Learner';
  const ageGroup = cachedLesson?.meta?.age_group ?? (routerState.ageGroup || '18-25');
  const difficulty = cachedLesson?.meta?.difficulty ?? (routerState.difficulty || 'beginner');
  const recaptchaToken = routerState.recaptchaToken || '';
  const language = cachedLesson?.meta?.language ?? (routerState.language || 'english');
  const length = cachedLesson?.meta?.length ?? (routerState.length || 'detailed');
  // Deep links (e.g. SampleLessonsSection) arrive with no router state at all.
  const includeQuiz = cachedLesson?.include_quiz ?? routerState.includeQuiz ?? true;
  // Search is opt-in, so a deep link with no state gets the cheap path — the
  // grounded one costs ~150k research tokens and the premium model.
  const webSearch = routerState.webSearch ?? false;
  // Written by an MCP client's own model (backend/mcp_authoring.py): played with
  // the browser's free voice only, so watching it never spends this app's
  // Live-voice or TTS credits.
  const freePlayback = cachedLesson?.meta?.author === 'mcp-client';

  const lessonState = useLesson({ topic, name: learnerName, ageGroup, difficulty, recaptchaToken, language, length, includeQuiz, webSearch }, cachedLesson);
  const totalSteps = lessonState.status === 'success' ? lessonState.lesson.steps.length : 0;
  const { currentStep, stepProgress, isPlaying, speed, pause, resume, reset, jumpTo, setStep, setSpeed } =
    usePlayback(totalSteps);

  // Caption sizing scales with the viewport AND with the board zoom, and the
  // board reserves exactly the strip the caption sits on, so the two can never
  // disagree at any zoom or window size.
  const viewport = useViewportSize();
  const [boardZoom, setBoardZoom] = useState(storedZoom);
  const capMetrics = useMemo(
    () => captionMetrics(viewport.h, boardZoom, viewport.w),
    [viewport.h, viewport.w, boardZoom],
  );

  const stepZoom = useCallback((dir: -1 | 1) => {
    setBoardZoom((z) => {
      const i = ZOOM_STEPS.indexOf(z);
      const next = ZOOM_STEPS[Math.min(ZOOM_STEPS.length - 1, Math.max(0, (i < 0 ? ZOOM_STEPS.indexOf(DEFAULT_ZOOM) : i) + dir))];
      try { localStorage.setItem(ZOOM_KEY, String(next)); } catch { /* private mode */ }
      return next;
    });
  }, []);

  const resetZoom = useCallback(() => {
    setBoardZoom(DEFAULT_ZOOM);
    try { localStorage.setItem(ZOOM_KEY, String(DEFAULT_ZOOM)); } catch { /* private mode */ }
  }, []);

  // Keyboard zoom, for driving the board while recording. Ignored while typing.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target as HTMLElement | null;
      const tag = t?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || t?.isContentEditable) return;
      if (e.key === '+' || e.key === '=') { e.preventDefault(); stepZoom(1); }
      else if (e.key === '-' || e.key === '_') { e.preventDefault(); stepZoom(-1); }
      else if (e.key === '0') { e.preventDefault(); resetZoom(); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [stepZoom, resetZoom]);

  // 'audio' = the Live session died and the board is speaking from pre-rendered
  // narration instead (see useNarrationFallback). 'fallback' is the genuinely
  // silent state, now only reached when the stored audio fails too.
  const [voiceMode, setVoiceMode] = useState<'pending' | 'active' | 'audio' | 'fallback' | 'complete'>(freePlayback ? 'audio' : 'pending');
  const [playbackState, setPlaybackState] = useState<'idle' | 'playing' | 'paused'>('idle');
  const [showScore, setShowScore] = useState(false);
  const [showComplete, setShowComplete] = useState(false);
  const [notesBusy, setNotesBusy] = useState(false);

  // ── Voice input state ──────────────────────────────────────────
  const [micEnabled, setMicEnabled] = useState(false);
  const [chatInput, setChatInput] = useState('');
  const [showChat, setShowChat] = useState(false);

  // ── Canvas history state ───────────────────────────────────────
  // Tracks which steps have been narrated so user can replay any scene
  const [historyStep, setHistoryStep] = useState<number | null>(null);
  const [showPanel, setShowPanel] = useState(false);
  const [panelTab, setPanelTab] = useState<'steps' | 'history'>('steps');

  const voiceStartedRef = useRef(false);
  const activeStepRef = useRef<HTMLDivElement>(null);
  const sessionIdRef = useRef('session-' + Date.now());
  const historySavedRef = useRef(false);

  // ── Session recorder (admin replay) — fail-silent, never awaited ─
  const recorderRef = useRef<SessionRecorder | null>(null);
  const recorderAttemptRef = useRef(0);

  const startRecorder = useCallback((lesson: Lesson) => {
    recorderAttemptRef.current += 1;
    recorderRef.current = createSessionRecorder({
      recordingId: `${sessionIdRef.current}-a${recorderAttemptRef.current}`,
      sessionId: sessionIdRef.current,
      topic,
      language,
      learnerName,
      requestId: lesson.request_id ?? '',
      lesson,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- topic/language/learnerName are per-mount constants
  }, []);

  const quizzes = lessonState.status === 'success' ? (lessonState.lesson.quizzes ?? []) : [];

  const voiceRef = useRef<{
    sendQuizAnswer: (scene: number, qi: number, sel: string | null) => void;
    sendTextInput: (text: string) => void;
    startMic: () => void;
    stopMic: () => void;
  } | null>(null);

  const onSendAnswer = useCallback(
    (scene: number, questionIndex: number, selected: string | null) => {
      voiceRef.current?.sendQuizAnswer(scene, questionIndex, selected);
      recorderRef.current?.log('quiz_answer', { scene, questionIndex, selected });
    },
    [],
  );

  const quiz = useQuiz({ quizzes, onSendAnswer });

  // No pause check here any more. This used to hold a paused step in a single
  // slot, which lost every step but the last when several arrived while paused —
  // and it could not hold back narration_complete at all, so a pause long enough
  // for the server to finish ended the lesson untaught. Both ends now gate on
  // the audio clock instead (useVoiceSession), so a step only reaches this
  // callback when its narration is actually being heard.
  const onAdvanceStep = useCallback(
    (step: number) => {
      setStep(step);
      setHistoryStep(null);
    },
    [setStep],
  );

  const onNarrationComplete = useCallback(
    (quizResults?: ServerQuizResults) => {
      setVoiceMode('complete');
      setPlaybackState('idle');
      quiz.endQuiz(quizResults);
      // No results = a teaching-only lesson (or a quiz that failed to generate).
      // Either way the recap slide is the right ending — otherwise the board
      // just stops on its last frame with no way forward.
      if (quizResults) setShowScore(true);
      else setShowComplete(true);
    },
    [quiz],
  );

  // Pre-rendered narration, used when the Live session dies. It drives the same
  // board callbacks a Live session does — the step advance draws the canvas, and
  // finishing ends the lesson the same way — so nothing downstream has to know
  // which of the two is talking.
  const lessonId = lessonState.status === 'success' ? lessonState.lesson.lesson_id : undefined;
  const requestId = lessonState.status === 'success' ? lessonState.lesson.request_id : undefined;
  const narrations = useMemo(
    () => (lessonState.status === 'success' ? lessonState.lesson.steps.map((s) => s.narration ?? '') : []),
    [lessonState],
  );
  const recordedNarration = useNarrationFallback({
    lessonId,
    requestId,
    totalSteps,
    narrations,
    language,
    onStep: onAdvanceStep,
    onComplete: onNarrationComplete,
  });

  const startFreePlayback = useCallback((fromStep: number) => {
    recordedNarration.stop();
    if (fromStep <= 0) reset();
    setHistoryStep(null);
    setShowScore(false);
    setShowComplete(false);
    setVoiceMode('audio');
    recordedNarration.start(Math.max(0, fromStep));
    setPlaybackState('playing');
  }, [recordedNarration, reset]);

  const onStartQuiz = useCallback((scene: number, questions: QuizQuestion[]) => {
    quiz.startSceneQuiz(scene, questions);
  }, [quiz]);

  const onQuizQuestion = useCallback((scene: number, questionIndex: number) => {
    quiz.setQuestionReading(scene, questionIndex);
  }, [quiz]);

  const onQuizQuestionReady = useCallback((scene: number, questionIndex: number) => {
    quiz.setQuestionReady(scene, questionIndex);
  }, [quiz]);

  const onQuizResults = useCallback(
    (scene: number, answers: { question_index: number; selected: string | null; correct: string; is_correct: boolean }[]) => {
      quiz.showBatchReveal(scene, answers);
    },
    [quiz],
  );

  const onTurnComplete = useCallback(() => {
    if (quiz.quizState === 'reveal') quiz.dismissReveal();
  }, [quiz]);

  const onWsEvent = useCallback((type: string, msg: Record<string, unknown>) => {
    recorderRef.current?.logWsEvent(type, msg);
  }, []);

  const onAudioGraphReady = useCallback((ctx: AudioContext, node: AudioWorkletNode) => {
    recorderRef.current?.attachAudio(ctx, node);
  }, []);

  const voice = useBoardVoice({
    onAdvanceStep, onNarrationComplete, onStartQuiz,
    onQuizQuestion, onQuizQuestionReady, onQuizResults, onTurnComplete,
    onWsEvent, onAudioGraphReady,
  });

  voiceRef.current = voice;

  // Start voice session when lesson loads
  useEffect(() => {
    if (lessonState.status !== 'success') return;
    // PREVIEW: never open a voice session (no tokens). Play animates silently.
    if (IS_PREVIEW) {
      setVoiceMode('fallback');
      setPlaybackState('idle');
      return;
    }
    if (freePlayback) {
      // Speech needs a user gesture, so wait for Play instead of autostarting.
      voiceStartedRef.current = true;
      setVoiceMode('audio');
      setPlaybackState('idle');
      return;
    }
    if (!voiceStartedRef.current) {
      voiceStartedRef.current = true;
      startRecorder(lessonState.lesson);
      voice.startSession(lessonState.lesson, { language, enableMic: micEnabled }).then(() => {
        setVoiceMode('active');
        setPlaybackState('playing');
      });
    }
  }, [lessonState.status]); // eslint-disable-line react-hooks/exhaustive-deps

  // Finalize any active recording when leaving the board (SPA nav = no pagehide).
  useEffect(() => () => recorderRef.current?.finalize('left'), []);

  // Auto-start mic when session becomes active and mic was requested
  useEffect(() => {
    if (micEnabled && voice.status === 'narrating' && !voice.isMicActive) {
      voice.startMic();
    }
  }, [micEnabled, voice.status]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    // only react if the CURRENT active session fails
    if (voice.status !== 'error' || voiceMode !== 'active') return;
    if (quiz.quizState !== 'idle') quiz.dismissReveal();

    // The Live session is gone, but this lesson's narration also exists as
    // stored audio, synthesized by a different model against a different quota
    // (backend/narration_api.py). Whatever killed the session — an exhausted
    // key, an overloaded preview model, a dropped socket — almost never reaches
    // that path, so try speaking before going silent. Pick up where the session
    // died rather than from the top.
    const diedAt = voice.lastError?.step ?? -1;
    if (lessonId) {
      setVoiceMode('audio');
      recordedNarration.start(diedAt > 0 ? diedAt : 0);
      // A session can also die WHILE paused — a network blip, or a Live socket
      // timing out during a long pause. Taking over is right; taking over by
      // speaking is not. Hand it back in the state the learner left it in.
      if (playbackState === 'paused') recordedNarration.pause();
      toast('Continuing with narrated playback');
      return;
    }
    setVoiceMode('fallback');
    setPlaybackState('idle');
    toast('Free voice credits are used up — continuing in silent mode');
  }, [voice.status, voiceMode]); // eslint-disable-line react-hooks/exhaustive-deps

  // The stored-audio path failed too — no cached lesson to read from, or
  // synthesis is down on every key. Only now is the board genuinely silent, and
  // that is the one case worth telling the learner about.
  useEffect(() => {
    if (voiceMode !== 'audio' || recordedNarration.status !== 'unavailable') return;
    setVoiceMode('fallback');
    setPlaybackState('idle');
    toast('Free voice credits are used up — continuing in silent mode');
  }, [recordedNarration.status, voiceMode]);

  // In audio mode the <audio> element owns the clock, so the transport pill
  // follows it — including the autoplay block that parks it in 'paused', which
  // turns Play into the user gesture that starts playback.
  useEffect(() => {
    if (voiceMode !== 'audio') return;
    if (recordedNarration.status === 'playing' || recordedNarration.status === 'loading') setPlaybackState('playing');
    else if (recordedNarration.status === 'paused') setPlaybackState('paused');
  }, [recordedNarration.status, voiceMode]);

  // Save history when narration completes
  useEffect(() => {
    if (voice.status === 'complete' && !historySavedRef.current && lessonState.status === 'success') {
      historySavedRef.current = true;
      const canvasSteps = lessonState.lesson.steps.map((s, i) => ({
        scene: s.scene,
        sceneTitle: s.scene_title,
        stepIndex: i,
        narration: s.narration,
      }));
      saveHistory(
        {
          sessionId: sessionIdRef.current,
          topic,
          language,
          transcript: voice.transcript,
          quizResults: quiz.results ?? null,
          canvasSteps,
        },
        user ? user.token : undefined,
      );
    }
  }, [voice.status]); // eslint-disable-line react-hooks/exhaustive-deps

  const errorTracked = useRef(false);
  useEffect(() => {
    if (lessonState.status === 'error' && !errorTracked.current) {
      errorTracked.current = true;
      // The real cause goes to analytics only; the learner sees UsageLimitScreen.
      trackEvent('lesson_error', { topic, error: lessonState.message });
    }
  }, [lessonState.status, topic]);

  const completedTracked = useRef(false);
  useEffect(() => {
    if (totalSteps > 0 && currentStep >= totalSteps - 1 && !isPlaying && !completedTracked.current) {
      completedTracked.current = true;
      trackEvent('lesson_completed', { topic, step_count: totalSteps });
    }
  }, [currentStep, isPlaying, totalSteps, topic]);

  useEffect(() => {
    activeStepRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [currentStep]);

  // ── Send text chat input ───────────────────────────────────────
  const handleSendChat = useCallback(() => {
    const text = chatInput.trim();
    if (!text) return;
    voiceRef.current?.sendTextInput(text);
    recorderRef.current?.log('chat', { text });
    setChatInput('');
  }, [chatInput]);

  // ── Preview helpers (VITE_APP_MODE=dev) ────────────────────────
  // Silent local playback + jump straight into the quiz / score UI so they can
  // be styled without a voice session or any backend tokens.
  // DEV/cheap mode: start the fixed pre-recorded lesson (real recorded audio +
  // quiz, zero AI cost). voiceMode 'active' so the caption follows the audio.
  const previewPlay = useCallback(() => {
    if (lessonState.status !== 'success') return;
    setShowScore(false);
    setVoiceMode('active');
    setPlaybackState('playing');
    void voice.startSession(lessonState.lesson, { language });
  }, [voice, language, lessonState]);

  const previewQuiz = useCallback(() => {
    const qz = quizzes[0];
    if (!qz) return;
    setShowScore(false);
    quiz.startSceneQuiz(qz.scene, qz.questions);
    setTimeout(() => quiz.setQuestionReading(qz.scene, 0), 60);
    setTimeout(() => quiz.setQuestionReady(qz.scene, 0), 120);
  }, [quizzes, quiz]);

  const previewScore = useCallback(() => {
    quiz.endQuiz(buildMockServerResults());
    setShowScore(true);
  }, [quiz]);

  // Teaching-only lessons end here instead of on the score slide. Preview mode
  // replays a fixed recording that always has quizzes, so this button is the
  // only way to see (and style) the slide without a real teaching-only session.
  const previewComplete = useCallback(() => {
    setShowScore(false);
    setShowComplete(true);
  }, []);

  // ── Board frames as a printable PDF ────────────────────────────
  // Built from the lesson data, not from playback, so it is the same document
  // at step one as it is at the end — the learner does not have to sit through
  // the lesson to keep it.
  const downloadNotes = useCallback(async () => {
    if (lessonState.status !== 'success' || notesBusy) return;
    setNotesBusy(true);
    const pending = toast.loading('Drawing your notes...');
    try {
      const pages = await downloadLessonPdf(lessonState.lesson, { topic, learnerName });
      toast.success(`Notes saved — ${pages} pages`, { id: pending });
      trackEvent('notes_downloaded', { topic, pages });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Could not build the notes PDF', { id: pending });
    } finally {
      setNotesBusy(false);
    }
  }, [lessonState, notesBusy, topic, learnerName]);

  // ── Pause / resume the whole lesson ────────────────────────────
  // Pause has to stop four clocks, or the lesson runs on without the learner:
  // the tutor's voice (pauseAudio suspends the playback context, which also
  // freezes the gate that releases board events), the drawing ramp (pause), a
  // live quiz countdown (pauseTimer — it used to run on wall time and submit a
  // blank answer while they were away) and, inside pauseAudio, the SERVER, which
  // otherwise keeps prompting Gemini and finishes the lesson unheard.
  const handlePause = useCallback(() => {
    quiz.pauseTimer();
    // Recorded narration: the <audio> element is the clock and there is no Live
    // session left to suspend.
    if (voiceMode === 'audio') {
      recordedNarration.pause();
      pause();
      setPlaybackState('paused');
      return;
    }
    voice.pauseAudio();
    recorderRef.current?.pause();
    pause();
    setPlaybackState('paused');
  }, [voice, pause, voiceMode, recordedNarration, quiz]);

  const handleResume = useCallback(() => {
    quiz.resumeTimer();
    if (voiceMode === 'audio') {
      recordedNarration.resume();
      resume();
      setPlaybackState('playing');
      return;
    }
    voice.resumeAudio();
    recorderRef.current?.resume();
    // The replay adapter drives the board itself, so it just resumes its own
    // clock above. A Live session resumes the drawing ramp for the step already
    // on the board; the steps after it arrive from the gate as the voice reaches
    // them, however long the pause was.
    if (!IS_PREVIEW) resume();
    setPlaybackState('playing');
  }, [voice, resume, voiceMode, recordedNarration, quiz]);

  // ── Restart session helper ─────────────────────────────────────
  const restartSession = useCallback((lesson: object) => {
    if (freePlayback) {
      startFreePlayback(0);
      return;
    }
    // Silence any recorded narration first — otherwise it keeps speaking over
    // the Live session this is about to open.
    recordedNarration.stop();
    // DEV/cheap mode: stop the replay and return to idle so Play restarts it.
    if (IS_PREVIEW) {
      voice.stopSession();
      reset();
      setShowScore(false);
      setVoiceMode('fallback');
      setPlaybackState('idle');
      return;
    }
    recorderRef.current?.finalize('restarted');
    voice.stopSession();
    voiceStartedRef.current = false;
    historySavedRef.current = false; // allow re-save on next completion
    reset();
    setHistoryStep(null);
    setShowScore(false);
    setVoiceMode('pending');   // always reset to pending — never stay in fallback
    setPlaybackState('idle');
    // small delay so stopSession cleans up before starting new one
    setTimeout(() => {
      startRecorder(lesson as Lesson);
      voice.startSession(lesson, { language, enableMic: micEnabled }).then(() => {
        setVoiceMode('active');
        setPlaybackState('playing');
      }).catch(() => {
        setVoiceMode('fallback');
        setPlaybackState('idle');
      });
    }, 150);
  }, [voice, reset, language, micEnabled, startFreePlayback]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Resume after a dropped session ───────────────
  // A session that dies mid-lesson reports the step the server had reached, so
  // the learner picks up there instead of sitting through the whole lesson
  // again. Same teardown as restartSession, minus the reset to step zero.
  const resumeSession = useCallback((lesson: object, startStep: number) => {
    if (IS_PREVIEW) return;
    recordedNarration.stop();
    recorderRef.current?.finalize('restarted');
    voice.stopSession();
    voiceStartedRef.current = false;
    historySavedRef.current = false;
    setHistoryStep(null);
    setShowScore(false);
    setVoiceMode('pending');
    setPlaybackState('idle');
    setTimeout(() => {
      startRecorder(lesson as Lesson);
      voice.startSession(lesson, { language, enableMic: micEnabled, startStep }).then(() => {
        setVoiceMode('active');
        setPlaybackState('playing');
      }).catch(() => {
        setVoiceMode('fallback');
        setPlaybackState('idle');
      });
    }, 150);
  }, [voice, language, micEnabled]); // eslint-disable-line react-hooks/exhaustive-deps

  /* ── Loading state ── */
  if (lessonState.status === 'loading') {
    return (
      <LessonPrepScreen
        progress={lessonState.progress}
        topic={topic}
        learnerName={learnerName}
        language={language}
        includeQuiz={includeQuiz}
        onBack={() => navigate('/')}
      />
    );
  }

  /* ── Error state ── */
  if (lessonState.status === 'error') {
    const isContentBlock = lessonState.message.includes("isn't suitable") || lessonState.message.includes('not allowed') || lessonState.message.includes('appropriate for an educational');
    // Anything other than a rejected topic is shown as the free plan running out
    // of AI credits — learners never see a server error.
    if (!isContentBlock) {
      return <UsageLimitScreen topic={topic} onRetry={() => window.location.reload()} onHome={() => navigate('/')} />;
    }
    return (
      <div className="paper-bg" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', minHeight: '100vh', gap: 16, background: L.paper.base, color: L.ink.body, fontFamily: L.font.body, padding: '0 24px' }}>
        <div style={{ fontSize: 40 }}>{isContentBlock ? '🚫' : '⚠️'}</div>
        <div style={{ fontSize: 20, fontFamily: L.font.display, color: isContentBlock ? L.chalk.main : L.error.main, maxWidth: 480, textAlign: 'center', fontWeight: 600 }}>
          {isContentBlock ? 'Topic not available' : 'Something went wrong'}
        </div>
        <div style={{ fontSize: 15, color: L.ink.muted, maxWidth: 440, textAlign: 'center', lineHeight: 1.6 }}>{lessonState.message}</div>
        <button onClick={() => navigate('/')} style={{ marginTop: 8, padding: '12px 28px', borderRadius: 14, background: L.warm.main, border: 'none', color: '#FDFBF6', cursor: 'pointer', fontSize: 14, fontWeight: 700, fontFamily: L.font.body, boxShadow: L.shadow.warm }}>
          {isContentBlock ? '← Choose a different topic' : '← Try again from homepage'}
        </button>
      </div>
    );
  }

  /* ── Score slide ── */
  if (showScore && quiz.results) {
    return <ScoreSlide results={quiz.results} topic={topic} learnerName={learnerName} onNewTopic={() => navigate('/')} onDownloadNotes={downloadNotes} notesBusy={notesBusy} />;
  }

  /* ── Lesson loaded ── */
  const { lesson } = lessonState;

  // Canvas history: which step to display (null = current live step)
  const displayStep = historyStep !== null ? historyStep : currentStep;

  // A dead session carries the step it got to; anything past the first step is
  // worth offering to continue from rather than restarting the whole lesson.
  const resumeStep = voice.lastError?.step ?? -1;
  const canResume = voiceMode === 'fallback' && !voice.isReplay && resumeStep > 0;

  const narration = displayStep >= 0 && displayStep < totalSteps ? lesson.steps[displayStep].narration : null;
  const currentSceneTitle = displayStep >= 0 && displayStep < totalSteps ? lesson.steps[displayStep].scene_title : null;

  const sceneGroups: { scene: number; title: string; steps: { idx: number; narration: string }[] }[] = [];
  let lastScene = -1;
  for (let i = 0; i < lesson.steps.length; i++) {
    const step = lesson.steps[i];
    if (step.scene !== lastScene) {
      sceneGroups.push({ scene: step.scene, title: step.scene_title, steps: [] });
      lastScene = step.scene;
    }
    sceneGroups[sceneGroups.length - 1].steps.push({ idx: i, narration: step.narration });
  }

  /* ── Lesson-complete slide (teaching-only ending — no score to show) ── */
  if (showComplete) {
    return (
      <LessonCompleteSlide
        topic={topic}
        learnerName={learnerName}
        lessonTitle={lesson.title}
        scenes={sceneGroups.map((g) => g.title)}
        onReviewBoard={() => setShowComplete(false)}
        onDownloadNotes={downloadNotes}
        notesBusy={notesBusy}
        onNewTopic={() => { voice.stopSession(); navigate('/'); }}
      />
    );
  }

  const scenesWithQuiz = new Set(quizzes.map((q) => q.scene));
  const isVoiceActive = voiceMode === 'active' && voice.status === 'narrating';
  const isConnecting = voiceMode === 'pending' || (voiceMode === 'active' && voice.status === 'connecting');
  const controlsLocked = playbackState === 'playing' || playbackState === 'paused';
  const chatDisabled = voiceMode === 'fallback' || voice.status !== 'narrating';
  const canSend = !!chatInput.trim() && voice.status === 'narrating' && voiceMode !== 'fallback';

  // Quiz overlay is driven by the recorded timeline in replay mode, otherwise by
  // the interactive quiz hook (live sessions + the preview quiz button).
  const replayQuizView = voice.isReplay ? voice.replayQuiz : null;
  const quizOverlayProps = replayQuizView
    ? {
        quizState: replayQuizView.quizState,
        currentQuestionIndex: replayQuizView.currentQuestionIndex,
        currentQuestions: replayQuizView.currentQuestions,
        timeRemaining: 0,
        selectedOption: replayQuizView.selectedOption,
        sceneAnswers: replayQuizView.sceneAnswers,
        onSelectOption: () => {},
      }
    : {
        quizState: quiz.quizState,
        currentQuestionIndex: quiz.currentQuestionIndex,
        currentQuestions: quiz.currentQuestions,
        timeRemaining: quiz.timeRemaining,
        selectedOption: quiz.selectedOption,
        sceneAnswers: quiz.sceneAnswers,
        onSelectOption: quiz.selectOption,
      };

  return (
    <div style={{ position: 'relative', width: '100vw', height: '100vh', overflow: 'hidden', background: L.paper.base, color: L.ink.body, fontFamily: L.font.body }}>

      {/* ── Full-bleed canvas (z0) — its bezel frames all four sides ── */}
      <div style={{ position: 'absolute', inset: 0, display: 'flex' }}>
        <ChalkboardCanvas
          lesson={lesson}
          currentStep={displayStep}
          stepProgress={historyStep !== null ? 1 : stepProgress}
          bottomInset={capMetrics.boardReserve}
          zoom={boardZoom}
          paused={playbackState === 'paused'}
        />
      </div>

      {/* ── Top-left pill: back · title · badges (z20) ── */}
      <div style={{ position: 'absolute', top: BOARD_CHROME_INSET, left: BOARD_CHROME_INSET, zIndex: 20, display: 'flex', alignItems: 'center', gap: 8, padding: '6px 8px', borderRadius: 14, maxWidth: 'calc(100vw - 24px)', ...GLASS }}>
        <button
          onClick={() => { voice.stopSession(); reset(); navigate('/'); }}
          style={{ padding: '5px 12px', borderRadius: 9, background: 'transparent', border: `1px solid ${L.rule.line}`, color: L.ink.muted, cursor: 'pointer', fontSize: 12, fontFamily: L.font.body, transition: 'border-color 0.2s, color 0.2s', flexShrink: 0 }}
          onMouseEnter={(e) => { e.currentTarget.style.borderColor = L.chalk.border; e.currentTarget.style.color = L.chalk.main; }}
          onMouseLeave={(e) => { e.currentTarget.style.borderColor = L.rule.line; e.currentTarget.style.color = L.ink.muted; }}
        >← Back</button>

        <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
          <div style={{ width: 22, height: 22, borderRadius: 6, background: L.chalk.main, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
            <span className="material-symbols-outlined" style={{ fontSize: 13, color: '#FDFBF6' }}>draw</span>
          </div>
          <div style={{ fontSize: 13, fontWeight: 700, color: L.ink.strong, letterSpacing: '-0.01em', fontFamily: L.font.display, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: 220 }}>
            {lesson.title || topic}
          </div>
        </div>

        {/* Preview-mode badge */}
        {IS_PREVIEW && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '2px 8px', borderRadius: 8, background: L.warm.soft, border: `1px solid ${L.warm.border}`, fontSize: 10, fontWeight: 700, color: L.warm.dark, letterSpacing: 0.5, fontFamily: L.font.mono, whiteSpace: 'nowrap', flexShrink: 0 }}>
            ● DEMO
          </div>
        )}

        {/* Language badge */}
        {language === 'urdu' && (
          <div style={{ fontSize: 10, color: L.chalk.main, background: L.chalk.tint, border: `1px solid ${L.chalk.border}`, padding: '2px 8px', borderRadius: 8, fontWeight: 700, whiteSpace: 'nowrap', flexShrink: 0 }}>
            🇵🇰 اردو
          </div>
        )}

        {/* LIVE indicator (live sessions only — never during a replay) */}
        {isVoiceActive && !voice.isReplay && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 5, padding: '3px 10px', borderRadius: 12, background: L.success.tint, border: `1px solid ${L.success.border}`, flexShrink: 0 }}>
            <div style={{ width: 6, height: 6, borderRadius: '50%', background: L.success.main, animation: 'pulse 1.5s ease-in-out infinite' }}/>
            <span style={{ fontSize: 10, color: L.success.main, fontWeight: 700, letterSpacing: 1 }}>LIVE</span>
          </div>
        )}

        {/* History viewing badge */}
        {historyStep !== null && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 5, padding: '3px 10px', borderRadius: 12, background: L.warm.tint, border: `1px solid ${L.warm.border}`, flexShrink: 0 }}>
            <span style={{ fontSize: 10, color: L.warm.main, fontWeight: 700, whiteSpace: 'nowrap' }}>📜 Step {historyStep + 1}</span>
            <button onClick={() => setHistoryStep(null)} style={{ background: 'none', border: 'none', color: L.warm.main, cursor: 'pointer', fontSize: 12, padding: 0, lineHeight: 1 }}>✕</button>
          </div>
        )}
      </div>

      {/* ── Top-right pill: speed · preview · panel toggle (z20) ── */}
      <div style={{ position: 'absolute', top: BOARD_CHROME_INSET, right: BOARD_CHROME_INSET, zIndex: 20, display: 'flex', alignItems: 'center', justifyContent: 'flex-end', flexWrap: 'wrap', gap: 8, maxWidth: 'calc(100vw - 60px)', padding: '6px 10px', borderRadius: 14, ...GLASS }}>
        <span style={{ fontSize: 10, color: L.ink.faint, fontFamily: L.font.mono }}>Speed</span>
        {[0.5, 1, 1.5, 2].map((s) => (
          <button key={s} onClick={() => !controlsLocked && setSpeed(s)} disabled={controlsLocked} style={{ padding: '3px 8px', borderRadius: 6, fontSize: 11, background: speed === s ? L.chalk.tint : 'transparent', border: `1px solid ${speed === s ? L.chalk.border : L.rule.line}`, color: speed === s ? L.chalk.main : L.ink.muted, cursor: controlsLocked ? 'not-allowed' : 'pointer', opacity: controlsLocked ? 0.35 : 1, fontFamily: L.font.mono }}>
            {s}x
          </button>
        ))}

        {/* Board zoom — scales the lesson AND its caption together. Never
            locked during playback: this is the control you reach for while
            recording. */}
        <div style={{ width: 1, height: 18, background: L.rule.line, flexShrink: 0 }} />
        <span style={{ fontSize: 10, color: L.ink.faint, fontFamily: L.font.mono }}>Zoom</span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 2, padding: 1, borderRadius: 8, border: `1px solid ${L.rule.line}`, flexShrink: 0 }}>
          <button
            onClick={() => stepZoom(-1)}
            disabled={boardZoom <= ZOOM_STEPS[0]}
            title="Zoom out (–)"
            aria-label="Zoom out"
            style={zoomBtn(boardZoom <= ZOOM_STEPS[0])}
          >−</button>
          <button
            onClick={resetZoom}
            title={`Board + caption zoom — click to reset to ${Math.round(DEFAULT_ZOOM * 100)}% (0)`}
            aria-label="Reset zoom"
            style={{ minWidth: 40, padding: '3px 4px', borderRadius: 6, background: boardZoom === DEFAULT_ZOOM ? 'transparent' : L.chalk.tint, border: 'none', color: boardZoom === DEFAULT_ZOOM ? L.ink.muted : L.chalk.main, cursor: 'pointer', fontSize: 11, fontWeight: 700, fontFamily: L.font.mono }}
          >{Math.round(boardZoom * 100)}%</button>
          <button
            onClick={() => stepZoom(1)}
            disabled={boardZoom >= ZOOM_STEPS[ZOOM_STEPS.length - 1]}
            title="Zoom in (+)"
            aria-label="Zoom in"
            style={zoomBtn(boardZoom >= ZOOM_STEPS[ZOOM_STEPS.length - 1])}
          >+</button>
        </div>

        {/* Preview-only: jump into quiz / score UI (no tokens) */}
        {IS_PREVIEW && (
          <>
            <button onClick={previewQuiz} title="Preview quiz" style={{ padding: '4px 9px', borderRadius: 8, background: L.warm.tint, border: `1px solid ${L.warm.border}`, color: L.warm.dark, cursor: 'pointer', fontSize: 12, fontWeight: 600, fontFamily: L.font.body }}>📝</button>
            <button onClick={previewScore} title="Preview score" style={{ padding: '4px 9px', borderRadius: 8, background: L.success.tint, border: `1px solid ${L.success.border}`, color: L.success.main, cursor: 'pointer', fontSize: 12, fontWeight: 600, fontFamily: L.font.body }}>🏆</button>
            <button onClick={previewComplete} title="Preview lesson-complete slide (teaching-only ending)" style={{ padding: '4px 9px', borderRadius: 8, background: L.chalk.tint, border: `1px solid ${L.chalk.border}`, color: L.chalk.main, cursor: 'pointer', fontSize: 12, fontWeight: 600, fontFamily: L.font.body }}>✅</button>
          </>
        )}

        <button
          onClick={downloadNotes}
          disabled={notesBusy}
          title="Download the board as PDF notes"
          style={{ padding: '5px 10px', borderRadius: 9, background: 'transparent', border: `1px solid ${L.rule.line}`, color: L.ink.muted, cursor: notesBusy ? 'wait' : 'pointer', opacity: notesBusy ? 0.5 : 1, display: 'flex', alignItems: 'center', fontFamily: L.font.body }}
        >
          <span className="material-symbols-outlined" style={{ fontSize: 16 }}>{notesBusy ? 'hourglass_top' : 'picture_as_pdf'}</span>
        </button>

        <button
          onClick={() => setShowPanel((v) => !v)}
          title="Steps & history"
          style={{ padding: '5px 11px', borderRadius: 9, background: showPanel ? L.chalk.tint : 'transparent', border: `1px solid ${showPanel ? L.chalk.border : L.rule.line}`, color: showPanel ? L.chalk.main : L.ink.muted, cursor: 'pointer', fontSize: 15, lineHeight: 1, fontFamily: L.font.body }}
        >☰</button>
      </div>

      {/* ── Narration caption (z15) — reserved lane, never over the board ── */}
      {(() => {
        const cardStyle: CSSProperties = {
          position: 'absolute',
          bottom: capMetrics.cardBottom,
          left: '50%',
          transform: 'translateX(-50%)',
          zIndex: 15,
          // Never wider than the board's cream screen, so it always reads as
          // sitting ON the board rather than crossing its frame.
          width: capMetrics.boxWidth,
          maxWidth: 'calc(100vw - 88px)',
          height: capMetrics.boxHeight,
          padding: `${capMetrics.padY}px ${capMetrics.padX}px`,
          borderRadius: 18,
          pointerEvents: 'none',
          ...GLASS,
        };

        // History view shows what was said back then, so it must not follow the
        // clock of what is being said now.
        const live = isVoiceActive && historyStep === null;
        const cues = live ? voice.captionCues : NO_CUES;

        if (cues.length || narration) {
          return (
            <CaptionTrack
              cues={cues}
              turn={live ? voice.captionTurn : null}
              getPlayedSec={voice.getPlayedSec}
              fallbackText={narration}
              metrics={capMetrics}
              active={live}
              icon={historyStep !== null ? '📜' : live ? '🔊' : '🎙️'}
              statusLabel={
                currentSceneTitle && lesson.scene_count > 1 ? (
                  <>
                    {currentSceneTitle}
                    {live && <span style={{ marginLeft: 8, color: L.warm.main }}>narrating</span>}
                    {historyStep !== null && <span style={{ marginLeft: 8, color: L.warm.main }}>history view</span>}
                  </>
                ) : null
              }
              style={cardStyle}
            />
          );
        }

        const hint =
          voice.status === 'connecting'
            ? { text: 'Connecting voice...', color: L.chalk.main }
            : voiceMode === 'complete'
              ? { text: 'Lesson complete ✓', color: L.success.main }
              : voiceMode === 'audio'
              ? (freePlayback && playbackState === 'idle'
                  ? { text: 'Press Play to start (free browser voice).', color: L.ink.muted }
                  : { text: 'Loading recorded narration...', color: L.chalk.main })
              : voiceMode === 'fallback'
                ? {
                    text: voice.isReplay
                      ? 'Press Play to start the lesson.'
                      : canResume
                        ? `Narration stopped at step ${resumeStep + 1}. Press Continue to pick up there.`
                        : 'Press Play to start (silent mode).',
                    color: canResume ? L.warm.dark : L.ink.muted,
                  }
                : { text: 'Starting voice narration...', color: L.ink.muted };

        return (
          <div style={{ ...cardStyle, display: 'flex', alignItems: 'center' }}>
            <div style={{ fontSize: Math.round(capMetrics.fontSize * 0.82), color: hint.color, fontStyle: 'italic', fontFamily: L.font.body, lineHeight: 1.4 }}>
              {hint.text}
            </div>
          </div>
        );
      })()}

      {/* ── User live speech bubble — shows when mic is on and user speaks (z25) ── */}
      {voice.isMicActive && voice.liveUserTranscript && (
        <div style={{
          position: 'absolute',
          // Above the caption card, never on top of it.
          bottom: capMetrics.cardBottom + capMetrics.boxHeight + 12,
          left: '50%',
          transform: 'translateX(-50%)',
          zIndex: 25,
          maxWidth: 420,
          width: '90%',
          padding: '10px 16px',
          borderRadius: 16,
          background: 'rgba(28,24,21,0.94)',
          border: '1px solid #E17C3455',
          boxShadow: '0 4px 24px rgba(0,0,0,0.4)',
          display: 'flex',
          alignItems: 'flex-start',
          gap: 10,
          backdropFilter: 'blur(8px)',
        }}>
          {/* Mic pulse indicator */}
          <div style={{
            width: 28,
            height: 28,
            borderRadius: '50%',
            background: '#E17C3422',
            border: '1px solid #E17C34',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
            animation: 'micPulse 1s ease-in-out infinite',
          }}>
            <span style={{ fontSize: 14 }}>🎤</span>
          </div>
          <div>
            <div style={{ fontSize: 10, color: '#E17C34', fontWeight: 700, letterSpacing: 1, marginBottom: 3, fontFamily: L.font.mono }}>
              YOU'RE SPEAKING
            </div>
            <div style={{ fontSize: 14, color: '#f0f0e8', fontFamily: L.font.hand, lineHeight: 1.5 }}>
              {voice.liveUserTranscript}
            </div>
          </div>
        </div>
      )}

      {/* ── Bottom-left: chat button (z20) — opens the left chat popup ── */}
      {!voice.isReplay && (
      <button
        onClick={() => setShowChat((v) => !v)}
        title="Chat with Sir Jee"
        style={{ position: 'absolute', bottom: CONTROLS_BOTTOM, left: BOARD_CHROME_INSET, zIndex: 20, display: 'flex', alignItems: 'center', gap: 6, padding: '11px 16px', borderRadius: 999, background: showChat ? L.chalk.main : 'rgba(255,253,250,0.92)', border: `1px solid ${showChat ? L.chalk.main : L.rule.line}`, color: showChat ? '#FDFBF6' : L.ink.muted, cursor: 'pointer', fontSize: 15, fontWeight: 600, fontFamily: L.font.body, backdropFilter: 'blur(8px)', WebkitBackdropFilter: 'blur(8px)', boxShadow: L.shadow.card }}
      >
        💬 <span style={{ fontSize: 12 }}>Chat</span>
      </button>
      )}

      {/* ── Bottom-center: playback pill (z20) ── */}
      {quiz.quizState === 'idle' && historyStep === null && (
        <div style={{ position: 'absolute', bottom: CONTROLS_BOTTOM, left: '50%', transform: 'translateX(-50%)', zIndex: 20, display: 'flex', alignItems: 'center', gap: 8, padding: '8px 10px', borderRadius: 999, ...GLASS }}>
          {playbackState === 'playing' ? (
            <button onClick={handlePause} style={playbackBtn(L.chalk.main)}>
              <span className="material-symbols-outlined" style={{ fontSize: 20 }}>pause</span> Pause
            </button>
          ) : playbackState === 'paused' ? (
            <button onClick={handleResume} style={playbackBtn(L.warm.main)}>
              <span className="material-symbols-outlined" style={{ fontSize: 20 }}>play_arrow</span> Resume
            </button>
          ) : (
            <button
              onClick={() => {
                if (IS_PREVIEW) return previewPlay();
                if (freePlayback) return startFreePlayback(0);
                if (canResume) return resumeSession(lesson, resumeStep);
                restartSession(lesson);
              }}
              disabled={!IS_PREVIEW && isConnecting}
              style={{ ...playbackBtn(L.chalk.main), cursor: (!IS_PREVIEW && isConnecting) ? 'not-allowed' : 'pointer', opacity: (!IS_PREVIEW && isConnecting) ? 0.4 : 1 }}
              title={canResume ? `Continue from step ${resumeStep + 1}` : undefined}
            >
              <span className="material-symbols-outlined" style={{ fontSize: 20 }}>play_arrow</span> {canResume ? 'Continue' : 'Play'}
            </button>
          )}
          <button
            onClick={() => restartSession(lesson)}
            title="Restart"
            style={{ width: 40, height: 40, borderRadius: '50%', background: 'transparent', border: `1px solid ${L.rule.line}`, color: L.ink.muted, cursor: 'pointer', fontSize: 16, fontFamily: L.font.body, display: 'flex', alignItems: 'center', justifyContent: 'center', transition: 'border-color 0.2s, color 0.2s' }}
            onMouseEnter={(e) => { e.currentTarget.style.borderColor = L.chalk.border; e.currentTarget.style.color = L.chalk.main; }}
            onMouseLeave={(e) => { e.currentTarget.style.borderColor = L.rule.line; e.currentTarget.style.color = L.ink.muted; }}
          >↺</button>
        </div>
      )}

      {/* ── Bottom-right: mic pill (z20) — live sessions only ── */}
      {!voice.isReplay && (
      <div style={{ position: 'absolute', bottom: CONTROLS_BOTTOM, right: BOARD_CHROME_INSET, zIndex: 20 }}>
        {voiceMode === 'fallback' || voiceMode === 'audio' ? (
          // Recorded narration can speak but cannot listen — answering questions
          // is the one thing only the Live session does.
          <div style={{ padding: '10px 14px', borderRadius: 999, fontSize: 11, color: L.warm.main, fontFamily: L.font.body, ...GLASS }}>
            🎤 Mic needs voice mode
          </div>
        ) : !voice.isMicActive ? (
          <button
            onClick={() => { setMicEnabled(true); restartSession(lesson); }}
            title="Enable microphone — restarts session with mic on"
            disabled={voice.status !== 'narrating'}
            style={{ padding: '10px 16px', borderRadius: 999, color: voice.status === 'narrating' ? L.ink.muted : L.ink.faint, cursor: voice.status === 'narrating' ? 'pointer' : 'not-allowed', fontSize: 12, fontFamily: L.font.body, display: 'flex', alignItems: 'center', gap: 6, opacity: voice.status === 'narrating' ? 1 : 0.6, ...GLASS }}
          >
            🎤 {voice.status === 'narrating' ? 'Enable Mic' : 'Mic (waiting...)'}
          </button>
        ) : (
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', padding: 6, borderRadius: 999, ...GLASS }}>
            <button
              onClick={() => voice.toggleMicMute()}
              style={{ padding: '8px 14px', borderRadius: 999, background: voice.isMicMuted ? L.paper.sunk : L.warm.soft, border: `1px solid ${voice.isMicMuted ? L.rule.line : L.warm.main}`, color: voice.isMicMuted ? L.ink.muted : L.warm.dark, cursor: 'pointer', fontSize: 12, fontFamily: L.font.body, display: 'flex', alignItems: 'center', gap: 4 }}
            >
              {voice.isMicMuted ? '🔇 Muted' : '🎤 Mic On'}
            </button>
            <button
              onClick={() => { voice.stopMic(); setMicEnabled(false); }}
              style={{ padding: '8px 10px', borderRadius: 999, background: 'transparent', border: `1px solid ${L.rule.line}`, color: L.ink.muted, cursor: 'pointer', fontSize: 11, fontFamily: L.font.body }}
              title="Turn off mic"
            >✕</button>
          </div>
        )}
      </div>
      )}

      {/* ── AI disclaimer (z5) ── */}
      <div style={{ position: 'absolute', bottom: DISCLAIMER_BOTTOM, left: '50%', transform: 'translateX(-50%)', zIndex: 5, fontSize: 10, color: L.ink.faint, textAlign: 'center', fontFamily: L.font.body, pointerEvents: 'none', whiteSpace: 'nowrap', maxWidth: '90vw', overflow: 'hidden', textOverflow: 'ellipsis' }}>
        AI-generated content may contain inaccuracies. Verify important information.
      </div>

      {/* ── Left chat popup (z40) — slides in from the left ── */}
      <div style={{ position: 'fixed', top: 0, bottom: 0, left: 0, zIndex: 40, width: 'min(340px, 88vw)', background: L.paper.raised, borderRight: `1px solid ${L.rule.line}`, boxShadow: showChat ? '0 0 40px rgba(28,24,21,0.18)' : 'none', display: 'flex', flexDirection: 'column', transform: showChat ? 'translateX(0)' : 'translateX(-110%)', transition: 'transform 0.25s ease' }}>
        {/* Header */}
        <div style={{ padding: '14px 16px', borderBottom: `1px solid ${L.rule.line}`, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexShrink: 0 }}>
          <span style={{ fontSize: 13, fontWeight: 700, color: L.ink.strong, fontFamily: L.font.display }}>💬 Chat with Sir Jee</span>
          <button onClick={() => setShowChat(false)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: L.ink.muted, fontSize: 18, lineHeight: 1 }}>✕</button>
        </div>

        {/* Transcript */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '12px 14px' }}>
          {voice.transcript.length === 0 ? (
            <div style={{ fontSize: 12, color: L.ink.faint, textAlign: 'center', padding: 20, fontFamily: L.font.body, lineHeight: 1.6 }}>
              No messages yet.<br/>Ask Sir Jee a question below.
            </div>
          ) : (
            voice.transcript.map((t, i) => (
              <div key={i} style={{ marginBottom: 10 }}>
                <div style={{ fontSize: 9, color: t.role === 'user' ? L.warm.main : L.chalk.main, fontFamily: L.font.mono, fontWeight: 700, marginBottom: 3 }}>
                  {t.role === 'user' ? '👤 YOU' : '🤖 SIR JEE'}
                </div>
                <div style={{ fontSize: 13, lineHeight: 1.55, color: L.ink.body, fontFamily: L.font.body, background: t.role === 'user' ? L.warm.tint : L.paper.sunk, border: `1px solid ${t.role === 'user' ? L.warm.border : L.rule.line}`, borderRadius: 10, padding: '8px 11px' }}>
                  {t.text}
                </div>
              </div>
            ))
          )}
        </div>

        {/* Fallback warning + input */}
        <div style={{ padding: '10px 12px', borderTop: `1px solid ${L.rule.line}`, background: L.paper.sunk, flexShrink: 0 }}>
          {voiceMode === 'fallback' && (
            <div style={{ fontSize: 11, color: L.warm.main, background: L.warm.tint, border: `1px solid ${L.warm.border}`, borderRadius: 8, padding: '6px 10px', marginBottom: 8, fontFamily: L.font.body }}>
              Free live-chat credits are used up for this lesson
            </div>
          )}
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <input
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') handleSendChat(); }}
              placeholder={language === 'urdu' ? 'استاد سے سوال پوچھیں...' : 'Ask the tutor a question...'}
              disabled={chatDisabled}
              style={{ flex: 1, padding: '9px 12px', borderRadius: 10, border: `1px solid ${L.rule.line}`, background: L.paper.raised, color: L.ink.strong, fontSize: 13, fontFamily: L.font.body, outline: 'none', opacity: chatDisabled ? 0.5 : 1 }}
            />
            <button
              onClick={handleSendChat}
              disabled={!canSend}
              style={{ padding: '9px 16px', borderRadius: 10, background: canSend ? L.chalk.main : L.paper.raised, border: `1px solid ${canSend ? L.chalk.main : L.rule.line}`, color: canSend ? '#fff' : L.ink.faint, cursor: canSend ? 'pointer' : 'not-allowed', fontSize: 12, fontWeight: 600, fontFamily: L.font.body, transition: 'all 0.2s' }}
            >Send</button>
          </div>
        </div>
      </div>

      {/* ── Right drawer (z40) — Steps / History tabs, slides in from right ── */}
      <div style={{ position: 'fixed', top: 0, bottom: 0, right: 0, zIndex: 40, width: 'min(300px, 88vw)', background: L.paper.raised, borderLeft: `1px solid ${L.rule.line}`, boxShadow: showPanel ? '0 0 40px rgba(28,24,21,0.18)' : 'none', display: 'flex', flexDirection: 'column', transform: showPanel ? 'translateX(0)' : 'translateX(110%)', transition: 'transform 0.25s ease' }}>
        {/* Tab header */}
        <div style={{ display: 'flex', alignItems: 'center', borderBottom: `1px solid ${L.rule.line}`, flexShrink: 0 }}>
          {(['steps', 'history'] as const).map((tab) => (
            <button
              key={tab}
              onClick={() => setPanelTab(tab)}
              style={{ flex: 1, padding: '11px 0', background: panelTab === tab ? L.paper.raised : 'transparent', border: 'none', borderBottom: panelTab === tab ? `2px solid ${L.warm.main}` : '2px solid transparent', color: panelTab === tab ? L.ink.strong : L.ink.muted, cursor: 'pointer', fontSize: 12, fontWeight: 700, fontFamily: L.font.body }}
            >
              {tab === 'steps' ? (lesson.scene_count > 1 ? `${lesson.scene_count} Scenes` : `Steps · ${totalSteps}`) : '📜 History'}
            </button>
          ))}
          <button onClick={() => setShowPanel(false)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: L.ink.muted, fontSize: 18, lineHeight: 1, padding: '0 12px' }}>✕</button>
        </div>

        {/* Body */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '12px' }}>
          {panelTab === 'steps' && sceneGroups.map((group) => (
            <div key={group.scene}>
              {lesson.scene_count > 1 && (
                <div style={{ fontSize: 10, color: L.ink.muted, fontWeight: 600, padding: '8px 0 6px 0', borderTop: group.scene > 0 ? `1px solid ${L.rule.line}` : 'none', marginTop: group.scene > 0 ? 8 : 0, letterSpacing: 0.3, display: 'flex', alignItems: 'center', gap: 6, fontFamily: L.font.body }}>
                  {group.title}
                  {scenesWithQuiz.has(group.scene) && (
                    <span style={{ fontSize: 8, color: L.warm.main, background: L.warm.tint, border: `1px solid ${L.warm.border}`, padding: '1px 5px', borderRadius: 4, fontWeight: 700 }}>QUIZ</span>
                  )}
                </div>
              )}
              {group.steps.map(({ idx, narration: stepNarration }) => {
                const isActive = idx === currentStep && historyStep === null;
                const isHistoryActive = idx === historyStep;
                const isDone = idx < currentStep;
                return (
                  <div
                    key={idx}
                    ref={isActive ? activeStepRef : undefined}
                    onClick={() => {
                      if (controlsLocked) {
                        // Locked (playing/paused): view this step's canvas via history
                        setHistoryStep(idx);
                        setPanelTab('history');
                      } else {
                        jumpTo(idx);
                      }
                    }}
                    style={{ display: 'flex', gap: 10, marginBottom: 3, cursor: 'pointer', padding: '8px 10px', borderRadius: 10, background: isHistoryActive ? L.warm.tint : isActive ? L.chalk.tint : 'transparent', border: `1px solid ${isHistoryActive ? L.warm.border : isActive ? L.chalk.border : 'transparent'}`, transition: 'all 0.15s' }}
                  >
                    <div style={{ width: 22, height: 22, borderRadius: '50%', flexShrink: 0, background: isDone ? L.success.tint : isActive ? L.chalk.soft : L.paper.raised, color: isDone ? L.success.main : isActive ? L.chalk.main : L.ink.faint, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 9, fontWeight: 700, fontFamily: L.font.mono, border: isActive ? `1px solid ${L.chalk.border}` : `1px solid ${L.rule.line}` }}>
                      {isDone ? '✓' : idx + 1}
                    </div>
                    <div style={{ fontSize: 11.5, lineHeight: 1.5, color: isActive ? L.ink.strong : isDone ? L.ink.muted : L.ink.faint, fontFamily: L.font.body }}>
                      {stepNarration?.slice(0, 60)}{(stepNarration?.length || 0) > 60 ? '…' : ''}
                    </div>
                  </div>
                );
              })}
            </div>
          ))}

          {panelTab === 'history' && (
            <>
              {lesson.steps.slice(0, currentStep + 1).map((step, idx) => (
                <div
                  key={idx}
                  onClick={() => setHistoryStep(idx)}
                  style={{ padding: '8px 10px', borderRadius: 8, marginBottom: 4, cursor: 'pointer', background: historyStep === idx ? L.warm.tint : 'transparent', border: `1px solid ${historyStep === idx ? L.warm.border : 'transparent'}`, transition: 'all 0.15s' }}
                >
                  <div style={{ fontSize: 9, color: L.ink.faint, fontFamily: L.font.mono, marginBottom: 2 }}>
                    Scene {step.scene + 1} · Step {idx + 1}
                  </div>
                  <div style={{ fontSize: 10, color: L.ink.muted, lineHeight: 1.4, fontFamily: L.font.body }}>
                    {step.narration.slice(0, 70)}{step.narration.length > 70 ? '…' : ''}
                  </div>
                </div>
              ))}
              {currentStep < 0 && (
                <div style={{ fontSize: 12, color: L.ink.faint, textAlign: 'center', padding: 16 }}>No steps yet</div>
              )}
            </>
          )}
        </div>

        {/* Back-to-live footer (history tab only) */}
        {panelTab === 'history' && historyStep !== null && (
          <div style={{ padding: '10px 12px', borderTop: `1px solid ${L.rule.line}`, flexShrink: 0 }}>
            <button onClick={() => setHistoryStep(null)} style={{ width: '100%', padding: '9px', borderRadius: 8, background: L.chalk.tint, border: `1px solid ${L.chalk.border}`, color: L.chalk.main, cursor: 'pointer', fontSize: 12, fontWeight: 600, fontFamily: L.font.body }}>
              ↩ Back to Live
            </button>
          </div>
        )}
      </div>

      {/* ── Quiz overlay (z50 — covers all floating chrome) ── */}
      <QuizOverlay {...quizOverlayProps} />

      <style>{`
        @keyframes spin { to { transform: rotate(360deg); } }
        @keyframes pulse { 0%, 100% { transform: scale(1); } 50% { transform: scale(1.15); } }
        @keyframes micPulse { 0%, 100% { transform: scale(1); box-shadow: 0 0 0 0 #E17C3444; } 50% { transform: scale(1.1); box-shadow: 0 0 0 6px #E17C3400; } }
        .material-symbols-outlined { font-variation-settings: 'FILL' 1, 'wght' 400, 'GRAD' 0, 'opsz' 24; }
        ::-webkit-scrollbar { width: 4px; }
        ::-webkit-scrollbar-track { background: transparent; }
        ::-webkit-scrollbar-thumb { background: ${L.rule.line}; border-radius: 2px; }
      `}</style>
    </div>
  );
}
