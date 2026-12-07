import { useEffect, useState } from 'react';
import faceImg from '../../assets/avatar/sirjee-face.png';
import { L } from '../../theme/lessonTokens';
import { progressPercent } from '../../hooks/lessonProgress';
import type { LessonProgress, PrepStage, PrepStageStatus } from '../../hooks/lessonProgress';

interface Props {
  progress: LessonProgress;
  topic: string;
  learnerName: string;
  language: 'english' | 'urdu';
  includeQuiz: boolean;
  onBack: () => void;
}

const STAGES: { key: PrepStage; icon: string; label: string; active: string; skipped: string }[] = [
  { key: 'research', icon: 'travel_explore', label: 'Gather facts', active: 'Searching for the latest facts…', skipped: 'Using what Sir Jee knows' },
  { key: 'lesson', icon: 'draw', label: 'Plan the board', active: 'Planning scenes & sketching diagrams…', skipped: '' },
  { key: 'quiz', icon: 'quiz', label: 'Checkpoints', active: 'Writing checkpoint questions…', skipped: 'Teaching only' },
];

// Typed diagram kinds (frontend/src/board/diagrams) → icon + friendly name.
const VISUAL_KIND: Record<string, { icon: string; name: string }> = {
  flow: { icon: 'arrow_right_alt', name: 'Flow' },
  cycle: { icon: 'autorenew', name: 'Cycle' },
  timeline: { icon: 'timeline', name: 'Timeline' },
  axes: { icon: 'show_chart', name: 'Graph' },
  bars: { icon: 'bar_chart', name: 'Bar chart' },
  compare: { icon: 'compare_arrows', name: 'Comparison' },
  figure: { icon: 'draw', name: 'Illustration' },
  tree: { icon: 'account_tree', name: 'Tree' },
  venn: { icon: 'join', name: 'Venn' },
  matrix: { icon: 'grid_view', name: 'Table' },
  stack: { icon: 'stacks', name: 'Layers' },
  equation: { icon: 'function', name: 'Equation' },
};
const visualKind = (kind: string) => VISUAL_KIND[kind] ?? { icon: 'gesture', name: 'Sketch' };

function warmUps(topic: string, includeQuiz: boolean): string[] {
  return [
    `Warm-up: what's one thing you already know about “${topic}”? Hold on to it, and see if it's right.`,
    'You can interrupt Sir Jee at any time. Just speak or type your question.',
    ...(includeQuiz ? ['Checkpoint questions come after some scenes, so listen for the key words.'] : []),
    'When the lesson ends, you can download the whole board as PDF notes.',
    'Tip: say the idea back in your own words. It sticks twice as well.',
  ];
}

function stageColors(status: PrepStageStatus) {
  if (status === 'done') return { fg: L.success.main, bg: L.success.tint, border: L.success.border };
  if (status === 'active') return { fg: L.warm.dark, bg: L.warm.tint, border: L.warm.border };
  return { fg: L.ink.faint, bg: 'transparent', border: L.rule.line };
}

