/**
 * Shared design tokens for the lesson / board experience.
 * Mirrors the warm "Sir Jee" brand palette from theme.ts — warm cream paper,
 * espresso ink/brand, single orange accent, Sora + Plus Jakarta type.
 * The board is a light cream "smart board" (like the landing hero), so lesson
 * ink reads on paper; DrawCommand remaps the DSL's dark-board colors to match.
 * Keep these values in lock-step with theme.ts so the board never drifts.
 */
export const L = {
  paper: {
    base: '#F6EEE2',
    raised: '#FFFDFA',
    sunk: '#ECE0CD',
  },
  ink: {
    strong: '#1C1815',
    body: '#5B5348',
    muted: '#857A6B',
    faint: '#B4A996',
  },
  rule: {
    line: '#E7DAC6',
    soft: '#F0E7D8',
  },
  chalk: {
    main: '#2B211A',
    dark: '#17110C',
    light: '#4A3B2E',
    tint: 'rgba(43,33,26,0.05)',
    soft: 'rgba(43,33,26,0.10)',
    border: 'rgba(43,33,26,0.22)',
    glow: 'rgba(43,33,26,0.16)',
  },
  warm: {
    main: '#E17C34',
    dark: '#CC6A24',
    tint: 'rgba(225,124,52,0.08)',
    soft: 'rgba(225,124,52,0.16)',
    border: 'rgba(225,124,52,0.30)',
  },
  success: {
    main: '#2F8A4A',
    tint: 'rgba(47,138,74,0.08)',
    soft: 'rgba(47,138,74,0.15)',
    border: 'rgba(47,138,74,0.32)',
  },
  error: {
    main: '#DC2626',
    tint: 'rgba(220,38,38,0.06)',
    soft: 'rgba(220,38,38,0.14)',
    border: 'rgba(220,38,38,0.32)',
  },
  /** The lesson board — a light cream "smart board" matching the landing hero */
  board: {
    surface: '#FFFDF9',   // cream screen
    grid: '#EADCC6',      // warm ruled-paper grid lines
    bezel: 'linear-gradient(160deg, #352C25 0%, #221B16 100%)', // dark monitor shell
    ink: '#2A2320',       // default board ink (text / strokes)
    surround: '#ECE0CD',
  },
  font: {
    display: '"Sora", system-ui, sans-serif',
    body: '"Plus Jakarta Sans", system-ui, sans-serif',
    mono: '"JetBrains Mono", monospace',
    hand: '"Caveat", cursive',
  },
  shadow: {
    card: '0 1px 2px rgba(28,24,21,0.05), 0 18px 44px rgba(28,24,21,0.09)',
    warm: '0 6px 20px rgba(225,124,52,0.28)',
  },
} as const;
