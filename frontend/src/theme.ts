import { createTheme } from '@mui/material/styles';

// Sir Jee — "modern academic" design tokens for the marketing + app shell.
// Cool white surfaces, cyan-teal primary, amber accent, slate ink scale.
// The dark lesson/board UI keeps its own palette via theme/lessonTokens.ts.
// NOTE: token *names* (paper/ink/rule/chalk/warm) are kept stable so every
// surface re-themes from here — only the values changed during the rebrand.
declare module '@mui/material/styles' {
  interface Palette {
    paper: { base: string; raised: string; sunk: string };
    ink: { strong: string; body: string; muted: string; faint: string };
    rule: { line: string; soft: string };
    warm: { main: string; soft: string; tint: string };
    chalk: { main: string; soft: string; tint: string };
  }
  interface PaletteOptions {
    paper?: { base: string; raised: string; sunk: string };
    ink?: { strong: string; body: string; muted: string; faint: string };
    rule?: { line: string; soft: string };
    warm?: { main: string; soft: string; tint: string };
    chalk?: { main: string; soft: string; tint: string };
  }
}

// Core palette — warm cream paper, near-black ink, single orange accent.
const PAPER_BASE = '#F6EEE2'; // warm cream page background
const PAPER_RAISED = '#FFFDFA'; // warm white — cards / elevated surfaces
const PAPER_SUNK = '#ECE0CD'; // tan — recessed bands / footer

const INK_STRONG = '#1C1815'; // warm near-black — headings, dark CTA pills
const INK_BODY = '#5B5348'; // warm brown-gray — body
const INK_MUTED = '#857A6B'; // muted stone — secondary
const INK_FAINT = '#B4A996'; // faint stone — tertiary

const RULE_LINE = '#E7DAC6'; // warm sand — borders
const RULE_SOFT = '#F0E7D8'; // softer dividers

const CHALK_MAIN = '#2B211A'; // espresso — brand marks, icon tiles, borders
const CHALK_DARK = '#17110C';
const CHALK_LIGHT = '#4A3B2E';
const CHALK_SOFT = 'rgba(43,33,26,0.10)';
const CHALK_TINT = 'rgba(43,33,26,0.05)';

const WARM_MAIN = '#E17C34'; // orange — accent word, highlight marker, CTA energy
const WARM_SOFT = 'rgba(225,124,52,0.16)';
const WARM_TINT = 'rgba(225,124,52,0.08)';

const DISPLAY_FONT = '"Sora", system-ui, sans-serif';
const BODY_FONT = '"Plus Jakarta Sans", system-ui, sans-serif';

const theme = createTheme({
  palette: {
    mode: 'light',
    primary: {
      main: CHALK_MAIN,
      dark: CHALK_DARK,
      light: CHALK_LIGHT,
      contrastText: '#FFFFFF',
    },
    secondary: {
      main: WARM_MAIN,
      contrastText: '#3A2402',
    },
    background: {
      default: PAPER_BASE,
      paper: PAPER_RAISED,
    },
    text: {
      primary: INK_STRONG,
      secondary: INK_BODY,
    },
    error: { main: '#DC2626' },
    success: { main: '#16A34A' },
    paper: { base: PAPER_BASE, raised: PAPER_RAISED, sunk: PAPER_SUNK },
    ink: { strong: INK_STRONG, body: INK_BODY, muted: INK_MUTED, faint: INK_FAINT },
    rule: { line: RULE_LINE, soft: RULE_SOFT },
    warm: { main: WARM_MAIN, soft: WARM_SOFT, tint: WARM_TINT },
    chalk: { main: CHALK_MAIN, soft: CHALK_SOFT, tint: CHALK_TINT },
  },
  typography: {
    fontFamily: BODY_FONT,
    h1: { fontFamily: DISPLAY_FONT, fontWeight: 800, letterSpacing: '-0.03em' },
    h2: { fontFamily: DISPLAY_FONT, fontWeight: 700, letterSpacing: '-0.025em' },
    h3: { fontFamily: DISPLAY_FONT, fontWeight: 600, letterSpacing: '-0.02em' },
    button: { textTransform: 'none', fontWeight: 600, letterSpacing: '0.005em' },
  },
  shape: {
    borderRadius: 16,
  },
  components: {
    MuiCssBaseline: {
      styleOverrides: {
        body: {
          backgroundColor: PAPER_BASE,
          color: INK_STRONG,
          minHeight: '100vh',
          WebkitFontSmoothing: 'antialiased',
        },
        '::selection': {
          background: 'rgba(225,124,52,0.20)',
        },
      },
    },
    MuiButton: {
      defaultProps: { disableElevation: true },
      styleOverrides: {
        root: {
          borderRadius: 999,
          fontFamily: BODY_FONT,
        },
      },
    },
    MuiChip: {
      styleOverrides: {
        root: { fontFamily: BODY_FONT },
      },
    },
    MuiCheckbox: {
      styleOverrides: {
        root: {
          color: INK_FAINT,
          '&.Mui-checked': { color: CHALK_MAIN },
        },
      },
    },
  },
});

export default theme;
