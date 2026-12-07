/**
 * Admin replay player — watch a recorded lesson session like a video:
 * the audio blob is the master clock; every frame maps audio.currentTime
 * through the pure replayMapper onto the SAME ChalkboardCanvas the student
 * saw, so scrubbing re-renders the board exactly as it was at that moment.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties, ReactNode, Ref } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import ChalkboardCanvas from '../components/board/ChalkboardCanvas';
import { L } from '../theme/lessonTokens';
import { useAuth } from '../contexts/AuthContext';
import {
  activeQuizAt,
  buildTimeline,
  captionCuesForStep,
  captionTurnForStep,
  lastIndexAtOrBefore,
  replayStateAt,
} from '../replay/replayMapper';
import CaptionTrack from '../components/board/CaptionTrack';
import { captionMetrics } from '../components/board/captionLayout';
import type { ReplayDoc } from '../replay/types';
import { apiUrl } from '../config/api';
import { downloadLessonPdf } from '../export/lessonPdf';
import { toast } from 'sonner';

const SESSION_KEY = 'sirjee_admin_key';
const SPEEDS = [1, 1.25, 1.5, 2];

function fmtClock(s: number): string {
  if (!Number.isFinite(s) || s < 0) s = 0;
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}:${sec.toString().padStart(2, '0')}`;
}

export default function ReplayPage() {
  const { recordingId } = useParams<{ recordingId: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const token = user?.token ?? sessionStorage.getItem(SESSION_KEY);

  const [doc, setDoc] = useState<ReplayDoc | null>(null);
  const [loadState, setLoadState] = useState<'loading' | 'ok' | 'error'>('loading');
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [audioMissing, setAudioMissing] = useState(false);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [t, setT] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [rate, setRate] = useState(1);
  const [panelTab, setPanelTab] = useState<'steps' | 'transcript'>('steps');

  // ── View toggles ───────────────────────────────────────────────
  // The written narration and the side panel are reviewer chrome: wanted while
  // reading a session, in the way while watching the board itself.
  const [showCaptions, setShowCaptions] = useState(true);
  const [showPanel, setShowPanel] = useState(true);
  // Board-only viewing. Backed by the Fullscreen API where the browser has it,
  // and still meaningful where it does not — the chrome goes either way, so the
  // button is never a dead control.
  const [focusMode, setFocusMode] = useState(false);
  const [notesBusy, setNotesBusy] = useState(false);
  const shellRef = useRef<HTMLDivElement>(null);

  /** The recorded lesson's board frames as a PDF — the same handout the learner
   *  can save, so a reviewer sees exactly what they would get. */
  const downloadNotes = useCallback(async () => {
    if (!doc || notesBusy) return;
    setNotesBusy(true);
    const pending = toast.loading('Drawing the notes...');
    try {
      const pages = await downloadLessonPdf(doc.lesson, {
        topic: doc.topic,
        learnerName: doc.learner_name ?? undefined,
        date: new Date(doc.created_at),
      });
      toast.success(`Notes saved — ${pages} pages`, { id: pending });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Could not build the notes PDF', { id: pending });
    } finally {
      setNotesBusy(false);
    }
  }, [doc, notesBusy]);

  const virtualLastTsRef = useRef(0);
  const activeUtteranceRef = useRef<HTMLDivElement>(null);
  const activeStepItemRef = useRef<HTMLDivElement>(null);

  // ── Load recording meta + audio ────────────────────────────────
  useEffect(() => {
    if (!token) {
      navigate('/admin');
      return;
    }
    if (!recordingId) return;
    let cancelled = false;
    let objectUrl: string | null = null;
    const headers = { Authorization: `Bearer ${token}` };

    (async () => {
      try {
        const res = await fetch(apiUrl(`/api/admin/replay/${encodeURIComponent(recordingId)}`), { headers });
        if (res.status === 401 || res.status === 403) {
          navigate('/admin');
          return;
        }
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const json = (await res.json()) as ReplayDoc;
        if (cancelled) return;
        setDoc(json);
        setDuration(json.duration || 0);
        setLoadState('ok');

        const audioRes = await fetch(
          apiUrl(`/api/admin/replay/${encodeURIComponent(recordingId)}/audio`),
          { headers },
        );
        if (cancelled) return;
        if (audioRes.ok) {
          const blob = await audioRes.blob();
          if (cancelled) return;
          objectUrl = URL.createObjectURL(blob);
          setAudioUrl(objectUrl);
        } else {
          setAudioMissing(true);
        }
      } catch {
        if (!cancelled) setLoadState('error');
      }
    })();

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [recordingId, token, navigate]);

  const timeline = useMemo(() => buildTimeline(doc?.events ?? []), [doc]);

  // CaptionTrack samples the clock from its own animation frame, so it reads a
  // ref rather than re-rendering this page on every tick.
  const tRef = useRef(0);
  tRef.current = t;
  const getPlayedSec = useCallback(() => tRef.current, []);
  // Pinned, not viewport-derived: the admin player is deliberately frozen at
  // the size it renders today, so board-side caption tuning cannot move it.
  const capMetrics = captionMetrics(900);

  // First step event of each scene → heavier ticks on the scrub bar.
  const sceneTicks = useMemo(() => {
    if (!doc) return [];
    const seen = new Set<number>();
    const ticks: { t: number; scene: number }[] = [];
    for (const ev of timeline.stepEvents) {
      const scene = doc.lesson.steps[ev.step]?.scene ?? 0;
      if (!seen.has(scene)) {
        seen.add(scene);
        ticks.push({ t: ev.t, scene });
      }
    }
    return ticks;
  }, [doc, timeline]);

  const hasAudio = !!audioUrl && !audioMissing;
  const effectiveDuration = duration > 0 ? duration : timeline.duration;

  // ── Master clock: rAF reads the <audio>, or integrates a virtual clock ──
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    virtualLastTsRef.current = performance.now();
    const tick = () => {
      if (hasAudio && audioRef.current) {
        setT(audioRef.current.currentTime);
      } else {
        const now = performance.now();
        const dt = ((now - virtualLastTsRef.current) / 1000) * rate;
        virtualLastTsRef.current = now;
        setT((prev) => {
          const next = prev + dt;
          if (next >= effectiveDuration) {
            setPlaying(false);
            return effectiveDuration;
          }
          return next;
        });
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, hasAudio, rate, effectiveDuration]);

  const seek = useCallback(
    (to: number) => {
      const clamped = Math.max(0, Math.min(to, effectiveDuration || 0));
      if (hasAudio && audioRef.current) {
        try {
          audioRef.current.currentTime = clamped;
        } catch { /* seeking before metadata — t state still moves */ }
      }
      setT(clamped);
    },
    [effectiveDuration, hasAudio],
  );

  const togglePlay = useCallback(() => {
    if (hasAudio && audioRef.current) {
      const a = audioRef.current;
      if (a.paused) {
        if (a.ended || (effectiveDuration > 0 && a.currentTime >= effectiveDuration - 0.05)) {
          a.currentTime = 0;
          setT(0);
        }
        a.play().catch(() => {});
      } else {
        a.pause();
      }
    } else {
      setT((prev) => (prev >= effectiveDuration - 0.05 ? 0 : prev));
      setPlaying((p) => !p);
    }
  }, [hasAudio, effectiveDuration]);

  // ── Board-only viewing ─────────────────────────────────────────
  const enterFocus = useCallback(() => {
    setFocusMode(true);
    const el = shellRef.current as
      | (HTMLDivElement & { webkitRequestFullscreen?: () => Promise<void> | void })
      | null;
    const request = el?.requestFullscreen ?? el?.webkitRequestFullscreen;
    if (!el || !request) return;
    // A refusal (permissions policy, an embedded frame) is not a failure worth
    // reporting: the chrome is already hidden, which is what was asked for.
    try {
      void Promise.resolve(request.call(el)).catch(() => {});
    } catch { /* focus mode alone */ }
  }, []);

  const exitFocus = useCallback(() => {
    setFocusMode(false);
    const d = document as Document & {
      webkitFullscreenElement?: Element | null;
      webkitExitFullscreen?: () => void;
    };
    if (d.fullscreenElement && d.exitFullscreen) void d.exitFullscreen().catch(() => {});
    else if (d.webkitFullscreenElement && d.webkitExitFullscreen) d.webkitExitFullscreen();
  }, []);

  // Esc, F11 and the browser's own exit control never reach the button, so the
  // chrome is restored from the event rather than from the click.
  useEffect(() => {
    const onChange = () => {
      const d = document as Document & { webkitFullscreenElement?: Element | null };
      if (!d.fullscreenElement && !d.webkitFullscreenElement) setFocusMode(false);
    };
    document.addEventListener('fullscreenchange', onChange);
    document.addEventListener('webkitfullscreenchange', onChange);
    return () => {
      document.removeEventListener('fullscreenchange', onChange);
      document.removeEventListener('webkitfullscreenchange', onChange);
    };
  }, []);

  // Keyboard: space = play/pause, arrows = ±5 s, Esc leaves board-only view.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.code === 'Space') {
        e.preventDefault();
        togglePlay();
      } else if (e.code === 'ArrowLeft') {
        seek(t - 5);
      } else if (e.code === 'ArrowRight') {
        seek(t + 5);
      } else if (e.code === 'Escape') {
        // Native fullscreen swallows this key and reports the exit through
        // fullscreenchange instead; this is the path for the CSS-only mode.
        exitFocus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [togglePlay, seek, t, exitFocus]);

  // Scrub bar pointer handling.
  const barRef = useRef<HTMLDivElement>(null);
  const seekFromClientX = useCallback(
    (clientX: number) => {
      const bar = barRef.current;
      if (!bar || effectiveDuration <= 0) return;
      const rect = bar.getBoundingClientRect();
      const frac = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
      seek(frac * effectiveDuration);
    },
    [seek, effectiveDuration],
  );

  const state = replayStateAt(timeline, t);
  const quiz = doc ? activeQuizAt(timeline, t) : null;
  const activeUtteranceIdx = lastIndexAtOrBefore(timeline.utterances, t);

  useEffect(() => {
    activeUtteranceRef.current?.scrollIntoView({ block: 'nearest' });
  }, [activeUtteranceIdx]);
  useEffect(() => {
    activeStepItemRef.current?.scrollIntoView({ block: 'nearest' });
  }, [state.step]);

  // Memoised on the step rather than rebuilt per frame: this page re-renders on
  // every animation frame, and CaptionTrack restarts its own sampling loop
  // whenever the track it is given changes identity. Above the early returns,
  // so the hook order does not change when the recording finishes loading.
  const captionCues = useMemo(
    () => captionCuesForStep(timeline, state.step),
    [timeline, state.step],
  );
  // The recorded audio this step is spoken over - what keeps the words on the
  // voice instead of on the order their deltas happened to arrive in.
  const captionTurn = useMemo(
    () => captionTurnForStep(timeline, state.step),
    [timeline, state.step],
  );

  if (loadState === 'loading') {
    return (
      <Shell>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 1, color: L.ink.muted, fontFamily: L.font.body, fontSize: 14 }}>
          Loading recording…
        </div>
      </Shell>
    );
  }
  if (loadState === 'error' || !doc) {
    return (
      <Shell>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', flex: 1, gap: 12, color: L.ink.muted, fontFamily: L.font.body }}>
          <div style={{ fontSize: 32 }}>🎬</div>
          <div style={{ fontSize: 15, color: L.ink.strong, fontWeight: 600 }}>Recording not found</div>
          <button onClick={() => navigate('/dashboard')} style={{ padding: '9px 20px', borderRadius: 10, background: L.chalk.tint, border: `1px solid ${L.chalk.border}`, color: L.chalk.main, cursor: 'pointer', fontSize: 13, fontWeight: 600, fontFamily: L.font.body }}>
            ← Back to dashboard
          </button>
        </div>
      </Shell>
    );
  }

  const { lesson } = doc;
  const narration = state.step >= 0 && state.step < lesson.steps.length ? lesson.steps[state.step].narration : null;
  const quizQuestionText =
    quiz && quiz.questionIndex !== null
      ? lesson.quizzes?.find((q) => q.scene === quiz.scene)?.questions[quiz.questionIndex]?.question
      : null;
  const pct = effectiveDuration > 0 ? (t / effectiveDuration) * 100 : 0;
  const captionBarStyle: CSSProperties = {
    height: capMetrics.boxHeight,
    padding: `${capMetrics.padY}px 22px`,
    background: L.paper.raised,
    borderBottom: `1px solid ${L.rule.line}`,
    flexShrink: 0,
    boxSizing: 'border-box',
  };

  return (
    <Shell rootRef={shellRef}>
      {/* ── Top bar — gone in board-only view ── */}
      {!focusMode && (
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 20px', borderBottom: `1px solid ${L.rule.line}`, flexShrink: 0, background: L.paper.raised }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
          <button
            onClick={() => navigate('/dashboard')}
            style={{ padding: '6px 14px', borderRadius: 8, background: 'transparent', border: `1px solid ${L.rule.line}`, color: L.ink.muted, cursor: 'pointer', fontSize: 12, fontFamily: L.font.body }}
          >← Dashboard</button>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
            <div style={{ width: 22, height: 22, borderRadius: 6, background: L.warm.main, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
              <span className="material-symbols-outlined" style={{ fontSize: 13, color: '#FDFBF6' }}>smart_display</span>
            </div>
            <div style={{ fontSize: 13, fontWeight: 700, color: L.ink.strong, fontFamily: L.font.display, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {lesson.title || doc.topic}
            </div>
          </div>
          <Badge bg={L.warm.tint} border={L.warm.border} color={L.warm.main}>REPLAY</Badge>
          {doc.status === 'partial' && (
            <Badge bg={L.warm.soft} border={L.warm.border} color={L.warm.dark}>PARTIAL · {doc.ended_reason}</Badge>
          )}
          {audioMissing && (
            <Badge bg={L.paper.sunk} border={L.rule.line} color={L.ink.muted}>NO AUDIO · silent replay</Badge>
          )}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexShrink: 0 }}>
          <div style={{ fontSize: 11, color: L.ink.faint, fontFamily: L.font.mono, whiteSpace: 'nowrap' }}>
            {doc.learner_name ? `${doc.learner_name} · ` : ''}{doc.language} · {new Date(doc.created_at).toLocaleString()}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <button
              onClick={() => setShowCaptions((v) => !v)}
              title={showCaptions ? 'Hide written narration' : 'Show written narration'}
              aria-pressed={showCaptions}
              style={viewBtn(showCaptions)}
            >
              <span className="material-symbols-outlined" style={{ fontSize: 17 }}>
                {showCaptions ? 'subtitles' : 'subtitles_off'}
              </span>
            </button>
            <button
              onClick={() => setShowPanel((v) => !v)}
              title={showPanel ? 'Hide side panel' : 'Show side panel'}
              aria-pressed={showPanel}
              style={viewBtn(showPanel)}
            >
              <span className="material-symbols-outlined" style={{ fontSize: 17 }}>
                {showPanel ? 'right_panel_close' : 'right_panel_open'}
              </span>
            </button>
            <button
              onClick={downloadNotes}
              disabled={notesBusy}
              title="Download the board as PDF notes"
              style={{ ...viewBtn(false), cursor: notesBusy ? 'wait' : 'pointer', opacity: notesBusy ? 0.5 : 1 }}
            >
              <span className="material-symbols-outlined" style={{ fontSize: 17 }}>
                {notesBusy ? 'hourglass_top' : 'picture_as_pdf'}
              </span>
            </button>
            <button onClick={enterFocus} title="Board only, fullscreen" style={viewBtn(false)}>
              <span className="material-symbols-outlined" style={{ fontSize: 17 }}>fullscreen</span>
            </button>
          </div>
        </div>
      </div>
      )}

      <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
        {/* ── Canvas + narration ── */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', position: 'relative', minWidth: 0 }}>
          {/* Written narration. Hidden as one unit — placeholder included, or
              closing it would leave an empty bar behind. */}
          {showCaptions && (narration || captionCues.length ? (
            <CaptionTrack
              cues={captionCues}
              turn={captionTurn}
              getPlayedSec={getPlayedSec}
              fallbackText={narration}
              metrics={capMetrics}
              active={playing}
              style={captionBarStyle}
            />
          ) : (
            <div style={{ ...captionBarStyle, display: 'flex', alignItems: 'center' }}>
              <div style={{ fontSize: 13, color: L.ink.muted, fontStyle: 'italic', fontFamily: L.font.body }}>Session start</div>
            </div>
          ))}

          {/* The way back out, since the top bar is gone in this view. */}
          {focusMode && (
            <button
              onClick={exitFocus}
              title="Exit board-only view (Esc)"
              style={{ position: 'absolute', top: 14, right: 14, zIndex: 12, display: 'flex', alignItems: 'center', gap: 6, padding: '7px 13px', borderRadius: 999, background: 'rgba(255,253,250,0.92)', backdropFilter: 'blur(8px)', WebkitBackdropFilter: 'blur(8px)', border: `1px solid ${L.rule.line}`, color: L.ink.muted, cursor: 'pointer', fontSize: 11, fontFamily: L.font.body }}
            >
              <span className="material-symbols-outlined" style={{ fontSize: 16 }}>fullscreen_exit</span>
              Exit
            </button>
          )}

          {quiz && (
            <div style={{ position: 'absolute', top: capMetrics.boxHeight + 20, left: '50%', transform: 'translateX(-50%)', zIndex: 8, padding: '10px 18px', borderRadius: 14, background: 'rgba(28,24,21,0.92)', border: `1px solid ${L.warm.main}55`, color: '#F6EEE2', fontFamily: L.font.body, fontSize: 13, maxWidth: 460, boxShadow: '0 8px 26px rgba(0,0,0,0.35)' }}>
              <span style={{ color: L.warm.main, fontWeight: 700, marginRight: 8 }}>📝 QUIZ</span>
              {quiz.questionIndex !== null ? `Q${quiz.questionIndex + 1}` : 'Intro'}
              {quizQuestionText ? ` — ${quizQuestionText.slice(0, 90)}${quizQuestionText.length > 90 ? '…' : ''}` : ''}
              {quiz.selected !== null && (
                <span style={{ marginLeft: 8, padding: '1px 8px', borderRadius: 6, background: `${L.warm.main}33`, border: `1px solid ${L.warm.main}66`, fontWeight: 700 }}>
                  picked {quiz.selected}
                </span>
              )}
            </div>
          )}

          <ChalkboardCanvas lesson={lesson} currentStep={state.step} stepProgress={state.stepProgress} paused={!playing} />
        </div>

        {/* ── Right panel: steps / transcript ── */}
        {showPanel && !focusMode && (
        <div style={{ width: 270, flexShrink: 0, borderLeft: `1px solid ${L.rule.line}`, display: 'flex', flexDirection: 'column', background: L.paper.sunk }}>
          <div style={{ display: 'flex', borderBottom: `1px solid ${L.rule.line}`, flexShrink: 0 }}>
            {(['steps', 'transcript'] as const).map((tab) => (
              <button
                key={tab}
                onClick={() => setPanelTab(tab)}
                style={{ flex: 1, padding: '10px 0', background: panelTab === tab ? L.paper.raised : 'transparent', border: 'none', borderBottom: panelTab === tab ? `2px solid ${L.warm.main}` : '2px solid transparent', color: panelTab === tab ? L.ink.strong : L.ink.muted, cursor: 'pointer', fontSize: 12, fontWeight: 700, fontFamily: L.font.body, textTransform: 'capitalize' }}
              >
                {tab === 'steps' ? `Steps · ${lesson.steps.length}` : 'Transcript'}
              </button>
            ))}
            <button
              onClick={() => setShowPanel(false)}
              title="Close panel"
              aria-label="Close panel"
              style={{ width: 32, flexShrink: 0, background: 'transparent', border: 'none', borderLeft: `1px solid ${L.rule.line}`, color: L.ink.muted, cursor: 'pointer', fontSize: 15, lineHeight: 1, fontFamily: L.font.body }}
            >×</button>
          </div>

          <div style={{ flex: 1, overflowY: 'auto', padding: '10px 10px' }}>
            {panelTab === 'steps' &&
              timeline.stepEvents.map((ev, i) => {
                const step = lesson.steps[ev.step];
                if (!step) return null;
                const isActive = ev.step === state.step;
                return (
                  <div
                    key={`${ev.step}-${i}`}
                    ref={isActive ? activeStepItemRef : undefined}
                    onClick={() => seek(ev.t + 0.01)}
                    style={{ display: 'flex', gap: 8, marginBottom: 3, cursor: 'pointer', padding: '7px 9px', borderRadius: 9, background: isActive ? L.warm.tint : 'transparent', border: `1px solid ${isActive ? L.warm.border : 'transparent'}` }}
                  >
                    <div style={{ fontSize: 9, color: L.warm.main, fontFamily: L.font.mono, fontWeight: 700, paddingTop: 2, flexShrink: 0, width: 30 }}>
                      {fmtClock(ev.t)}
                    </div>
                    <div style={{ fontSize: 11, lineHeight: 1.45, color: isActive ? L.ink.strong : L.ink.muted, fontFamily: L.font.body }}>
                      <span style={{ color: L.ink.faint, fontFamily: L.font.mono, fontSize: 9 }}>S{step.scene + 1}·{ev.step + 1}</span>{' '}
                      {step.narration.slice(0, 64)}{step.narration.length > 64 ? '…' : ''}
                    </div>
                  </div>
                );
              })}

            {panelTab === 'transcript' && (
              timeline.utterances.length === 0 ? (
                <div style={{ fontSize: 12, color: L.ink.faint, textAlign: 'center', padding: 16, fontFamily: L.font.body }}>No transcript captured</div>
              ) : (
                timeline.utterances.map((u, i) => {
                  const isActive = i === activeUtteranceIdx;
                  return (
                    <div
                      key={i}
                      ref={isActive ? activeUtteranceRef : undefined}
                      onClick={() => seek(u.t + 0.01)}
                      style={{ marginBottom: 6, cursor: 'pointer', padding: '7px 9px', borderRadius: 9, background: isActive ? L.chalk.tint : 'transparent', border: `1px solid ${isActive ? L.chalk.border : 'transparent'}` }}
                    >
                      <div style={{ fontSize: 9, color: u.role === 'user' ? L.warm.main : L.chalk.main, fontFamily: L.font.mono, fontWeight: 700, marginBottom: 2 }}>
                        {u.role === 'user' ? '👤 STUDENT' : '🤖 SIR JEE'} · {fmtClock(u.t)}
                      </div>
                      <div style={{ fontSize: 11, lineHeight: 1.5, color: isActive ? L.ink.strong : L.ink.muted, fontFamily: L.font.body }}>
                        {u.text.slice(0, 220)}{u.text.length > 220 ? '…' : ''}
                      </div>
                    </div>
                  );
                })
              )
            )}
          </div>
        </div>
        )}
      </div>

      {/* ── Player bar ── */}
      <div style={{ flexShrink: 0, background: L.paper.raised, borderTop: `1px solid ${L.rule.line}`, padding: '10px 18px 12px' }}>
        {/* Scrub bar */}
        <div
          ref={barRef}
          onPointerDown={(e) => {
            (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
            seekFromClientX(e.clientX);
          }}
          onPointerMove={(e) => {
            if (e.buttons & 1) seekFromClientX(e.clientX);
          }}
          style={{ position: 'relative', height: 22, cursor: 'pointer', display: 'flex', alignItems: 'center', touchAction: 'none' }}
        >
          <div style={{ position: 'relative', width: '100%', height: 6, borderRadius: 3, background: L.rule.soft, overflow: 'visible' }}>
            {/* Quiz spans */}
            {effectiveDuration > 0 && timeline.quizSpans.map((s, i) => (
              <div key={`q${i}`} style={{ position: 'absolute', left: `${(s.start / effectiveDuration) * 100}%`, width: `${Math.max(0.5, ((s.end - s.start) / effectiveDuration) * 100)}%`, top: 0, bottom: 0, background: L.warm.soft, borderRadius: 3 }} />
            ))}
            {/* Played portion */}
            <div style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: `${pct}%`, background: L.warm.main, borderRadius: 3 }} />
            {/* Step ticks */}
            {effectiveDuration > 0 && timeline.stepEvents.map((ev, i) => (
              <div key={`s${i}`} style={{ position: 'absolute', left: `${(ev.t / effectiveDuration) * 100}%`, top: 1, bottom: 1, width: 1, background: 'rgba(28,24,21,0.28)' }} />
            ))}
            {/* Scene ticks (heavier) */}
            {effectiveDuration > 0 && sceneTicks.map((ev, i) => (
              <div key={`sc${i}`} style={{ position: 'absolute', left: `${(ev.t / effectiveDuration) * 100}%`, top: -3, bottom: -3, width: 2, background: L.chalk.main, borderRadius: 1 }} />
            ))}
            {/* Pause / interrupt marks */}
            {effectiveDuration > 0 && timeline.pauseMarks.map((pm, i) => (
              <div key={`p${i}`} title="Student paused here" style={{ position: 'absolute', left: `${(pm / effectiveDuration) * 100}%`, top: -8, fontSize: 8, transform: 'translateX(-50%)' }}>⏸</div>
            ))}
            {effectiveDuration > 0 && timeline.interruptMarks.map((im, i) => (
              <div key={`i${i}`} title="Student interrupted" style={{ position: 'absolute', left: `${(im / effectiveDuration) * 100}%`, top: -8, fontSize: 8, transform: 'translateX(-50%)' }}>✋</div>
            ))}
            {/* Playhead */}
            <div style={{ position: 'absolute', left: `${pct}%`, top: '50%', transform: 'translate(-50%, -50%)', width: 14, height: 14, borderRadius: '50%', background: L.warm.main, border: '2.5px solid #FFFDFA', boxShadow: '0 1px 5px rgba(28,24,21,0.35)' }} />
          </div>
        </div>

        {/* Controls row */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 6 }}>
          <button onClick={togglePlay} aria-label={playing ? 'Pause' : 'Play'} style={{ width: 40, height: 40, borderRadius: '50%', background: L.chalk.main, color: '#FDFBF6', border: 'none', cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
            <span className="material-symbols-outlined" style={{ fontSize: 22 }}>{playing ? 'pause' : 'play_arrow'}</span>
          </button>
          <button onClick={() => seek(t - 5)} title="Back 5s (←)" style={skipBtnStyle}>−5s</button>
          <button onClick={() => seek(t + 5)} title="Forward 5s (→)" style={skipBtnStyle}>+5s</button>
          <div style={{ fontSize: 12, color: L.ink.muted, fontFamily: L.font.mono, minWidth: 86 }}>
            {fmtClock(t)} / {fmtClock(effectiveDuration)}
          </div>
          <div style={{ flex: 1 }} />
          <span style={{ fontSize: 10, color: L.ink.faint, fontFamily: L.font.mono }}>Speed</span>
          {SPEEDS.map((s) => (
            <button
              key={s}
              onClick={() => {
                setRate(s);
                if (audioRef.current) audioRef.current.playbackRate = s;
              }}
              style={{ padding: '3px 9px', borderRadius: 6, fontSize: 11, background: rate === s ? L.chalk.tint : 'transparent', border: `1px solid ${rate === s ? L.chalk.border : L.rule.line}`, color: rate === s ? L.chalk.main : L.ink.muted, cursor: 'pointer', fontFamily: L.font.mono }}
            >
              {s}x
            </button>
          ))}
        </div>
      </div>

      {hasAudio && (
        <audio
          ref={audioRef}
          src={audioUrl ?? undefined}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
          onLoadedMetadata={() => {
            const a = audioRef.current;
            if (!a) return;
            a.playbackRate = rate;
            if (Number.isFinite(a.duration) && a.duration > 0) {
              setDuration(a.duration);
            } else {
              // Chrome MediaRecorder webm has no duration header — force it to
              // compute one by seeking far past the end, then rewind.
              const onDur = () => {
                if (Number.isFinite(a.duration) && a.duration > 0) {
                  a.removeEventListener('durationchange', onDur);
                  a.currentTime = 0;
                  setDuration(a.duration);
                }
              };
              a.addEventListener('durationchange', onDur);
              try {
                a.currentTime = 1e10;
              } catch { /* keep the finalize duration fallback */ }
            }
          }}
          style={{ display: 'none' }}
        />
      )}

      <style>{`.material-symbols-outlined { font-variation-settings: 'FILL' 1, 'wght' 400, 'GRAD' 0, 'opsz' 24; }
        ::-webkit-scrollbar { width: 4px; } ::-webkit-scrollbar-track { background: transparent; }
        ::-webkit-scrollbar-thumb { background: ${L.rule.line}; border-radius: 2px; }`}</style>
    </Shell>
  );
}

const skipBtnStyle: CSSProperties = {
  padding: '6px 12px',
  borderRadius: 8,
  background: 'transparent',
  border: `1px solid ${L.rule.line}`,
  color: L.ink.muted,
  cursor: 'pointer',
  fontSize: 11,
  fontFamily: L.font.mono,
};

/** Top-bar view toggle. Filled while the thing it controls is on screen. */
const viewBtn = (on: boolean): CSSProperties => ({
  width: 30,
  height: 30,
  padding: 0,
  borderRadius: 8,
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  background: on ? L.chalk.tint : 'transparent',
  border: `1px solid ${on ? L.chalk.border : L.rule.line}`,
  color: on ? L.chalk.main : L.ink.muted,
  cursor: 'pointer',
  flexShrink: 0,
});

function Shell({ children, rootRef }: { children: ReactNode; rootRef?: Ref<HTMLDivElement> }) {
  return (
    // The fullscreen target. It already paints its own background, so the
    // browser's default black backdrop never shows through in board-only view.
    <div ref={rootRef} style={{ display: 'flex', flexDirection: 'column', height: '100vh', background: L.paper.base, color: L.ink.body, fontFamily: L.font.body }}>
      {children}
    </div>
  );
}

function Badge({ bg, border, color, children }: { bg: string; border: string; color: string; children: ReactNode }) {
  return (
    <div style={{ padding: '2px 9px', borderRadius: 8, background: bg, border: `1px solid ${border}`, fontSize: 9.5, fontWeight: 700, color, letterSpacing: 0.6, fontFamily: L.font.mono, whiteSpace: 'nowrap' }}>
      {children}
    </div>
  );
}
