import { useState, useRef } from 'react';
import type { KeyboardEvent } from 'react';
import { useNavigate, Link as RouterLink } from 'react-router-dom';
import type { LessonLength } from '../types/lesson';
import Box from '@mui/material/Box';
import Container from '@mui/material/Container';
import Typography from '@mui/material/Typography';
import CircularProgress from '@mui/material/CircularProgress';
import { useTheme } from '@mui/material/styles';
import type { Theme } from '@mui/material/styles';
import MarketingShell from '../components/layout/MarketingShell';
import BrandMark from '../components/layout/BrandMark';
import Eyebrow from '../components/ui/Eyebrow';
import Button from '../components/ui/Button';
import { useRecaptcha } from '../hooks/useRecaptcha';
import { validateTopic, validateName } from '../utils/validation';

type Language = 'english' | 'urdu';
type Difficulty = 'beginner' | 'intermediate' | 'advanced';
type Length = LessonLength;
type QuizMode = 'quiz' | 'teach';
type ResearchMode = 'web' | 'offline';

// A few MDCAT / ECAT topics to seed the input — one tap fills it in.
const EXAMPLE_TOPICS = [
  'Enzyme inhibition',
  'Projectile motion',
  'The cell cycle',
  "Newton's laws of motion",
  'Redox reactions',
];

const LANGUAGES: { value: Language; label: string }[] = [
  { value: 'english', label: 'English' },
  { value: 'urdu', label: 'اردو' },
];

const LEVELS: { value: Difficulty; label: string }[] = [
  { value: 'beginner', label: 'Beginner' },
  { value: 'intermediate', label: 'Intermediate' },
  { value: 'advanced', label: 'Advanced' },
];

// Length is BREADTH (how much ground a lesson covers) for the first three, and
// then MAX adds a third axis on top: FIDELITY. Max is the only tier that spends
// budget on the picture rather than on more of them — 3D glyphs, more diagrams
// per scene, more labelled parts. The other two axes are unchanged by it:
// breadth stays at the detailed setting, depth stays on the quiz/teach toggle.
const LENGTHS: { value: Length; label: string }[] = [
  { value: 'micro', label: 'Very short' },
  { value: 'short', label: 'Short' },
  { value: 'detailed', label: 'Detailed' },
  { value: 'max', label: 'Max' },
];

// "Just teach" drops the quiz and spends that budget on explanation instead:
// more steps per scene, longer narration, worked examples (see the backend's
// TEACH_ONLY_DIRECTIVE). Defaults to "quiz" so the existing flow is unchanged.
const QUIZ_MODES: { value: QuizMode; label: string }[] = [
  { value: 'quiz', label: 'Quiz me' },
  { value: 'teach', label: 'Just teach' },
];

// Research is the single most expensive stage of a lesson: a grounded run bills
// around 150k input tokens plus a per-search fee, against roughly 5k for the
// lesson call itself. Worth every token for a topic that moves (a 2026 exam
// syllabus, a live news event); wasted on one the model already knows cold.
//
// So it is OPT-IN, and "Skip search" leads. Turning it on also moves the whole
// request to the premium model at any length (the search tool needs one), which
// is the other half of what it costs — see resolve_claude_model in the backend.
const RESEARCH_MODES: { value: ResearchMode; label: string }[] = [
  { value: 'offline', label: 'Skip search' },
  { value: 'web', label: 'Search the web' },
];

const TRUST = [
  { icon: 'lock_open', label: 'No sign-up needed' },
  { icon: 'payments', label: 'Free to start' },
  { icon: 'translate', label: 'Urdu + English' },
];

/**
 * Details page for the "Start a free lesson" flow.
 *
 * The learner only has to type a topic — that's the one field lesson
 * generation needs. Everything else (language, level, name) is an optional
 * refinement, tucked below so the fast path stays a single input + button.
 *
 * On submit we run reCAPTCHA and hand off to the board, passing the learner
 * inputs via router state; BoardPage falls back to defaults for anything blank.
 */
