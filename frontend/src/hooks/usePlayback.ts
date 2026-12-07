import { useState, useRef, useCallback, useEffect } from 'react';

const STEP_DURATION = 4500; // ms per step at 1x speed

export function usePlayback(totalSteps: number) {
  const [currentStep, setCurrentStep] = useState(-1);
  const [stepProgress, setStepProgress] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);

  const animRef = useRef<number | null>(null);
  const startRef = useRef(0);
  const playingRef = useRef(false);

  const cancelAnim = useCallback(() => {
    if (animRef.current !== null) {
      cancelAnimationFrame(animRef.current);
      animRef.current = null;
    }
  }, []);

  /**
   * The one ramp driver, shared by all three entry points (start a step, resume
   * a paused one, jump to a voice-driven one). They were three hand-copied rAF
   * loops, which is how two of them ended up able to run at the same time.
   *
   * `rate` is separate from `speed` on purpose: voice-driven drawing must ignore
   * the speed control, because the narration audio does not speed up with it and
   * the board would drift away from what is being said.
   */
  const runRamp = useCallback(
    (fromProgress: number, rate: number, onComplete: () => void) => {
      cancelAnim();
      startRef.current = performance.now() - (fromProgress * STEP_DURATION) / rate;

      const tick = (now: number) => {
        if (!playingRef.current) return;
        const elapsed = (now - startRef.current) * rate;
        const p = Math.min(elapsed / STEP_DURATION, 1);
        setStepProgress(p);

        if (p < 1) {
          animRef.current = requestAnimationFrame(tick);
        } else {
          animRef.current = null;
          onComplete();
        }
      };
      animRef.current = requestAnimationFrame(tick);
    },
    [cancelAnim],
  );

  const pause = useCallback(() => {
    cancelAnim();
    setIsPlaying(false);
    playingRef.current = false;
  }, [cancelAnim]);

  /**
   * Resume the current step's drawing where it stopped — and stop there.
   *
   * It used to schedule the NEXT step two seconds after the ramp finished.
   * Nothing on the board wants that: every caller has an external clock — the
   * Live narration, or the recorded <audio> — that decides when a step is over
   * and calls setStep itself. So resuming raced that clock, and because a
   * finished ramp sits at progress 1, a resume completed instantly and started
   * the chain immediately: the board walked itself to the end of the lesson at
   * 4.5s a step while the tutor was still on the step you paused.
   *
   * It now behaves exactly like setStep: finish the ramp, hold, wait to be told.
   */
  const resume = useCallback(() => {
    if (isPlaying || totalSteps === 0 || currentStep < 0) return;
    setIsPlaying(true);
    playingRef.current = true;
    runRamp(stepProgress, speed, () => {
      setIsPlaying(false);
      playingRef.current = false;
    });
  }, [isPlaying, totalSteps, currentStep, stepProgress, speed, runRamp]);

  const reset = useCallback(() => {
    cancelAnim();
    setIsPlaying(false);
    playingRef.current = false;
    setCurrentStep(-1);
    setStepProgress(0);
  }, [cancelAnim]);

  const jumpTo = useCallback(
    (step: number) => {
      cancelAnim();
      setIsPlaying(false);
      playingRef.current = false;
      setCurrentStep(step);
      setStepProgress(1);
    },
    [cancelAnim],
  );

  // Voice-driven: externally set the current step (auto-animates progress).
  const setStep = useCallback(
    (step: number) => {
      setCurrentStep(step);
      setStepProgress(0);
      setIsPlaying(true);
      playingRef.current = true;
      // Draw the step, then hold at progress = 1. The voice session decides when
      // to move on, so there is no scheduled next step here.
      runRamp(0, 1, () => {
        setIsPlaying(false);
        playingRef.current = false;
      });
    },
    [runRamp],
  );

  // Cleanup on unmount
  useEffect(() => cancelAnim, [cancelAnim]);

  return { currentStep, stepProgress, isPlaying, speed, pause, resume, reset, jumpTo, setStep, setSpeed };
}
