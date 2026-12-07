import { Link as RouterLink } from 'react-router-dom';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import Section from '../ui/Section';
import Eyebrow from '../ui/Eyebrow';
import Tag from '../ui/Tag';
import SirJeeAvatar from './SirJeeAvatar';

const SAMPLES = [
  {
    subject: 'Biology · MDCAT',
    topic: 'Glycolysis',
    blurb: 'How one glucose molecule becomes usable energy — drawn step by step.',
  },
  {
    subject: 'Physics · ECAT',
    topic: 'Projectile Motion',
    blurb: 'Why the launch angle decides the range, worked out on the board.',
  },
  {
    subject: 'Chemistry · MDCAT',
    topic: "Le Chatelier's Principle",
    blurb: 'How a reaction at equilibrium fights back when you disturb it.',
  },
];

export default function SampleLessonsSection() {
  const theme = useTheme();
  return (
    <Section id="samples">
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', md: '1.4fr 0.6fr' },
          gap: { xs: 3, md: 5 },
          alignItems: 'center',
          mb: { xs: 5, md: 7 },
        }}
      >
        <Box sx={{ maxWidth: 680 }}>
          <Eyebrow tone="amber">See it yourself</Eyebrow>
          <Typography
            variant="h2"
            sx={{ mt: 2, fontSize: { xs: '2rem', md: '2.6rem' }, lineHeight: 1.12, color: theme.palette.ink.strong }}
          >
            Watch concepts come to life.
          </Typography>
          <Typography sx={{ mt: 2, fontSize: '1.05rem', lineHeight: 1.6, color: theme.palette.ink.body }}>
            From biology to physics, Sir Jee draws it out so you finally get it. Pick a topic and watch him
            teach it live — no sign-up needed to look.
          </Typography>
        </Box>
        <Box sx={{ display: { xs: 'none', md: 'flex' }, justifyContent: 'center' }}>
          <SirJeeAvatar pose="point" width={210} alt="Sir Jee ready to teach a sample lesson" />
        </Box>
      </Box>

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(3, 1fr)' }, gap: 3 }}>
        {SAMPLES.map((s) => (
          <Box
            key={s.topic}
            component={RouterLink}
            to={`/board/${encodeURIComponent(s.topic)}`}
            sx={{
              textDecoration: 'none',
              display: 'flex',
              flexDirection: 'column',
              p: { xs: 3, md: 3.5 },
              borderRadius: '18px',
              background: theme.palette.paper.raised,
              border: `1px solid ${theme.palette.rule.line}`,
              boxShadow: '0 1px 2px rgba(28,24,21,0.04)',
              transition: 'transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease',
              '&:hover': {
                transform: 'translateY(-3px)',
                boxShadow: '0 16px 40px rgba(28,24,21,0.09)',
                borderColor: 'rgba(225,124,52,0.35)',
                '& .play': { background: theme.palette.chalk.main, color: '#fff' },
              },
            }}
          >
            <Box sx={{ mb: 2 }}>
              <Tag tone="teal">{s.subject}</Tag>
            </Box>
            <Typography
              sx={{
                fontFamily: '"Sora", sans-serif',
                fontWeight: 600,
                fontSize: '1.32rem',
                color: theme.palette.ink.strong,
                letterSpacing: '-0.01em',
                mb: 1,
              }}
            >
              {s.topic}
            </Typography>
            <Typography sx={{ fontSize: '0.92rem', lineHeight: 1.6, color: theme.palette.ink.body, flex: 1 }}>
              {s.blurb}
            </Typography>
            <Box sx={{ mt: 2.5, display: 'flex', alignItems: 'center', gap: 1 }}>
              <Box
                className="play"
                sx={{
                  width: 34,
                  height: 34,
                  borderRadius: '50%',
                  background: theme.palette.chalk.tint,
                  color: theme.palette.chalk.main,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  transition: 'all 0.2s ease',
                }}
              >
                <span className="material-symbols-outlined" style={{ fontSize: 20 }}>play_arrow</span>
              </Box>
              <Typography sx={{ fontSize: '0.9rem', fontWeight: 700, color: theme.palette.chalk.main }}>
                Watch lesson
              </Typography>
            </Box>
          </Box>
        ))}
      </Box>
    </Section>
  );
}
