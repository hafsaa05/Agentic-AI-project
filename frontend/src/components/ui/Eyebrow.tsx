import type { ReactNode } from 'react';
import Box from '@mui/material/Box';
import { useTheme } from '@mui/material/styles';

interface EyebrowProps {
  children: ReactNode;
  /** 'teal' (default) | 'amber' | 'muted' */
  tone?: 'teal' | 'amber' | 'muted';
  /** Show a small leading tick mark. */
  tick?: boolean;
}

/** Mono, uppercase, letter-spaced kicker label that sits above headings. */
export default function Eyebrow({ children, tone = 'teal', tick = true }: EyebrowProps) {
  const theme = useTheme();
  const color =
    tone === 'amber'
      ? theme.palette.warm.main
      : tone === 'muted'
        ? theme.palette.ink.muted
        : theme.palette.chalk.main;

  return (
    <Box
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 1,
        fontFamily: '"JetBrains Mono", monospace',
        fontSize: '0.72rem',
        fontWeight: 600,
        letterSpacing: '0.16em',
        textTransform: 'uppercase',
        color,
      }}
    >
      {tick && (
        <Box
          component="span"
          sx={{ width: 18, height: 2, borderRadius: 2, background: color, opacity: 0.75 }}
        />
      )}
      {children}
    </Box>
  );
}
