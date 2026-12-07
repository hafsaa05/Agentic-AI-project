import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ChangeEvent, ReactNode } from 'react';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import { apiUrl } from '../../config/api';
import { fmtNum, fmtTime } from './format';
import { FILTERS, filterEntries, needsAttention } from './mcpLog';
import type { Filter, McpEntry, McpFull, McpLog } from './mcpLog';

/* What MCP clients (Claude Code, Codex, any agent) handed Sir Jee: lessons,
   quizzes and figure checks, whatever became of them. The lesson cache only
   holds the winners; this log also shows the rejected, kept and anonymous
   ones, which is where client models go wrong and what to improve next. */

type Tone = { bg: string; border: string; text: string };
const GOOD: Tone = { bg: 'rgba(16,185,129,0.08)', border: 'rgba(16,185,129,0.25)', text: '#059669' };
const WARN: Tone = { bg: 'rgba(245,158,11,0.1)', border: 'rgba(245,158,11,0.28)', text: '#B45309' };
const BAD: Tone = { bg: 'rgba(239,68,68,0.08)', border: 'rgba(239,68,68,0.25)', text: '#DC2626' };
const INFO: Tone = { bg: 'rgba(59,130,246,0.08)', border: 'rgba(59,130,246,0.25)', text: '#2563EB' };
const GREY: Tone = { bg: 'rgba(148,163,184,0.12)', border: 'rgba(148,163,184,0.3)', text: '#64748B' };

const OUTCOME_TONE: Record<string, Tone> = {
  stored: GOOD, replaced: GOOD, usable: GOOD, ready: GOOD,
  kept: INFO, anonymous: GREY, not_stored: WARN,
  rejected: BAD, unusable: BAD,
};
const OUTCOME_LABEL: Record<string, string> = {
  stored: 'Stored', replaced: 'Replaced', kept: 'Kept old', anonymous: 'Anonymous',
  not_stored: 'Store down', rejected: 'Rejected', usable: 'Usable', unusable: 'Unusable', ready: 'Ready',
};
const TOOL_LABEL: Record<string, string> = {
  submit_lesson: 'Lesson', check_figure: 'Figure check', submit_quiz: 'Quiz',
};
const VERDICT_TONE: Record<string, Tone> = { good: GOOD, needs_work: WARN, resolved: GREY };
const VERDICT_LABEL: Record<string, string> = { good: 'Good', needs_work: 'Needs work', resolved: 'Resolved' };

function Pill({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <Box component="span" sx={{ px: 0.85, py: 0.25, borderRadius: '5px', background: tone.bg, border: `1px solid ${tone.border}`, fontSize: '0.68rem', fontWeight: 700, color: tone.text, fontFamily: '"JetBrains Mono", monospace', whiteSpace: 'nowrap' }}>
      {children}
    </Box>
  );
}

function SmallButton({ onClick, disabled, active, children }: {
  onClick: () => void; disabled?: boolean; active?: boolean; children: ReactNode;
}) {
  const theme = useTheme();
  return (
    <Box
      component="button"
      type="button"
      onClick={onClick}
      disabled={disabled}
      sx={{
        px: 1.3, py: 0.5, borderRadius: '999px', cursor: disabled ? 'default' : 'pointer',
        background: active ? theme.palette.chalk.tint : 'transparent',
        border: `1px solid ${active ? theme.palette.chalk.soft : theme.palette.rule.line}`,
        color: active ? theme.palette.chalk.main : theme.palette.ink.muted,
        fontSize: '0.72rem', fontWeight: 700, fontFamily: '"IBM Plex Sans", sans-serif', whiteSpace: 'nowrap',
        opacity: disabled ? 0.5 : 1,
        '&:hover:not(:disabled)': { background: theme.palette.rule.soft },
      }}
    >
      {children}
    </Box>
  );
}

function JsonBlock({ label, value }: { label: string; value: unknown }) {
  const theme = useTheme();
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const text = useMemo(() => JSON.stringify(value, null, 2), [value]);
  if (value === undefined || value === null) return null;
  return (
    <Box sx={{ mt: 1.2 }}>
      <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
        <SmallButton onClick={() => setOpen((o) => !o)} active={open}>
          {open ? 'Hide' : 'Show'} {label} ({fmtNum(text.length)} chars)
        </SmallButton>
        <SmallButton onClick={() => {
          navigator.clipboard?.writeText(text).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); }).catch(() => {});
        }}>
          {copied ? 'Copied' : 'Copy JSON'}
        </SmallButton>
      </Box>
      {open && (
        <Box component="pre" sx={{ mt: 1, p: 1.5, maxHeight: 420, overflow: 'auto', borderRadius: '10px', background: theme.palette.rule.soft, fontSize: '0.72rem', lineHeight: 1.5, fontFamily: '"JetBrains Mono", monospace', color: theme.palette.ink.body, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
          {text}
        </Box>
      )}
    </Box>
  );
}

