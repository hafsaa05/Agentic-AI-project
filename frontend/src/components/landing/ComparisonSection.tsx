import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import Section from '../ui/Section';
import Eyebrow from '../ui/Eyebrow';

type Val = 'yes' | 'no' | 'partial';

const COLS = ['Sir Jee', 'ChatGPT', 'NotebookLM', 'Maqsad', 'PrepMDCAT'];

const ROWS: { label: string; vals: Val[] }[] = [
  { label: 'Draws concepts live on a board', vals: ['yes', 'no', 'partial', 'no', 'no'] },
  { label: 'Two-way voice — interrupt any time', vals: ['yes', 'no', 'no', 'no', 'partial'] },
  { label: 'Teaches in Urdu', vals: ['yes', 'partial', 'partial', 'no', 'partial'] },
  { label: 'ECAT / MDCAT syllabus-native', vals: ['yes', 'no', 'no', 'yes', 'yes'] },
  { label: 'No uploads — just type a topic', vals: ['yes', 'yes', 'no', 'yes', 'yes'] },
  { label: 'Quiz, score & certificate', vals: ['yes', 'no', 'no', 'yes', 'yes'] },
  { label: 'On-demand, your own pace', vals: ['yes', 'yes', 'yes', 'no', 'yes'] },
];

function Mark({ v }: { v: Val }) {
  const theme = useTheme();
  if (v === 'yes')
    return (
      <span className="material-symbols-outlined" style={{ fontSize: 22, color: theme.palette.chalk.main, fontVariationSettings: "'FILL' 1" }}>
        check_circle
      </span>
    );
  if (v === 'partial')
    return (
      <span className="material-symbols-outlined" style={{ fontSize: 22, color: theme.palette.warm.main }}>
        remove
      </span>
    );
  return (
    <span className="material-symbols-outlined" style={{ fontSize: 20, color: theme.palette.ink.faint }}>
      close
    </span>
  );
}

export default function ComparisonSection() {
  const theme = useTheme();
  return (
    <Section id="compare" band>
      <Box sx={{ maxWidth: 720, mb: { xs: 4, md: 6 } }}>
        <Eyebrow tone="teal">The Sir Jee difference</Eyebrow>
        <Typography
          variant="h2"
          sx={{ mt: 2, fontSize: { xs: '2rem', md: '2.6rem' }, lineHeight: 1.12, color: theme.palette.ink.strong }}
        >
          How Sir Jee compares.
        </Typography>
        <Typography sx={{ mt: 2, fontSize: '1.05rem', lineHeight: 1.6, color: theme.palette.ink.body }}>
          Others summarise, drill, or lecture. Sir Jee actually teaches — drawing, talking, and
          checking that it stuck.
        </Typography>
      </Box>

      {/* table */}
      <Box sx={{ overflowX: 'auto', borderRadius: '20px', border: `1px solid ${theme.palette.rule.line}`, background: theme.palette.paper.raised }}>
        <Box sx={{ minWidth: 720 }}>
          {/* header */}
          <Box sx={{ display: 'grid', gridTemplateColumns: '1.6fr repeat(5, 1fr)', alignItems: 'stretch' }}>
            <Box sx={{ p: 2 }} />
            {COLS.map((c, i) => (
              <Box
                key={c}
                sx={{
                  p: 1.5,
                  textAlign: 'center',
                  background: i === 0 ? theme.palette.chalk.main : 'transparent',
                  borderTopLeftRadius: i === 0 ? 14 : 0,
                  borderTopRightRadius: i === 0 ? 14 : 0,
                  m: i === 0 ? 0.75 : 0,
                  mb: 0,
                }}
              >
                <Typography
                  sx={{
                    fontFamily: '"Sora", sans-serif',
                    fontWeight: 700,
                    fontSize: { xs: '0.86rem', md: '0.98rem' },
                    color: i === 0 ? '#FFFFFF' : theme.palette.ink.strong,
                    letterSpacing: '-0.01em',
                  }}
                >
                  {c}
                </Typography>
              </Box>
            ))}
          </Box>

          {/* rows */}
          {ROWS.map((row, ri) => (
            <Box
              key={row.label}
              sx={{
                display: 'grid',
                gridTemplateColumns: '1.6fr repeat(5, 1fr)',
                alignItems: 'center',
                borderTop: `1px solid ${theme.palette.rule.soft}`,
                background: ri % 2 ? 'transparent' : 'rgba(28,24,21,0.012)',
              }}
            >
              <Box sx={{ p: 2 }}>
                <Typography sx={{ fontSize: '0.92rem', fontWeight: 600, color: theme.palette.ink.body }}>
                  {row.label}
                </Typography>
              </Box>
              {row.vals.map((v, ci) => (
                <Box
                  key={ci}
                  sx={{
                    p: 1.5,
                    display: 'flex',
                    justifyContent: 'center',
                    alignItems: 'center',
                    alignSelf: 'stretch',
                    background: ci === 0 ? theme.palette.chalk.tint : 'transparent',
                    mx: ci === 0 ? 0.75 : 0,
                    ...(ci === 0 && ri === ROWS.length - 1 && { borderBottomLeftRadius: 14, borderBottomRightRadius: 14, mb: 0.75 }),
                  }}
                >
                  <Mark v={v} />
                </Box>
              ))}
            </Box>
          ))}
        </Box>
      </Box>

      <Typography sx={{ mt: 2, fontSize: '0.76rem', color: theme.palette.ink.faint, lineHeight: 1.6, maxWidth: 860 }}>
        Comparison based on publicly listed features as of June 2026. NotebookLM generates pre-rendered
        video/audio overviews from sources you upload; PrepMDCAT's visualisation explains existing
        diagrams rather than drawing lessons live; Maqsad centres on live human classes and MCQ banks.
      </Typography>

      {/* NotebookLM callout */}
      <Box
        sx={{
          mt: 4,
          p: { xs: 3, md: 4 },
          borderRadius: '20px',
          background: theme.palette.paper.raised,
          border: `1px solid ${theme.palette.rule.line}`,
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', md: 'auto 1fr' },
          gap: { xs: 2, md: 3 },
          alignItems: 'center',
        }}
      >
        <Box
          sx={{
            width: 54,
            height: 54,
            borderRadius: '15px',
            background: theme.palette.warm.tint,
            border: `1px solid ${theme.palette.warm.soft}`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <span className="material-symbols-outlined" style={{ fontSize: 28, color: theme.palette.warm.main }}>
            help
          </span>
        </Box>
        <Box>
          <Typography sx={{ fontFamily: '"Sora", sans-serif', fontWeight: 600, fontSize: '1.2rem', color: theme.palette.ink.strong, mb: 0.75 }}>
            “Isn't this just NotebookLM?”
          </Typography>
          <Typography sx={{ fontSize: '0.96rem', lineHeight: 1.65, color: theme.palette.ink.body }}>
            NotebookLM turns documents <em>you</em> upload into a pre-rendered video you watch once. Sir
            Jee needs no uploads — he teaches from a built-in MDCAT/ECAT brain, draws live as he speaks,
            lets you interrupt in Urdu, and quizzes you at the end.{' '}
            <Box component="span" sx={{ fontWeight: 700, color: theme.palette.ink.strong }}>
              NotebookLM makes a video from your notes; Sir Jee becomes the teacher you never had.
            </Box>
          </Typography>
        </Box>
      </Box>
    </Section>
  );
}
