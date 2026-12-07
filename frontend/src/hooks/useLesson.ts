import { useState, useEffect } from 'react';
import type { Lesson, LessonParams } from '../types/lesson';
import { IS_PREVIEW } from '../config/appMode';
import { apiUrl } from '../config/api';
import { buildMockLesson } from '../board/mockLesson';
import { buildDiagramGalleryLesson, buildEngineDemoLesson } from '../board/mockDiagrams';
import { loadDemoRecording } from '../replay/demoRecording';
import { applyProgressEvent, initialProgress } from './lessonProgress';
import type { LessonProgress, ProgressEvent } from './lessonProgress';

type LessonState =
  | { status: 'loading'; progress: LessonProgress }
  | { status: 'success'; lesson: Lesson }
  | { status: 'error'; message: string };

type StreamEvent =
  | ProgressEvent
  | { type: 'ping' }
  | { type: 'lesson'; lesson: Lesson }
  | { type: 'error'; status: number; message: string };

// ── In-flight request cache ───────────────────────────────────────
// React 19 StrictMode double-invokes effects in dev: mount → run → cleanup
// → run again. Without dedup that fires TWO lesson requests back-to-back, and
// the second trips the server rate limit (1/30s) → 429 "Too many requests" on
// a fresh load. Keying in-flight requests by signature makes the second invoke
// reuse the first. Each entry also keeps the progress events seen so far, so a
// subscriber that attaches late still gets the whole board plan.
interface InflightLesson {
  promise: Promise<Lesson>;
  events: ProgressEvent[];
  listeners: Set<(ev: ProgressEvent) => void>;
}

const inflight = new Map<string, InflightLesson>();

async function errorMessage(res: Response): Promise<string> {
  try {
    const body = await res.json();
    const detail = body.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map((e: { msg?: string }) => e.msg || '').join(', ');
  } catch {
    // fall through to the generic message
  }
  return `Server error (${res.status})`;
}

/** Read the NDJSON stream, forwarding progress, until the lesson (or an error) arrives. */
async function readLessonStream(res: Response, onEvent: (ev: ProgressEvent) => void): Promise<Lesson> {
  if (!res.body) throw new Error('Streaming is not supported by this browser.');
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffered = '';
  for (;;) {
    const { done, value } = await reader.read();
    buffered += decoder.decode(value, { stream: !done });
    const lines = buffered.split('\n');
    buffered = done ? '' : lines.pop() ?? '';
    for (const line of lines) {
      if (!line.trim()) continue;
      let ev: StreamEvent;
      try {
        ev = JSON.parse(line) as StreamEvent;
      } catch {
        continue; // a malformed progress line is not worth failing the lesson over
      }
      if (ev.type === 'lesson') return ev.lesson;
      if (ev.type === 'error') throw new Error(ev.message);
      if (ev.type !== 'ping') onEvent(ev);
    }
    if (done) break;
  }
  throw new Error('The connection dropped while your lesson was being prepared. Please try again.');
}

// The server allows one new lesson per IP per window (RATE_LIMIT, 1/30s by
// default). Starting a second topic inside that window used to land on the
// error screen; the loading screen now just waits and asks again.
const RATE_LIMIT_RETRY_MS = 8000;
const RATE_LIMIT_MAX_RETRIES = 5;

async function fetchWithRateLimitRetry(url: string, init: RequestInit): Promise<Response> {
  for (let attempt = 0; ; attempt++) {
    const res = await fetch(url, init);
    if (res.status !== 429 || attempt >= RATE_LIMIT_MAX_RETRIES) return res;
    const retryAfter = Number(res.headers.get('Retry-After'));
    const waitMs = Number.isFinite(retryAfter) && retryAfter > 0
      ? Math.min(retryAfter * 1000 + 250, 31000)
      : RATE_LIMIT_RETRY_MS;
    await new Promise((r) => setTimeout(r, waitMs));
  }
}

