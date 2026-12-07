import type { ReactNode } from 'react';
import Box from '@mui/material/Box';
import { useTheme } from '@mui/material/styles';

interface TagProps {
  children: ReactNode;
  tone?: 'teal' | 'amber' | 'neutral';
  /** Optional Material Symbols icon name. */
  icon?: string;
}

/** Small pill label — subject chips, badges, trust markers. */
export default function Tag({ children, tone = 'neutral', icon }: TagProps) {
  const theme = useTheme();
  const map = {
    teal: { fg: theme.palette.chalk.main, bg: theme.palette.chalk.tint, bd: theme.palette.chalk.soft },
    amber: { fg: '#B45309', bg: theme.palette.warm.tint, bd: theme.palette.warm.soft },
    neutral: { fg: theme.palette.ink.body, bg: theme.palette.paper.raised, bd: theme.palette.rule.line },
  }[tone];

  return (
    <Box
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 0.6,
        px: 1.4,
        py: 0.55,
        borderRadius: '999px',
        fontSize: '0.78rem',
        fontWeight: 600,
        color: map.fg,
        background: map.bg,
        border: `1px solid ${map.bd}`,
        whiteSpace: 'nowrap',
      }}
    >
      {icon && (
        <span className="material-symbols-outlined" style={{ fontSize: 15, color: map.fg }}>
          {icon}
        </span>
      )}
      {children}
    </Box>
  );
}
