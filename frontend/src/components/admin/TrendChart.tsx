import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import { fmtNum } from './format';

interface Point {
  date: string;
  value: number;
}

interface TrendChartProps {
  data: Point[];
  label?: string;
}

const W = 640;
const H = 200;
const PAD = { top: 16, right: 12, bottom: 22, left: 12 };

/** Lightweight responsive area+line chart (no chart library). */
export default function TrendChart({ data, label = 'per day' }: TrendChartProps) {
  const theme = useTheme();
  const teal = theme.palette.chalk.main;

  const max = Math.max(1, ...data.map((d) => d.value));
  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const n = data.length;

  const x = (i: number) => PAD.left + (n <= 1 ? innerW / 2 : (i / (n - 1)) * innerW);
  const y = (v: number) => PAD.top + innerH - (v / max) * innerH;

  const linePath = data.map((d, i) => `${i === 0 ? 'M' : 'L'} ${x(i).toFixed(1)} ${y(d.value).toFixed(1)}`).join(' ');
  const areaPath =
    n > 0
      ? `${linePath} L ${x(n - 1).toFixed(1)} ${(PAD.top + innerH).toFixed(1)} L ${x(0).toFixed(1)} ${(PAD.top + innerH).toFixed(1)} Z`
      : '';

  const total = data.reduce((s, d) => s + d.value, 0);
  const first = data[0]?.date ?? '';
  const last = data[n - 1]?.date ?? '';

  return (
    <Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', mb: 1 }}>
        <Typography sx={{ fontSize: '0.78rem', color: theme.palette.ink.muted }}>
          Peak {fmtNum(max)} {label}
        </Typography>
        <Typography sx={{ fontSize: '0.78rem', color: theme.palette.ink.muted }}>
          {fmtNum(total)} total
        </Typography>
      </Box>
      <Box component="svg" viewBox={`0 0 ${W} ${H}`} sx={{ width: '100%', height: 'auto', display: 'block' }}>
        <defs>
          <linearGradient id="trendFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={teal} stopOpacity="0.22" />
            <stop offset="100%" stopColor={teal} stopOpacity="0" />
          </linearGradient>
        </defs>
        {/* baseline */}
        <line
          x1={PAD.left}
          y1={PAD.top + innerH}
          x2={W - PAD.right}
          y2={PAD.top + innerH}
          stroke={theme.palette.rule.line}
          strokeWidth={1}
        />
        {areaPath && <path d={areaPath} fill="url(#trendFill)" />}
        {linePath && <path d={linePath} fill="none" stroke={teal} strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" />}
      </Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', mt: 0.5 }}>
        <Typography sx={{ fontSize: '0.72rem', color: theme.palette.ink.faint, fontFamily: '"JetBrains Mono", monospace' }}>
          {first}
        </Typography>
        <Typography sx={{ fontSize: '0.72rem', color: theme.palette.ink.faint, fontFamily: '"JetBrains Mono", monospace' }}>
          {last}
        </Typography>
      </Box>
    </Box>
  );
}
