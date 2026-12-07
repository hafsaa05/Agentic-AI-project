/**
 * SessionRecorder — records a live lesson for the admin replay player.
 *
 * Captures (a) the AI tutor's voice by tapping the existing 24 kHz playback
 * worklet node into a MediaStreamAudioDestinationNode + MediaRecorder (the
 * student's microphone is NEVER recorded — their speech reaches the replay as
 * transcript text only), and (b) a timeline of events (step advances, pauses,
 * quiz activity, transcripts) stamped with the AudioContext clock, which
 * freezes during pause exactly like the recorded audio does.
 *
 * The voice session hands the board-visible frames over when the play gate
 * RELEASES them, not when they arrive off the socket, so the timeline lines up
 * with the audio in this file rather than with the (much faster) generation
 * stream. Whatever a recording says happened at second 40 is what the recorded
 * voice is saying at second 40.
 *
 * PRODUCTION-SAFETY CONTRACT: this module must never affect the live lesson.
 * Every public method swallows its own errors, uploads are fire-and-forget on
 * an ordered background chain, and 3 consecutive upload failures self-disable
 * the recorder for the rest of the session.
 */
import { IS_PREVIEW } from '../config/appMode';
import { apiUrl } from '../config/api';
import type { Lesson } from '../types/lesson';
import type { ReplayEvent } from './types';

export interface SessionRecorderMeta {
  recordingId: string;
  sessionId: string;
  topic: string;
  language: string;
  learnerName: string;
  requestId: string;
  lesson: Lesson;
}

export interface SessionRecorder {
  /** Wire up audio capture once the voice session's playback graph exists. */
  attachAudio(ctx: AudioContext, node: AudioWorkletNode): void;
  /** Record a control message from the voice WebSocket. */
  logWsEvent(type: string, msg: Record<string, unknown>): void;
  /** Record a UI-side event (chat sent, quiz answer picked, …). */
  log(type: string, data?: Record<string, unknown>): void;
  pause(): void;
  resume(): void;
  finalize(reason: string): void;
}

const NOOP_RECORDER: SessionRecorder = {
  attachAudio: () => {},
  logWsEvent: () => {},
  log: () => {},
  pause: () => {},
  resume: () => {},
  finalize: () => {},
};

const CHUNK_MS = 5000;
const FLUSH_MS = 5000;
const MAX_EVENT_TEXT = 500;
const MAX_BUFFERED_EVENTS = 2000;
const MAX_UPLOAD_FAILURES = 3;

function pickMimeType(): string {
  if (typeof MediaRecorder === 'undefined') return '';
  for (const mime of ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4']) {
    try {
      if (MediaRecorder.isTypeSupported(mime)) return mime;
    } catch {
      /* isTypeSupported itself can throw on odd UAs */
    }
  }
  return '';
}

