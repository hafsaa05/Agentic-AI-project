import { useCallback, useEffect, useState } from 'react';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import { apiUrl } from '../../config/api';
import { fmtTime } from './format';

/* Every user's MCP connection token (from the Connect page), newest first,
   with a revoke for any of them. Only hints are shown; tokens are never stored. */

interface AdminToken {
  token_id: string;
  name: string;
  hint: string;
  user_id: string;
  user_email: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export default function McpTokensPanel({ token }: { token: string }) {
  const theme = useTheme();
  const [rows, setRows] = useState<AdminToken[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    fetch(apiUrl('/api/admin/mcp-tokens'), { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d: { tokens: AdminToken[] }) => { setRows(d.tokens); setFailed(false); })
      .catch(() => setFailed(true));
  }, [token]);

  useEffect(() => { load(); }, [load]);

  const revoke = (id: string) => {
    setBusy(id);
    fetch(apiUrl(`/api/admin/mcp-tokens/${encodeURIComponent(id)}/revoke`), {
      method: 'POST', headers: { Authorization: `Bearer ${token}` },
    })
      .then(() => load())
      .catch(() => {})
      .finally(() => setBusy(null));
  };

  const muted = { fontSize: '0.78rem', color: theme.palette.ink.muted };
  if (failed) return <Typography sx={muted}>Tokens could not be loaded.</Typography>;
  if (!rows) return <Typography sx={muted}>Loading tokens…</Typography>;
  if (rows.length === 0) return <Typography sx={muted}>No one has created a connection token yet.</Typography>;

  return (
    <Box data-testid="mcp-tokens-panel">
      {rows.map((t) => (
        <Box key={t.token_id} sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr auto', sm: '1.4fr 1.4fr 1fr 1fr auto' }, gap: 1, alignItems: 'center', px: 1, py: 1.1, borderBottom: `1px solid ${theme.palette.rule.soft}`, opacity: t.revoked_at ? 0.5 : 1 }}>
          <Box sx={{ minWidth: 0 }}>
            <Typography sx={{ fontSize: '0.85rem', fontWeight: 600, color: theme.palette.ink.strong, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.name}</Typography>
            <Typography sx={{ fontSize: '0.72rem', color: theme.palette.ink.faint, fontFamily: '"JetBrains Mono", monospace' }}>{t.hint}</Typography>
          </Box>
          <Typography sx={{ ...muted, display: { xs: 'none', sm: 'block' }, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.user_email || t.user_id}</Typography>
          <Typography sx={{ ...muted, display: { xs: 'none', sm: 'block' } }}>Created {fmtTime(t.created_at)}</Typography>
          <Typography sx={{ ...muted, display: { xs: 'none', sm: 'block' } }}>
            {t.revoked_at ? `Revoked ${fmtTime(t.revoked_at)}` : t.last_used_at ? `Used ${fmtTime(t.last_used_at)}` : 'Never used'}
          </Typography>
          {!t.revoked_at ? (
            <Box component="button" type="button" disabled={busy === t.token_id} onClick={() => revoke(t.token_id)}
              sx={{ px: 1.3, py: 0.5, borderRadius: '999px', border: `1px solid ${theme.palette.rule.line}`, background: 'transparent', color: theme.palette.ink.muted, fontSize: '0.72rem', fontWeight: 700, cursor: 'pointer', '&:hover': { color: '#DC2626' } }}>
              Revoke
            </Box>
          ) : <Box />}
        </Box>
      ))}
    </Box>
  );
}