function Detail({ entry, token, onReviewed }: { entry: McpEntry; token: string; onReviewed: (e: McpEntry) => void }) {
  const theme = useTheme();
  const [full, setFull] = useState<McpFull | null>(null);
  const [failed, setFailed] = useState(false);
  const [note, setNote] = useState(entry.review?.note ?? '');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let live = true;
    fetch(apiUrl(`/api/admin/mcp/${encodeURIComponent(entry.entry_id)}`), { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((doc: McpFull) => { if (live) setFull(doc); })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [entry.entry_id, token]);

  const review = (verdict: string) => {
    setSaving(true);
    fetch(apiUrl(`/api/admin/mcp/${encodeURIComponent(entry.entry_id)}/review`), {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ verdict, note }),
    })
      .then((r) => { if (r.ok) onReviewed({ ...entry, review: { verdict, note, at: new Date().toISOString() } }); })
      .catch(() => {})
      .finally(() => setSaving(false));
  };

  const muted = { fontSize: '0.78rem', color: theme.palette.ink.muted, lineHeight: 1.6 };
  const doc = full ?? entry;
  const list = (title: string, items?: string[]) => (items && items.length > 0 ? (
    <Box sx={{ mt: 1.2 }}>
      <Typography sx={{ fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase', color: theme.palette.ink.faint }}>{title}</Typography>
      <Box component="ul" sx={{ m: 0, pl: 2.5 }}>
        {items.map((n, i) => <Typography component="li" key={i} sx={muted}>{n}</Typography>)}
      </Box>
    </Box>
  ) : null);

  return (
    <Box sx={{ px: 1.5, py: 1.5, mb: 1, borderRadius: '12px', background: theme.palette.paper.raised, border: `1px dashed ${theme.palette.rule.line}` }} data-testid="mcp-detail">
      <Typography sx={muted}>
        {doc.client?.name ? `${doc.client.name}${doc.client.version ? ` ${doc.client.version}` : ''}` : 'unknown client'}
        {' · '}{doc.transport ?? '—'}{doc.user ? ` · ${doc.user}` : ''}
        {doc.settings && <> · {Object.entries(doc.settings).map(([k, v]) => `${k}=${String(v)}`).join(' ')}</>}
      </Typography>
      {doc.error && <Typography sx={{ ...muted, color: '#DC2626', mt: 1 }}>{doc.error}</Typography>}
      {list('Validator notes', doc.notes)}
      {list('Figure problems', doc.problems)}
      {doc.dropped?.length ? <Typography sx={{ ...muted, color: '#B45309', mt: 1 }}>Too large to keep: {doc.dropped.join(', ')}</Typography> : null}
      {failed && <Typography sx={{ ...muted, mt: 1 }}>Could not load the full entry.</Typography>}
      {!full && !failed && <Typography sx={{ ...muted, mt: 1 }}>Loading the full entry…</Typography>}
      {full && (
        <>
          <JsonBlock label="lesson as sent" value={full.submitted} />
          <JsonBlock label="lesson as stored" value={full.lesson} />
          <JsonBlock label="figure spec" value={full.spec} />
          <JsonBlock label="quiz questions" value={full.questions} />
        </>
      )}
      <Box sx={{ mt: 1.8, display: 'flex', flexWrap: 'wrap', gap: 0.8, alignItems: 'center' }}>
        <Box
          component="input"
          value={note}
          onChange={(e: ChangeEvent<HTMLInputElement>) => setNote(e.target.value)}
          placeholder="Note for the fix (optional)"
          aria-label="Review note"
          sx={{ flex: '1 1 220px', minWidth: 0, px: 1.2, py: 0.7, borderRadius: '8px', border: `1px solid ${theme.palette.rule.line}`, background: 'transparent', color: theme.palette.ink.body, fontSize: '0.8rem', fontFamily: '"IBM Plex Sans", sans-serif' }}
        />
        {(['good', 'needs_work', 'resolved'] as const).map((v) => (
          <SmallButton key={v} onClick={() => review(v)} disabled={saving} active={entry.review?.verdict === v}>
            {VERDICT_LABEL[v]}
          </SmallButton>
        ))}
      </Box>
    </Box>
  );
}

export default function McpPanel({ token, days }: { token: string; days: number }) {
  const theme = useTheme();
  const [log, setLog] = useState<McpLog | null>(null);
  const [failed, setFailed] = useState(false);
  const [filter, setFilter] = useState<Filter>('attention');
  const [openId, setOpenId] = useState<string | null>(null);

  const load = useCallback(() => {
    fetch(apiUrl(`/api/admin/mcp?days=${days}`), { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((l: McpLog) => { setLog(l); setFailed(false); })
      .catch(() => setFailed(true));
  }, [token, days]);

  useEffect(() => { load(); }, [load]);

  const rows = useMemo(() => filterEntries(log?.entries ?? [], filter), [log, filter]);
  const attention = useMemo(() => (log?.entries ?? []).filter(needsAttention).length, [log]);

  const onReviewed = (updated: McpEntry) => setLog((l) => l && {
    ...l, entries: l.entries.map((e) => (e.entry_id === updated.entry_id ? updated : e)),
  });

  if (failed) {
    return <Typography sx={{ fontSize: '0.85rem', color: theme.palette.ink.muted }}>The MCP log could not be loaded.</Typography>;
  }
  if (!log) {
    return <Typography sx={{ fontSize: '0.85rem', color: theme.palette.ink.muted }}>Loading the MCP log…</Typography>;
  }

  const total = log.entries.length;
  const faint = { fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase' as const, color: theme.palette.ink.faint };

  return (
    <Box data-testid="mcp-panel">
      <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted, mb: 2, lineHeight: 1.6 }}>
        Everything external AI clients sent through the MCP server in the last {log.range_days} days &mdash;
        lessons, quizzes and figure checks written on <em>their</em> credits, including the ones the
        validators rejected or that lost to an already-stored lesson. Open a row to see exactly what the
        model sent, what Sir Jee repaired, and mark it for a fix.
      </Typography>

      {total === 0 ? (
        <Typography sx={{ fontSize: '0.85rem', color: theme.palette.ink.muted }}>No MCP submissions in this window yet.</Typography>
      ) : (
        <>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr 1.4fr' }, gap: 2, mb: 2.5 }}>
            <Box>
              <Typography sx={faint}>Outcomes</Typography>
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.7, mt: 0.8 }}>
                {Object.entries(log.outcomes).sort((a, b) => b[1] - a[1]).map(([k, n]) => {
                  const [tool, outcome] = k.split(':');
                  return (
                    <Pill key={k} tone={OUTCOME_TONE[outcome] ?? GREY}>
                      {TOOL_LABEL[tool] ?? tool} · {OUTCOME_LABEL[outcome] ?? outcome} · {fmtNum(n)}
                    </Pill>
                  );
                })}
              </Box>
            </Box>
            <Box>
              <Typography sx={faint}>Clients</Typography>
              {log.clients.slice(0, 6).map((c) => (
                <Typography key={c.client} sx={{ fontSize: '0.8rem', color: theme.palette.ink.body, fontFamily: '"JetBrains Mono", monospace' }}>
                  {c.client} · {fmtNum(c.calls)}
                </Typography>
              ))}
            </Box>
            <Box>
              <Typography sx={faint}>Commonest notes &amp; problems</Typography>
              {log.top_problems.length === 0 && (
                <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted }}>None &mdash; clean submissions.</Typography>
              )}
              {log.top_problems.slice(0, 6).map((p) => (
                <Typography key={p.text} sx={{ fontSize: '0.78rem', color: theme.palette.ink.body, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  <Box component="span" sx={{ fontFamily: '"JetBrains Mono", monospace', color: theme.palette.ink.faint, mr: 0.8 }}>{p.count}×</Box>
                  {p.text}
                </Typography>
              ))}
            </Box>
          </Box>

          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.8, mb: 1.5 }}>
            {FILTERS.map((f) => (
              <SmallButton key={f.key} onClick={() => setFilter(f.key)} active={filter === f.key}>
                {f.label}{f.key === 'attention' ? ` · ${attention}` : ''}
              </SmallButton>
            ))}
            <SmallButton onClick={load}>Refresh</SmallButton>
          </Box>

          <Box sx={{ display: { xs: 'none', sm: 'grid' }, gridTemplateColumns: '0.8fr 0.9fr 1.8fr 1fr 0.9fr 0.9fr', px: 1, pb: 1, borderBottom: `1px solid ${theme.palette.rule.line}` }}>
            {['When', 'Outcome', 'Topic', 'Client', 'Shape', ''].map((h, i) => (
              <Typography key={i} sx={faint}>{h}</Typography>
            ))}
          </Box>
          {rows.length === 0 && (
            <Typography sx={{ fontSize: '0.85rem', color: theme.palette.ink.muted, px: 1, py: 2 }}>Nothing here for this filter.</Typography>
          )}
          {rows.map((e) => {
            const open = openId === e.entry_id;
            const shape = e.tool === 'submit_lesson'
              ? `${e.scenes ?? 0} sc · ${e.steps ?? 0} st · ${e.diagrams ?? 0} fig · ${e.moving_pictures ?? 0} moving`
              : e.tool === 'check_figure'
                ? `${e.kind ?? 'figure'}${e.rank ? ` · rank ${e.rank}` : ''}`
                : `${e.accepted ?? 0} q`;
            const issues = (e.notes?.length ?? 0) + (e.problems?.length ?? 0) + (e.error ? 1 : 0);
            return (
              <Box key={e.entry_id}>
                <Box
                  data-testid="mcp-row"
                  sx={{
                    display: 'grid',
                    gridTemplateColumns: { xs: '1fr auto', sm: '0.8fr 0.9fr 1.8fr 1fr 0.9fr 0.9fr' },
                    alignItems: 'center', gap: 1, px: 1, py: 1.2,
                    borderBottom: `1px solid ${theme.palette.rule.soft}`,
                  }}
                >
                  <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.75rem', color: theme.palette.ink.faint, fontFamily: '"JetBrains Mono", monospace' }}>
                    {e.created_at ? fmtTime(e.created_at) : '—'}
                  </Typography>
                  <Box sx={{ display: { xs: 'none', sm: 'flex' }, flexWrap: 'wrap', gap: 0.5 }}>
                    <Pill tone={OUTCOME_TONE[e.outcome] ?? GREY}>{OUTCOME_LABEL[e.outcome] ?? e.outcome}</Pill>
                    {e.review && <Pill tone={VERDICT_TONE[e.review.verdict] ?? GREY}>{VERDICT_LABEL[e.review.verdict] ?? e.review.verdict}</Pill>}
                  </Box>
                  <Box sx={{ minWidth: 0 }}>
                    <Typography sx={{ fontSize: '0.85rem', fontWeight: 600, color: theme.palette.ink.strong, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {e.topic || e.subject || '—'}
                    </Typography>
                    <Typography sx={{ fontSize: '0.72rem', color: theme.palette.ink.muted, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {TOOL_LABEL[e.tool] ?? e.tool}{e.title ? ` · ${e.title}` : ''}
                      {issues > 0 && <Box component="span" sx={{ ml: 0.8, color: '#B45309' }}>· {issues} note{issues > 1 ? 's' : ''}</Box>}
                    </Typography>
                  </Box>
                  <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.78rem', color: theme.palette.ink.muted, fontFamily: '"JetBrains Mono", monospace', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {e.client?.name || 'unknown'}
                  </Typography>
                  <Typography sx={{ display: { xs: 'none', sm: 'block' }, fontSize: '0.75rem', color: theme.palette.ink.body, fontFamily: '"JetBrains Mono", monospace' }}>
                    {shape}
                  </Typography>
                  <Box sx={{ display: 'flex', gap: 0.8, justifySelf: { xs: 'end', sm: 'start' } }}>
                    {e.lesson_id && (
                      <Box component="a" href={`/lesson/${encodeURIComponent(e.lesson_id)}`} target="_blank" rel="noreferrer"
                        sx={{ px: 1.3, py: 0.5, borderRadius: '999px', border: `1px solid ${theme.palette.rule.line}`, color: theme.palette.chalk.main, fontSize: '0.72rem', fontWeight: 700, textDecoration: 'none', whiteSpace: 'nowrap' }}>
                        Board
                      </Box>
                    )}
                    <SmallButton onClick={() => setOpenId(open ? null : e.entry_id)} active={open}>
                      {open ? 'Close' : 'Details'}
                    </SmallButton>
                  </Box>
                </Box>
                {open && <Detail entry={e} token={token} onReviewed={onReviewed} />}
              </Box>
            );
          })}
        </>
      )}
    </Box>
  );
}