export default function LessonPrepScreen({ progress, topic, learnerName, language, includeQuiz, onBack }: Props) {
  const [now, setNow] = useState(() => Date.now());
  const [startedAt] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(id);
  }, []);

  const elapsed = Math.floor((now - startedAt) / 1000);
  const pct = Math.round(progressPercent(progress, now));
  const lessonActive = progress.stages.lesson === 'active';
  const activeStage = STAGES.find((s) => progress.stages[s.key] === 'active');

  // Rotate "did you know" facts when research found some, otherwise warm-ups.
  const cards = progress.facts.length ? progress.facts : warmUps(topic, includeQuiz);
  const cardIdx = Math.floor(elapsed / 7) % cards.length;

  return (
    <div className="paper-bg grain-overlay prep-root" style={{ minHeight: '100vh', background: L.paper.base, color: L.ink.body, fontFamily: L.font.body, padding: '40px 16px 32px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 20, position: 'relative', overflowX: 'hidden' }}>
      {/* ── Sir Jee, thinking ── */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 14, maxWidth: 720, width: '100%' }}>
        <div className="prep-bob" style={{ position: 'relative', flexShrink: 0 }}>
          <img src={faceImg} alt="" width={64} height={64} style={{ borderRadius: '50%', border: `2px solid ${L.chalk.border}`, background: L.paper.raised, boxShadow: L.shadow.card }} />
          <div style={{ position: 'absolute', top: -6, right: -10, background: L.paper.raised, border: `1px solid ${L.rule.line}`, borderRadius: 12, padding: '3px 7px', display: 'flex', gap: 3 }} aria-hidden>
            <span className="prep-dot" /><span className="prep-dot" style={{ animationDelay: '.2s' }} /><span className="prep-dot" style={{ animationDelay: '.4s' }} />
          </div>
        </div>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 26, fontWeight: 600, color: L.ink.strong, fontFamily: L.font.hand, lineHeight: 1.15 }}>
            Sir Jee is preparing your lesson, {learnerName}
          </div>
          <div style={{ fontSize: 14, color: L.ink.muted, fontFamily: L.font.display, fontStyle: 'italic', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            “{topic}”
          </div>
        </div>
      </div>

      {language === 'urdu' && (
        <div style={{ fontSize: 13, color: L.chalk.main, background: L.chalk.tint, border: `1px solid ${L.chalk.border}`, padding: '4px 12px', borderRadius: 8, fontFamily: 'serif' }}>
          🇵🇰 اردو زبان میں سبق تیار ہو رہا ہے
        </div>
      )}

      {/* ── Real stages ── */}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', justifyContent: 'center', maxWidth: 720, width: '100%' }} role="list" aria-label="Preparation steps">
        {STAGES.map((s) => {
          const status = progress.stages[s.key];
          const c = stageColors(status);
          const icon = status === 'done' ? 'check_circle' : s.icon;
          return (
            <div key={s.key} role="listitem" className={status === 'active' ? 'prep-pulse' : undefined} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '6px 12px', borderRadius: 999, border: `1px solid ${c.border}`, background: c.bg, color: c.fg, fontSize: 13, fontWeight: 600, transition: 'all .3s ease' }}>
              <span className="material-symbols-outlined" style={{ fontSize: 17 }}>{icon}</span>
              <span>{status === 'skipped' && s.skipped ? s.skipped : s.label}</span>
            </div>
          );
        })}
      </div>

      <div style={{ width: '100%', maxWidth: 720 }}>
        <div style={{ height: 6, background: L.rule.soft, borderRadius: 3, overflow: 'hidden' }} role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <div style={{ height: '100%', width: `${pct}%`, background: L.warm.main, borderRadius: 3, transition: 'width .5s ease' }} />
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 6, fontSize: 13, color: L.ink.muted }}>
          <span style={{ color: L.chalk.main, fontFamily: L.font.hand, fontSize: 17, fontWeight: 600 }}>
            {activeStage ? activeStage.active : 'Getting started…'}
          </span>
          <span style={{ fontFamily: L.font.mono, fontSize: 12, color: L.ink.faint }}>{elapsed}s</span>
        </div>
      </div>

      {/* ── The board plan, filling in as the lesson is written ── */}
      <div style={{ width: '100%', maxWidth: 720, background: L.board.bezel, borderRadius: 18, padding: 10, boxShadow: L.shadow.card }}>
        <div style={{ background: L.board.surface, borderRadius: 11, padding: '18px 20px', minHeight: 220, backgroundImage: `linear-gradient(${L.board.grid} 1px, transparent 1px)`, backgroundSize: '100% 32px', backgroundPosition: '0 31px' }}>
          <div style={{ fontSize: 11, letterSpacing: '.12em', textTransform: 'uppercase', color: L.ink.faint, fontWeight: 700, marginBottom: 6 }}>Lesson plan</div>
          {progress.title && (
            <div className="prep-write" style={{ fontFamily: L.font.hand, fontSize: 28, fontWeight: 700, color: L.board.ink, lineHeight: 1.2, marginBottom: 8 }}>
              {progress.title}
            </div>
          )}

          {progress.scenes.length === 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12, paddingTop: 8 }}>
              <div style={{ fontFamily: L.font.hand, fontSize: 20, color: L.ink.muted }}>
                {lessonActive ? `Thinking about the best way to explain this to you…` : 'Getting the chalk ready…'}
                <span className="prep-caret" aria-hidden>|</span>
              </div>
              {[82, 64, 74].map((w, i) => (
                <div key={i} className="prep-shimmer" style={{ height: 12, width: `${w}%`, borderRadius: 6, animationDelay: `${i * 0.25}s` }} />
              ))}
            </div>
          ) : (
            <ol style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 12 }}>
              {progress.scenes.map((title, i) => {
                const isLast = i === progress.scenes.length - 1;
                const points = progress.points.filter((p) => p.scene === i);
                const visuals = progress.visuals.filter((v) => v.scene === i);
                return (
                  <li key={i} className="prep-rise" style={{ display: 'flex', gap: 12 }}>
                    <div style={{ flexShrink: 0, width: 26, height: 26, borderRadius: '50%', background: isLast && lessonActive ? L.warm.main : L.chalk.main, color: '#FDFBF6', fontSize: 13, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center', marginTop: 2 }}>
                      {i + 1}
                    </div>
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div className="prep-write" style={{ fontFamily: L.font.hand, fontSize: 22, fontWeight: 600, color: L.board.ink, lineHeight: 1.25 }}>
                        {title}
                        {isLast && lessonActive && <span className="prep-caret" aria-hidden> ✎</span>}
                      </div>
                      {(points.length > 0 || visuals.length > 0) && (
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                          {points.map((p, j) => (
                            <span key={`p${j}`} className="prep-rise" style={{ fontSize: 12.5, color: L.ink.body, background: L.chalk.tint, border: `1px solid ${L.rule.line}`, borderRadius: 8, padding: '3px 8px', maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                              {p.text}
                            </span>
                          ))}
                          {visuals.map((v, j) => {
                            const k = visualKind(v.kind);
                            return (
                              <span key={`v${j}`} className="prep-rise" style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 12.5, color: L.warm.dark, background: L.warm.tint, border: `1px solid ${L.warm.border}`, borderRadius: 8, padding: '3px 8px', maxWidth: '100%', overflow: 'hidden', whiteSpace: 'nowrap' }}>
                                <span className="material-symbols-outlined" style={{ fontSize: 15 }}>{k.icon}</span>
                                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{v.caption ? `${k.name}: ${v.caption}` : `${k.name} diagram`}</span>
                              </span>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      </div>

      {/* ── Something worth reading while you wait ── */}
      <div key={`${progress.facts.length ? 'f' : 'w'}${cardIdx}`} className="prep-fade" style={{ width: '100%', maxWidth: 720, display: 'flex', gap: 12, alignItems: 'flex-start', background: L.paper.raised, border: `1px solid ${L.rule.line}`, borderRadius: 14, padding: '14px 16px', boxShadow: L.shadow.card }}>
        <span className="material-symbols-outlined" style={{ fontSize: 22, color: L.warm.main }}>{progress.facts.length ? 'lightbulb' : 'psychology'}</span>
        <div>
          <div style={{ fontSize: 11, letterSpacing: '.12em', textTransform: 'uppercase', color: L.ink.faint, fontWeight: 700, marginBottom: 2 }}>
            {progress.facts.length ? 'Did you know?' : 'While you wait'}
          </div>
          <div style={{ fontSize: 15, color: L.ink.strong, lineHeight: 1.5 }}>{cards[cardIdx]}</div>
        </div>
      </div>

      <button onClick={onBack} style={{ marginTop: 4, padding: '10px 22px', borderRadius: 10, background: 'transparent', border: `1px solid ${L.rule.line}`, color: L.ink.muted, cursor: 'pointer', fontSize: 13, fontFamily: L.font.body }}>
        ← Go back
      </button>

      <style>{`
        .material-symbols-outlined{font-variation-settings:'FILL' 1,'wght' 400,'GRAD' 0,'opsz' 24}
        @keyframes prepBob{0%,100%{transform:translateY(0)}50%{transform:translateY(-4px)}}
        @keyframes prepDot{0%,80%,100%{opacity:.25;transform:translateY(0)}40%{opacity:1;transform:translateY(-2px)}}
        @keyframes prepPulse{0%,100%{box-shadow:0 0 0 0 ${L.warm.soft}}50%{box-shadow:0 0 0 6px transparent}}
        @keyframes prepWrite{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0 0 0 0)}}
        @keyframes prepRise{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
        @keyframes prepFade{from{opacity:0}to{opacity:1}}
        @keyframes prepCaret{0%,100%{opacity:1}50%{opacity:0}}
        @keyframes prepShimmer{0%{background-position:-200px 0}100%{background-position:calc(200px + 100%) 0}}
        .prep-bob{animation:prepBob 2.4s ease-in-out infinite}
        .prep-dot{width:5px;height:5px;border-radius:50%;background:${L.chalk.main};animation:prepDot 1.2s infinite}
        .prep-pulse{animation:prepPulse 1.8s ease-out infinite}
        .prep-write{animation:prepWrite .9s steps(24,end) both}
        .prep-rise{animation:prepRise .4s ease-out both}
        .prep-fade{animation:prepFade .6s ease-out both}
        .prep-caret{animation:prepCaret 1s step-end infinite;color:${L.warm.main}}
        .prep-shimmer{background:linear-gradient(90deg,${L.rule.soft} 0,${L.rule.line} 50%,${L.rule.soft} 100%);background-size:200px 100%;background-repeat:no-repeat;background-color:${L.rule.soft};animation:prepShimmer 1.4s linear infinite}
        @media (prefers-reduced-motion: reduce){.prep-root *{animation:none!important}}
      `}</style>
    </div>
  );
}
