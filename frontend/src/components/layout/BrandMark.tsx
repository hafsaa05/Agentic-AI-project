import { useState } from 'react';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import faceImg from '../../assets/avatar/sirjee-face.png';

interface BrandMarkProps {
  size?: 'sm' | 'md';
  showWordmark?: boolean;
  /** Render light, for dark backgrounds. */
  onDark?: boolean;
}

/**
 * Sir Jee brand lockup — the round mascot face + wordmark. Falls back to an
 * "SJ" monogram tile if the avatar image is unavailable.
 */
export default function BrandMark({ size = 'md', showWordmark = true, onDark = false }: BrandMarkProps) {
  const theme = useTheme();
  const [imgOk, setImgOk] = useState(true);
  const dim = size === 'sm' ? 32 : 38;
  const wordColor = onDark ? '#FFFFFF' : theme.palette.ink.strong;

  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.15 }}>
      <Box
        sx={{
          position: 'relative',
          width: dim,
          height: dim,
          borderRadius: '50%',
          overflow: 'hidden',
          flexShrink: 0,
          border: `1.5px solid ${onDark ? 'rgba(255,255,255,0.5)' : theme.palette.rule.line}`,
          background: theme.palette.paper.sunk,
          boxShadow: '0 3px 10px rgba(28,24,21,0.18)',
        }}
      >
        {imgOk ? (
          <Box
            component="img"
            src={faceImg}
            alt="Sir Jee"
            onError={() => setImgOk(false)}
            sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
          />
        ) : (
          <Box
            sx={{
              width: '100%',
              height: '100%',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              background: 'linear-gradient(155deg, #3A2E24 0%, #1C1815 100%)',
            }}
          >
            <Typography
              component="span"
              sx={{
                fontFamily: '"Sora", sans-serif',
                fontWeight: 800,
                fontSize: size === 'sm' ? '0.9rem' : '1rem',
                color: theme.palette.warm.main,
                letterSpacing: '-0.04em',
                lineHeight: 1,
              }}
            >
              SJ
            </Typography>
          </Box>
        )}
      </Box>

      {showWordmark && (
        <Typography
          sx={{
            fontFamily: '"Sora", sans-serif',
            fontWeight: 700,
            fontSize: size === 'sm' ? '1.06rem' : '1.2rem',
            color: wordColor,
            letterSpacing: '-0.03em',
          }}
        >
          Sir Jee
        </Typography>
      )}
    </Box>
  );
}
