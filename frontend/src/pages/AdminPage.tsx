import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import Box from '@mui/material/Box';
import Container from '@mui/material/Container';
import Typography from '@mui/material/Typography';
import CircularProgress from '@mui/material/CircularProgress';
import { useTheme } from '@mui/material/styles';
import { useAuth } from '../contexts/AuthContext';
import BrandMark from '../components/layout/BrandMark';
import Button from '../components/ui/Button';
import StatCard from '../components/admin/StatCard';
import BarList from '../components/admin/BarList';
import TrendChart from '../components/admin/TrendChart';
import McpPanel from '../components/admin/McpPanel';
import McpTokensPanel from '../components/admin/McpTokensPanel';
import { fmtNum, fmtTime } from '../components/admin/format';
import type { ReplayListItem } from '../replay/types';
import { apiUrl } from '../config/api';

const SESSION_KEY = 'sirjee_admin_key';

const AGENT_SHORT: Record<string, string> = {
  topic_researcher: 'Research',
  lesson_generator: 'Lesson',
  quiz_generator: 'Quiz',
  narration: 'Narration',
};
const AGENT_PILL: Record<string, { bg: string; border: string; text: string }> = {
  topic_researcher: { bg: 'rgba(59,130,246,0.08)', border: 'rgba(59,130,246,0.2)', text: '#2563EB' },
  lesson_generator: { bg: 'rgba(16,185,129,0.08)', border: 'rgba(16,185,129,0.2)', text: '#059669' },
  quiz_generator:   { bg: 'rgba(245,158,11,0.08)',  border: 'rgba(245,158,11,0.2)',  text: '#B45309' },
  narration:        { bg: 'rgba(139,92,246,0.08)',  border: 'rgba(139,92,246,0.2)',  text: '#7C3AED' },
};

/* Per-provider accent, so the three quotas stay visually distinct at a glance.
   Keys are the backend's provider ids (token_costs.provider_for), NOT model
   names — a model rename must not silently drop a provider back to grey. */
const PROVIDER_STYLE: Record<string, { bg: string; border: string; text: string; icon: string }> = {
  gemini:       { bg: 'rgba(59,130,246,0.08)',  border: 'rgba(59,130,246,0.22)',  text: '#2563EB', icon: 'auto_awesome' },
  claude:       { bg: 'rgba(225,124,52,0.08)',  border: 'rgba(225,124,52,0.24)',  text: '#C2410C', icon: 'psychology' },
  groq:         { bg: 'rgba(16,185,129,0.08)',  border: 'rgba(16,185,129,0.22)',  text: '#059669', icon: 'bolt' },
  digitalocean: { bg: 'rgba(139,92,246,0.08)',  border: 'rgba(139,92,246,0.22)',  text: '#7C3AED', icon: 'cloud' },
};
const PROVIDER_FALLBACK = { bg: 'rgba(100,116,139,0.08)', border: 'rgba(100,116,139,0.22)', text: '#475569', icon: 'help' };

interface ProviderStat {
  provider: string;
  label: string;
  input: number;
  output: number;
  total: number;
  runs: number;
  models: string[];
}

interface AgentStat {
  agent: string;
  label: string;
  input: number;
  output: number;
  total: number;
  runs: number;
  fallbacks: number;
  avg_latency_ms: number;
}

interface Stats {
  range_days: number;
  totals: {
    lessons: number;
    events: number;
    total_tokens: number;
    input_tokens: number;
    output_tokens: number;
    avg_tokens_per_lesson: number;
    fallback_runs: number;
  };
  agents: AgentStat[];
  providers: ProviderStat[];
  series: { date: string; tokens: number; lessons: number }[];
  top_topics: { topic: string; lessons: number; tokens: number }[];
  languages: { language: string; lessons: number }[];
  recent: { request_id?: string; lesson_id?: string; topic: string; language: string; total: number; total_latency_ms: number; agents: Record<string, { tokens: number; latency_ms: number }>; created_at: string }[];
}

