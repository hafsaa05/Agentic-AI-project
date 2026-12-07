import { useEffect, useState } from 'react';
import { apiUrl } from '../config/api';
import type { Lesson, LessonLength } from '../types/lesson';
import { initialProgress } from './lessonProgress';
import type { LessonProgress } from './lessonProgress';

export interface CachedLesson extends Lesson {
  from_cache: boolean;
  meta?: {
    topic?: string;
    age_group?: string;
    difficulty?: string;
    language?: 'english' | 'urdu';
    length?: LessonLength;
    /** 'mcp-client' when an MCP client's own model wrote the lesson. */
    author?: string;
  };
}

type CachedLessonState =
  | { status: 'loading'; progress: LessonProgress }
  | { status: 'success'; lesson: CachedLesson }
  | { status: 'error'; message: string };

type LoadedState = Exclude<CachedLessonState, { status: 'loading' }>;

/** Fetch existing content without calling lesson generation or reCAPTCHA. */
export async function loadCachedLesson(lessonId: string, signal?: AbortSignal): Promise<LoadedState> {
  try {
    const response = await fetch(apiUrl(`/api/lesson/${encodeURIComponent(lessonId)}`), { signal });
    if (response.status === 404) {
      return { status: 'error', message: 'This lesson is not available any more.' };
    }
    if (!response.ok) throw new Error('Lesson request failed');
    const lesson = await response.json() as CachedLesson;
    return { status: 'success', lesson };
  } catch {
    return { status: 'error', message: 'We could not open this lesson. Please try again.' };
  }
}

export function useCachedLesson(lessonId: string): CachedLessonState & { retry: () => void } {
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<{ id: string; attempt: number; state: LoadedState } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    loadCachedLesson(lessonId, controller.signal).then((state) => {
      if (!controller.signal.aborted) setLoaded({ id: lessonId, attempt, state });
    });
    return () => controller.abort();
  }, [lessonId, attempt]);

  const state: CachedLessonState = loaded?.id === lessonId && loaded.attempt === attempt
    ? loaded.state
    : { status: 'loading', progress: initialProgress(true) };
  return { ...state, retry: () => setAttempt((value) => value + 1) };
}
