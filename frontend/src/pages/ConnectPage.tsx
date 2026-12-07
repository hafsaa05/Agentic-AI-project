import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ChangeEvent, KeyboardEvent, ReactNode } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import Box from '@mui/material/Box';
import Container from '@mui/material/Container';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import { toast } from 'sonner';
import MarketingShell from '../components/layout/MarketingShell';
import MarketingNavbar from '../components/layout/MarketingNavbar';
import MarketingFooter from '../components/layout/MarketingFooter';
import Button from '../components/ui/Button';
import { useAuth } from '../contexts/AuthContext';
import { API_BASE, apiUrl } from '../config/api';
import { clientConfigs, mcpUrl } from '../connect/clientConfigs';
import type { ClientId } from '../connect/clientConfigs';
import { fmtTime } from '../components/admin/format';

/* "Connect your AI": a signed-in user makes a personal MCP token and gets
   ready-to-paste setup for Claude Code, Claude Desktop, Cursor, VS Code, Codex
   and Gemini CLI. Their AI then writes Sir Jee lessons on its own credits. */

interface TokenRow {
  token_id: string;
  name: string;
  hint: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

interface MyLesson {
  entry_id: string;
  created_at: string;
  outcome: string;
  topic?: string;
  title?: string;
  lesson_id: string;
  scenes?: number;
  diagrams?: number;
  client?: { name?: string };
}

interface Info {
  http_enabled: boolean;
  max_tokens: number;
  trace_limit_per_minute: number;
}

function copy(text: string, what: string) {
  navigator.clipboard?.writeText(text)
    .then(() => toast.success(`${what} copied`))
    .catch(() => toast.error('Copy failed; select the text and copy it by hand'));
}

function Card({ step, title, children }: { step?: string; title: string; children: ReactNode }) {
  const theme = useTheme();
  return (
    <Box sx={{ p: { xs: 2.5, md: 3.5 }, mb: 3, borderRadius: '18px', background: theme.palette.paper.raised, border: `1px solid ${theme.palette.rule.line}`, boxShadow: '0 1px 2px rgba(15,23,42,0.04)' }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.2, mb: 2 }}>
        {step && (
          <Box sx={{ width: 28, height: 28, borderRadius: '50%', background: theme.palette.chalk.tint, border: `1px solid ${theme.palette.chalk.soft}`, color: theme.palette.chalk.main, display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: '0.85rem', flexShrink: 0 }}>
            {step}
          </Box>
        )}
        <Typography sx={{ fontFamily: '"Fraunces", serif', fontWeight: 600, fontSize: '1.15rem', color: theme.palette.ink.strong }}>
          {title}
        </Typography>
      </Box>
      {children}
    </Box>
  );
}

function Code({ text, label }: { text: string; label: string }) {
  return (
    <Box sx={{ position: 'relative' }}>
      <Box component="pre" data-testid="connect-snippet" sx={{ m: 0, p: 2, pr: 10, borderRadius: '12px', background: '#1C1815', color: '#F6EEE2', fontSize: '0.78rem', lineHeight: 1.55, fontFamily: '"JetBrains Mono", monospace', whiteSpace: 'pre-wrap', wordBreak: 'break-all', overflowX: 'auto' }}>
        {text}
      </Box>
      <Box
        component="button"
        type="button"
        onClick={() => copy(text, label)}
        sx={{ position: 'absolute', top: 10, right: 10, px: 1.3, py: 0.5, borderRadius: '999px', border: '1px solid rgba(246,238,226,0.3)', background: 'rgba(246,238,226,0.08)', color: '#F6EEE2', fontSize: '0.72rem', fontWeight: 700, cursor: 'pointer', fontFamily: '"IBM Plex Sans", sans-serif', '&:hover': { background: 'rgba(246,238,226,0.16)' } }}
      >
        Copy
      </Box>
    </Box>
  );
}