export default function StartPage() {
  const theme = useTheme();
  const navigate = useNavigate();
  const { executeRecaptcha } = useRecaptcha();

  const [topic, setTopic] = useState('');
  const [name, setName] = useState('');
  const [language, setLanguage] = useState<Language>('english');
  const [difficulty, setDifficulty] = useState<Difficulty>('beginner');
  const [length, setLength] = useState<Length>('detailed');
  const [quizMode, setQuizMode] = useState<QuizMode>('quiz');
  const [researchMode, setResearchMode] = useState<ResearchMode>('offline');

  const [topicError, setTopicError] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const topicRef = useRef<HTMLInputElement>(null);

  const canSubmit = topic.trim().length >= 2 && !submitting;

  const handleSubmit = async () => {
    const tErr = validateTopic(topic);
    const nErr = name.trim() ? validateName(name) : null;
    setTopicError(tErr);
    setNameError(nErr);
    if (tErr || nErr) {
      if (tErr) topicRef.current?.focus();
      return;
    }

    setSubmitting(true);
    const trimmedTopic = topic.trim();
    let recaptchaToken = '';
    try {
      recaptchaToken = await executeRecaptcha('generate_lesson');
    } catch {
      recaptchaToken = '';
    }

    navigate(`/board/${encodeURIComponent(trimmedTopic)}`, {
      state: {
        name: name.trim() || undefined,
        ageGroup: '18-25', // MDCAT/ECAT audience — fixed, not a form field
        difficulty,
        language,
        length,
        includeQuiz: quizMode === 'quiz',
        webSearch: researchMode === 'web',
        recaptchaToken,
      },
    });
  };

  const handleTopicKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      handleSubmit();
    }
  };

  const fieldReset = (setter: (v: string) => void, errSetter: (v: string | null) => void) =>
    (value: string) => {
      setter(value);
      errSetter(null);
    };

  const setTopicValue = fieldReset(setTopic, setTopicError);
  const setNameValue = fieldReset(setName, setNameError);

  return (
    <MarketingShell>
      {/* Slim header — logo home link only; the page itself is the CTA. */}
      <Box
        component="header"
        sx={{
          py: 2.5,
          borderBottom: `1px solid ${theme.palette.rule.soft}`,
        }}
      >
        <Container
          maxWidth="lg"
          sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}
        >
          <Box component={RouterLink} to="/" sx={{ textDecoration: 'none' }}>
            <BrandMark size="sm" />
          </Box>
          <Box
            component={RouterLink}
            to="/"
            sx={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 0.5,
              textDecoration: 'none',
              fontSize: '0.88rem',
              fontWeight: 600,
              color: theme.palette.ink.muted,
              transition: 'color 0.18s ease',
              '&:hover': { color: theme.palette.ink.strong },
            }}
          >
            <span className="material-symbols-outlined" style={{ fontSize: 18 }}>
              arrow_back
            </span>
            Back
          </Box>
        </Container>
      </Box>

      <Container
        maxWidth="sm"
        sx={{ flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'center', py: { xs: 6, md: 8 } }}
      >
        <Box sx={{ textAlign: 'center', mb: 4 }}>
          <Box sx={{ display: 'flex', justifyContent: 'center', mb: 2 }}>
            <Eyebrow tone="amber">Free lesson</Eyebrow>
          </Box>
          <Typography
            variant="h1"
            sx={{
              fontSize: { xs: '2.1rem', md: '2.7rem' },
              lineHeight: 1.08,
              color: theme.palette.ink.strong,
            }}
          >
            What do you want to learn?
          </Typography>
          <Typography
            sx={{
              mt: 2,
              fontSize: { xs: '1rem', md: '1.08rem' },
              lineHeight: 1.6,
              color: theme.palette.ink.body,
              maxWidth: 440,
              mx: 'auto',
            }}
          >
            Type any MDCAT or ECAT topic. Sir Jee will draw it on the board, explain it in your
            language, and — if you want — quiz you until it sticks.
          </Typography>
        </Box>

        {/* The essential field — topic. */}
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 1.25,
            px: 2.25,
            py: 0.5,
            minHeight: 62,
            background: theme.palette.paper.raised,
            border: `2px solid ${topicError ? theme.palette.error.main : theme.palette.rule.line}`,
            borderRadius: 3,
            boxShadow: '0 6px 22px rgba(15,23,42,0.06)',
            transition: 'border-color 0.18s ease, box-shadow 0.18s ease',
            '&:focus-within': {
              borderColor: theme.palette.chalk.main,
              boxShadow: `0 0 0 4px ${theme.palette.chalk.tint}, 0 6px 22px rgba(15,23,42,0.06)`,
            },
          }}
        >
          <span
            className="material-symbols-outlined"
            style={{ fontSize: 22, color: theme.palette.chalk.main, flexShrink: 0 }}
          >
            edit
          </span>
          <Box
            component="input"
            ref={topicRef}
            autoFocus
            value={topic}
            onChange={(e: React.ChangeEvent<HTMLInputElement>) => setTopicValue(e.target.value)}
            onKeyDown={handleTopicKeyDown}
            placeholder="e.g. Enzyme inhibition"
            maxLength={200}
            aria-label="Lesson topic"
            sx={{
              flex: 1,
              border: 'none',
              outline: 'none',
              background: 'transparent',
              fontFamily: theme.typography.fontFamily,
              fontSize: '1.08rem',
              fontWeight: 500,
              color: theme.palette.ink.strong,
              '&::placeholder': { color: theme.palette.ink.faint, fontWeight: 400 },
            }}
          />
        </Box>
        {topicError && (
          <Typography sx={{ mt: 1, ml: 0.5, fontSize: '0.82rem', color: theme.palette.error.main }}>
            {topicError}
          </Typography>
        )}

        {/* Example seeds. */}
        <Box sx={{ mt: 2, display: 'flex', flexWrap: 'wrap', gap: 1, alignItems: 'center' }}>
          <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted, mr: 0.5 }}>
            Try:
          </Typography>
          {EXAMPLE_TOPICS.map((ex) => (
            <Box
              key={ex}
              component="button"
              type="button"
              onClick={() => {
                setTopicValue(ex);
                topicRef.current?.focus();
              }}
              sx={{
                cursor: 'pointer',
                px: 1.4,
                py: 0.5,
                borderRadius: 999,
                fontFamily: theme.typography.fontFamily,
                fontSize: '0.8rem',
                fontWeight: 500,
                color: theme.palette.ink.body,
                background: theme.palette.paper.raised,
                border: `1px solid ${theme.palette.rule.line}`,
                transition: 'all 0.16s ease',
                '&:hover': {
                  borderColor: theme.palette.chalk.main,
                  color: theme.palette.chalk.main,
                  background: theme.palette.chalk.tint,
                },
              }}
            >
              {ex}
            </Box>
          ))}
        </Box>

        {/* Optional refinements. */}
        <Box
          sx={{
            mt: 4,
            p: { xs: 2.25, md: 3 },
            background: theme.palette.paper.raised,
            border: `1px solid ${theme.palette.rule.line}`,
            borderRadius: 3,
            display: 'flex',
            flexDirection: 'column',
            gap: 3,
          }}
        >
          <FieldRow label="Language" hint="How Sir Jee speaks & writes">
            <Segmented
              options={LANGUAGES}
              value={language}
              onChange={setLanguage}
              theme={theme}
            />
          </FieldRow>

          <FieldRow label="Level" hint="How deep to go">
            <Segmented
              options={LEVELS}
              value={difficulty}
              onChange={setDifficulty}
              theme={theme}
            />
          </FieldRow>

          <FieldRow label="Quiz" hint="Just teach = no quiz, deeper explanation">
            <Segmented
              options={QUIZ_MODES}
              value={quizMode}
              onChange={setQuizMode}
              theme={theme}
            />
          </FieldRow>

          <FieldRow label="Research" hint="Search the web for a topic that changes · costs more, uses the stronger model">
            <Segmented
              options={RESEARCH_MODES}
              value={researchMode}
              onChange={setResearchMode}
              theme={theme}
            />
          </FieldRow>

          <FieldRow label="Length" hint="Very short = fastest demo · Detailed = full lesson">
            <Segmented
              options={LENGTHS}
              value={length}
              onChange={setLength}
              theme={theme}
            />
          </FieldRow>

          <FieldRow label="Your name" hint="Optional — personalises the lesson">
            <Box
              component="input"
              value={name}
              onChange={(e: React.ChangeEvent<HTMLInputElement>) => setNameValue(e.target.value)}
              placeholder="Learner"
              maxLength={50}
              aria-label="Your name (optional)"
              sx={{
                width: '100%',
                boxSizing: 'border-box',
                px: 1.75,
                py: 1.25,
                borderRadius: 2,
                border: `1.5px solid ${nameError ? theme.palette.error.main : theme.palette.rule.line}`,
                outline: 'none',
                background: theme.palette.paper.base,
                fontFamily: theme.typography.fontFamily,
                fontSize: '0.95rem',
                color: theme.palette.ink.strong,
                transition: 'border-color 0.18s ease',
                '&::placeholder': { color: theme.palette.ink.faint },
                '&:focus': { borderColor: theme.palette.chalk.main, background: theme.palette.paper.raised },
              }}
            />
          </FieldRow>
          {nameError && (
            <Typography sx={{ mt: -1.5, fontSize: '0.82rem', color: theme.palette.error.main }}>
              {nameError}
            </Typography>
          )}
        </Box>

        {/* Submit. */}
        <Button
          variant="accent"
          size="lg"
          onClick={handleSubmit}
          disabled={!canSubmit}
          sx={{ mt: 4, width: '100%', opacity: canSubmit ? 1 : 0.55 }}
          endIcon={
            submitting ? (
              <CircularProgress size={18} thickness={5} sx={{ color: '#3A2402' }} />
            ) : (
              <span className="material-symbols-outlined" style={{ fontSize: 20 }}>
                arrow_forward
              </span>
            )
          }
        >
          {submitting ? 'Preparing your lesson…' : 'Start lesson'}
        </Button>

        <Box
          sx={{
            mt: 3,
            display: 'flex',
            flexWrap: 'wrap',
            justifyContent: 'center',
            gap: { xs: 1.5, sm: 2.5 },
          }}
        >
          {TRUST.map((t) => (
            <Box key={t.label} sx={{ display: 'flex', alignItems: 'center', gap: 0.6 }}>
              <span
                className="material-symbols-outlined"
                style={{ fontSize: 17, color: theme.palette.chalk.main }}
              >
                {t.icon}
              </span>
              <Typography sx={{ fontSize: '0.82rem', color: theme.palette.ink.muted, fontWeight: 500 }}>
                {t.label}
              </Typography>
            </Box>
          ))}
        </Box>
      </Container>
    </MarketingShell>
  );
}

