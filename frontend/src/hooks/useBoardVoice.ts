/**
 * Board session selector — returns the live LLM voice session in production and
 * the zero-cost replay adapter in dev/cheap mode (VITE_APP_MODE=dev).
 *
 * Both hooks are always called (rules of hooks); IS_PREVIEW is a build-time
 * constant, so in production this returns the untouched useVoiceSession object
 * and the board behaves exactly as before.
 */
import { IS_PREVIEW } from '../config/appMode';
import { useVoiceSession, type UseVoiceSessionOptions } from './useVoiceSession';
import { useReplayVoiceSession, type BoardVoice } from './useReplayVoiceSession';

export type { BoardVoice } from './useReplayVoiceSession';

export function useBoardVoice(options: UseVoiceSessionOptions = {}): BoardVoice {
  const live = useVoiceSession(options);
  const replay = useReplayVoiceSession(options);

  if (IS_PREVIEW) return replay;
  return { ...live, isReplay: false, replayQuiz: null, restart: () => {} };
}
