import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';

interface StatCardProps {
  icon: string;
  label: string;
  value: string;
  sub?: string;
  accent?: boolean;
}

/** A single KPI tile for the admin overview row. */
export default function StatCard({ icon, label, value, sub, accent = false }: StatCardProps) {
  const theme = useTheme();
  const color = accent ? theme.palette.warm.main : theme.palette.chalk.main;
  const bg = accent ? theme.palette.warm.tint : theme.palette.chalk.tint;
  const bd = accent ? theme.palette.warm.soft : theme.palette.chalk.soft;

  return (
    <Box
      sx={{
        p: { xs: 2.5, md: 3 },
        borderRadius: '16px',
        background: theme.palette.paper.raised,
        border: `1px solid ${theme.palette.rule.line}`,
        boxShadow: '0 1px 2px rgba(15,23,42,0.04)',
      }}
    >
      <Box
        sx={{
          width: 40,
          height: 40,
          borderRadius: '11px',
          background: bg,
          border: `1px solid ${bd}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          mb: 1.75,
        }}
      >
        <span className="material-symbols-outlined" style={{ fontSize: 22, color }}>
          {icon}
        </span>
      </Box>
      <Typography
        sx={{
          fontFamily: '"Fraunces", serif',
          fontWeight: 800,
          fontSize: { xs: '1.7rem', md: '2rem' },
          lineHeight: 1,
          letterSpacing: '-0.02em',
          color: theme.palette.ink.strong,
        }}
      >
        {value}
      </Typography>
      <Typography sx={{ mt: 1, fontSize: '0.82rem', fontWeight: 600, color: theme.palette.ink.body }}>
        {label}
      </Typography>
      {sub && (
        <Typography sx={{ mt: 0.25, fontSize: '0.74rem', color: theme.palette.ink.faint }}>{sub}</Typography>
      )}
    </Box>
  );
}
