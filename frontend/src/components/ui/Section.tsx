import type { ReactNode } from 'react';
import Box from '@mui/material/Box';
import Container from '@mui/material/Container';
import type { SxProps, Theme } from '@mui/material/styles';
import { useTheme } from '@mui/material/styles';

type MaxWidth = 'sm' | 'md' | 'lg' | 'xl' | false;

interface SectionProps {
  children: ReactNode;
  id?: string;
  /** Tinted recessed background to separate from neighbours. */
  band?: boolean;
  maxWidth?: MaxWidth;
  sx?: SxProps<Theme>;
  containerSx?: SxProps<Theme>;
}

/**
 * Vertical-rhythm section wrapper used across marketing surfaces.
 * Provides consistent padding + a centered container, with an optional
 * tinted band. Reusable by future pages (dashboard, start form).
 */
export default function Section({
  children,
  id,
  band = false,
  maxWidth = 'lg',
  sx,
  containerSx,
}: SectionProps) {
  const theme = useTheme();
  return (
    <Box
      component="section"
      id={id}
      sx={{
        position: 'relative',
        py: { xs: 8, md: 12 },
        scrollMarginTop: 80,
        ...(band && {
          background: theme.palette.paper.sunk,
          borderTop: `1px solid ${theme.palette.rule.line}`,
          borderBottom: `1px solid ${theme.palette.rule.line}`,
        }),
        ...sx,
      }}
    >
      <Container maxWidth={maxWidth} sx={containerSx}>
        {children}
      </Container>
    </Box>
  );
}
