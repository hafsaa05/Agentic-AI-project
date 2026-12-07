import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import { fmtNum } from './format';

export interface BarItem {
  label: string;
  value: number;
  sub?: string;
}

interface BarListProps {
  items: BarItem[];
  tone?: 'teal' | 'amber';
  emptyText?: string;
}

/** Horizontal bar list, max-normalised. Used for tokens-by-agent, top topics, languages. */
export default function BarList({ items, tone = 'teal', emptyText = 'No data yet.' }: BarListProps) {
  const theme = useTheme();
  const fill = tone === 'amber' ? theme.palette.warm.main : theme.palette.chalk.main;
  const track = theme.palette.paper.sunk;
  const max = Math.max(1, ...items.map((i) => i.value));

  if (items.length === 0) {
    return (
      <Typography sx={{ fontSize: '0.88rem', color: theme.palette.ink.faint, py: 2 }}>{emptyText}</Typography>
    );
  }

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.75 }}>
      {items.map((it) => (
        <Box key={it.label}>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', mb: 0.6, gap: 2 }}>
            <Typography
              sx={{
                fontSize: '0.86rem',
                fontWeight: 600,
                color: theme.palette.ink.strong,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
            >
              {it.label}
            </Typography>
            <Typography sx={{ fontSize: '0.84rem', fontWeight: 700, color: fill, flexShrink: 0 }}>
              {fmtNum(it.value)}
              {it.sub && (
                <Box component="span" sx={{ ml: 0.75, fontWeight: 500, color: theme.palette.ink.faint, fontSize: '0.76rem' }}>
                  {it.sub}
                </Box>
              )}
            </Typography>
          </Box>
          <Box sx={{ height: 8, borderRadius: 999, background: track, overflow: 'hidden' }}>
            <Box
              sx={{
                height: '100%',
                width: `${Math.max(2, (it.value / max) * 100)}%`,
                borderRadius: 999,
                background: `linear-gradient(90deg, ${fill}, ${tone === 'amber' ? '#FBBF24' : '#2A93AC'})`,
                transition: 'width 0.5s ease',
              }}
            />
          </Box>
        </Box>
      ))}
    </Box>
  );
}