export default function ConnectPage() {
  const theme = useTheme();
  const { user, logout } = useAuth();
  const [expired, setExpired] = useState(false);
  const [tokens, setTokens] = useState<TokenRow[] | null>(null);
  const [info, setInfo] = useState<Info | null>(null);
  const [name, setName] = useState('');
  const [fresh, setFresh] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [client, setClient] = useState<ClientId>('claude-code');
  const [checkInput, setCheckInput] = useState('');
  const [checkResult, setCheckResult] = useState<'ok' | 'bad' | null>(null);
  const [loadError, setLoadError] = useState('');
  const [lessons, setLessons] = useState<MyLesson[] | null>(null);

  const url = useMemo(() => mcpUrl(API_BASE, window.location.origin), []);
  const configs = useMemo(() => clientConfigs(url, fresh), [url, fresh]);
  const chosen = configs.find((c) => c.id === client) ?? configs[0];
  const auth = useMemo(() => (user ? { Authorization: `Bearer ${user.token}` } : undefined), [user]);

  const load = useCallback(() => {
    if (!auth) return;
    fetch(apiUrl('/api/mcp/tokens'), { headers: auth })
      .then(async (r) => {
        if (r.status === 401) setExpired(true);
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`);
        return r.json();
      })
      .then((d: { tokens: TokenRow[] }) => { setTokens(d.tokens); setLoadError(''); })
      .catch((e: Error) => setLoadError(e.message));
  }, [auth]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!auth) return;
    fetch(apiUrl('/api/mcp/my-lessons'), { headers: auth })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d: { lessons: MyLesson[] }) => setLessons(d.lessons))
      .catch(() => setLessons([]));
  }, [auth]);
  useEffect(() => {
    fetch(apiUrl('/api/mcp/info')).then((r) => (r.ok ? r.json() : null)).then(setInfo).catch(() => {});
  }, []);

  const create = () => {
    if (!auth || busy) return;
    setBusy(true);
    fetch(apiUrl('/api/mcp/tokens'), {
      method: 'POST',
      headers: { ...auth, 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: name.trim() || chosen.label }),
    })
      .then(async (r) => {
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
        setFresh(d.token);
        setCheckInput(d.token);
        setName('');
        toast.success('Token created. Copy it now: it is shown only once.');
        load();
      })
      .catch((e: Error) => toast.error(e.message))
      .finally(() => setBusy(false));
  };

  const revoke = (row: TokenRow) => {
    if (!auth) return;
    fetch(apiUrl(`/api/mcp/tokens/${encodeURIComponent(row.token_id)}`), { method: 'DELETE', headers: auth })
      .then(async (r) => {
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`);
        toast.success(`Revoked "${row.name}". Clients using it stop working now.`);
        if (fresh && row.hint.endsWith(fresh.slice(-4))) setFresh(null);
        load();
      })
      .catch((e: Error) => toast.error(e.message));
  };

  const check = () => {
    const token = checkInput.trim();
    if (!token) return;
    fetch(apiUrl('/api/mcp/whoami'), { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => setCheckResult(r.ok ? 'ok' : 'bad'))
      .catch(() => setCheckResult('bad'));
  };

  const body = { fontSize: '0.92rem', color: theme.palette.ink.body, lineHeight: 1.65 };
  const active = (tokens ?? []).filter((t) => !t.revoked_at);
  const inputSx = { flex: '1 1 220px', minWidth: 0, px: 1.5, py: 1, borderRadius: '10px', border: `1px solid ${theme.palette.rule.line}`, background: theme.palette.paper.base, color: theme.palette.ink.strong, fontSize: '0.9rem', fontFamily: '"IBM Plex Sans", sans-serif' };

  return (
    <MarketingShell>
      <MarketingNavbar />
      <Container maxWidth="md" sx={{ py: { xs: 5, md: 8 }, flex: 1 }}>
        <Typography component="h1" sx={{ fontFamily: '"Fraunces", serif', fontWeight: 700, fontSize: { xs: '2rem', md: '2.6rem' }, color: theme.palette.ink.strong, mb: 1.5, lineHeight: 1.15 }}>
          Connect your AI to Sir Jee
        </Typography>
        <Typography sx={{ ...body, mb: 4, maxWidth: 640 }}>
          Use Sir Jee from Claude, Cursor, VS Code, Codex or Gemini. Your AI writes the whiteboard lessons,
          quizzes and moving diagrams with <b>its own</b> model, Sir Jee checks and stores them, and you watch
          them on the board. Every lesson it makes is listed at the bottom of this page.
        </Typography>

        {user && expired ? (
          <Card title="Sign in again">
            <Typography sx={{ ...body, mb: 2.5 }}>
              Your sign-in has expired. Sign in again to manage your connections; tokens you already made keep working.
            </Typography>
            <Button component={RouterLink} to="/auth?next=/connect" onClick={() => logout()} variant="accent" size="md">
              Sign in again
            </Button>
          </Card>
        ) : !user ? (
          <Card title="Sign in first">
            <Typography sx={{ ...body, mb: 2.5 }}>
              A connection token belongs to your account, so lessons your AI makes are saved to you.
            </Typography>
            <Button component={RouterLink} to="/auth?next=/connect" variant="accent" size="md">
              Sign in to connect
            </Button>
          </Card>
        ) : (
          <>
            {info && !info.http_enabled && (
              <Typography sx={{ ...body, color: '#B45309', mb: 3 }}>
                Remote connections are switched off on this server right now. Tokens still work once it is back on.
              </Typography>
            )}

            <Card step="1" title="Create a connection token">
              <Typography sx={{ ...body, mb: 2 }}>
                One token per AI client is best: you can revoke each on its own. You can have
                up to {info?.max_tokens ?? 10} at a time.
              </Typography>
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.2 }}>
                <Box
                  component="input"
                  value={name}
                  onChange={(e: ChangeEvent<HTMLInputElement>) => setName(e.target.value)}
                  onKeyDown={(e: KeyboardEvent) => { if (e.key === 'Enter') create(); }}
                  placeholder={`Name it, e.g. "${chosen.label} on my laptop"`}
                  aria-label="Token name"
                  maxLength={60}
                  sx={inputSx}
                />
                <Button onClick={create} disabled={busy} variant="accent" size="md" data-testid="create-token">
                  {busy ? 'Creating…' : 'Create token'}
                </Button>
              </Box>
              {fresh && (
                <Box data-testid="fresh-token" sx={{ mt: 2.5, p: 2, borderRadius: '12px', background: 'rgba(245,158,11,0.08)', border: '1px solid rgba(245,158,11,0.3)' }}>
                  <Typography sx={{ fontSize: '0.85rem', fontWeight: 700, color: '#B45309', mb: 1 }}>
                    Copy this token now. It is shown only once and works like a password: anyone holding it can use Sir Jee as you.
                  </Typography>
                  <Code text={fresh} label="Token" />
                </Box>
              )}
            </Card>

            <Card step="2" title="Add Sir Jee to your AI client">
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.8, mb: 2 }} role="tablist">
                {configs.map((c) => (
                  <Box
                    key={c.id}
                    component="button"
                    type="button"
                    role="tab"
                    aria-selected={c.id === client}
                    onClick={() => setClient(c.id)}
                    sx={{
                      px: 1.6, py: 0.7, borderRadius: '999px', cursor: 'pointer',
                      border: `1px solid ${c.id === client ? theme.palette.chalk.soft : theme.palette.rule.line}`,
                      background: c.id === client ? theme.palette.chalk.tint : 'transparent',
                      color: c.id === client ? theme.palette.chalk.main : theme.palette.ink.body,
                      fontWeight: 700, fontSize: '0.8rem', fontFamily: '"IBM Plex Sans", sans-serif',
                    }}
                  >
                    {c.label}
                  </Box>
                ))}
              </Box>
              <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted, mb: 1 }}>{chosen.where}</Typography>
              <Code text={chosen.snippet} label={`${chosen.label} setup`} />
              {chosen.note && <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted, mt: 1 }}>{chosen.note}</Typography>}
              {!fresh && (
                <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted, mt: 1 }}>
                  Create a token above and it is filled in here for you; otherwise replace <code>&lt;your token&gt;</code>.
                </Typography>
              )}
              <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted, mt: 1.5 }}>
                Server address: <code>{url}</code>
              </Typography>
            </Card>

            <Card step="3" title="Ask your AI for a lesson">
              <Typography sx={body}>
                Try: <i>&ldquo;Use Sir Jee to make a short lesson on how a bicycle pump works, with a moving diagram,
                and give me the board link.&rdquo;</i> Your AI reads Sir Jee&rsquo;s brief, writes the lesson, checks its
                figures with Sir Jee, and gets back a link to watch it.
              </Typography>
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.2, mt: 2.5, alignItems: 'center' }}>
                <Box
                  component="input"
                  value={checkInput}
                  onChange={(e: ChangeEvent<HTMLInputElement>) => { setCheckInput(e.target.value); setCheckResult(null); }}
                  placeholder="Paste a token to check it"
                  aria-label="Token to check"
                  type="password"
                  sx={inputSx}
                />
                <Button onClick={check} variant="secondary" size="md">Check token</Button>
                {checkResult === 'ok' && <Typography data-testid="check-ok" sx={{ color: '#059669', fontWeight: 700, fontSize: '0.85rem' }}>Valid: ready to use</Typography>}
                {checkResult === 'bad' && <Typography data-testid="check-bad" sx={{ color: '#DC2626', fontWeight: 700, fontSize: '0.85rem' }}>Not valid (revoked or mistyped)</Typography>}
              </Box>
            </Card>

            <Card title={`Your tokens · ${active.length} active`}>
              {loadError && <Typography sx={{ ...body, color: '#DC2626' }}>{loadError}</Typography>}
              {!loadError && tokens === null && <Typography sx={body}>Loading…</Typography>}
              {tokens && tokens.length === 0 && <Typography sx={body}>No tokens yet.</Typography>}
              {tokens && tokens.map((t) => (
                <Box key={t.token_id} data-testid="token-row" sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr auto', sm: '1.4fr 1.3fr 1fr auto' }, gap: 1, alignItems: 'center', py: 1.3, borderBottom: `1px solid ${theme.palette.rule.soft}`, opacity: t.revoked_at ? 0.55 : 1 }}>
                  <Box sx={{ minWidth: 0 }}>
                    <Typography sx={{ fontWeight: 600, fontSize: '0.9rem', color: theme.palette.ink.strong, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.name}</Typography>
                    <Typography sx={{ fontSize: '0.75rem', color: theme.palette.ink.faint, fontFamily: '"JetBrains Mono", monospace' }}>{t.hint}</Typography>
                  </Box>
                  <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.78rem', color: theme.palette.ink.muted }}>
                    Created {fmtTime(t.created_at)}
                  </Typography>
                  <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.78rem', color: theme.palette.ink.muted }}>
                    {t.revoked_at ? `Revoked ${fmtTime(t.revoked_at)}` : t.last_used_at ? `Used ${fmtTime(t.last_used_at)}` : 'Never used'}
                  </Typography>
                  {!t.revoked_at ? (
                    <Box component="button" type="button" onClick={() => revoke(t)}
                      sx={{ px: 1.4, py: 0.5, borderRadius: '999px', border: `1px solid ${theme.palette.rule.line}`, background: 'transparent', color: theme.palette.ink.muted, fontSize: '0.75rem', fontWeight: 700, cursor: 'pointer', '&:hover': { color: '#DC2626', borderColor: 'rgba(220,38,38,0.4)' } }}>
                      Revoke
                    </Box>
                  ) : <Box />}
                </Box>
              ))}
              {info && (
                <Typography sx={{ fontSize: '0.78rem', color: theme.palette.ink.faint, mt: 2 }}>
                  Limit: {info.trace_limit_per_minute} calls a minute per token. Revoking stops a client at once.
                </Typography>
              )}
            </Card>

            <Card title={`Lessons your AI made${lessons && lessons.length ? ` · ${lessons.length}` : ''}`}>
              {lessons === null && <Typography sx={body}>Loading…</Typography>}
              {lessons && lessons.length === 0 && (
                <Typography sx={body}>None yet. Once your AI submits a lesson, it appears here with a link to watch it.</Typography>
              )}
              {lessons && lessons.map((l) => (
                <Box key={l.entry_id} data-testid="my-lesson" sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr auto', sm: '2fr 1fr 1fr auto' }, gap: 1, alignItems: 'center', py: 1.2, borderBottom: `1px solid ${theme.palette.rule.soft}` }}>
                  <Box sx={{ minWidth: 0 }}>
                    <Typography sx={{ fontWeight: 600, fontSize: '0.9rem', color: theme.palette.ink.strong, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{l.title || l.topic}</Typography>
                    <Typography sx={{ fontSize: '0.75rem', color: theme.palette.ink.muted, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {l.topic}{l.client?.name ? ` · via ${l.client.name}` : ''}{l.outcome === 'kept' ? ' · an earlier version was kept' : ''}
                    </Typography>
                  </Box>
                  <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.78rem', color: theme.palette.ink.muted }}>
                    {l.scenes ?? 0} scene{l.scenes === 1 ? '' : 's'} · {l.diagrams ?? 0} figure{l.diagrams === 1 ? '' : 's'}
                  </Typography>
                  <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.78rem', color: theme.palette.ink.muted }}>{fmtTime(l.created_at)}</Typography>
                  <Button component={RouterLink} to={`/lesson/${encodeURIComponent(l.lesson_id)}`} variant="secondary" size="md">Watch</Button>
                </Box>
              ))}
            </Card>
          </>
        )}
      </Container>
      <MarketingFooter />
    </MarketingShell>
  );
}