function fmtBytes(n: number): string {
  if (!n) return '0 MB';
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function fmtDur(s: number): string {
  if (!Number.isFinite(s) || s <= 0) return '—';
  const m = Math.floor(s / 60);
  return `${m}:${Math.floor(s % 60).toString().padStart(2, '0')}`;
}

const STATUS_PILL: Record<string, { bg: string; border: string; text: string; label: string }> = {
  ready: { bg: 'rgba(16,185,129,0.08)', border: 'rgba(16,185,129,0.25)', text: '#059669', label: 'Ready' },
  partial: { bg: 'rgba(245,158,11,0.1)', border: 'rgba(245,158,11,0.28)', text: '#B45309', label: 'Partial' },
  recording: { bg: 'rgba(59,130,246,0.08)', border: 'rgba(59,130,246,0.25)', text: '#2563EB', label: 'Live / unfinished' },
};

/* The glyph library's own statuses. Deliberately not reusing STATUS_PILL above:
   both have a "ready", and they mean different things (a finished recording vs
   a servable drawing). One map for two vocabularies is how a rename in one
   silently relabels the other. */
const GLYPH_PILL: Record<string, { bg: string; border: string; text: string; label: string }> = {
  ready:     { bg: 'rgba(16,185,129,0.08)', border: 'rgba(16,185,129,0.25)', text: '#059669', label: 'Serving' },
  review:    { bg: 'rgba(245,158,11,0.1)',  border: 'rgba(245,158,11,0.28)', text: '#B45309', label: 'Needs review' },
  requested: { bg: 'rgba(59,130,246,0.08)', border: 'rgba(59,130,246,0.25)', text: '#2563EB', label: 'Wanted' },
  rejected:  { bg: 'rgba(148,163,184,0.12)', border: 'rgba(148,163,184,0.3)', text: '#64748B', label: 'Rejected' },
};

interface GlyphRow {
  name: string;
  status: string;
  subject?: string;
  title?: string;
  requests?: number;
  last_topic?: string;
  last_wanted_at?: string;
  drawn_at?: string;
  votes?: string;
  reason?: string;
  errors?: number;
  last_error?: string;
}

interface GlyphLibrary {
  glyphs: GlyphRow[];
  counts: Record<string, number>;
  synthesis_enabled: boolean;
  auto_publish: boolean;
  runs_today: number;
  daily_limit: number;
}

type View = 'loading' | 'ok' | 'unauth' | 'password' | 'wrong_password' | 'forbidden' | 'error';

const RANGES = [7, 30, 90];

function cap(s: string) {
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

export default function AdminPage() {
  const theme = useTheme();
  const { user, logout } = useAuth();
  const [days, setDays] = useState(30);
  const [view, setView] = useState<View>('loading');
  const [data, setData] = useState<Stats | null>(null);
  const [pwInput, setPwInput] = useState('');
  const pwRef = useRef<HTMLInputElement>(null);
  const [replays, setReplays] = useState<ReplayListItem[] | null>(null);
  const [replayStorage, setReplayStorage] = useState(0);
  const [glyphs, setGlyphs] = useState<GlyphLibrary | null>(null);

  // The credential the MCP panel sends; read at render so a typed password counts.
  const adminToken = view === 'ok' ? (user?.token ?? sessionStorage.getItem(SESSION_KEY)) : null;

  /** True while the stored key is one the admin typed a moment ago. */
  const typedRef = useRef(false);

  const load = useCallback(() => {
    const token = user?.token ?? sessionStorage.getItem(SESSION_KEY);
    if (!token) {
      setView('password');
      return;
    }
    setView('loading');
    fetch(apiUrl(`/api/admin/stats?days=${days}`), { headers: { Authorization: `Bearer ${token}` } })
      .then(async (res) => {
        if (res.status === 401) {
          // A password just typed and refused is a wrong password; a stale
          // stored one just asks again.
          sessionStorage.removeItem(SESSION_KEY);
          setView(typedRef.current ? 'wrong_password' : 'password');
          if (typedRef.current) setTimeout(() => pwRef.current?.focus(), 50);
          typedRef.current = false;
          return;
        }
        typedRef.current = false;
        if (res.status === 403) {
          setView('forbidden');
          return;
        }
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const json = (await res.json()) as Stats;
        setData(json);
        setView('ok');
        // Session recordings — best-effort side load; the panel just stays
        // empty if this fails, never blocking the stats view.
        fetch(apiUrl(`/api/admin/replays?days=${days}`), { headers: { Authorization: `Bearer ${token}` } })
          .then((r) => (r.ok ? r.json() : null))
          .then((rep: { recordings: ReplayListItem[]; storage_total_bytes: number } | null) => {
            if (rep) {
              setReplays(rep.recordings);
              setReplayStorage(rep.storage_total_bytes);
            }
          })
          .catch(() => {});
        // Glyph library — same best-effort side load. An older backend without
        // the endpoint just leaves the panel out rather than erroring the page.
        fetch(apiUrl('/api/admin/glyphs'), { headers: { Authorization: `Bearer ${token}` } })
          .then((r) => (r.ok ? r.json() : null))
          .then((lib: GlyphLibrary | null) => lib && setGlyphs(lib))
          .catch(() => {});
      })
      .catch(() => setView('error'));
  }, [user, days]);

  const loadRef = useRef(load);
  useEffect(() => { loadRef.current = load; }, [load]);

  /* Approve or pull a synthesised glyph. Reloads the listing rather than
     patching the row locally: approving also republishes the spec into the
     server's in-memory registry and evicts the lessons cached without it, so
     what comes back is the only trustworthy picture of what happened. */
  const [busyGlyph, setBusyGlyph] = useState<string | null>(null);
  const glyphAction = useCallback((name: string, action: 'approve' | 'reject') => {
    const token = user?.token ?? sessionStorage.getItem(SESSION_KEY);
    if (!token || busyGlyph) return;
    setBusyGlyph(name);
    fetch(apiUrl(`/api/admin/glyphs/${encodeURIComponent(name)}/${action}`), {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(() => fetch(apiUrl('/api/admin/glyphs'), { headers: { Authorization: `Bearer ${token}` } }))
      .then((r) => (r.ok ? r.json() : null))
      .then((lib: GlyphLibrary | null) => lib && setGlyphs(lib))
      .catch(() => {})
      .finally(() => setBusyGlyph(null));
  }, [user, busyGlyph]);

  /* The password is checked by the server, never here: the page stores what
     was typed for this tab and lets the first admin request accept or refuse it. */
  const submitPassword = () => {
    const typed = pwInput.trim();
    if (!typed) return;
    sessionStorage.setItem(SESSION_KEY, typed);
    typedRef.current = true;
    setPwInput('');
    loadRef.current();
  };

  useEffect(() => {
    load();
  }, [load]);

  // request_id → recording_id, to link token rows to their session recording.
  const replayByRequest = useMemo(() => {
    const m: Record<string, string> = {};
    (replays ?? []).forEach((r) => {
      if (r.request_id) m[r.request_id] = r.recording_id;
    });
    return m;
  }, [replays]);

  /* Provider rows, biggest spender first. `?? []` because a backend older than
     the provider rollup returns no `providers` key at all — the panel should
     render empty, not crash the whole dashboard. */
  const providerRows = useMemo(() => data?.providers ?? [], [data]);
  const providerTotal = useMemo(
    () => providerRows.reduce((sum, p) => sum + p.total, 0),
    [providerRows],
  );

  return (
    <Box className="paper-bg" sx={{ minHeight: '100vh' }}>
      {/* Top bar */}
      <Box
        sx={{
          position: 'sticky',
          top: 0,
          zIndex: 100,
          background: 'rgba(247,249,252,0.85)',
          backdropFilter: 'blur(14px)',
          borderBottom: `1px solid ${theme.palette.rule.line}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          px: { xs: 2, md: 5 },
          py: 1.5,
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
          <Box component={RouterLink} to="/" sx={{ textDecoration: 'none' }}>
            <BrandMark size="sm" />
          </Box>
          <Box
            sx={{
              px: 1,
              py: 0.3,
              borderRadius: '6px',
              background: theme.palette.chalk.tint,
              border: `1px solid ${theme.palette.chalk.soft}`,
              fontSize: '0.66rem',
              fontWeight: 700,
              letterSpacing: '0.1em',
              textTransform: 'uppercase',
              color: theme.palette.chalk.main,
              fontFamily: '"JetBrains Mono", monospace',
            }}
          >
            Admin
          </Box>
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Box component={RouterLink} to="/" sx={{ display: { xs: 'none', sm: 'block' }, textDecoration: 'none', fontSize: '0.85rem', fontWeight: 600, color: theme.palette.ink.body, '&:hover': { color: theme.palette.chalk.main } }}>
            View site
          </Box>
          {user && (
            <Box
              component="button"
              onClick={() => { logout(); sessionStorage.removeItem(SESSION_KEY); setView('password'); }}
              sx={{
                px: 1.75, py: 0.7, borderRadius: '999px', border: `1px solid ${theme.palette.rule.line}`,
                background: 'transparent', color: theme.palette.ink.muted, fontSize: '0.78rem', fontWeight: 600,
                cursor: 'pointer', fontFamily: '"IBM Plex Sans", sans-serif',
                '&:hover': { borderColor: 'rgba(220,38,38,0.4)', color: '#DC2626' },
              }}
            >
              Sign out
            </Box>
          )}
        </Box>
      </Box>

      <Container maxWidth="lg" sx={{ py: { xs: 4, md: 6 } }}>
        {view === 'loading' && (
          <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', py: 14, gap: 2 }}>
            <CircularProgress sx={{ color: theme.palette.chalk.main }} />
            <Typography sx={{ color: theme.palette.ink.muted, fontSize: '0.9rem' }}>Loading metrics…</Typography>
          </Box>
        )}

        {(view === 'password' || view === 'wrong_password') && (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: { xs: 8, md: 12 } }}>
            <Box sx={{ maxWidth: 400, width: '100%', textAlign: 'center', p: { xs: 4, md: 5 }, borderRadius: '20px', background: theme.palette.paper.raised, border: `1px solid ${theme.palette.rule.line}`, boxShadow: '0 16px 40px rgba(15,23,42,0.07)' }}>
              <Box sx={{ width: 56, height: 56, mx: 'auto', mb: 2.5, borderRadius: '15px', background: theme.palette.chalk.tint, border: `1px solid ${theme.palette.chalk.soft}`, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <span className="material-symbols-outlined" style={{ fontSize: 28, color: theme.palette.chalk.main }}>shield_lock</span>
              </Box>
              <Typography sx={{ fontFamily: '"Fraunces", serif', fontWeight: 700, fontSize: '1.4rem', color: theme.palette.ink.strong, mb: 1 }}>
                Admin access
              </Typography>
              <Typography sx={{ fontSize: '0.9rem', color: theme.palette.ink.muted, mb: 3 }}>
                Enter the admin password to view usage metrics.
              </Typography>
              {view === 'wrong_password' && (
                <Box sx={{ mb: 2, px: 2, py: 1.5, borderRadius: '10px', background: 'rgba(220,38,38,0.06)', border: '1px solid rgba(220,38,38,0.2)' }}>
                  <Typography sx={{ fontSize: '0.85rem', color: '#DC2626', fontWeight: 600 }}>Incorrect password.</Typography>
                </Box>
              )}
              <Box
                component="input"
                ref={pwRef}
                type="password"
                placeholder="Password"
                value={pwInput}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => { setPwInput(e.target.value); if (view === 'wrong_password') setView('password'); }}
                onKeyDown={(e: React.KeyboardEvent<HTMLInputElement>) => { if (e.key === 'Enter') submitPassword(); }}
                autoFocus
                sx={{
                  width: '100%', boxSizing: 'border-box', mb: 2,
                  px: 2, py: 1.4,
                  borderRadius: '10px',
                  border: `1.5px solid ${view === 'wrong_password' ? 'rgba(220,38,38,0.4)' : theme.palette.rule.line}`,
                  background: theme.palette.paper.sunk,
                  fontSize: '0.95rem', fontFamily: '"IBM Plex Sans", sans-serif',
                  color: theme.palette.ink.strong,
                  outline: 'none',
                  '&:focus': { borderColor: theme.palette.chalk.main },
                }}
              />
              <Button variant="primary" onClick={submitPassword} sx={{ width: '100%' }}>
                Unlock dashboard
              </Button>
            </Box>
          </Box>
        )}

        {view === 'unauth' && (
          <Gate
            icon="lock"
            title="Admin sign-in required"
            body="Sign in with an admin account to view usage and token analytics."
            action={<Button component={RouterLink} to="/auth" variant="primary">Sign in</Button>}
          />
        )}

        {view === 'forbidden' && (
          <Gate
            icon="block"
            title="Not authorised"
            body={`This account (${user?.email ?? ''}) isn't on the admin allowlist. Add it to ADMIN_EMAILS on the backend.`}
            action={<Button component={RouterLink} to="/" variant="secondary">Back to site</Button>}
          />
        )}

        {view === 'error' && (
          <Gate
            icon="cloud_off"
            title="Couldn't reach the server"
            body="The backend isn't responding. Start the API (and MongoDB) on :8000, then retry."
            action={<Button onClick={load} variant="primary">Retry</Button>}
          />
        )}

        {view === 'ok' && data && (
          <>
            {/* Header + range */}
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, justifyContent: 'space-between', alignItems: 'flex-end', mb: 4 }}>
              <Box>
                <Typography sx={{ fontFamily: '"Fraunces", serif', fontWeight: 800, fontSize: { xs: '1.8rem', md: '2.2rem' }, letterSpacing: '-0.02em', color: theme.palette.ink.strong }}>
                  Usage overview
                </Typography>
                <Typography sx={{ mt: 0.5, color: theme.palette.ink.muted, fontSize: '0.9rem' }}>
                  Last {data.range_days} days · {fmtNum(data.totals.events)} agent runs across research, lesson &amp; quiz
                </Typography>
              </Box>
              <Box sx={{ display: 'flex', gap: 0.5, p: 0.5, borderRadius: '999px', background: theme.palette.paper.sunk, border: `1px solid ${theme.palette.rule.line}` }}>
                {RANGES.map((r) => (
                  <Box
                    key={r}
                    component="button"
                    onClick={() => setDays(r)}
                    sx={{
                      px: 1.75, py: 0.6, borderRadius: '999px', border: 'none', cursor: 'pointer',
                      fontSize: '0.8rem', fontWeight: 700, fontFamily: '"IBM Plex Sans", sans-serif',
                      background: days === r ? theme.palette.paper.raised : 'transparent',
                      color: days === r ? theme.palette.chalk.main : theme.palette.ink.muted,
                      boxShadow: days === r ? '0 1px 3px rgba(15,23,42,0.1)' : 'none',
                    }}
                  >
                    {r}d
                  </Box>
                ))}
              </Box>
            </Box>

            {data.totals.lessons === 0 && (
              <Box sx={{ mb: 3, p: 2.5, borderRadius: '14px', background: theme.palette.warm.tint, border: `1px solid ${theme.palette.warm.soft}`, display: 'flex', gap: 1.5, alignItems: 'center' }}>
                <span className="material-symbols-outlined" style={{ color: '#B45309' }}>info</span>
                <Typography sx={{ fontSize: '0.9rem', color: '#7C3A06' }}>
                  No usage recorded in this window yet. Generate a lesson (try a sample on the homepage), then refresh — metrics appear here.
                </Typography>
              </Box>
            )}

            {/* KPI cards */}
            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' }, gap: 2, mb: 3 }}>
              <StatCard icon="help" label="Questions asked" value={fmtNum(data.totals.lessons)} sub="lessons generated" />
              <StatCard icon="toll" label="Total tokens" value={fmtNum(data.totals.total_tokens)} sub={`in ${fmtNum(data.totals.input_tokens)} · out ${fmtNum(data.totals.output_tokens)}`} />
              <StatCard icon="calculate" label="Avg / lesson" value={fmtNum(data.totals.avg_tokens_per_lesson)} sub="tokens per lesson" />
              <StatCard icon="warning" label="Fallback runs" value={fmtNum(data.totals.fallback_runs)} sub="backup provider" accent />
            </Box>

            {/* Tokens by provider — which vendor's quota is actually being spent.
                Separate from "Tokens by agent": one agent can answer from any
                provider depending on where the fallback chain landed. */}
            <Box sx={{ mb: 3 }}>
            <Panel title="Tokens by provider">
              {providerRows.length === 0 && (
                <Typography sx={{ fontSize: '0.88rem', color: theme.palette.ink.faint, py: 2 }}>
                  No provider breakdown from this backend yet.
                </Typography>
              )}
              <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', md: `repeat(${Math.min(Math.max(providerRows.length, 1), 4)}, 1fr)` }, gap: 2 }}>
                {providerRows.map((pr) => {
                  const st = PROVIDER_STYLE[pr.provider] ?? PROVIDER_FALLBACK;
                  const share = providerTotal > 0 ? Math.round((pr.total / providerTotal) * 100) : 0;
                  return (
                    <Box
                      key={pr.provider}
                      sx={{
                        p: 2.25,
                        borderRadius: '14px',
                        background: pr.total > 0 ? st.bg : theme.palette.paper.sunk,
                        border: `1px solid ${pr.total > 0 ? st.border : theme.palette.rule.line}`,
                      }}
                    >
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mb: 1.25 }}>
                        <span className="material-symbols-outlined" style={{ fontSize: 18, color: pr.total > 0 ? st.text : theme.palette.ink.faint }}>
                          {st.icon}
                        </span>
                        <Typography sx={{ fontSize: '0.8rem', fontWeight: 700, color: pr.total > 0 ? st.text : theme.palette.ink.muted }}>
                          {pr.label}
                        </Typography>
                      </Box>
                      <Typography sx={{ fontFamily: '"Fraunces", serif', fontWeight: 800, fontSize: '1.6rem', lineHeight: 1, letterSpacing: '-0.02em', color: theme.palette.ink.strong }}>
                        {fmtNum(pr.total)}
                      </Typography>
                      <Typography sx={{ mt: 0.75, fontSize: '0.74rem', color: theme.palette.ink.body }}>
                        {fmtNum(pr.input)} in · {fmtNum(pr.output)} out
                      </Typography>
                      <Typography sx={{ mt: 0.25, fontSize: '0.74rem', color: theme.palette.ink.faint }}>
                        {pr.runs === 0 ? 'unused this window' : `${fmtNum(pr.runs)} run${pr.runs === 1 ? '' : 's'} · ${share}% of tokens`}
                      </Typography>
                      {pr.models.length > 0 && (
                        <Typography sx={{ mt: 1, fontSize: '0.68rem', fontFamily: '"JetBrains Mono", monospace', color: theme.palette.ink.faint, wordBreak: 'break-word' }}>
                          {pr.models.join(', ')}
                        </Typography>
                      )}
                    </Box>
                  );
                })}
              </Box>
            </Panel>
            </Box>

            {/* Agent tokens + trend */}
            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 3, mb: 3 }}>
              <Panel title="Tokens by agent">
                <BarList items={data.agents.map((a) => ({ label: a.label, value: a.total, sub: `${a.runs} runs` }))} />
                {data.agents.length > 0 && (
                  <Box sx={{ mt: 2.5, pt: 2, borderTop: `1px solid ${theme.palette.rule.soft}` }}>
                    {data.agents.map((a) => (
                      <Box key={a.agent} sx={{ display: 'flex', justifyContent: 'space-between', py: 0.5, fontSize: '0.8rem' }}>
                        <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted }}>{a.label}</Typography>
                        <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.body }}>
                          {fmtNum(a.input)} in · {fmtNum(a.output)} out · {a.avg_latency_ms >= 1000 ? (a.avg_latency_ms / 1000).toFixed(1) + 's' : Math.round(a.avg_latency_ms) + 'ms'} avg
                          {a.fallbacks > 0 && <Box component="span" sx={{ color: theme.palette.warm.main }}> · {a.fallbacks} fb</Box>}
                        </Typography>
                      </Box>
                    ))}
                  </Box>
                )}
              </Panel>
              <Panel title="Tokens per day">
                <TrendChart data={data.series.map((s) => ({ date: s.date.slice(5), value: s.tokens }))} label="tokens" />
              </Panel>
            </Box>

            {/* Topics + languages */}
            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1.4fr 1fr' }, gap: 3, mb: 3 }}>
              <Panel title="Top topics">
                <BarList items={data.top_topics.map((t) => ({ label: t.topic, value: t.tokens, sub: `${t.lessons}×` }))} emptyText="No topics yet." />
              </Panel>
              <Panel title="Languages">
                <BarList tone="amber" items={data.languages.map((l) => ({ label: cap(l.language), value: l.lessons }))} emptyText="No data yet." />
              </Panel>
            </Box>

            {/* Recent sessions */}
            <Panel title={`Recent sessions (last ${data.recent.length})`}>
              {data.recent.length === 0 ? (
                <Typography sx={{ fontSize: '0.88rem', color: theme.palette.ink.faint, py: 2 }}>No lessons yet.</Typography>
              ) : (
                <Box>
                  <Box sx={{ display: { xs: 'none', sm: 'grid' }, gridTemplateColumns: '1.8fr 0.7fr 0.65fr 0.8fr', px: 1, pb: 1, borderBottom: `1px solid ${theme.palette.rule.line}` }}>
                    {['Topic / agents', 'Language', 'Tokens · time', 'When'].map((h) => (
                      <Typography key={h} sx={{ fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase', color: theme.palette.ink.faint }}>
                        {h}
                      </Typography>
                    ))}
                  </Box>
                  {data.recent.map((r, i) => (
                    <Box
                      key={i}
                      sx={{
                        display: 'grid',
                        gridTemplateColumns: { xs: '1fr auto', sm: '1.8fr 0.7fr 0.65fr 0.8fr' },
                        alignItems: 'flex-start',
                        gap: 1,
                        px: 1,
                        py: 1.4,
                        borderBottom: `1px solid ${theme.palette.rule.soft}`,
                      }}
                    >
                      {/* Topic + per-agent pills */}
                      <Box>
                        <Typography sx={{ fontSize: '0.88rem', fontWeight: 600, color: theme.palette.ink.strong, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', mb: 0.6 }}>
                          {r.topic}
                        </Typography>
                        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                          {/* The screen recording when there is one; otherwise (MCP and A2A
                              lessons are never opened in a browser) the lesson itself. */}
                          {((r.request_id && replayByRequest[r.request_id]) || r.lesson_id) && (
                            <Box
                              component={RouterLink}
                              to={r.request_id && replayByRequest[r.request_id]
                                ? `/admin/replay/${replayByRequest[r.request_id]}`
                                : `/lesson/${r.lesson_id}`}
                              title={r.request_id && replayByRequest[r.request_id]
                                ? 'Watch the screen recording of this session'
                                : 'Play this lesson on the board (no screen recording: it was made outside the website)'}
                              sx={{
                                px: 0.85, py: 0.2, borderRadius: '5px',
                                background: 'rgba(225,124,52,0.1)', border: '1px solid rgba(225,124,52,0.3)',
                                fontSize: '0.68rem', fontWeight: 700, color: '#E17C34',
                                fontFamily: '"JetBrains Mono", monospace', lineHeight: 1.7,
                                whiteSpace: 'nowrap', textDecoration: 'none',
                                '&:hover': { background: 'rgba(225,124,52,0.18)' },
                              }}
                            >
                              ▶ Watch
                            </Box>
                          )}
                          {Object.entries(r.agents)
                            .sort(([, a], [, b]) => b.tokens - a.tokens)
                            .map(([agent, { tokens, latency_ms }]) => {
                              const pill = AGENT_PILL[agent] ?? { bg: 'rgba(100,100,100,0.08)', border: 'rgba(100,100,100,0.2)', text: '#555' };
                              const lat = latency_ms >= 1000 ? `${(latency_ms / 1000).toFixed(1)}s` : `${latency_ms}ms`;
                              return (
                                <Box
                                  key={agent}
                                  component="span"
                                  sx={{
                                    px: 0.85, py: 0.2,
                                    borderRadius: '5px',
                                    background: pill.bg,
                                    border: `1px solid ${pill.border}`,
                                    fontSize: '0.68rem', fontWeight: 700,
                                    color: pill.text,
                                    fontFamily: '"JetBrains Mono", monospace',
                                    lineHeight: 1.7,
                                    whiteSpace: 'nowrap',
                                  }}
                                >
                                  {AGENT_SHORT[agent] ?? agent} {fmtNum(tokens)} · {lat}
                                </Box>
                              );
                            })}
                        </Box>
                      </Box>

                      {/* Language */}
                      <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.82rem', color: theme.palette.ink.muted, pt: 0.3 }}>
                        {cap(r.language)}
                      </Typography>

                      {/* Total tokens + total latency */}
                      <Box sx={{ display: { xs: 'none', sm: 'flex' }, flexDirection: 'column', pt: 0.3 }}>
                        <Typography sx={{ fontSize: '0.82rem', fontWeight: 700, color: theme.palette.chalk.main, lineHeight: 1.4 }}>
                          {fmtNum(r.total)}
                        </Typography>
                        {r.total_latency_ms > 0 && (
                          <Typography sx={{ fontSize: '0.72rem', color: theme.palette.ink.muted, fontFamily: '"JetBrains Mono", monospace', lineHeight: 1.4 }}>
                            {r.total_latency_ms >= 1000 ? `${(r.total_latency_ms / 1000).toFixed(1)}s` : `${r.total_latency_ms}ms`} total
                          </Typography>
                        )}
                      </Box>

                      {/* When */}
                      <Typography sx={{ fontSize: '0.78rem', color: theme.palette.ink.faint, fontFamily: '"JetBrains Mono", monospace', textAlign: { xs: 'right', sm: 'left' }, pt: 0.3 }}>
                        {fmtTime(r.created_at)}
                      </Typography>
                    </Box>
                  ))}
                </Box>
              )}
            </Panel>

            {/* Session recordings */}
            <Box sx={{ mt: 3 }}>
              <Panel title={`Session recordings${replayStorage > 0 ? ` · ${fmtBytes(replayStorage)} stored` : ''}`}>
                {!replays || replays.length === 0 ? (
                  <Typography sx={{ fontSize: '0.88rem', color: theme.palette.ink.faint, py: 2 }}>
                    No recordings yet — every lesson delivered on the board is recorded automatically and appears here.
                  </Typography>
                ) : (
                  <Box>
                    <Box sx={{ display: { xs: 'none', sm: 'grid' }, gridTemplateColumns: '1.8fr 0.55fr 0.65fr 0.75fr 0.8fr 0.6fr', px: 1, pb: 1, borderBottom: `1px solid ${theme.palette.rule.line}` }}>
                      {['Topic / learner', 'Language', 'Length · size', 'Status', 'When', ''].map((h, i) => (
                        <Typography key={i} sx={{ fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase', color: theme.palette.ink.faint }}>
                          {h}
                        </Typography>
                      ))}
                    </Box>
                    {replays.map((r) => {
                      const pill = STATUS_PILL[r.status] ?? STATUS_PILL.recording;
                      return (
                        <Box
                          key={r.recording_id}
                          sx={{
                            display: 'grid',
                            gridTemplateColumns: { xs: '1fr auto', sm: '1.8fr 0.55fr 0.65fr 0.75fr 0.8fr 0.6fr' },
                            alignItems: 'center',
                            gap: 1, px: 1, py: 1.3,
                            borderBottom: `1px solid ${theme.palette.rule.soft}`,
                          }}
                        >
                          <Box sx={{ minWidth: 0 }}>
                            <Typography sx={{ fontSize: '0.88rem', fontWeight: 600, color: theme.palette.ink.strong, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                              {r.topic || '(untitled)'}
                            </Typography>
                            <Typography sx={{ fontSize: '0.72rem', color: theme.palette.ink.muted }}>
                              {r.learner_name || 'Learner'}
                              {typeof r.quiz_score === 'number' && (
                                <Box component="span" sx={{ ml: 1, color: r.quiz_score >= 70 ? '#059669' : '#B45309', fontWeight: 700 }}>
                                  {r.quiz_score}%
                                </Box>
                              )}
                            </Typography>
                          </Box>
                          <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.82rem', color: theme.palette.ink.muted }}>
                            {cap(r.language)}
                          </Typography>
                          <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.78rem', color: theme.palette.ink.body, fontFamily: '"JetBrains Mono", monospace' }}>
                            {fmtDur(r.duration)} · {fmtBytes(r.audio_bytes)}
                          </Typography>
                          <Box sx={{ display: { xs: 'none', sm: 'block' } }}>
                            <Box component="span" sx={{ px: 0.85, py: 0.25, borderRadius: '5px', background: pill.bg, border: `1px solid ${pill.border}`, fontSize: '0.68rem', fontWeight: 700, color: pill.text, fontFamily: '"JetBrains Mono", monospace', whiteSpace: 'nowrap' }}>
                              {pill.label}
                            </Box>
                          </Box>
                          <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.78rem', color: theme.palette.ink.faint, fontFamily: '"JetBrains Mono", monospace' }}>
                            {fmtTime(r.created_at)}
                          </Typography>
                          <Box
                            component={RouterLink}
                            to={`/admin/replay/${r.recording_id}`}
                            sx={{
                              justifySelf: { xs: 'end', sm: 'start' },
                              px: 1.5, py: 0.6, borderRadius: '999px',
                              background: theme.palette.chalk.tint,
                              border: `1px solid ${theme.palette.chalk.soft}`,
                              color: theme.palette.chalk.main,
                              fontSize: '0.75rem', fontWeight: 700,
                              fontFamily: '"IBM Plex Sans", sans-serif',
                              textDecoration: 'none', whiteSpace: 'nowrap',
                              '&:hover': { background: theme.palette.chalk.soft },
                            }}
                          >
                            ▶ Watch
                          </Box>
                        </Box>
                      );
                    })}
                  </Box>
                )}
              </Panel>
            </Box>

            {/* MCP submissions - lessons, quizzes and figures external AI clients wrote */}
            {adminToken && (
              <Box sx={{ mt: 3 }}>
                <Panel title="MCP lessons & figures">
                  <McpPanel token={adminToken} days={days} />
                </Panel>
              </Box>
            )}
            {adminToken && (
              <Box sx={{ mt: 3 }}>
                <Panel title="MCP connection tokens">
                  <McpTokensPanel token={adminToken} />
                </Panel>
              </Box>
            )}

            {/* Glyph library - the art the board taught itself to draw */}
            {glyphs && glyphs.glyphs.length > 0 && (
              <Box sx={{ mt: 3 }}>
                <Panel title={`Glyph library · ${glyphs.counts.ready ?? 0} serving`}>
                  <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted, mb: 2, lineHeight: 1.6 }}>
                    Diagrams a lesson asked for that the board could not draw. Each one is drawn once
                    in the background, checked by a vision critic, then stored and served to every
                    later lesson on the topic &mdash; so it costs tokens exactly once.
                    {' '}
                    <Box component="span" sx={{ fontFamily: '"JetBrains Mono", monospace', fontSize: '0.75rem', color: theme.palette.ink.faint }}>
                      {glyphs.synthesis_enabled
                        ? `synthesis on · ${glyphs.runs_today}/${glyphs.daily_limit} runs today · ${glyphs.auto_publish ? 'auto-publishing' : 'held for review'}`
                        : 'synthesis off · demand is still being recorded'}
                    </Box>
                  </Typography>
                  <Box sx={{ display: { xs: 'none', sm: 'grid' }, gridTemplateColumns: '1.6fr 0.8fr 0.5fr 1.1fr 0.7fr 0.9fr', px: 1, pb: 1, borderBottom: `1px solid ${theme.palette.rule.line}` }}>
                    {['Glyph', 'Status', 'Asks', 'Last wanted for', 'When', ''].map((h, i) => (
                      <Typography key={i} sx={{ fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase', color: theme.palette.ink.faint }}>
                        {h}
                      </Typography>
                    ))}
                  </Box>
                  {glyphs.glyphs.map((g) => {
                    const pill = GLYPH_PILL[g.status] ?? GLYPH_PILL.requested;
                    const busy = busyGlyph === g.name;
                    return (
                      <Box
                        key={g.name}
                        sx={{
                          display: 'grid',
                          gridTemplateColumns: { xs: '1fr auto', sm: '1.6fr 0.8fr 0.5fr 1.1fr 0.7fr 0.9fr' },
                          alignItems: 'center',
                          gap: 1, px: 1, py: 1.3,
                          borderBottom: `1px solid ${theme.palette.rule.soft}`,
                          opacity: busy ? 0.5 : 1,
                        }}
                      >
                        <Box sx={{ minWidth: 0 }}>
                          <Typography sx={{ fontSize: '0.85rem', fontWeight: 600, color: theme.palette.ink.strong, fontFamily: '"JetBrains Mono", monospace', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {g.name}
                          </Typography>
                          <Typography sx={{ fontSize: '0.72rem', color: theme.palette.ink.muted, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {g.title || g.subject || '—'}
                            {g.votes && <Box component="span" sx={{ ml: 0.8, color: '#059669' }}>critic {g.votes}</Box>}
                            {g.status === 'rejected' && g.reason && (
                              <Box component="span" sx={{ ml: 0.8, color: theme.palette.ink.faint }}>· {g.reason}</Box>
                            )}
                            {/* A wanted row with failed runs behind it looks
                                identical to one that was never tried. It is
                                not: it is on its way to being retired. */}
                            {g.status !== 'rejected' && !!g.errors && (
                              <Box component="span" sx={{ ml: 0.8, color: '#B45309' }}>
                                · {g.errors} failed run{g.errors > 1 ? 's' : ''}
                              </Box>
                            )}
                          </Typography>
                        </Box>
                        <Box sx={{ display: { xs: 'none', sm: 'block' } }}>
                          <Box component="span" sx={{ px: 0.85, py: 0.25, borderRadius: '5px', background: pill.bg, border: `1px solid ${pill.border}`, fontSize: '0.68rem', fontWeight: 700, color: pill.text, fontFamily: '"JetBrains Mono", monospace', whiteSpace: 'nowrap' }}>
                            {pill.label}
                          </Box>
                        </Box>
                        <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.8rem', color: theme.palette.ink.body, fontFamily: '"JetBrains Mono", monospace' }}>
                          {fmtNum(g.requests ?? 0)}
                        </Typography>
                        <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.78rem', color: theme.palette.ink.muted, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {g.last_topic || '—'}
                        </Typography>
                        <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.78rem', color: theme.palette.ink.faint, fontFamily: '"JetBrains Mono", monospace' }}>
                          {g.drawn_at || g.last_wanted_at ? fmtTime((g.drawn_at || g.last_wanted_at)!) : '—'}
                        </Typography>
                        <Box sx={{ display: 'flex', gap: 0.8, justifySelf: { xs: 'end', sm: 'start' } }}>
                          {/* `review` is the only state with a decision to make.
                              `ready` still gets a pull - that is the undo for a
                              picture that turned out to be wrong on the board. */}
                          {g.status === 'review' && (
                            <GlyphButton onClick={() => glyphAction(g.name, 'approve')} disabled={busy} tone="go">
                              Publish
                            </GlyphButton>
                          )}
                          {(g.status === 'review' || g.status === 'ready') && (
                            <GlyphButton onClick={() => glyphAction(g.name, 'reject')} disabled={busy} tone="stop">
                              Pull
                            </GlyphButton>
                          )}
                        </Box>
                      </Box>
                    );
                  })}
                </Panel>
              </Box>
            )}
          </>
        )}
      </Container>
    </Box>
  );
}

function GlyphButton({ onClick, disabled, tone, children }: {
  onClick: () => void; disabled: boolean; tone: 'go' | 'stop'; children: ReactNode;
}) {
  const theme = useTheme();
  const go = tone === 'go';
  return (
    <Box
      component="button"
      onClick={onClick}
      disabled={disabled}
      sx={{
        px: 1.3, py: 0.5, borderRadius: '999px', cursor: disabled ? 'default' : 'pointer',
        background: go ? 'rgba(16,185,129,0.08)' : 'transparent',
        border: `1px solid ${go ? 'rgba(16,185,129,0.3)' : theme.palette.rule.line}`,
        color: go ? '#059669' : theme.palette.ink.muted,
        fontSize: '0.72rem', fontWeight: 700, fontFamily: '"IBM Plex Sans", sans-serif',
        whiteSpace: 'nowrap',
        '&:hover:not(:disabled)': { background: go ? 'rgba(16,185,129,0.16)' : theme.palette.rule.soft },
      }}
    >
      {children}
    </Box>
  );
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  const theme = useTheme();
  return (
    <Box
      sx={{
        p: { xs: 2.5, md: 3 },
        borderRadius: '18px',
        background: theme.palette.paper.raised,
        border: `1px solid ${theme.palette.rule.line}`,
        boxShadow: '0 1px 2px rgba(15,23,42,0.04)',
      }}
    >
      <Typography sx={{ fontFamily: '"Fraunces", serif', fontWeight: 600, fontSize: '1.1rem', color: theme.palette.ink.strong, mb: 2.5 }}>
        {title}
      </Typography>
      {children}
    </Box>
  );
}

function Gate({ icon, title, body, action }: { icon: string; title: string; body: string; action: ReactNode }) {
  const theme = useTheme();
  return (
    <Box sx={{ display: 'flex', justifyContent: 'center', py: { xs: 8, md: 12 } }}>
      <Box sx={{ maxWidth: 440, textAlign: 'center', p: { xs: 4, md: 5 }, borderRadius: '20px', background: theme.palette.paper.raised, border: `1px solid ${theme.palette.rule.line}`, boxShadow: '0 16px 40px rgba(15,23,42,0.07)' }}>
        <Box sx={{ width: 56, height: 56, mx: 'auto', mb: 2.5, borderRadius: '15px', background: theme.palette.chalk.tint, border: `1px solid ${theme.palette.chalk.soft}`, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <span className="material-symbols-outlined" style={{ fontSize: 28, color: theme.palette.chalk.main }}>{icon}</span>
        </Box>
        <Typography sx={{ fontFamily: '"Fraunces", serif', fontWeight: 700, fontSize: '1.4rem', color: theme.palette.ink.strong, mb: 1 }}>
          {title}
        </Typography>
        <Typography sx={{ fontSize: '0.95rem', lineHeight: 1.6, color: theme.palette.ink.body, mb: 3 }}>
          {body}
        </Typography>
        {action}
      </Box>
    </Box>
  );
}