export function createSessionRecorder(meta: SessionRecorderMeta): SessionRecorder {
  const flagOff = (import.meta.env.VITE_REPLAY_RECORDING ?? '') === 'off';
  if (IS_PREVIEW || flagOff) return NOOP_RECORDER;

  let ctx: AudioContext | null = null;
  let mediaRecorder: MediaRecorder | null = null;
  let disabled = false;
  let finalized = false;
  let started = false;
  let seq = 0;
  let failures = 0;
  const events: ReplayEvent[] = [];
  let flushTimer: ReturnType<typeof setInterval> | null = null;

  // All uploads run on this ordered chain so chunks arrive in seq order and
  // nothing starts before /start has been accepted.
  let chain: Promise<void> = Promise.resolve();

  const now = () => {
    try {
      return ctx ? ctx.currentTime : 0;
    } catch {
      return 0;
    }
  };

  const giveUp = (why: string) => {
    if (!disabled) console.warn('[Recorder] disabled:', why);
    disabled = true;
  };

  const postJson = async (path: string, body: unknown): Promise<boolean> => {
    try {
      const res = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        keepalive: true,
      });
      return res.ok;
    } catch {
      return false;
    }
  };

  const enqueue = (job: () => Promise<void>) => {
    chain = chain.then(job).catch(() => {});
  };

  const uploadChunk = (chunkSeq: number, blob: Blob) => {
    enqueue(async () => {
      if (disabled || !started) return;
      const url = apiUrl(`/api/replay/chunk?recording_id=${encodeURIComponent(meta.recordingId)}&seq=${chunkSeq}`);
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          const res = await fetch(url, { method: 'POST', body: blob, keepalive: blob.size < 60_000 });
          if (res.ok) {
            failures = 0;
            return;
          }
          if (res.status === 404 || res.status === 413) break; // no point retrying
        } catch {
          /* retry once */
        }
      }
      if (++failures >= MAX_UPLOAD_FAILURES) giveUp('chunk uploads failing');
    });
  };

  const flushEvents = (useBeacon = false) => {
    if (events.length === 0) return;
    const batch = events.splice(0, 500);
    if (useBeacon && typeof navigator !== 'undefined' && navigator.sendBeacon) {
      try {
        const payload = new Blob(
          [JSON.stringify({ recording_id: meta.recordingId, events: batch })],
          { type: 'application/json' },
        );
        navigator.sendBeacon(apiUrl('/api/replay/events'), payload);
        return;
      } catch {
        /* fall through to fetch */
      }
    }
    enqueue(async () => {
      if (disabled || !started) return;
      const ok = await postJson(apiUrl('/api/replay/events'), {
        recording_id: meta.recordingId,
        events: batch,
      });
      if (!ok && ++failures >= MAX_UPLOAD_FAILURES) giveUp('event uploads failing');
    });
  };

  const push = (type: string, data?: Record<string, unknown>) => {
    if (disabled || finalized) return;
    if (events.length >= MAX_BUFFERED_EVENTS) return;
    const ev: ReplayEvent = { t: now(), wt: Date.now(), type };
    if (data) ev.data = data;
    events.push(ev);
  };

  const sendFinalize = (reason: string, duration: number, useBeacon: boolean) => {
    const body = { recording_id: meta.recordingId, duration, reason };
    if (useBeacon && typeof navigator !== 'undefined' && navigator.sendBeacon) {
      try {
        navigator.sendBeacon(
          apiUrl('/api/replay/finalize'),
          new Blob([JSON.stringify(body)], { type: 'application/json' }),
        );
        return;
      } catch {
        /* fall through */
      }
    }
    enqueue(async () => {
      await postJson(apiUrl('/api/replay/finalize'), body);
    });
  };

  const onPageHide = () => {
    try {
      if (finalized || disabled) return;
      finalized = true;
      if (flushTimer) clearInterval(flushTimer);
      push('finalize', { reason: 'closed' });
      // MediaRecorder can't flush synchronously here — the last ≤5 s of audio
      // is accepted as lost; the recording is served as "partial".
      flushEvents(true);
      sendFinalize('closed', now(), true);
    } catch {
      /* never throw from a lifecycle handler */
    }
  };

  const recorder: SessionRecorder = {
    attachAudio(audioCtx, node) {
      try {
        if (disabled || finalized || started) return;
        ctx = audioCtx;
        const mime = pickMimeType();

        // Register the recording first; audio/event uploads chain behind it.
        started = true;
        enqueue(async () => {
          const ok = await postJson(apiUrl('/api/replay/start'), {
            recording_id: meta.recordingId,
            session_id: meta.sessionId,
            topic: meta.topic,
            language: meta.language,
            mime,
            learner_name: meta.learnerName,
            request_id: meta.requestId,
            lesson: meta.lesson,
          });
          if (!ok) giveUp('/api/replay/start rejected');
        });

        if (mime) {
          // Second tap on the playback node — the student keeps hearing the
          // untouched node→destination path; only the AI voice is recorded.
          const dest = audioCtx.createMediaStreamDestination();
          node.connect(dest);
          mediaRecorder = new MediaRecorder(dest.stream, {
            mimeType: mime,
            audioBitsPerSecond: 32_000,
          });
          mediaRecorder.ondataavailable = (e: BlobEvent) => {
            try {
              if (e.data && e.data.size > 0) uploadChunk(seq++, e.data);
            } catch {
              /* drop the chunk, keep the lesson alive */
            }
          };
          mediaRecorder.start(CHUNK_MS);
        }
        // No MediaRecorder support → events-only recording (silent replay).

        push('recording_start', { mime, ua: navigator.userAgent.slice(0, 120) });
        flushTimer = setInterval(() => {
          try {
            flushEvents();
          } catch {
            /* keep ticking */
          }
        }, FLUSH_MS);
        window.addEventListener('pagehide', onPageHide);
      } catch (err) {
        console.warn('[Recorder] attachAudio failed:', err);
        giveUp('attachAudio failed');
      }
    },

    logWsEvent(type, msg) {
      try {
        if (disabled || finalized) return;
        switch (type) {
          case 'advance_step':
            // `at` is the step's position in the narration audio stream, added
            // by the voice session. Transcript deltas carry the same clock, so
            // a replay can group them by step exactly instead of by whatever
            // was on screen when they arrived.
            push('step', { step: msg.step, at: msg.at });
            break;
          case 'transcript':
            push('transcript', {
              role: msg.role,
              text: String(msg.text ?? '').slice(0, MAX_EVENT_TEXT),
              // Audio-stream position, so a replay can rebuild the caption
              // timing instead of guessing from event arrival order.
              at: msg.at,
            });
            break;
          case 'interrupted':
            push('interrupted');
            break;
          case 'turn_complete':
            push('turn_complete');
            break;
          case 'start_quiz':
            // Questions are omitted — they live in the lesson snapshot.
            push('quiz_start', { scene: msg.scene });
            break;
          case 'quiz_question':
            push('quiz_question', { scene: msg.scene, question_index: msg.question_index });
            break;
          case 'quiz_question_ready':
            push('quiz_ready', { scene: msg.scene, question_index: msg.question_index });
            break;
          case 'quiz_results':
            push('quiz_results', { scene: msg.scene, answers: msg.answers });
            break;
          case 'narration_complete': {
            const results = msg.quiz_results as { score?: number } | undefined | null;
            push('complete', { score: results?.score ?? null });
            recorder.finalize('completed');
            break;
          }
          case 'error':
            push('voice_error', { message: String(msg.message ?? '').slice(0, MAX_EVENT_TEXT) });
            break;
          default:
            break;
        }
      } catch {
        /* recording must never break the lesson */
      }
    },

    log(type, data) {
      try {
        push(type, data);
      } catch {
        /* ignore */
      }
    },

    pause() {
      try {
        if (mediaRecorder?.state === 'recording') mediaRecorder.pause();
        push('pause');
      } catch {
        /* ignore */
      }
    },

    resume() {
      try {
        if (mediaRecorder?.state === 'paused') mediaRecorder.resume();
        push('resume');
      } catch {
        /* ignore */
      }
    },

    finalize(reason) {
      try {
        if (finalized || !started) return;
        finalized = true;
        const duration = now();
        window.removeEventListener('pagehide', onPageHide);
        if (flushTimer) clearInterval(flushTimer);
        events.push({ t: duration, wt: Date.now(), type: 'finalize', data: { reason } });

        if (mediaRecorder && mediaRecorder.state !== 'inactive') {
          // stop() flushes the tail chunk through ondataavailable before onstop.
          const mr = mediaRecorder;
          mr.onstop = () => {
            try {
              flushEvents();
              sendFinalize(reason, duration, false);
            } catch {
              /* ignore */
            }
          };
          mr.stop();
        } else {
          flushEvents();
          sendFinalize(reason, duration, false);
        }
      } catch (err) {
        console.warn('[Recorder] finalize failed:', err);
      }
    },
  };

  return recorder;
}
