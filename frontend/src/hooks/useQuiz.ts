/**
 * Quiz state management hook — tracks quiz progress across scenes.
 */
import { useState, useRef, useCallback } from 'react';
import type { QuizQuestion, QuizAnswer, QuizResults, SceneQuiz } from '../types/lesson';

const QUIZ_TIMER = Number(import.meta.env.VITE_QUIZ_TIMER_SECONDS) || 6;

export type QuizState = 'idle' | 'intro' | 'reading' | 'waiting' | 'answered' | 'reveal';

interface UseQuizOptions {
  quizzes: SceneQuiz[];
  onSendAnswer: (scene: number, questionIndex: number, selected: string | null) => void;
}

export function useQuiz({ quizzes, onSendAnswer }: UseQuizOptions) {
  const [quizState, setQuizState] = useState<QuizState>('idle');
  const [currentScene, setCurrentScene] = useState(-1);
  const [currentQuestionIndex, setCurrentQuestionIndex] = useState(0);
  const [timeRemaining, setTimeRemaining] = useState(QUIZ_TIMER);
  const [selectedOption, setSelectedOption] = useState<string | null>(null);
  const [answers, setAnswers] = useState<QuizAnswer[]>([]);
  const [sceneAnswers, setSceneAnswers] = useState<QuizAnswer[]>([]);
  const [results, setResults] = useState<QuizResults | null>(null);
  const [currentQuestions, setCurrentQuestions] = useState<QuizQuestion[]>([]);

  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const answerSentRef = useRef(false);
  const pendingReadingRef = useRef<{ scene: number; questionIndex: number } | null>(null);
  // Option clicked during 'reading' — submitted immediately when reading finishes
  const preSelectedOptionRef = useRef<string | null>(null);
  const answerDisplayTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const quizStateRef = useRef<QuizState>(quizState);
  quizStateRef.current = quizState;

  // When the countdown runs out, as wall-clock time. Held rather than counted
  // from a start instant so a pause can move it: the answer window belongs to
  // the learner, and it must not drain while the lesson is stopped.
  const deadlineRef = useRef(0);
  /** Milliseconds left, while paused. Null whenever no countdown is on hold. */
  const heldMsRef = useRef<number | null>(null);

  const clearTimer = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    // Any reason to stop the clock — answered, revealed, quiz over — also ends
    // the hold, so a later resume cannot revive a question already settled.
    heldMsRef.current = null;
  }, []);

  const clearAnswerDisplayTimer = useCallback(() => {
    if (answerDisplayTimerRef.current) {
      clearTimeout(answerDisplayTimerRef.current);
      answerDisplayTimerRef.current = null;
    }
  }, []);

  const transitionToReading = useCallback(
    (scene: number, questionIndex: number) => {
      console.log(`[Quiz] Transitioning to reading: scene=${scene} Q${questionIndex}`);
      setCurrentQuestionIndex(questionIndex);
      setSelectedOption(null);
      answerSentRef.current = false;
      pendingReadingRef.current = null;
      preSelectedOptionRef.current = null;
      setQuizState('reading');
    },
    [],
  );

  const submitAnswer = useCallback(
    (selected: string | null) => {
      if (answerSentRef.current) return;
      answerSentRef.current = true;
      clearTimer();

      const quiz = quizzes.find((q) => q.scene === currentScene);
      if (!quiz) {
        console.warn('[Quiz] No quiz found for scene', currentScene);
        return;
      }

      const q = quiz.questions[currentQuestionIndex];
      const isCorrect = selected === q.correct;

      console.log(
        `[Quiz] Answer submitted: scene=${currentScene} Q${currentQuestionIndex} selected=${selected} correct=${q.correct} isCorrect=${isCorrect}`,
      );

      const answer: QuizAnswer = {
        scene: currentScene,
        questionIndex: currentQuestionIndex,
        selected,
        correct: q.correct,
        isCorrect,
      };

      setSceneAnswers((prev) => [...prev, answer]);
      setSelectedOption(selected);

      // Transition to "answered" state — show selection for 1.5s before allowing next question
      setQuizState('answered');

      // Send to backend
      onSendAnswer(currentScene, currentQuestionIndex, selected);

      // After 1.5s, process any buffered next question
      clearAnswerDisplayTimer();
      answerDisplayTimerRef.current = setTimeout(() => {
        const pending = pendingReadingRef.current;
        if (pending) {
          transitionToReading(pending.scene, pending.questionIndex);
        }
        // If no pending, we stay in 'answered' state until quiz_question arrives
      }, 1500);
    },
    [currentScene, currentQuestionIndex, quizzes, onSendAnswer, clearTimer, clearAnswerDisplayTimer, transitionToReading],
  );

  /** Tick the countdown down to `deadlineRef`, and submit nothing when it lands. */
  const runCountdown = useCallback(() => {
    clearTimer();
    setTimeRemaining(Math.max(0, Math.ceil((deadlineRef.current - Date.now()) / 1000)));
    timerRef.current = setInterval(() => {
      const msLeft = deadlineRef.current - Date.now();
      setTimeRemaining(Math.max(0, Math.ceil(msLeft / 1000)));
      if (msLeft <= 0) {
        console.log('[Quiz] Timer expired, auto-submitting null');
        submitAnswer(null);
      }
    }, 250);
  }, [clearTimer, submitAnswer]);

  const startTimer = useCallback(() => {
    answerSentRef.current = false;

    const preSelected = preSelectedOptionRef.current;
    preSelectedOptionRef.current = null;

    if (preSelected) {
      // User answered during reading — skip timer, submit immediately
      setTimeRemaining(QUIZ_TIMER);
      setQuizState('waiting');
      submitAnswer(preSelected);
      return;
    }

    setTimeRemaining(QUIZ_TIMER);
    setSelectedOption(null);
    setQuizState('waiting');

    clearTimer();
    deadlineRef.current = Date.now() + QUIZ_TIMER * 1000;
    runCountdown();
  }, [clearTimer, runCountdown, submitAnswer]);

  /**
   * Stop the countdown where it stands. The learner pausing to think, take a
   * call or come back in an hour must not find the question answered for them —
   * this clock used to run on wall time and auto-submit null while they were away.
   */
  const pauseTimer = useCallback(() => {
    if (timerRef.current === null) return; // nothing counting
    const left = Math.max(0, deadlineRef.current - Date.now());
    clearTimer(); // clears the hold too, so set it after
    heldMsRef.current = left;
  }, [clearTimer]);

  /** Give the held time back, starting from now. */
  const resumeTimer = useCallback(() => {
    if (heldMsRef.current === null) return;
    deadlineRef.current = Date.now() + heldMsRef.current;
    heldMsRef.current = null;
    runCountdown();
  }, [runCountdown]);

  const startSceneQuiz = useCallback(
    (scene: number, questions: QuizQuestion[]) => {
      console.log(`[Quiz] Starting quiz for scene ${scene} with ${questions.length} questions`);
      setCurrentScene(scene);
      setCurrentQuestionIndex(0);
      setCurrentQuestions(questions);
      setSceneAnswers([]);
      setSelectedOption(null);
      answerSentRef.current = false;
      pendingReadingRef.current = null;
      preSelectedOptionRef.current = null;
      clearAnswerDisplayTimer();
      setQuizState('intro');
    },
    [clearAnswerDisplayTimer],
  );

  const setQuestionReading = useCallback(
    (scene: number, questionIndex: number) => {
      const currentState = quizStateRef.current;
      console.log(`[Quiz] quiz_question received: scene=${scene} Q${questionIndex}, current state=${currentState}`);

      // If we're in 'answered' or 'waiting' state, buffer this transition
      if (currentState === 'answered' || currentState === 'waiting') {
        console.log('[Quiz] Buffering next question (showing answer feedback)');
        pendingReadingRef.current = { scene, questionIndex };
        return;
      }

      transitionToReading(scene, questionIndex);
    },
    [transitionToReading],
  );

  const setQuestionReady = useCallback(
    (_scene: number, questionIndex: number) => {
      console.log(`[Quiz] quiz_question_ready: Q${questionIndex} — starting ${QUIZ_TIMER}s timer`);
      startTimer();
    },
    [startTimer],
  );

  const selectOption = useCallback(
    (option: string) => {
      const state = quizStateRef.current;

      if (state === 'reading') {
        // Pre-select during reading — submit when TTS finishes
        console.log(`[Quiz] Option pre-selected during reading: ${option}`);
        preSelectedOptionRef.current = option;
        setSelectedOption(option);
        return;
      }

      if (state !== 'waiting' || answerSentRef.current) {
        console.log(`[Quiz] selectOption ignored: state=${state} answerSent=${answerSentRef.current}`);
        return;
      }
      console.log(`[Quiz] Option selected: ${option}`);
      submitAnswer(option);
    },
    [submitAnswer],
  );

  const showBatchReveal = useCallback(
    (scene: number, serverAnswers: { question_index: number; selected: string | null; correct: string; is_correct: boolean }[]) => {
      console.log(`[Quiz] Batch reveal for scene ${scene}:`, serverAnswers);
      clearTimer();
      clearAnswerDisplayTimer();
      pendingReadingRef.current = null;
      setQuizState('reveal');

      // Use server answers as source of truth
      const newSceneAnswers: QuizAnswer[] = serverAnswers.map((a) => ({
        scene,
        questionIndex: a.question_index,
        selected: a.selected,
        correct: a.correct,
        isCorrect: a.is_correct,
      }));
      setSceneAnswers(newSceneAnswers);
      setAnswers((prev) => [...prev, ...newSceneAnswers]);
    },
    [clearTimer, clearAnswerDisplayTimer],
  );

  const endQuiz = useCallback(
    (serverResults?: {
      total_questions: number;
      correct_count: number;
      score: number;
      passed: boolean;
      per_scene: { scene: number; scene_title: string; correct: number; total: number }[];
      answers: { scene: number; question_index: number; selected: string | null; correct: string; is_correct: boolean }[];
    }) => {
      clearTimer();
      clearAnswerDisplayTimer();
      pendingReadingRef.current = null;
      setQuizState('idle');

      if (serverResults) {
        console.log(`[Quiz] Final results: score=${serverResults.score}% (${serverResults.correct_count}/${serverResults.total_questions})`);
        setResults({
          totalQuestions: serverResults.total_questions,
          correctCount: serverResults.correct_count,
          score: serverResults.score,
          passed: serverResults.passed,
          perScene: serverResults.per_scene.map((s) => ({
            scene: s.scene,
            sceneTitle: s.scene_title,
            correct: s.correct,
            total: s.total,
          })),
          answers: serverResults.answers.map((a) => ({
            scene: a.scene,
            questionIndex: a.question_index,
            selected: a.selected,
            correct: a.correct,
            isCorrect: a.is_correct,
          })),
        });
      } else if (answers.length > 0) {
        // Compute locally from accumulated answers
        const allAnswers = answers;
        const total = allAnswers.length;
        const correct = allAnswers.filter((a) => a.isCorrect).length;
        const score = total > 0 ? Math.round((correct / total) * 100) : 0;
        console.log(`[Quiz] Final results (local): score=${score}% (${correct}/${total})`);

        const sceneMap = new Map<number, { scene: number; sceneTitle: string; correct: number; total: number }>();
        for (const a of allAnswers) {
          const existing = sceneMap.get(a.scene);
          if (existing) {
            existing.total++;
            if (a.isCorrect) existing.correct++;
          } else {
            const quiz = quizzes.find((q) => q.scene === a.scene);
            sceneMap.set(a.scene, {
              scene: a.scene,
              sceneTitle: quiz?.scene_title || `Scene ${a.scene + 1}`,
              correct: a.isCorrect ? 1 : 0,
              total: 1,
            });
          }
        }

        setResults({
          totalQuestions: total,
          correctCount: correct,
          score,
          passed: score >= 70,
          perScene: Array.from(sceneMap.values()),
          answers: allAnswers,
        });
      }
    },
    [clearTimer, clearAnswerDisplayTimer, answers, quizzes],
  );

  const dismissReveal = useCallback(() => {
    console.log('[Quiz] Dismissing reveal overlay');
    setQuizState('idle');
    setSceneAnswers([]);
    setSelectedOption(null);
  }, []);

  return {
    quizState,
    currentScene,
    currentQuestionIndex,
    currentQuestions,
    timeRemaining,
    selectedOption,
    answers,
    sceneAnswers,
    results,
    startSceneQuiz,
    setQuestionReading,
    setQuestionReady,
    selectOption,
    showBatchReveal,
    dismissReveal,
    endQuiz,
    pauseTimer,
    resumeTimer,
  };
}
