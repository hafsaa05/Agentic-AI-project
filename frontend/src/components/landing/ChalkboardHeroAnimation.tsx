import type { ReactNode } from 'react';
import { motion } from 'framer-motion';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import faceImg from '../../assets/avatar/sirjee-face.png';

/**
 * The signature hero visual: a dark-bezel "smart monitor" on which Sir Jee
 * writes a Quadratic Formula lesson stroke-by-stroke (looping) — title, the
 * formula, a parabola with its two roots, and a right triangle. Header shows
 * his live status; a marker toolbar + left tool rail frame it so it reads as
 * the real product, not a stock illustration.
 */

const INK = '#2A2320'; // dark strokes on white
const CURVE = '#E17C34'; // orange accent
const TEAL = '#2D6F6A'; // supporting cool accent
const FAINT = 'rgba(42,35,32,0.5)';

const HAND = '"Caveat", cursive';

// One shared 7.5s loop, then a 3s pause before it redraws — calm, not busy.
const DUR = 7.5;
const RPT = { repeat: Infinity, repeatType: 'loop' as const, repeatDelay: 3 };

/** A stroke that draws itself between `s`→`e` (fractions of the loop), holds, then erases. */
function Draw({
  d,
  stroke = INK,
  sw = 2.5,
  s,
  e,
}: {
  d: string;
  stroke?: string;
  sw?: number;
  s: number;
  e: number;
}) {
  return (
    <motion.path
      d={d}
      fill="none"
      stroke={stroke}
      strokeWidth={sw}
      strokeLinecap="round"
      strokeLinejoin="round"
      initial={{ pathLength: 0, opacity: 0 }}
      animate={{ pathLength: [0, 0, 1, 1, 0], opacity: [0, 1, 1, 1, 0] }}
      transition={{ duration: DUR, times: [0, s, e, 0.9, 1], ...RPT }}
    />
  );
}

/** Handwritten text that fades in at `tin`, holds, then fades before the loop restarts. */
function Ink({
  tin,
  size = 21,
  fill = INK,
  weight = 400,
  children,
  ...rest
}: {
  tin: number;
  size?: number;
  fill?: string;
  weight?: number;
  children: ReactNode;
  [k: string]: unknown;
}) {
  return (
    <motion.text
      fill={fill}
      style={{ fontFamily: HAND, fontSize: size, fontWeight: weight }}
      initial={{ opacity: 0 }}
      animate={{ opacity: [0, 1, 1, 0] }}
      transition={{ duration: DUR, times: [0, tin, 0.9, 1], ...RPT }}
      {...rest}
    >
      {children}
    </motion.text>
  );
}

const RAIL_ICONS = ['home', 'draw', 'change_history', 'functions', 'category', 'image', 'layers', 'settings'];
const MARKERS = ['#E8A0A6', '#C4362E', '#E17C34', '#3F9D57', '#3B78C2', '#1C1815'];