function requestLesson(params: LessonParams, key: string): InflightLesson {
  const existing = inflight.get(key);
  if (existing) return existing;

  const events: ProgressEvent[] = [];
  const listeners = new Set<(ev: ProgressEvent) => void>();
  const emit = (ev: ProgressEvent) => {
    events.push(ev);
    listeners.forEach((fn) => fn(ev));
  };

  const promise = fetchWithRateLimitRetry(apiUrl('/api/generate-lesson/stream'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      topic: params.topic,
      name: params.name,
      age_group: params.ageGroup,
      difficulty: params.difficulty,
      recaptcha_token: params.recaptchaToken,
      language: params.language ?? 'english',
      length: params.length ?? 'detailed',
      include_quiz: params.includeQuiz ?? true,
      web_search: params.webSearch ?? false,
    }),
  }).then(async (res) => {
    if (!res.ok) throw new Error(await errorMessage(res));
    return readLessonStream(res, emit);
  });

  const entry: InflightLesson = { promise, events, listeners };
  inflight.set(key, entry);
  // Drop from the cache once settled so retries and future loads refetch.
  entry.promise.catch(() => {}).finally(() => {
    inflight.delete(key);
  });
  return entry;
}

export function useLesson(params: LessonParams, cachedLesson?: Lesson): LessonState & { retry: () => void } {
  const includeQuiz = params.includeQuiz ?? true;
  const [state, setState] = useState<LessonState>(cachedLesson
    ? { status: 'success', lesson: cachedLesson }
    : { status: 'loading', progress: initialProgress(includeQuiz) });
  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    if (cachedLesson) return;
    let cancelled = false;

    // DEV/cheap mode (VITE_APP_MODE=dev): never touch the backend (no tokens).
    if (IS_PREVIEW) {
      // Topic containing "gallery" shows one scene per typed diagram kind.
      if (/gallery/i.test(params.topic)) {
        setState({ status: 'success', lesson: buildDiagramGalleryLesson(params.name) });
        return () => { cancelled = true; };
      }
      // Topic containing "engine" shows the animated four-stroke engine alone.
      if (/engine/i.test(params.topic)) {
        setState({ status: 'success', lesson: buildEngineDemoLesson() });
        return () => { cancelled = true; };
      }
      // Otherwise replay the fixed bundled recording's lesson (a real recorded
      // lesson, zero AI cost). Until a recording is installed, fall back to the
      // built-in sample lesson.
      setState({ status: 'loading', progress: initialProgress(includeQuiz) });
      loadDemoRecording().then((rec) => {
        if (cancelled) return;
        setState({
          status: 'success',
          lesson: rec?.doc.lesson ?? buildMockLesson(params.topic, params.name),
        });
      });
      return () => { cancelled = true; };
    }

    const key = JSON.stringify([
      params.topic,
      params.name,
      params.ageGroup,
      params.difficulty,
      params.recaptchaToken,
      params.language ?? 'english',
      params.length ?? 'detailed',
      includeQuiz,
      params.webSearch ?? false,
      retryCount,
    ]);

    const entry = requestLesson(params, key);
    // Catch up on anything a previous subscriber (StrictMode's first mount) saw.
    setState({ status: 'loading', progress: entry.events.reduce(applyProgressEvent, initialProgress(includeQuiz)) });

    const onEvent = (ev: ProgressEvent) => {
      if (cancelled) return;
      setState((s) => (s.status === 'loading' ? { ...s, progress: applyProgressEvent(s.progress, ev) } : s));
    };
    entry.listeners.add(onEvent);

    entry.promise
      .then((lesson) => {
        if (!cancelled) setState({ status: 'success', lesson });
      })
      .catch((err: Error) => {
        if (!cancelled) setState({ status: 'error', message: err.message });
      });

    return () => {
      cancelled = true;
      entry.listeners.delete(onEvent);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.topic, params.name, params.ageGroup, params.difficulty, params.recaptchaToken, params.language, params.length, params.includeQuiz, params.webSearch, retryCount, cachedLesson]);

  const retry = () => setRetryCount((c) => c + 1);

  return { ...state, retry };
}
