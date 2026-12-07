/**
 * A queue that releases work when the narration audio reaches it.
 *
 * The voice server finishes GENERATING a step long before the learner has
 * finished HEARING it, and it announces each boundary — advance_step, the quiz
 * frames, narration_complete — the moment generation is done. Acting on those
 * as they arrive puts the board ahead of the voice, and turns a pause into a
 * fast-forward: with playback suspended the frames keep landing, so a lesson
 * paused early used to reach narration_complete having taught nothing.
 *
 * So each frame is filed at a position on the audio timeline (the write head:
 * how much narration has been received) and released when the play head gets
 * there. Suspending playback stops the play head, so a paused lesson simply
 * holds — for three minutes or three hours — and carries on where the voice
 * left off.
 */

export interface PlayGate {
  /** File `run` at `at` seconds on the audio timeline. */
  push(at: number, run: () => void): void;
  /** Release everything the play head has reached, oldest first. */
  drain(playedSec: number): void;
  /** Drop everything still waiting — the audio it belonged to is gone. */
  clear(): void;
  /** Entries still waiting. */
  size(): number;
}

export function createPlayGate(): PlayGate {
  let queue: { at: number; run: () => void }[] = [];

  return {
    push(at: number, run: () => void) {
      // The write head only grows, so pushing keeps the queue sorted and equal
      // positions stay in arrival order — which is what makes turn_complete
      // land before the advance_step the server sent right after it.
      queue.push({ at, run });
    },

    drain(playedSec: number) {
      while (queue.length > 0 && queue[0].at <= playedSec) {
        const next = queue.shift();
        try {
          next?.run();
        } catch (err) {
          // Shifted before running, and swallowed here: one handler failing is
          // a bug in that handler, not a reason to strand the rest of the
          // lesson behind it.
          console.error('[PlayGate] queued handler threw', err);
        }
      }
    },

    clear() {
      queue = [];
    },

    size() {
      return queue.length;
    },
  };
}