export default function ChalkboardHeroAnimation() {
  return (
    <Box
      className="animate-float"
      sx={{
        position: 'relative',
        width: '100%',
        maxWidth: 560,
        mx: 'auto',
        p: '9px',
        borderRadius: '26px',
        background: 'linear-gradient(160deg, #352C25 0%, #221B16 100%)',
        boxShadow:
          '0 34px 70px rgba(28,24,21,0.30), 0 8px 20px rgba(28,24,21,0.18), inset 0 2px 0 rgba(255,255,255,0.08)',
      }}
    >
      <Box sx={{ display: 'flex', borderRadius: '17px', overflow: 'hidden', background: '#FFFDF9' }}>
        {/* left tool rail */}
        <Box
          sx={{
            width: 38,
            flexShrink: 0,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 1.35,
            py: 1.5,
            background: 'linear-gradient(180deg, #2C2420 0%, #221B16 100%)',
            borderRight: '1px solid rgba(0,0,0,0.35)',
          }}
        >
          {RAIL_ICONS.map((ic, i) => (
            <Box
              key={ic}
              sx={{
                width: 26,
                height: 26,
                borderRadius: '8px',
                display: 'grid',
                placeItems: 'center',
                background: i === 1 ? CURVE : 'transparent',
                boxShadow: i === 1 ? '0 4px 10px rgba(225,124,52,0.45)' : 'none',
              }}
            >
              <span
                className="material-symbols-outlined"
                style={{
                  fontSize: 17,
                  color: i === 1 ? '#fff' : 'rgba(255,251,244,0.62)',
                }}
              >
                {ic}
              </span>
            </Box>
          ))}
        </Box>

        {/* screen */}
        <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
          {/* header */}
          <Box
            sx={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              px: 1.75,
              py: 1.1,
              background: '#FFFFFF',
              borderBottom: '1px solid rgba(28,24,21,0.07)',
            }}
          >
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Box
                component="img"
                src={faceImg}
                alt=""
                sx={{
                  width: 26,
                  height: 26,
                  borderRadius: '50%',
                  objectFit: 'cover',
                  border: '1px solid rgba(28,24,21,0.12)',
                }}
              />
              <Typography sx={{ fontFamily: '"Sora", sans-serif', fontWeight: 700, fontSize: '0.9rem', color: INK }}>
                Sir Jee
              </Typography>
            </Box>
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 0.6,
                px: 1,
                py: 0.4,
                borderRadius: '999px',
                background: 'rgba(63,125,78,0.10)',
                border: '1px solid rgba(63,125,78,0.28)',
              }}
            >
              <motion.span
                style={{ width: 7, height: 7, borderRadius: '50%', background: '#3F9D57', display: 'block' }}
                animate={{ opacity: [1, 0.3, 1] }}
                transition={{ duration: 1.4, repeat: Infinity }}
              />
              <Box sx={{ fontSize: '0.72rem', fontWeight: 700, color: '#2F7D46' }}>Live</Box>
            </Box>
          </Box>

          {/* canvas */}
          <Box
            sx={{
              position: 'relative',
              aspectRatio: '460 / 335',
              background: '#FFFDF9',
              backgroundImage:
                "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='26' height='26'%3E%3Cpath d='M 26 0 L 0 0 0 26' fill='none' stroke='%23efe6d7' stroke-width='1'/%3E%3C/svg%3E\")",
            }}
          >
            <Box
              component="svg"
              viewBox="0 0 460 335"
              sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}
            >
              {/* title + underline */}
              <Ink x={30} y={40} tin={0.05} size={28} weight={700}>
                Quadratic Formula
              </Ink>
              <Draw d="M32 51 Q170 60 322 50" stroke={CURVE} sw={3.5} s={0.06} e={0.16} />

              {/* the formula:  x = ( -b ± √(b² − 4ac) ) / 2a */}
              <Ink x={172} y={122} tin={0.2} size={24} textAnchor="end">
                x =
              </Ink>
              <Ink x={250} y={106} tin={0.22} size={23} textAnchor="middle">
                {'−b ± √(b'}
                <tspan dy={-8} fontSize={15}>
                  2
                </tspan>
                <tspan dy={8}>{' − 4ac)'}</tspan>
              </Ink>
              <Draw d="M182 116 L320 116" sw={2.5} s={0.18} e={0.25} />
              <Ink x={250} y={140} tin={0.24} size={23} textAnchor="middle">
                2a
              </Ink>

              {/* parabola with two roots */}
              <Draw d="M92 200 L92 296" s={0.3} e={0.38} sw={2.2} />
              <Draw d="M92 200 L88 209 M92 200 L96 209" s={0.3} e={0.38} sw={2.2} />
              <Draw d="M76 268 L210 268" s={0.32} e={0.42} sw={2.2} />
              <Draw d="M210 268 L201 264 M210 268 L201 272" s={0.32} e={0.42} sw={2.2} />
              <Ink x={80} y={198} tin={0.42} size={18} fill={FAINT}>
                y
              </Ink>
              <Ink x={214} y={273} tin={0.42} size={18} fill={FAINT}>
                x
              </Ink>
              <Draw d="M104 214 Q143 322 182 214" stroke={CURVE} sw={3.2} s={0.44} e={0.58} />
              {[116, 170].map((cx, i) => (
                <motion.circle
                  key={cx}
                  cx={cx}
                  cy={268}
                  r={4.5}
                  fill={CURVE}
                  initial={{ opacity: 0, scale: 0 }}
                  animate={{ opacity: [0, 0, 1, 1, 0], scale: [0, 0, 1, 1, 0] }}
                  transition={{ duration: DUR, times: [0, 0.58 + i * 0.02, 0.63 + i * 0.02, 0.9, 1], ...RPT }}
                />
              ))}
              <Ink x={108} y={286} tin={0.62} size={17} fill={TEAL}>
                x₁
              </Ink>
              <Ink x={172} y={286} tin={0.64} size={17} fill={TEAL}>
                x₂
              </Ink>

              {/* right triangle + pythagoras */}
              <Draw d="M300 208 L300 288 L398 288 Z" s={0.62} e={0.78} sw={2.6} />
              <Draw d="M300 278 L310 278 L310 288" s={0.78} e={0.82} sw={1.6} />
              <Ink x={288} y={252} tin={0.8} size={19}>
                a
              </Ink>
              <Ink x={346} y={306} tin={0.8} size={19}>
                b
              </Ink>
              <Ink x={358} y={240} tin={0.8} size={19}>
                c
              </Ink>
              <Ink x={350} y={322} tin={0.84} size={19} textAnchor="middle">
                a
                <tspan dy={-7} fontSize={13}>
                  2
                </tspan>
                <tspan dy={7}> + b</tspan>
                <tspan dy={-7} fontSize={13}>
                  2
                </tspan>
                <tspan dy={7}> = c</tspan>
                <tspan dy={-7} fontSize={13}>
                  2
                </tspan>
              </Ink>
            </Box>
          </Box>

          {/* marker toolbar */}
          <Box
            sx={{
              display: 'flex',
              alignItems: 'center',
              gap: 1,
              px: 1.75,
              py: 1,
              background: '#FFFFFF',
              borderTop: '1px solid rgba(28,24,21,0.07)',
            }}
          >
            <span className="material-symbols-outlined" style={{ fontSize: 19, color: INK }}>
              edit
            </span>
            <span className="material-symbols-outlined" style={{ fontSize: 19, color: 'rgba(28,24,21,0.45)' }}>
              ink_eraser
            </span>
            <Box sx={{ width: '1px', height: 16, background: 'rgba(28,24,21,0.12)', mx: 0.5 }} />
            {MARKERS.map((c) => (
              <Box
                key={c}
                sx={{ width: 14, height: 14, borderRadius: '50%', background: c, border: '1px solid rgba(0,0,0,0.12)' }}
              />
            ))}
            <Box sx={{ flex: 1 }} />
            <Box
              dir="rtl"
              sx={{
                fontFamily: '"Noto Nastaliq Urdu", serif',
                fontSize: '0.72rem',
                color: FAINT,
                display: { xs: 'none', sm: 'block' },
              }}
            >
              اردو + English
            </Box>
          </Box>
        </Box>
      </Box>
    </Box>
  );
}
