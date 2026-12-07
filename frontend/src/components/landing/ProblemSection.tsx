import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import Section from '../ui/Section';
import Eyebrow from '../ui/Eyebrow';
import FeatureCard from '../ui/FeatureCard';

const PAINS = [
  {
    icon: 'payments',
    title: 'Tutors cost a fortune',
    body: 'A good MDCAT or ECAT tutor charges Rs 15,000–50,000+ a month. For most families, that is simply out of reach.',
  },
  {
    icon: 'groups',
    title: 'Academies teach to the crowd',
    body: 'One teacher, hundreds of students, a single pace. Fall behind once and the class never waits for you.',
  },
  {
    icon: 'description',
    title: 'ChatGPT buries you in text',
    body: 'Walls of text you scroll, nod at, and forget by morning. Plain words do not stick the night before a test.',
  },
  {
    icon: 'translate',
    title: 'English-only, but you think in Urdu',
    body: 'Concepts feel foreign when nobody explains them in the language that actually lives in your head.',
  },
];

export default function ProblemSection() {
  const theme = useTheme();
  return (
    <Section band>
      <Box sx={{ maxWidth: 680, mb: { xs: 5, md: 7 } }}>
        <Eyebrow tone="muted">The problem</Eyebrow>
        <Typography
          variant="h2"
          sx={{ mt: 2, fontSize: { xs: '2rem', md: '2.6rem' }, lineHeight: 1.12, color: theme.palette.ink.strong }}
        >
          Every MDCAT &amp; ECAT student knows this feeling.
        </Typography>
        <Typography sx={{ mt: 2, fontSize: '1.05rem', lineHeight: 1.6, color: theme.palette.ink.body }}>
          The dream is a doctor or an engineer. The barrier is almost never intelligence — it is access.
        </Typography>
      </Box>

      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr', md: 'repeat(4, 1fr)' },
          gap: 2.5,
        }}
      >
        {PAINS.map((p) => (
          <FeatureCard key={p.title} icon={p.icon} title={p.title}>
            {p.body}
          </FeatureCard>
        ))}
      </Box>
    </Section>
  );
}
