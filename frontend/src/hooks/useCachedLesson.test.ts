import { afterEach, describe, expect, it, vi } from 'vitest';

const ID = 'a'.repeat(64);
const lesson = {
  title: 'Water cycle',
  steps: [{ narration: 'Water evaporates.', draws: [], scene: 0, scene_title: 'Water' }],
  scene_count: 1,
  quizzes: [],
  include_quiz: false,
  lesson_id: ID,
  from_cache: true,
  meta: { topic: 'Water cycle', language: 'urdu' },
};

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.resetModules();
});

describe('cached lesson requests', () => {
  it('loads the lesson by id from the configured API origin without generating', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/');
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(lesson)));
    vi.stubGlobal('fetch', fetch);
    const { loadCachedLesson } = await import('./useCachedLesson');

    const state = await loadCachedLesson(ID);

    expect(fetch).toHaveBeenCalledOnce();
    expect(fetch).toHaveBeenCalledWith(`https://api.example.test/api/lesson/${ID}`, { signal: undefined });
    expect(state).toEqual({ status: 'success', lesson });
  });

  it('uses same-origin URLs by default', async () => {
    vi.stubEnv('VITE_API_BASE_URL', '');
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(lesson)));
    vi.stubGlobal('fetch', fetch);
    const { loadCachedLesson } = await import('./useCachedLesson');
    await loadCachedLesson(ID);
    expect(fetch).toHaveBeenCalledWith(`/api/lesson/${ID}`, { signal: undefined });
  });

  it('maps a missing lesson to an unavailable message', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"detail":"Lesson not found"}', { status: 404 })));
    const { loadCachedLesson } = await import('./useCachedLesson');
    expect(await loadCachedLesson(ID)).toEqual({ status: 'error', message: 'This lesson is not available any more.' });
  });

  it.each([
    ['network failure', () => Promise.reject(new TypeError('Failed to fetch'))],
    ['server failure', () => Promise.resolve(new Response('', { status: 503 }))],
    ['invalid JSON', () => Promise.resolve(new Response('invalid'))],
  ])('offers recovery after a %s', async (_label, response) => {
    vi.stubGlobal('fetch', vi.fn(response));
    const { loadCachedLesson } = await import('./useCachedLesson');
    expect(await loadCachedLesson(ID)).toEqual({ status: 'error', message: 'We could not open this lesson. Please try again.' });
  });

  it('passes cancellation to the request', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(lesson)));
    vi.stubGlobal('fetch', fetch);
    const { loadCachedLesson } = await import('./useCachedLesson');
    const controller = new AbortController();
    expect((await loadCachedLesson(ID, controller.signal)).status).toBe('success');
    expect(fetch.mock.calls[0][1]).toEqual({ signal: controller.signal });
  });
});
