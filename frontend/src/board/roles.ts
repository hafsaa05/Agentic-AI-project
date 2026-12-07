/* Semantic color roles for the lesson DSL, plus legacy hex remapping.

   The AI names a color by MEANING ("water", "energy", "heat"); this module is
   the single source of truth for what those roles look like on the warm cream
   board (#FFFDF9). Each role is a triple:
     stroke — outline / line / text-on-cream color (≥3:1 against the board)
     fill   — soft pastel shape fill (light enough that ink text reads on it)
     onFill — label color guaranteed ≥4.5:1 against that role's fill
   Diagram compilers resolve roles to explicit hexes at compile time; the
   renderer resolves whatever is left (roles on freeform items, legacy hexes).

   Legacy lessons carry dark-board hexes (near-white "chalk", bright yellows);
   mapColor() remaps those to ink-forward equivalents so old stored lessons and
   fallback-model output keep rendering exactly as before. */

export type RoleName =
  | 'ink'
  | 'muted'
  | 'highlight'
  | 'energy'
  | 'heat'
  | 'water'
  | 'plant'
  | 'biology'
  | 'process'
  | 'abstract'
  | 'structure';

export interface RoleColors {
  stroke: string;
  fill: string;
  onFill: string;
}

export const INK = '#2A2320';

/* Strokes reuse the hexes the legacy remap already outputs on this board,
   so role colors and remapped legacy colors converge on the same palette.
   (highlight uses the darker brand orange — #E17C34 is under 3:1 on cream.) */
export const ROLES: Record<RoleName, RoleColors> = {
  ink:       { stroke: '#2A2320', fill: '#F1EAE0', onFill: '#2A2320' },
  muted:     { stroke: '#857A6B', fill: '#F3EEE6', onFill: '#5B5348' },
  highlight: { stroke: '#CC6A24', fill: '#FBEADC', onFill: '#8A4A16' },
  energy:    { stroke: '#C4841C', fill: '#F9EDD4', onFill: '#7A5010' },
  heat:      { stroke: '#C4362E', fill: '#F9E3E0', onFill: '#8F241E' },
  water:     { stroke: '#2F6FB0', fill: '#E3EDF7', onFill: '#1F4E80' },
  plant:     { stroke: '#3F9D57', fill: '#E4F2E7', onFill: '#256B39' },
  biology:   { stroke: '#C25E86', fill: '#F8E7EE', onFill: '#8E3D5F' },
  process:   { stroke: '#2D6F6A', fill: '#E1EFED', onFill: '#1E4F4B' },
  abstract:  { stroke: '#6E52B3', fill: '#ECE7F7', onFill: '#4C3684' },
  structure: { stroke: '#7C4E28', fill: '#F2E8DD', onFill: '#5C3A1E' },
};

export function isRole(c?: string | null): c is RoleName {
  return !!c && Object.prototype.hasOwnProperty.call(ROLES, c);
}

/* ── Legacy dark-board palette remap ──────────────────────────────────────
   The v1/early-v2 DSL was written for a black board (near-white "chalk",
   bright yellows/greens). Those hexes are remapped to darker, ink-forward
   versions that read on cream while keeping meaning (blue stays blue). */

const COLOR_MAP: Record<string, string> = {
  '#e8e4d9': INK, // white chalk / default → ink
  '#e8e4e9': INK,
  '#ffffff': INK,
  '#fff': INK,
  '#f5c842': '#C4841C', // yellow → amber (headings, energy)
  '#5cb85c': '#3F9D57', // green
  '#3d8b3d': '#2F7D46', // dark-green fill
  '#5ba3e6': '#2F6FB0', // blue
  '#e07050': '#C4362E', // red / coral
  '#f0a050': '#CC6A24', // orange
  '#e88aaf': '#C25E86', // pink
  '#5ab8b8': '#2D6F6A', // teal
  '#9b7ed8': '#6E52B3', // purple
  '#8b6914': '#7C4E28', // brown fill
  '#b9c4b9': '#857A6B', // caption grey → muted ink
  '#2a3a2a': INK,
};

/* Deliberate pastel fills (all ROLES[*].fill values) are lighter than the
   luminance clamp threshold but must never be pulled down to ink. */
const KNOWN_FILL_HEXES = new Set(
  Object.values(ROLES).map((r) => r.fill.toLowerCase()),
);

function parseHex(hex: string): [number, number, number] | null {
  let h = hex.trim().replace('#', '');
  if (h.length === 3) h = h.split('').map((c) => c + c).join('');
  if (!/^[0-9a-fA-F]{6}$/.test(h)) return null;
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}

/** Perceived luma 0..1 (same weights the remap threshold was tuned against). */
function luma(rgb: [number, number, number]): number {
  return (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255;
}

/** Nearest legacy palette key by RGB distance → its remapped value. */
function snapToPalette(rgb: [number, number, number]): string {
  let best = INK;
  let bestDist = Infinity;
  for (const [key, mapped] of Object.entries(COLOR_MAP)) {
    const kRgb = parseHex(key);
    if (!kRgb) continue;
    const dist = (rgb[0] - kRgb[0]) ** 2 + (rgb[1] - kRgb[1]) ** 2 + (rgb[2] - kRgb[2]) ** 2;
    if (dist < bestDist) {
      bestDist = dist;
      best = mapped;
    }
  }
  return best;
}

/** Remap a DSL color (role name or hex) to its light-board equivalent. */
export function mapColor(c?: string | null): string {
  if (!c || c === 'none') return 'none';
  const key = c.trim().toLowerCase();
  if (isRole(key)) return ROLES[key].stroke;
  if (COLOR_MAP[key]) return COLOR_MAP[key];
  if (KNOWN_FILL_HEXES.has(key)) return c; // deliberate pastel fill — keep
  const rgb = parseHex(key);
  if (rgb) {
    const lum = luma(rgb);
    if (lum > 0.72) return INK; // too light to read on cream
    if (lum > 0.62) return snapToPalette(rgb); // mid-tone gamble → nearest known hue
  }
  return c;
}

/** Color for an outline/line: role → its stroke, otherwise legacy remap. */
export function resolveStroke(c?: string | null): string {
  const key = typeof c === 'string' ? c.trim().toLowerCase() : c;
  if (isRole(key)) return ROLES[key].stroke;
  return mapColor(c);
}

/** Color for a shape fill: role → its pastel fill, otherwise legacy remap. */
export function resolveFill(c?: string | null): string {
  const key = typeof c === 'string' ? c.trim().toLowerCase() : c;
  if (isRole(key)) return ROLES[key].fill;
  return mapColor(c);
}

/** Color for text sitting on the cream board: role → its stroke hue. */
export function resolveText(c?: string | null): string {
  const key = typeof c === 'string' ? c.trim().toLowerCase() : c;
  if (isRole(key)) return ROLES[key].stroke;
  return mapColor(c);
}
