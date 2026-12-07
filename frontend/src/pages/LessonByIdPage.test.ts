import { createElement } from 'react';
import { renderToString } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import * as cachedLessons from '../hooks/useCachedLesson';

function renderLessonRoute(): string {
  return renderToString(createElement(MemoryRouter, {
    initialEntries: [`/lesson/${'a'.repeat(64)}`],
  }, createElement(App)));
}

afterEach(() => vi.restoreAllMocks());

describe('cached lesson route', () => {
  it('opens the cached lesson loader at a shared lesson link', () => {
    const html = renderLessonRoute();
    expect(html).toContain('Opening your lesson');
    expect(html).toContain('role="status"');
  });

  it('shows unavailable lessons with a link home and a retry', () => {
    vi.spyOn(cachedLessons, 'useCachedLesson').mockReturnValue({
      status: 'error', message: 'This lesson is not available any more.', retry: vi.fn(),
    });
    const html = renderLessonRoute();
    expect(html).toContain('This lesson is not available any more.');
    expect(html).toContain('role="alert"');
    expect(html).toContain('href="/"');
    expect(html).toContain('Try again');
  });

  it('reuses the normal board with the cached lesson and its language', () => {
    vi.spyOn(cachedLessons, 'useCachedLesson').mockReturnValue({
      status: 'success',
      lesson: {
        title: 'Water cycle',
        lesson_id: 'a'.repeat(64),
        from_cache: true,
        steps: [{ narration: 'Water evaporates.', draws: [], scene: 0, scene_title: 'Water' }],
        scene_count: 1,
        include_quiz: false,
        meta: { topic: 'Water cycle', language: 'urdu' },
      },
      retry: vi.fn(),
    });
    const html = renderLessonRoute();
    expect(html).toContain('Water cycle');
    expect(html).toContain('اردو');
    expect(html).not.toContain('Opening your lesson');
    expect(html).not.toContain('Plan the board');
  });

  it('plays lessons written by an MCP client with the free browser voice, never the Live session', () => {
    vi.spyOn(cachedLessons, 'useCachedLesson').mockReturnValue({
      status: 'success',
      lesson: {
        title: 'Bubble sort',
        lesson_id: 'b'.repeat(64),
        from_cache: true,
        steps: [{ narration: 'Neighbours swap.', draws: [], scene: 0, scene_title: 'Swaps' }],
        scene_count: 1,
        include_quiz: false,
        meta: { topic: 'Bubble sort', language: 'english', author: 'mcp-client' },
      },
      retry: vi.fn(),
    });
    const html = renderLessonRoute();
    expect(html).toContain('Press Play to start (free browser voice).');
    expect(html).not.toContain('Connecting voice');
  });
});
