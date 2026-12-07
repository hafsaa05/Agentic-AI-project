/* The figure studio: type a topic, get ONE moving figure on the real board.

   Calls POST /api/live-figure, which runs only the drawing stage: no lesson,
   no quiz, no narration, so a try costs one drawing call. Every figure drawn
   (here or inside a lesson) is saved by the backend; the list on the left
   reopens any of them for no tokens at all. */

import { useCallback, useEffect, useState } from 'react';
import type { CSSProperties, FormEvent } from 'react';
import ChalkboardCanvas from '../components/board/ChalkboardCanvas';
import { apiUrl } from '../config/api';
import { L } from '../theme/lessonTokens';
import type { Lesson } from '../types/lesson';

interface SavedFigure {
  id: string;
  topic: string | null;
  caption: string | null;
  source: string | null;
  saved_at: string | null;
  shapes: number;
  motions: string[];
  kind?: 'figure' | 'trace';
  steps?: number;
}

type FigureLesson = Lesson & { figure_id?: string | null; seconds?: number | null };

const SOURCE_LABEL: Record<string, string> = {
  studio: 'studio',
  lesson: 'lesson',
  lesson_auto: 'lesson (auto)',
};

const PANEL: CSSProperties = {
  width: 320,
  flexShrink: 0,
  display: 'flex',
  flexDirection: 'column',
  gap: 14,
  padding: 18,
  background: L.paper.raised,
  borderRight: `1px solid ${L.rule.line}`,
  fontFamily: L.font.body,
  overflow: 'hidden',
};

async function detailOf(res: Response): Promise<string> {
  try {
    const data = await res.json();
    return typeof data?.detail === 'string' ? data.detail : `Request failed (${res.status})`;
  } catch {
    return `Request failed (${res.status})`;
  }
}

