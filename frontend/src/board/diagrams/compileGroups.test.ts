import { describe, expect, it } from 'vitest';
import type { DiagramBlock } from '../../types/lesson';
import { ICON_NAMES, drawIcon } from '../icons';
import { transformPath } from '../icons/svgPath';
import { pathBBox } from './audit';
import { auditDiagram } from './audit';
import { compileDiagram } from './index';
import { compileGroups } from './compileGroups';

const block = (groups: DiagramBlock['groups']): DiagramBlock => ({
  block: 'diagram', placement: 'full', width: 0, height: 0, items: [], kind: 'groups', groups,
});

describe('compileGroups', () => {
  it('draws two parties within the board contract', () => {
    const c = compileGroups(block([
      { text: 'Democrats', icon: 'donkey', role: 'water', points: ['Bigger federal role', 'Left / liberal'] },
      { text: 'Republicans', icon: 'elephant', role: 'heat', points: ['Smaller government'] },
    ]))!;
    expect(c).not.toBeNull();
    expect(auditDiagram(c)).toEqual([]);
    expect(c.width).toBeLessThanOrEqual(640);
    const texts = c.items.filter((i) => i.type === 'text').map((i) => (i as { content: string }).content);
    expect(texts).toContain('DEMOCRATS');
    expect(texts).toContain('Smaller government');
  });

  it('fits three groups, with and without an icon', () => {
    const c = compileDiagram(block([{ text: 'House', icon: 'government_building' }, { text: 'Senate' }, { text: 'Courts', icon: 'gavel' }]))!;
    expect(c.width).toBeLessThanOrEqual(640);
    expect(auditDiagram(c)).toEqual([]);
  });

  it('needs at least two groups', () => {
    expect(compileGroups(block([{ text: 'Alone' }]))).toBeNull();
  });
});

describe('icons', () => {
  it('every icon stays inside its square', () => {
    for (const name of ICON_NAMES) {
      const items = drawIcon(name, 100, 50, 48, '#2F6FB0', '#F1EAE0');
      expect(items.length, name).toBeGreaterThan(0);
      for (const it of items) {
        const b = pathBBox((it as { d: string }).d)!;
        expect(b, name).not.toBeNull();
        expect(b.x0, name).toBeGreaterThanOrEqual(99);
        expect(b.y0, name).toBeGreaterThanOrEqual(49);
        expect(b.x1, name).toBeLessThanOrEqual(149);
        expect(b.y1, name).toBeLessThanOrEqual(99);
      }
    }
  });

  it('transformPath reads compact arc flags and relative commands', () => {
    expect(transformPath('M1 1a1 1 0 011 1h2v1z', 2, 10, 0)).toBe('M12 2A2 2 0 0 1 14 4L18 4L18 6Z');
    expect(transformPath('M0 0s1 1 2 0', 1, 0, 0)).toBe('M0 0C0 0 1 1 2 0');
  });
});
