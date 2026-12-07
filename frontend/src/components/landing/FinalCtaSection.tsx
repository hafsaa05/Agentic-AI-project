import { Link as RouterLink } from 'react-router-dom';
import Box from '@mui/material/Box';
import Container from '@mui/material/Container';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import Eyebrow from '../ui/Eyebrow';
import Button from '../ui/Button';
import SirJeeAvatar from './SirJeeAvatar';
import faceImg from '../../assets/avatar/sirjee-face.png';

const QUICK = [
  { icon: 'biotech', label: 'Solve a biology MCQ' },
  { icon: 'lightbulb', label: 'Explain a concept' },
  { icon: 'history_edu', label: 'Practice a past paper' },
];

export default function FinalCtaSection() {
  const theme = useTheme();

  return (
    <Box
      component="section"
      className="band-warm"
      sx={{ position: 'relative', borderTop: `1px solid ${theme.palette.rule.line}`, overflow: 'hidden' }}
    >
      <Container maxWidth="lg" sx={{ py: { xs: 9, md: 13 } }}>
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', md: '1.05fr 0.95fr' },
            gap: { xs: 6, md: 5 },
            alignItems: 'center',
          }}
        >
          {/* Copy */}
          <Box>
            <Eyebrow tone="amber">Start today</Eyebrow>
            <Typography
              variant="h2"
              sx={{ mt: 2, fontSize: { xs: '2.2rem', md: '3rem' }, lineHeight: 1.05, color: theme.palette.ink.strong }}
            >
              Learn smarter. Understand better.{' '}
              <Box component="span" sx={{ color: theme.palette.warm.main }}>
                With Sir Jee.
              </Box>
            </Typography>
            <Typography
              sx={{
                mt: 2.5,
                fontSize: { xs: '1.05rem', md: '1.15rem' },
                lineHeight: 1.6,
                color: theme.palette.ink.body,
                maxWidth: 520,
              }}
            >
              Join students across Pakistan learning with an AI tutor who truly teaches — patient, visual,
              and ready whenever you are.
            </Typography>
            <Box sx={{ mt: 4 }}>
              <Button
                component={RouterLink}
                to="/start"
                variant="accent"
                size="lg"
                endIcon={<span className="material-symbols-outlined" style={{ fontSize: 20 }}>arrow_forward</span>}
              >
                Get started for free
              </Button>
            </Box>
            <Typography sx={{ mt: 1.5, fontSize: '0.82rem', color: theme.palette.ink.muted }}>
              No credit card required.
            </Typography>
          </Box>

          {/* Avatar + chat panel */}
          <Box sx={{ position: 'relative', display: 'flex', justifyContent: 'center', alignItems: 'flex-end', minHeight: 320 }}>
            <SirJeeAvatar pose="point" alt="Sir Jee ready to teach you" width={{ xs: 210, md: 290 }} />
            <Box
              sx={{
                position: 'absolute',
                top: { xs: -4, md: 4 },
                right: { xs: 0, md: -8 },
                width: { xs: 188, md: 226 },
                p: 2,
                borderRadius: '16px',
                background: theme.palette.paper.raised,
                border: `1px solid ${theme.palette.rule.line}`,
                boxShadow: '0 16px 40px rgba(28,24,21,0.14)',
              }}
            >
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.25 }}>
                <Box
                  component="img"
                  src={faceImg}
                  alt=""
                  sx={{ width: 22, height: 22, borderRadius: '50%', objectFit: 'cover', border: `1px solid ${theme.palette.rule.line}` }}
                />
                <Typography sx={{ fontFamily: '"Sora", sans-serif', fontWeight: 700, fontSize: '0.82rem', color: theme.palette.ink.strong }}>
                  Sir Jee
                </Typography>
              </Box>
              <Typography sx={{ fontSize: '0.82rem', lineHeight: 1.5, color: theme.palette.ink.body, mb: 1.5 }}>
                Hi! 👋 What would you like to learn today?
              </Typography>
              {QUICK.map((q) => (
                <Box
                  key={q.label}
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 0.8,
                    px: 1.2,
                    py: 0.9,
                    mb: 0.8,
                    borderRadius: '10px',
                    border: `1px solid ${theme.palette.rule.line}`,
                    background: theme.palette.paper.base,
                    '&:last-of-type': { mb: 0 },
                  }}
                >
                  <span className="material-symbols-outlined" style={{ fontSize: 16, color: theme.palette.warm.main }}>
                    {q.icon}
                  </span>
                  <Typography sx={{ fontSize: '0.76rem', fontWeight: 600, color: theme.palette.ink.strong }}>
                    {q.label}
                  </Typography>
                </Box>
              ))}
            </Box>
          </Box>
        </Box>
      </Container>
    </Box>
  );
}
