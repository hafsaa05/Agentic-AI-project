import { describe, expect, it } from 'vitest';
import {
  INK,
  ROLES,
  isRole,
  mapColor,
  resolveFill,
  resolveStroke,
  resolveText,
} from './roles';

const BOARD_SURFACE = '#FFFDF9';

/* WCAG relative luminance + contrast ratio (the invariants the palette must
   satisfy by construction — tuning the hexes must keep these passing). */
function srgbToLinear(channel: number): number {
  const s = channel / 255;
  return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
}

function relLuminance(hex: string): number {
  const h = hex.replace('#', '');
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  return 0.2126 * srgbToLinear(r) + 0.7152 * srgbToLinear(g) + 0.0722 * srgbToLinear(b);
}

function contrast(a: string, b: string): number {
  const la = relLuminance(a);
  const lb = relLuminance(b);
  const [hi, lo] = la > lb ? [la, lb] : [lb, la];
  return (hi + 0.05) / (lo + 0.05);
}

describe('role palette invariants', () => {
  const entries = Object.entries(ROLES);

  it('every fill is a light pastel (reads as paper, not paint)', () => {
    for (const [role, c] of entries) {
      expect(relLuminance(c.fill), `${role}.fill ${c.fill}`).toBeGreaterThanOrEqual(0.78);
    }
  });

  it('every onFill label clears 4.5:1 on its own fill', () => {
    for (const [role, c] of entries) {
      expect(contrast(c.onFill, c.fill), `${role} onFill/fill`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('every stroke clears 3:1 on the cream board', () => {
    for (const [role, c] of entries) {
      expect(contrast(c.stroke, BOARD_SURFACE), `${role}.stroke ${c.stroke}`).toBeGreaterThanOrEqual(3.0);
    }
  });
});

describe('mapColor', () => {
  it('resolves role names to their stroke hue', () => {
    expect(mapColor('water')).toBe(ROLES.water.stroke);
    expect(mapColor('energy')).toBe(ROLES.energy.stroke);
    expect(mapColor('WATER')).toBe(ROLES.water.stroke); // case-insensitive
  });

  it('keeps the legacy dark-board remap table intact', () => {
    expect(mapColor('#e8e4d9')).toBe(INK);
    expect(mapColor('#ffffff')).toBe(INK);
    expect(mapColor('#f5c842')).toBe('#C4841C');
    expect(mapColor('#5ba3e6')).toBe('#2F6FB0');
    expect(mapColor('#e07050')).toBe('#C4362E');
    expect(mapColor('#b9c4b9')).toBe('#857A6B');
  });

  it('never munges the deliberate pastel role fills', () => {
    for (const [role, c] of Object.entries(ROLES)) {
      expect(mapColor(c.fill), `${role}.fill`).toBe(c.fill);
      expect(mapColor(c.fill.toUpperCase()), `${role}.fill uppercased`).toBe(c.fill.toUpperCase());
    }
  });

  it('clamps unknown near-white hexes to ink', () => {
    expect(mapColor('#fffff0')).toBe(INK);
    expect(mapColor('#f0f0f0')).toBe(INK);
  });

  it('snaps unknown mid-tone hexes to the nearest known hue', () => {
    // #a8b8a8 (luma ≈ 0.70) is closest to legacy caption grey #b9c4b9.
    expect(mapColor('#a8b8a8')).toBe('#857A6B');
  });

  it('passes dark readable hexes through unchanged', () => {
    expect(mapColor('#336699')).toBe('#336699');
    expect(mapColor(INK)).toBe(INK);
  });

  it('honors none/empty', () => {
    expect(mapColor('none')).toBe('none');
    expect(mapColor(undefined)).toBe('none');
    expect(mapColor(null)).toBe('none');
  });
});

describe('role resolvers', () => {
  it('resolveStroke / resolveFill / resolveText pick the right tuple member', () => {
    expect(resolveStroke('water')).toBe(ROLES.water.stroke);
    expect(resolveFill('water')).toBe(ROLES.water.fill);
    expect(resolveText('water')).toBe(ROLES.water.stroke);
    expect(resolveFill('Heat')).toBe(ROLES.heat.fill); // case-insensitive
  });

  it('falls back to legacy remap for hexes', () => {
    expect(resolveStroke('#e8e4d9')).toBe(INK);
    expect(resolveFill('#5ba3e6')).toBe('#2F6FB0');
    expect(resolveText('#b9c4b9')).toBe('#857A6B');
  });

  it('isRole distinguishes roles from hexes and junk', () => {
    expect(isRole('water')).toBe(true);
    expect(isRole('#2F6FB0')).toBe(false);
    expect(isRole('chartreuse')).toBe(false);
    expect(isRole(null)).toBe(false);
  });
});
