import { Link as RouterLink } from 'react-router-dom';
import Box from '@mui/material/Box';
import Container from '@mui/material/Container';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import Eyebrow from '../ui/Eyebrow';
import Button from '../ui/Button';
import HeroScene from './HeroScene';

const TRUST = [
  { icon: 'check_circle', label: 'No card needed' },
  { icon: 'translate', label: 'Urdu + English' },
  { icon: 'verified', label: 'PMDC & HEC aligned' },
];

const STACK = [
  ['#E8A05A', '#CC6A24'],
  ['#C98B57', '#A15A2B'],
  ['#8A6A4A', '#5B4632'],
];

export default function HeroSection() {
  const theme = useTheme();

  return (
    <Box
      component="section"
      sx={{
        position: 'relative',
        overflow: 'visible',
        // Smooth warm wash — bright top-left fading to warm peach, like the concept.
        background:
          'radial-gradient(120% 88% at 12% 0%, #FCF6EC 0%, rgba(252,246,236,0) 44%), linear-gradient(138deg, #F7EFE3 0%, #F1E1CD 52%, #EACBAE 100%)',
      }}
    >
      <Container maxWidth="lg" sx={{ pt: { xs: 4, md: 7 }, pb: { xs: 6, md: 10 } }}>
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', md: '1.04fr 0.96fr' },
            gap: { xs: 5, md: 4 },
            alignItems: 'center',
          }}
        >
          {/* Copy */}
          <Box>
            <Eyebrow tone="amber">For MDCAT &amp; ECAT aspirants</Eyebrow>

            <Typography
              variant="h1"
              sx={{
                mt: 2.5,
                fontSize: { xs: '2.7rem', sm: '3.3rem', md: '3.9rem' },
                lineHeight: 1.0,
                letterSpacing: '-0.04em',
                color: theme.palette.ink.strong,
              }}
            >
              Your{' '}
              <Box
                component="span"
                sx={{
                  position: 'relative',
                  color: theme.palette.warm.main,
                  whiteSpace: 'nowrap',
                  '&::after': {
                    content: '""',
                    position: 'absolute',
                    left: -2,
                    right: -2,
                    bottom: '0.08em',
                    height: '0.34em',
                    background: 'rgba(225,124,52,0.28)',
                    transform: 'rotate(-1.4deg)',
                    borderRadius: 3,
                    zIndex: -1,
                  },
                }}
              >
                AI Tutor.
              </Box>
              <Box component="br" sx={{ display: { xs: 'none', sm: 'block' } }} /> Explains like a real teacher.
            </Typography>

            <Typography
              sx={{
                mt: 3,
                fontSize: { xs: '1.02rem', md: '1.14rem' },
                lineHeight: 1.65,
                color: theme.palette.ink.body,
                maxWidth: 520,
              }}
            >
              A live AI tutor that draws, explains out loud, and quizzes you on any MDCAT or ECAT topic —
              teaching on a smart canvas just like your favourite teacher, only available 24/7.
            </Typography>

            <Box sx={{ mt: 4, display: 'flex', flexWrap: 'wrap', gap: 1.5 }}>
              <Button
                component={RouterLink}
                to="/start"
                variant="accent"
                size="lg"
                endIcon={<span className="material-symbols-outlined" style={{ fontSize: 20 }}>arrow_forward</span>}
              >
                Start learning
              </Button>
              <Button
                component="a"
                href="#experience"
                variant="secondary"
                size="lg"
                startIcon={
                  <span className="material-symbols-outlined" style={{ fontSize: 20, color: theme.palette.warm.main }}>
                    play_circle
                  </span>
                }
              >
                See how it works
              </Button>
            </Box>

            {/* Social proof — honest, no fabricated counts */}
            <Box sx={{ mt: 4, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
              <Box sx={{ display: 'flex' }}>
                {STACK.map(([a, b], i) => (
                  <Box
                    key={i}
                    sx={{
                      width: 34,
                      height: 34,
                      borderRadius: '50%',
                      border: '2px solid',
                      borderColor: theme.palette.paper.base,
                      ml: i === 0 ? 0 : '-10px',
                      background: `linear-gradient(150deg, ${a} 0%, ${b} 100%)`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      color: 'rgba(255,255,255,0.9)',
                    }}
                  >
                    <span className="material-symbols-outlined" style={{ fontSize: 18 }}>person</span>
                  </Box>
                ))}
              </Box>
              <Box>
                <Box sx={{ display: 'flex', gap: '1px', color: theme.palette.warm.main }}>
                  {[0, 1, 2, 3, 4].map((i) => (
                    <span
                      key={i}
                      className="material-symbols-outlined"
                      style={{ fontSize: 16, fontVariationSettings: "'FILL' 1" }}
                    >
                      star
                    </span>
                  ))}
                </Box>
                <Typography sx={{ fontSize: '0.82rem', color: theme.palette.ink.muted, fontWeight: 500, mt: 0.2 }}>
                  Loved by MDCAT &amp; ECAT students across Pakistan
                </Typography>
              </Box>
            </Box>

            <Box sx={{ mt: 3, display: 'flex', flexWrap: 'wrap', gap: { xs: 1.5, sm: 2.5 } }}>
              {TRUST.map((t) => (
                <Box key={t.label} sx={{ display: 'flex', alignItems: 'center', gap: 0.6 }}>
                  <span
                    className="material-symbols-outlined"
                    style={{ fontSize: 17, color: theme.palette.warm.main }}
                  >
                    {t.icon}
                  </span>
                  <Typography sx={{ fontSize: '0.83rem', color: theme.palette.ink.muted, fontWeight: 500 }}>
                    {t.label}
                  </Typography>
                </Box>
              ))}
            </Box>
          </Box>

          {/* Visual — the classroom desk scene */}
          <Box sx={{ order: { xs: -1, md: 0 }, position: 'relative' }}>
            <HeroScene />
          </Box>
        </Box>
      </Container>
    </Box>
  );
}
