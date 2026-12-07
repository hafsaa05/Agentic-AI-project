import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import Section from '../ui/Section';
import Eyebrow from '../ui/Eyebrow';
import Tag from '../ui/Tag';

const EXAMS = [
  {
    code: 'MDCAT',
    sub: 'Medical & dental colleges',
    align: 'PMDC MDCAT 2026 · NUMS',
    subjects: ['Biology', 'Chemistry', 'Physics', 'English', 'Logical Reasoning'],
    samples: ['Glycolysis', 'The nephron', 'Bonding', 'Le Chatelier'],
  },
  {
    code: 'ECAT',
    sub: 'Engineering universities',
    align: 'HEC ECAT · UET · NUST · GIKI',
    subjects: ['Mathematics', 'Physics', 'Chemistry', 'English', 'Computer'],
    samples: ['Projectile motion', 'Integration', 'Logic gates', 'Vectors'],
  },
];

export default function SubjectsSection() {
  const theme = useTheme();
  return (
    <Section id="subjects">
      <Box sx={{ maxWidth: 680, mb: { xs: 5, md: 7 } }}>
        <Eyebrow tone="teal">Coverage</Eyebrow>
        <Typography
          variant="h2"
          sx={{ mt: 2, fontSize: { xs: '2rem', md: '2.6rem' }, lineHeight: 1.12, color: theme.palette.ink.strong }}
        >
          Built for the exams that decide your future.
        </Typography>
        <Typography sx={{ mt: 2, fontSize: '1.05rem', lineHeight: 1.6, color: theme.palette.ink.body }}>
          Every subject on the entry-test syllabus — taught the way a real teacher would, one concept
          at a time.
        </Typography>
      </Box>

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 3 }}>
        {EXAMS.map((e) => (
          <Box
            key={e.code}
            sx={{
              position: 'relative',
              p: { xs: 3, md: 4 },
              borderRadius: '20px',
              background: theme.palette.paper.raised,
              border: `1px solid ${theme.palette.rule.line}`,
              boxShadow: '0 1px 2px rgba(28,24,21,0.04)',
              overflow: 'hidden',
            }}
          >
            <Box
              sx={{
                position: 'absolute',
                top: 0,
                left: 0,
                right: 0,
                height: 4,
                background: `linear-gradient(90deg, ${theme.palette.chalk.main}, ${theme.palette.warm.main})`,
              }}
            />
            <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1.5, mb: 0.5 }}>
              <Typography
                sx={{
                  fontFamily: '"Sora", sans-serif',
                  fontWeight: 800,
                  fontSize: '1.8rem',
                  color: theme.palette.ink.strong,
                  letterSpacing: '-0.02em',
                }}
              >
                {e.code}
              </Typography>
              <Typography sx={{ fontSize: '0.92rem', color: theme.palette.ink.muted }}>{e.sub}</Typography>
            </Box>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.6, mb: 2.5 }}>
              <span className="material-symbols-outlined" style={{ fontSize: 16, color: theme.palette.chalk.main }}>
                verified
              </span>
              <Typography
                sx={{
                  fontSize: '0.78rem',
                  fontWeight: 600,
                  color: theme.palette.chalk.main,
                  fontFamily: '"JetBrains Mono", monospace',
                  letterSpacing: '0.02em',
                }}
              >
                {e.align}
              </Typography>
            </Box>

            <Typography sx={{ fontSize: '0.72rem', fontWeight: 700, letterSpacing: '0.12em', textTransform: 'uppercase', color: theme.palette.ink.faint, mb: 1.25 }}>
              Subjects
            </Typography>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mb: 2.5 }}>
              {e.subjects.map((s) => (
                <Tag key={s} tone="teal">{s}</Tag>
              ))}
            </Box>

            <Typography sx={{ fontSize: '0.72rem', fontWeight: 700, letterSpacing: '0.12em', textTransform: 'uppercase', color: theme.palette.ink.faint, mb: 1.25 }}>
              Try a topic
            </Typography>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
              {e.samples.map((s) => (
                <Tag key={s} tone="neutral" icon="play_circle">{s}</Tag>
              ))}
            </Box>
          </Box>
        ))}
      </Box>
    </Section>
  );
}
