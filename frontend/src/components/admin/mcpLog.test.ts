import { describe, expect, it } from 'vitest';
import { filterEntries, needsAttention } from './mcpLog';
import type { McpEntry } from './mcpLog';

const row = (over: Partial<McpEntry>): McpEntry => ({
  entry_id: Math.random().toString(16).slice(2), created_at: '2026-12-01T00:00:00Z',
  tool: 'submit_lesson', outcome: 'stored', ...over,
});

describe('MCP admin log filters', () => {
  it('flags failures, losing resubmits and noted rows, not clean ones', () => {
    expect(needsAttention(row({}))).toBe(false);
    expect(needsAttention(row({ outcome: 'rejected' }))).toBe(true);
    expect(needsAttention(row({ outcome: 'kept' }))).toBe(true);
    expect(needsAttention(row({ tool: 'check_figure', outcome: 'unusable' }))).toBe(true);
    expect(needsAttention(row({ notes: ['Unknown glyph: x'] }))).toBe(true);
    expect(needsAttention(row({ dropped: ['lesson'] }))).toBe(true);
  });

  it('a reviewed row leaves the attention list unless it still needs work', () => {
    expect(needsAttention(row({ outcome: 'rejected', review: { verdict: 'resolved' } }))).toBe(false);
    expect(needsAttention(row({ outcome: 'rejected', review: { verdict: 'good' } }))).toBe(false);
    expect(needsAttention(row({ outcome: 'rejected', review: { verdict: 'needs_work' } }))).toBe(true);
  });

  it('filters by tool and by attention', () => {
    const rows = [row({}), row({ tool: 'check_figure', outcome: 'usable' }),
      row({ tool: 'submit_quiz', outcome: 'ready' }), row({ outcome: 'rejected' })];
    expect(filterEntries(rows, 'all')).toHaveLength(4);
    expect(filterEntries(rows, 'submit_lesson')).toHaveLength(2);
    expect(filterEntries(rows, 'check_figure')).toHaveLength(1);
    expect(filterEntries(rows, 'submit_quiz')).toHaveLength(1);
    expect(filterEntries(rows, 'attention').map((r) => r.outcome)).toEqual(['rejected']);
  });
});