export default function LiveFigurePage() {
  const [topic, setTopic] = useState('');
  const [lesson, setLesson] = useState<FigureLesson | null>(null);
  const [saved, setSaved] = useState<SavedFigure[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [paused, setPaused] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const res = await fetch(apiUrl('/api/live-figure'));
      if (res.ok) setSaved((await res.json()).figures ?? []);
    } catch {
      /* the list is a convenience; the page works without it */
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const draw = async (event: FormEvent) => {
    event.preventDefault();
    const asked = topic.trim();
    if (asked.length < 2 || busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(apiUrl('/api/live-figure'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ topic: asked }),
      });
      if (!res.ok) throw new Error(await detailOf(res));
      setLesson(await res.json());
      setPaused(false);
      void refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Drawing failed.');
    } finally {
      setBusy(false);
    }
  };

  const open = async (id: string) => {
    if (busy) return;
    setError(null);
    try {
      const res = await fetch(apiUrl(`/api/live-figure/${id}`));
      if (!res.ok) throw new Error(await detailOf(res));
      setLesson(await res.json());
      setPaused(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not open that figure.');
    }
  };

  const spec = lesson?.steps[0]?.blocks?.find((b) => b.block === 'diagram');
  const drawn = spec && spec.block === 'diagram'
    ? (spec.glyph_spec as { kind?: string; steps?: unknown[]; motion?: { motions?: { type: string }[] } } | undefined)
    : undefined;
  const motions = drawn?.motion?.motions ?? [];
  const dryRun = drawn?.kind === 'trace' ? (drawn.steps?.length ?? 0) : null;

  return (
    <div style={{ position: 'fixed', inset: 0, display: 'flex', background: L.paper.base, color: L.ink.body }}>
      <aside style={PANEL}>
        <div>
          <div style={{ fontFamily: L.font.display, fontWeight: 700, fontSize: 20, color: L.ink.strong }}>Figure studio</div>
          <div style={{ fontSize: 13, color: L.ink.muted, marginTop: 4, lineHeight: 1.45 }}>
            Draws only the moving figure for a topic. No lesson, quiz or voice is generated.
          </div>
        </div>

        <form onSubmit={draw} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <input
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="e.g. How a refrigerator works, or: merge sort"
            maxLength={160}
            autoFocus
            style={{
              padding: '10px 12px', borderRadius: 10, border: `1px solid ${L.rule.line}`, background: L.paper.base,
              color: L.ink.strong, fontSize: 14, fontFamily: L.font.body, outline: 'none',
            }}
          />
          <button
            type="submit"
            disabled={busy || topic.trim().length < 2}
            style={{
              padding: '10px 12px', borderRadius: 10, border: 'none', fontSize: 14, fontWeight: 700,
              fontFamily: L.font.body, color: '#FDFBF6', background: L.chalk.main,
              cursor: busy ? 'progress' : 'pointer', opacity: busy || topic.trim().length < 2 ? 0.6 : 1,
            }}
          >
            {busy ? 'Drawing and checking… (30–150 s)' : 'Draw moving figure'}
          </button>
        </form>

        {error && (
          <div style={{ fontSize: 13, color: L.error.main, lineHeight: 1.4 }}>{error}</div>
        )}

        {lesson && (
          <div style={{ fontSize: 12.5, color: L.ink.muted, lineHeight: 1.5, padding: '10px 12px', borderRadius: 10, background: L.paper.sunk }}>
            <div style={{ color: L.ink.strong, fontWeight: 700 }}>{lesson.title}</div>
            {dryRun != null
              ? <div>Dry run: {dryRun} steps, played in a loop</div>
              : <div>Moves: {motions.length ? motions.map((m) => m.type).join(', ') : 'nothing (still figure)'}</div>}
            {lesson.seconds != null && <div>Drawn in {lesson.seconds}s</div>}
            {lesson.figure_id && <div style={{ fontFamily: L.font.mono, fontSize: 11, wordBreak: 'break-all' }}>Saved: {lesson.figure_id}</div>}
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              style={{
                marginTop: 8, padding: '5px 12px', borderRadius: 8, border: `1px solid ${L.rule.line}`,
                background: 'transparent', color: L.ink.body, fontSize: 12, cursor: 'pointer', fontFamily: L.font.body,
              }}
            >
              {paused ? 'Play' : 'Pause'}
            </button>
          </div>
        )}

        <div style={{ fontSize: 12, fontWeight: 700, color: L.ink.faint, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
          Saved figures ({saved.length})
        </div>
        <div style={{ flex: 1, minHeight: 0, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 6 }}>
          {saved.length === 0 && (
            <div style={{ fontSize: 13, color: L.ink.faint }}>Nothing saved yet. Every figure drawn lands here.</div>
          )}
          {saved.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => void open(f.id)}
              style={{
                textAlign: 'left', padding: '8px 10px', borderRadius: 10, cursor: 'pointer', fontFamily: L.font.body,
                border: `1px solid ${lesson?.figure_id === f.id ? L.chalk.border : L.rule.line}`,
                background: lesson?.figure_id === f.id ? L.chalk.tint : L.paper.base,
              }}
            >
              <div style={{ fontSize: 13, fontWeight: 600, color: L.ink.strong }}>{f.topic || f.id}</div>
              <div style={{ fontSize: 11.5, color: L.ink.muted, marginTop: 2 }}>
                {f.kind === 'trace' ? `dry run · ${f.steps ?? 0} steps` : `${f.shapes} shapes · ${f.motions.join(', ') || 'still'}`}
                {' · '}{SOURCE_LABEL[f.source ?? ''] ?? f.source}
              </div>
            </button>
          ))}
        </div>
      </aside>

      <main style={{ flex: 1, minWidth: 0, position: 'relative', display: 'flex' }}>
        {lesson ? (
          <ChalkboardCanvas key={lesson.figure_id ?? lesson.title} lesson={lesson} currentStep={0} stepProgress={1} paused={paused} />
        ) : (
          <div style={{ margin: 'auto', textAlign: 'center', color: L.ink.faint, fontFamily: L.font.body, padding: 24 }}>
            <div style={{ fontFamily: L.font.hand, fontSize: 30, color: L.ink.muted }}>
              {busy ? 'Drawing…' : 'Type a topic and press Draw'}
            </div>
            <div style={{ fontSize: 13, marginTop: 8 }}>The figure appears here on the board and keeps moving.</div>
          </div>
        )}
      </main>
    </div>
  );
}
