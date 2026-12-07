import type { ReactNode } from 'react';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';

interface FeatureCardProps {
  /** Material Symbols icon name, e.g. "draw". */
  icon: string;
  title: string;
  children: ReactNode;
  /** Accent the icon tile amber instead of teal. */
  accent?: boolean;
}

/** White surface card: icon tile + title + body. Reusable across pages. */
export default function FeatureCard({ icon, title, children, accent = false }: FeatureCardProps) {
  const theme = useTheme();
  const tileColor = accent ? theme.palette.warm.main : theme.palette.chalk.main;
  const tileBg = accent ? theme.palette.warm.tint : theme.palette.chalk.tint;

  return (
    <Box
      sx={{
        height: '100%',
        p: { xs: 3, md: 3.5 },
        borderRadius: '18px',
        background: theme.palette.paper.raised,
        border: `1px solid ${theme.palette.rule.line}`,
        boxShadow: '0 1px 2px rgba(28,24,21,0.05)',
        transition: 'transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease',
        '&:hover': {
          transform: 'translateY(-3px)',
          boxShadow: '0 16px 40px rgba(28,24,21,0.10)',
          borderColor: 'rgba(225,124,52,0.40)',
        },
      }}
    >
      <Box
        sx={{
          width: 46,
          height: 46,
          borderRadius: '13px',
          background: tileBg,
          border: `1px solid ${accent ? theme.palette.warm.soft : theme.palette.chalk.soft}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          mb: 2,
        }}
      >
        <span className="material-symbols-outlined" style={{ fontSize: 24, color: tileColor }}>
          {icon}
        </span>
      </Box>
      <Typography
        sx={{
          fontFamily: '"Sora", sans-serif',
          fontWeight: 700,
          fontSize: '1.12rem',
          color: theme.palette.ink.strong,
          letterSpacing: '-0.02em',
          mb: 1,
        }}
      >
        {title}
      </Typography>
      <Typography sx={{ fontSize: '0.92rem', lineHeight: 1.65, color: theme.palette.ink.body }}>
        {children}
      </Typography>
    </Box>
  );
}
