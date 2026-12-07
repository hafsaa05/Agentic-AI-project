/* Pure helpers and types for the admin MCP panel (kept apart so tests need no DOM). */

export interface McpEntry {
  entry_id: string;
  created_at: string;
  tool: 'submit_lesson' | 'check_figure' | 'submit_quiz' | string;
  outcome: string;
  client?: { name?: string; version?: string };
  transport?: string;
  user?: string;
  topic?: string;
  subject?: string;
  kind?: string;
  title?: string;
  lesson_id?: string;
  scenes?: number;
  steps?: number;
  figures_sent?: number;
  diagrams?: number;
  /** Figures, pictures and groups: diagrams that move on the board. */
  moving_pictures?: number;
  accepted?: number;
  rank?: number;
  notes?: string[];
  problems?: string[];
  error?: string;
  settings?: Record<string, unknown>;
  dropped?: string[];
  review?: { verdict: string; note?: string; at?: string };
}

export interface McpFull extends McpEntry {
  submitted?: unknown;
  lesson?: unknown;
  spec?: unknown;
  questions?: unknown;
}

export interface McpLog {
  range_days: number;
  entries: McpEntry[];
  outcomes: Record<string, number>;
  clients: { client: string; calls: number }[];
  top_problems: { text: string; count: number }[];
}

export type Filter = 'all' | 'attention' | 'submit_lesson' | 'check_figure' | 'submit_quiz';
export const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'attention', label: 'Needs attention' },
  { key: 'submit_lesson', label: 'Lessons' },
  { key: 'check_figure', label: 'Figure checks' },
  { key: 'submit_quiz', label: 'Quizzes' },
];

/** Rows an admin should look at: failures, a losing resubmit, or validator notes. */
export function needsAttention(e: McpEntry): boolean {
  if (e.review?.verdict === 'resolved' || e.review?.verdict === 'good') return false;
  return ['rejected', 'unusable', 'kept', 'not_stored'].includes(e.outcome)
    || (e.notes?.length ?? 0) > 0 || (e.problems?.length ?? 0) > 0 || !!e.dropped?.length;
}

export function filterEntries(entries: McpEntry[], filter: Filter): McpEntry[] {
  if (filter === 'all') return entries;
  if (filter === 'attention') return entries.filter(needsAttention);
  return entries.filter((e) => e.tool === filter);
}

