import type { ElementType, ReactNode } from 'react';
import MuiButton from '@mui/material/Button';
import type { ButtonProps as MuiButtonProps } from '@mui/material/Button';
import type { SxProps, Theme } from '@mui/material/styles';

type Variant = 'primary' | 'accent' | 'secondary' | 'ghost';
type Size = 'md' | 'lg';

interface ButtonProps extends Omit<MuiButtonProps, 'variant' | 'color' | 'size'> {
  variant?: Variant;
  size?: Size;
  /** Render as a different element, e.g. RouterLink or 'a'. */
  component?: ElementType;
  to?: string;
  href?: string;
  children: ReactNode;
}

const sizeSx: Record<Size, SxProps<Theme>> = {
  md: { px: 2.6, py: 1, fontSize: '0.9rem' },
  lg: { px: 3.4, py: 1.45, fontSize: '1.02rem' },
};

function variantSx(variant: Variant): SxProps<Theme> {
  switch (variant) {
    case 'accent':
      // Solid near-black pill — the primary conversion CTA.
      return {
        background: 'linear-gradient(180deg, #2E241C 0%, #1C1815 100%)',
        color: '#FBF6EE',
        border: '1px solid rgba(0,0,0,0.4)',
        boxShadow: '0 1px 0 rgba(255,255,255,0.08) inset, 0 10px 24px rgba(28,24,21,0.28)',
        '&:hover': {
          background: 'linear-gradient(180deg, #3A2E24 0%, #24201A 100%)',
          boxShadow: '0 1px 0 rgba(255,255,255,0.08) inset, 0 12px 30px rgba(28,24,21,0.36)',
          transform: 'translateY(-1px)',
        },
      };
    case 'primary':
      // Orange solid — energetic secondary action.
      return {
        background: 'linear-gradient(180deg, #EE9A4D 0%, #E17C34 55%, #CC6A24 100%)',
        color: '#FFFFFF',
        border: '1px solid rgba(160,74,20,0.35)',
        boxShadow: '0 1px 0 rgba(255,255,255,0.35) inset, 0 8px 22px rgba(225,124,52,0.34)',
        '&:hover': {
          background: 'linear-gradient(180deg, #EE9A4D 0%, #D97328 55%, #BE611F 100%)',
          boxShadow: '0 1px 0 rgba(255,255,255,0.35) inset, 0 10px 28px rgba(225,124,52,0.44)',
          transform: 'translateY(-1px)',
        },
      };
    case 'secondary':
      // Warm white with a subtle border — pairs beside the dark CTA.
      return {
        background: '#FFFDFA',
        color: 'ink.strong',
        border: '1.5px solid',
        borderColor: 'rule.line',
        boxShadow: '0 1px 2px rgba(28,24,21,0.05)',
        '&:hover': {
          borderColor: 'warm.main',
          color: 'warm.main',
          background: 'rgba(225,124,52,0.06)',
          transform: 'translateY(-1px)',
        },
      };
    case 'ghost':
    default:
      return {
        background: 'transparent',
        color: 'ink.body',
        '&:hover': { background: 'rgba(28,24,21,0.05)', color: 'ink.strong' },
      };
  }
}

/**
 * Brand button with four intents:
 *  - accent   solid near-black, the primary conversion CTA
 *  - primary  orange solid, energetic secondary action
 *  - secondary warm white w/ subtle border (orange on hover)
 *  - ghost    text-only
 * Pass `component={RouterLink} to="…"` for navigation.
 */
export default function Button({
  variant = 'primary',
  size = 'md',
  sx,
  children,
  ...rest
}: ButtonProps) {
  return (
    <MuiButton
      disableElevation
      sx={{
        borderRadius: 999,
        fontWeight: 700,
        textTransform: 'none',
        whiteSpace: 'nowrap',
        transition: 'transform 0.18s ease, box-shadow 0.18s ease, background 0.18s ease',
        '& .MuiButton-endIcon, & .MuiButton-startIcon': { display: 'inline-flex' },
        ...sizeSx[size],
        ...variantSx(variant),
        ...sx,
      }}
      {...(rest as MuiButtonProps)}
    >
      {children}
    </MuiButton>
  );
}
