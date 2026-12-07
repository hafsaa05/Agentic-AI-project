import { useState } from 'react';
import Box from '@mui/material/Box';
import type { SxProps, Theme } from '@mui/material/styles';
import heroImg from '../../assets/avatar/sirjee-hero.png';
import waveImg from '../../assets/avatar/sirjee-wave.png';
import pointImg from '../../assets/avatar/sirjee-point.png';

// The 3D "Sir Jee" mascot. `point` is a clean transparent cutout (pen raised,
// teaching); drop cleaner transparent poses into src/assets/avatar/ with the
// same names to upgrade with zero code changes.
const POSES = { hero: heroImg, wave: waveImg, point: pointImg } as const;

interface SirJeeAvatarProps {
  pose?: keyof typeof POSES;
  alt?: string;
  float?: boolean;
  width?: number | string | Record<string, number | string>;
  sx?: SxProps<Theme>;
}

export default function SirJeeAvatar({
  pose = 'hero',
  alt = 'Sir Jee, your AI tutor',
  float = true,
  width = { xs: 220, md: 300 },
  sx,
}: SirJeeAvatarProps) {
  const [ok, setOk] = useState(true);

  return (
    <Box sx={{ position: 'relative', display: 'inline-flex', justifyContent: 'center', ...sx }}>
      {/* soft ground shadow so the mascot reads as floating on the paper */}
      <Box
        aria-hidden
        sx={{
          position: 'absolute',
          left: '50%',
          bottom: 4,
          transform: 'translateX(-50%)',
          width: '60%',
          height: 24,
          borderRadius: '50%',
          background: 'radial-gradient(ellipse at center, rgba(28,24,21,0.18), transparent 70%)',
          filter: 'blur(3px)',
          zIndex: 0,
        }}
      />
      {ok ? (
        <Box
          component="img"
          src={POSES[pose]}
          alt={alt}
          onError={() => setOk(false)}
          className={float ? 'animate-float' : undefined}
          sx={{
            position: 'relative',
            zIndex: 1,
            width,
            maxWidth: '100%',
            height: 'auto',
            display: 'block',
            filter: 'drop-shadow(0 18px 30px rgba(28,24,21,0.18))',
            userSelect: 'none',
            pointerEvents: 'none',
          }}
        />
      ) : (
        <Box
          sx={{
            width,
            aspectRatio: '3 / 4',
            borderRadius: 4,
            border: '2px dashed',
            borderColor: 'rule.line',
            display: 'grid',
            placeItems: 'center',
            color: 'ink.faint',
            background: 'paper.raised',
          }}
        >
          <span className="material-symbols-outlined" style={{ fontSize: 48 }}>
            face
          </span>
        </Box>
      )}
    </Box>
  );
}