// ── Small building blocks ─────────────────────────────────────────

function FieldRow({
  label,
  hint,
  children,
}: {
  label: string;
  hint: string;
  children: React.ReactNode;
}) {
  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: { xs: 'column', sm: 'row' },
        alignItems: { xs: 'stretch', sm: 'center' },
        justifyContent: 'space-between',
        gap: { xs: 1, sm: 2 },
      }}
    >
      <Box sx={{ minWidth: 0 }}>
        <Typography sx={{ fontSize: '0.92rem', fontWeight: 600, color: 'ink.strong' }}>
          {label}
        </Typography>
        <Typography sx={{ fontSize: '0.78rem', color: 'ink.muted' }}>{hint}</Typography>
      </Box>
      <Box sx={{ flexShrink: 0 }}>{children}</Box>
    </Box>
  );
}

function Segmented<T extends string>({
  options,
  value,
  onChange,
  theme,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
  theme: Theme;
}) {
  return (
    <Box
      sx={{
        display: 'inline-flex',
        p: 0.5,
        gap: 0.5,
        borderRadius: 999,
        background: theme.palette.paper.base,
        border: `1px solid ${theme.palette.rule.line}`,
      }}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <Box
            key={opt.value}
            component="button"
            type="button"
            onClick={() => onChange(opt.value)}
            sx={{
              cursor: 'pointer',
              px: 1.8,
              py: 0.7,
              borderRadius: 999,
              border: 'none',
              fontFamily: theme.typography.fontFamily,
              fontSize: '0.85rem',
              fontWeight: 600,
              whiteSpace: 'nowrap',
              transition: 'all 0.16s ease',
              color: active ? '#FBF6EE' : theme.palette.ink.muted,
              background: active
                ? 'linear-gradient(180deg, #2E241C 0%, #1C1815 100%)'
                : 'transparent',
              boxShadow: active ? '0 4px 12px rgba(28,24,21,0.28)' : 'none',
              '&:hover': active ? {} : { color: theme.palette.ink.strong },
            }}
          >
            {opt.label}
          </Box>
        );
      })}
    </Box>
  );
}
