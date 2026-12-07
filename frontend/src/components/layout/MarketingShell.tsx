import type { ReactNode } from 'react';
import Box from '@mui/material/Box';

interface MarketingShellProps {
  children: ReactNode;
}

/**
 * Warm parchment page wrapper shared across marketing surfaces
 * (landing, terms). Provides the paper base, subtle chalk glow,
 * and a fine grain overlay.
 */
export default function MarketingShell({ children }: MarketingShellProps) {
  return (
    <Box
      className="paper-bg grain-overlay"
      sx={{
        minHeight: '100vh',
        display: 'flex',
        flexDirection: 'column',
        position: 'relative',
        overflowX: 'hidden',
      }}
    >
      <Box sx={{ position: 'relative', zIndex: 2, display: 'flex', flexDirection: 'column', flex: 1 }}>
        {children}
      </Box>
    </Box>
  );
}
