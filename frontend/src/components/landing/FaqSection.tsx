import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import Accordion from '@mui/material/Accordion';
import AccordionSummary from '@mui/material/AccordionSummary';
import AccordionDetails from '@mui/material/AccordionDetails';
import { useTheme } from '@mui/material/styles';
import Section from '../ui/Section';
import Eyebrow from '../ui/Eyebrow';

const FAQS = [
  {
    q: 'Is Sir Jee free?',
    a: 'You can start learning for free, no card required. Premium plans for unlimited lessons are on the way.',
  },
  {
    q: 'Can it really teach in Urdu?',
    a: 'Yes. Sir Jee explains in Urdu, English, or the natural mix of both that most Pakistani students actually use.',
  },
  {
    q: 'Which exams and boards does it cover?',
    a: 'MDCAT (PMDC & NUMS) and ECAT (HEC / UET / NUST / GIKI), across every subject on the entry-test syllabus.',
  },
  {
    q: 'Is the content accurate and syllabus-aligned?',
    a: 'Lessons are built around the entry-test syllabus and show their working. Like any AI it can occasionally err, so we encourage you to verify key facts — but it is designed to teach the exam, not generic theory.',
  },
  {
    q: 'Do I need to upload my notes or books?',
    a: 'No. Just type a topic. Sir Jee teaches from a built-in MDCAT/ECAT brain — no PDFs, no setup.',
  },
  {
    q: 'Does it work on my phone?',
    a: 'Yes. Sir Jee runs in any modern browser on a phone, tablet, or laptop.',
  },
];

export default function FaqSection() {
  const theme = useTheme();
  return (
    <Section id="faq" maxWidth="md">
      <Box sx={{ mb: { xs: 4, md: 6 } }}>
        <Eyebrow tone="teal">Questions</Eyebrow>
        <Typography
          variant="h2"
          sx={{ mt: 2, fontSize: { xs: '2rem', md: '2.6rem' }, lineHeight: 1.12, color: theme.palette.ink.strong }}
        >
          Everything you might be wondering.
        </Typography>
      </Box>

      <Box>
        {FAQS.map((f) => (
          <Accordion
            key={f.q}
            disableGutters
            elevation={0}
            sx={{
              background: 'transparent',
              border: 'none',
              borderBottom: `1px solid ${theme.palette.rule.line}`,
              '&:before': { display: 'none' },
            }}
          >
            <AccordionSummary
              expandIcon={
                <span className="material-symbols-outlined" style={{ color: theme.palette.chalk.main }}>
                  expand_more
                </span>
              }
              sx={{ px: 0, py: 1.25 }}
            >
              <Typography sx={{ fontWeight: 700, fontSize: '1.05rem', color: theme.palette.ink.strong }}>
                {f.q}
              </Typography>
            </AccordionSummary>
            <AccordionDetails sx={{ px: 0, pb: 2.5, pt: 0 }}>
              <Typography sx={{ fontSize: '0.96rem', lineHeight: 1.7, color: theme.palette.ink.body, maxWidth: 640 }}>
                {f.a}
              </Typography>
            </AccordionDetails>
          </Accordion>
        ))}
      </Box>
    </Section>
  );
}
