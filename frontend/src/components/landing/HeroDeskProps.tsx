import Box from '@mui/material/Box';
import type { SxProps, Theme } from '@mui/material/styles';

/**
 * Foreground desk props for the hero scene — a potted plant, a stack of books,
 * and a "Sir Jee" mug. Pure inline SVG so they stay crisp, theme-warm, and
 * weightless. Each sits on its own soft contact shadow.
 */

interface PropProps {
  sx?: SxProps<Theme>;
  width?: number | Record<string, number>;
}

const shadow = 'drop-shadow(0 10px 14px rgba(28,24,21,0.18))';

export function Plant({ sx, width = 96 }: PropProps) {
  return (
    <Box sx={{ position: 'absolute', width, filter: shadow, ...sx }}>
      <Box component="svg" viewBox="0 0 96 132" sx={{ width: '100%', height: 'auto', display: 'block' }}>
        <defs>
          <linearGradient id="pot" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#E4A46A" />
            <stop offset="1" stopColor="#C57A3D" />
          </linearGradient>
          <linearGradient id="leafA" x1="0" y1="1" x2="0" y2="0">
            <stop offset="0" stopColor="#2F7D46" />
            <stop offset="1" stopColor="#57A86A" />
          </linearGradient>
          <linearGradient id="leafB" x1="0" y1="1" x2="0" y2="0">
            <stop offset="0" stopColor="#286B54" />
            <stop offset="1" stopColor="#3F9D6E" />
          </linearGradient>
        </defs>
        {/* leaves */}
        <g>
          <path d="M48 84 C22 76 16 40 30 18 C44 40 52 58 48 84 Z" fill="url(#leafB)" />
          <path d="M48 84 C74 76 80 40 66 18 C52 40 44 58 48 84 Z" fill="url(#leafA)" />
          <path d="M48 86 C34 74 30 44 40 26 C50 46 52 66 48 86 Z" fill="url(#leafA)" opacity="0.95" />
          <path d="M48 86 C60 76 66 50 60 30 C50 50 46 66 48 86 Z" fill="url(#leafB)" opacity="0.9" />
          <path d="M48 88 L48 60" stroke="rgba(20,60,36,0.35)" strokeWidth="1.4" strokeLinecap="round" />
        </g>
        {/* pot */}
        <path d="M26 84 H70 L64 126 A4 4 0 0 1 60 130 H36 A4 4 0 0 1 32 126 Z" fill="url(#pot)" />
        <path d="M22 80 H74 A3 3 0 0 1 77 83 V88 A3 3 0 0 1 74 91 H22 A3 3 0 0 1 19 88 V83 A3 3 0 0 1 22 80 Z" fill="#EBB27C" />
        <path d="M22 80 H74 A3 3 0 0 1 77 83 V84 H19 V83 A3 3 0 0 1 22 80 Z" fill="rgba(255,255,255,0.35)" />
      </Box>
    </Box>
  );
}

export function Books({ sx, width = 140 }: PropProps) {
  return (
    <Box sx={{ position: 'absolute', width, filter: shadow, ...sx }}>
      <Box component="svg" viewBox="0 0 140 72" sx={{ width: '100%', height: 'auto', display: 'block' }}>
        {/* bottom book */}
        <g>
          <rect x="6" y="46" width="128" height="20" rx="4" fill="#B4472E" />
          <rect x="6" y="46" width="128" height="6" rx="3" fill="#C85A3E" />
          <rect x="14" y="50" width="112" height="12" rx="2" fill="#F4E9D6" />
          <rect x="14" y="50" width="112" height="12" rx="2" fill="none" stroke="rgba(0,0,0,0.06)" />
        </g>
        {/* middle book */}
        <g>
          <rect x="12" y="28" width="116" height="19" rx="4" fill="#2D6F6A" />
          <rect x="12" y="28" width="116" height="6" rx="3" fill="#3A857F" />
          <rect x="20" y="32" width="100" height="11" rx="2" fill="#EFE3CE" />
        </g>
        {/* top book */}
        <g>
          <rect x="22" y="12" width="98" height="18" rx="4" fill="#E17C34" />
          <rect x="22" y="12" width="98" height="6" rx="3" fill="#EE9A4D" />
          <rect x="30" y="16" width="82" height="10" rx="2" fill="#FBF3E4" />
          <circle cx="71" cy="21" r="3" fill="#E17C34" />
        </g>
      </Box>
    </Box>
  );
}

export function Mug({ sx, width = 92 }: PropProps) {
  return (
    <Box sx={{ position: 'absolute', width, filter: shadow, ...sx }}>
      <Box component="svg" viewBox="0 0 92 90" sx={{ width: '100%', height: 'auto', display: 'block' }}>
        <defs>
          <linearGradient id="mug" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#FFFFFF" />
            <stop offset="0.5" stopColor="#F4ECDD" />
            <stop offset="1" stopColor="#E4D5BE" />
          </linearGradient>
        </defs>
        {/* handle */}
        <path d="M70 34 C86 32 88 60 68 62" fill="none" stroke="#E0CFB4" strokeWidth="8" strokeLinecap="round" />
        {/* body */}
        <path d="M18 30 H72 V66 A10 10 0 0 1 62 76 H28 A10 10 0 0 1 18 66 Z" fill="url(#mug)" />
        {/* rim + coffee */}
        <ellipse cx="45" cy="30" rx="27" ry="6.5" fill="#EFE6D6" />
        <ellipse cx="45" cy="30" rx="20.5" ry="4.6" fill="#5B3A22" />
        <ellipse cx="45" cy="30" rx="20.5" ry="4.6" fill="none" stroke="rgba(0,0,0,0.12)" />
        {/* wordmark */}
        <text
          x="45"
          y="55"
          textAnchor="middle"
          style={{ fontFamily: '"Sora", sans-serif', fontWeight: 700, fontSize: 12 }}
          fill="#2B211A"
        >
          Sir Jee
        </text>
        <path d="M20 40 Q22 52 20 64" stroke="rgba(255,255,255,0.6)" strokeWidth="2.5" fill="none" strokeLinecap="round" />
      </Box>
    </Box>
  );
}
