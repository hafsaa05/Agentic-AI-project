import { motion } from 'framer-motion';
import Box from '@mui/material/Box';
import Container from '@mui/material/Container';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import SirJeeAvatar from './SirJeeAvatar';

interface Card {
  key: string;
  icon: string;
  title: string;
  body: string;
  tintBg: string;
  glyph: string;
  style: Record<string, string>; // desktop absolute position
  delay: number;
  fdelay: string; // float stagger
}

const CARDS: Card[] = [
  {
    key: 'live',
    icon: 'record_voice_over',
    title: 'Live AI Tutor',
    body: 'Talk, ask, and learn in real-time.',
    tintBg: 'rgba(43,33,26,0.08)',
    glyph: '#2B211A',
    style: { left: '26%', top: '8%' },
    delay: 0.1,
    fdelay: '0s',
  },
  {
    key: 'draws',
    icon: 'draw',
    title: 'Draws & Explains',
    body: 'Visual explanations that make sense.',
    tintBg: 'rgba(43,33,26,0.08)',
    glyph: '#2B211A',
    style: { left: '25%', top: '52%' },
    delay: 0.24,
    fdelay: '-3s',
  },
  {
    key: 'canvas',
    icon: 'co_present',
    title: 'Smart Canvas',
    body: 'Interactive whiteboard just like a real class.',
    tintBg: 'rgba(225,124,52,0.16)',
    glyph: '#C4661F',
    style: { right: '0%', top: '13%' },
    delay: 0.18,
    fdelay: '-1.5s',
  },
  {
    key: 'always',
    icon: 'schedule',
    title: 'Always Available',
    body: '24/7 help, anytime you need it.',
    tintBg: 'rgba(108,90,192,0.16)',
    glyph: '#6C5AC0',
    style: { right: '2%', top: '53%' },
    delay: 0.32,
    fdelay: '-4.5s',
  },
];

function CardBody({ card }: { card: Card }) {
  return (
    <Box
      sx={{
        display: 'flex',
        gap: 1.25,
        p: 1.75,
        borderRadius: '16px',
        background: 'rgba(255,253,249,0.72)',
        backdropFilter: 'blur(10px)',
        WebkitBackdropFilter: 'blur(10px)',
        border: '1px solid rgba(255,255,255,0.7)',
        boxShadow: '0 12px 30px rgba(28,24,21,0.12)',
      }}
    >
      <Box
        sx={{
          flexShrink: 0,
          width: 38,
          height: 38,
          borderRadius: '11px',
          background: card.tintBg,
          display: 'grid',
          placeItems: 'center',
        }}
      >
        <span className="material-symbols-outlined" style={{ fontSize: 20, color: card.glyph }}>
          {card.icon}
        </span>
      </Box>
      <Box>
        <Typography
          sx={{
            fontFamily: '"Sora", sans-serif',
            fontWeight: 700,
            fontSize: '0.92rem',
            color: 'ink.strong',
            letterSpacing: '-0.01em',
            lineHeight: 1.2,
          }}
        >
          {card.title}
        </Typography>
        <Typography sx={{ fontSize: '0.8rem', lineHeight: 1.4, color: 'ink.muted', mt: 0.4 }}>
          {card.body}
        </Typography>
      </Box>
    </Box>
  );
}

function Heading() {
  const theme = useTheme();
  return (
    <>
      <Typography
        variant="h2"
        sx={{ fontSize: { xs: '2rem', md: '2.5rem' }, lineHeight: 1.08, color: theme.palette.ink.strong }}
      >
        The Tutoring Experience, Reimagined.
      </Typography>
      <Typography sx={{ mt: 2, fontSize: '1rem', lineHeight: 1.6, color: theme.palette.ink.body }}>
        Sir Jee doesn't just answer — he teaches, draws, and makes you understand.
      </Typography>
    </>
  );
}

export default function ExperienceSection() {
  const theme = useTheme();

  return (
    <Box
      component="section"
      id="experience"
      sx={{
        position: 'relative',
        py: { xs: 8, md: 10 },
        borderTop: `1px solid ${theme.palette.rule.line}`,
        borderBottom: `1px solid ${theme.palette.rule.line}`,
        background:
          'radial-gradient(62% 90% at 60% 44%, #f2dcb8 0%, #e8cda2 52%, #dcbb8d 100%)',
      }}
    >
      {/* scroll-to-explore pill */}
      <Box
        component={motion.div}
        initial={{ opacity: 0, y: -6 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true }}
        transition={{ duration: 0.5 }}
        sx={{
          display: 'flex',
          justifyContent: 'center',
          alignItems: 'center',
          gap: 0.75,
          color: theme.palette.ink.muted,
          mb: { xs: 4, md: 0 },
        }}
      >
        <Box
          component={motion.span}
          animate={{ y: [0, 3, 0] }}
          transition={{ duration: 1.6, repeat: Infinity }}
          sx={{ display: 'inline-flex' }}
        >
          <span className="material-symbols-outlined" style={{ fontSize: 18 }}>expand_circle_down</span>
        </Box>
        <Typography sx={{ fontSize: '0.82rem', fontWeight: 600, letterSpacing: '0.01em' }}>
          Scroll to explore
        </Typography>
      </Box>

      <Container maxWidth="lg">
        {/* ---------- desktop stage ---------- */}
        <Box sx={{ display: { xs: 'none', md: 'block' }, position: 'relative', minHeight: 500 }}>
          {/* heading, left */}
          <Box sx={{ position: 'absolute', left: 0, top: '50%', transform: 'translateY(-50%)', width: 270, zIndex: 4 }}>
            <Heading />
          </Box>

          {/* avatar, center-right */}
          <Box
            component={motion.div}
            initial={{ opacity: 0, scale: 0.92 }}
            whileInView={{ opacity: 1, scale: 1 }}
            viewport={{ once: true }}
            transition={{ duration: 0.6, ease: 'easeOut' }}
            style={{ position: 'absolute', left: '45%', bottom: -8, zIndex: 2 }}
          >
            <SirJeeAvatar pose="point" width={356} alt="Sir Jee pointing at the feature cards" />
          </Box>

          {/* floating cards */}
          {CARDS.map((card) => (
            <Box
              key={card.key}
              component={motion.div}
              initial={{ opacity: 0, y: 16 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.5, delay: card.delay, ease: 'easeOut' }}
              style={{ position: 'absolute', width: 224, zIndex: 3, ...card.style }}
            >
              <Box className="animate-float" sx={{ animationDelay: card.fdelay }}>
                <CardBody card={card} />
              </Box>
            </Box>
          ))}
        </Box>

        {/* ---------- mobile stacked ---------- */}
        <Box sx={{ display: { xs: 'block', md: 'none' }, textAlign: 'center' }}>
          <Heading />
          <Box sx={{ display: 'flex', justifyContent: 'center', my: 4 }}>
            <SirJeeAvatar pose="point" width={230} />
          </Box>
          <Box sx={{ display: 'grid', gap: 2, textAlign: 'left' }}>
            {CARDS.map((card) => (
              <CardBody key={card.key} card={card} />
            ))}
          </Box>
        </Box>
      </Container>
    </Box>
  );
}
