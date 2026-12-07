import type { Lesson } from '../types/lesson';

/**
 * One timeline event in a session recording.
 * `t` is the recording clock — the playback AudioContext's currentTime, which
 * freezes while the lesson is paused, so it lines up 1:1 with the recorded
 * audio timeline. `wt` is wall-clock (Date.now) kept as a debugging backup.
 */
export interface ReplayEvent {
  t: number;
  wt: number;
  type: string;
  data?: Record<string, unknown>;
}

export type ReplayStatus = 'recording' | 'ready' | 'partial';

/** List row from GET /api/admin/replays (heavy fields excluded). */
export interface ReplayListItem {
  recording_id: string;
  session_id: string;
  topic: string;
  language: string;
  learner_name: string;
  request_id: string;
  mime: string;
  status: ReplayStatus;
  duration: number;
  ended_reason: string;
  audio_bytes: number;
  chunk_count: number;
  created_at: string;
  quiz_score?: number | null;
}

/** Full document from GET /api/admin/replay/{id}. */
export interface ReplayDoc extends Omit<ReplayListItem, 'quiz_score'> {
  lesson: Lesson;
  events: ReplayEvent[];
}
