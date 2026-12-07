import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import Section from '../ui/Section';
import Eyebrow from '../ui/Eyebrow';
import { FOUNDERS } from '../../config/founders';

export default function FounderStorySection() {
  const theme = useTheme();
  return (
    <Section band>
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', md: '1.1fr 0.9fr' },
          gap: { xs: 5, md: 7 },
          alignItems: 'center',
        }}
      >
        <Box>
          <Eyebrow tone="muted">Our story</Eyebrow>
          <Typography
            variant="h2"
            sx={{ mt: 2, fontSize: { xs: '2rem', md: '2.6rem' }, lineHeight: 1.12, color: theme.palette.ink.strong }}
          >
            Built by students, for students.
          </Typography>
          <Typography sx={{ mt: 2.5, fontSize: '1.05rem', lineHeight: 1.7, color: theme.palette.ink.body }}>
            Sir Jee started with a frustrating truth: the students who need the best teaching can often
            least afford it. We watched capable friends stall — not for lack of effort, but for lack of a
            teacher who had time for them.
          </Typography>
          <Typography sx={{ mt: 2, fontSize: '1.05rem', lineHeight: 1.7, color: theme.palette.ink.body }}>
            So we built the tutor we wished we'd had: patient, visual, fluent in Urdu, and free to start.
          </Typography>
        </Box>

        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {FOUNDERS.map((f) => (
            <Box
              key={f.name}
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 2,
                p: 2.5,
                borderRadius: '16px',
                background: theme.palette.paper.raised,
                border: `1px solid ${theme.palette.rule.line}`,
                boxShadow: '0 1px 2px rgba(28,24,21,0.04)',
              }}
            >
              <Box
                sx={{
                  width: 56,
                  height: 56,
                  borderRadius: '50%',
                  flexShrink: 0,
                  background: 'linear-gradient(155deg, #3A2E24 0%, #2B211A 60%, #17110C 100%)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  boxShadow: '0 4px 12px rgba(225,124,52,0.3)',
                }}
              >
                <Typography sx={{ fontFamily: '"Sora", sans-serif', fontWeight: 700, fontSize: '1.25rem', color: '#fff' }}>
                  {f.initials}
                </Typography>
              </Box>
              <Box>
                <Typography sx={{ fontWeight: 700, fontSize: '1.05rem', color: theme.palette.ink.strong }}>
                  {f.name}
                </Typography>
                <Typography sx={{ fontSize: '0.85rem', color: theme.palette.warm.main, fontWeight: 600 }}>
                  {f.role}
                </Typography>
              </Box>
            </Box>
          ))}
        </Box>
      </Box>
    </Section>
  );
}
