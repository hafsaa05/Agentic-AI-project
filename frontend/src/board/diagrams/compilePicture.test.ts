import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import type { DiagramBlock } from '../../types/lesson';
import { drawIcon, registerIcons, resolveIcon } from '../icons';
import { transformPath } from '../icons/svgPath';
import { auditDiagram, pathBBox } from './audit';
import { compileDiagram } from './index';
import { compilePicture } from './compilePicture';

// The full Material table the backend resolves against (genIcons.mjs).
const ALL: Record<string, string[]> = JSON.parse(
  readFileSync(resolve(__dirname, '../../../../backend/models/mui_icon_paths.json'), 'utf8'),
);

const block = (tiles: DiagramBlock['tiles'], extra: Partial<DiagramBlock> = {}): DiagramBlock => ({
  block: 'diagram', placement: 'full', width: 0, height: 0, items: [], kind: 'picture', tiles, ...extra,
});

const texts = (items: { type: string }[]) =>
  items.filter((i) => i.type === 'text').map((i) => (i as unknown as { content: string }).content);

describe('compilePicture', () => {
  it('draws a linked story of bundled icons within the board contract', () => {
    const c = compilePicture(block([
      { text: 'Weakened virus', icon: 'warning', role: 'heat' },
      { text: 'Vaccine injected', icon: 'hospital' },
      { text: 'Antibodies made', icon: 'shield', role: 'plant' },
      { text: 'Protected', icon: 'heart', role: 'water', note: 'for years' },
    ], { linked: true }))!;
    expect(c).not.toBeNull();
    expect(auditDiagram(c)).toEqual([]);
    expect(c.width).toBeLessThanOrEqual(640);
    expect(c.items.filter((i) => i.type === 'arrow')).toHaveLength(3);
    expect(texts(c.items)).toContain('for years');
  });

  it('draws icons that arrived with the lesson, and only after they arrive', () => {
    const b = block([{ text: 'Volcano', icon: 'volcano' }, { text: 'Tsunami', icon: 'tsunami' }], {
      icon_paths: { volcano: ALL.volcano, tsunami: ALL.tsunami },
    });
    const before = compilePicture(b)!;
    expect(texts(before.items)).toContain('V'); // initial: not registered yet
    const c = compileDiagram(b)!; // the dispatcher registers icon_paths first
    expect(texts(c.items)).not.toContain('V');
    expect(c.items.filter((i) => i.type === 'path').length).toBeGreaterThanOrEqual(2);
    expect(auditDiagram(c)).toEqual([]);
  });

  it('fits five tiles with long labels, and rejects fewer than two', () => {
    const c = compileDiagram(block(['Agriculture sector', 'Manufacturing', 'Services and trade', 'Remittances', 'Mining']
      .map((text, i) => ({ text, icon: ['farm', 'factory', 'store', 'money', 'worker'][i] })), { linked: true }))!;
    expect(c.width).toBeLessThanOrEqual(640);
    expect(auditDiagram(c)).toEqual([]);
    expect(compilePicture(block([{ text: 'Alone', icon: 'star' }]))).toBeNull();
  });

  it('ignores malformed runtime icons and never overrides a bundled one', () => {
    registerIcons({ evil_icon: ['M0 0<script>'], heart: ['M0 0L24 24Z'], broken: ['M1'] });
    expect(resolveIcon('evil_icon')).toBeNull();
    expect(resolveIcon('broken')).toBeNull();
    const heart = drawIcon('heart', 0, 0, 24, '#000', '#fff')[0] as { d: string };
    expect(heart.d).not.toBe('M0 0L24 24Z');
  });
});

describe('full Material set', () => {
  it('every icon the backend can send parses and stays inside its square', () => {
    const bad: string[] = [];
    for (const [name, parts] of Object.entries(ALL)) {
      try {
        const d = parts.map((p) => transformPath(p, 2, 100, 50)).join('');
        const b = pathBBox(d);
        if (!b || b.x0 < 99 || b.y0 < 49 || b.x1 > 149 || b.y1 > 99) bad.push(name);
      } catch {
        bad.push(name);
      }
    }
    expect(Object.keys(ALL).length).toBeGreaterThan(2000);
    expect(bad).toEqual([]);
  });
});

describe('long tile labels', () => {
  it('wrap onto two lines instead of being cut off', async () => {
    const { compilePicture, labelLines } = await import('./compilePicture');
    expect(labelLines('Memory recognises it', 120)).toEqual(['Memory', 'recognises it']);
    expect(labelLines('Germ', 120)).toEqual(['Germ']);
    const compiled = compilePicture({
      block: 'diagram', kind: 'picture', placement: 'full', width: 0, height: 0, items: [], linked: true,
      tiles: [{ text: 'Germ returns', icon: 'virus' }, { text: 'Memory recognises it', icon: 'brain' },
        { text: 'Antibodies flood in', icon: 'shield' }, { text: 'You stay healthy', icon: 'heart' }],
    } as never)!;
    const texts = compiled.items.filter((it) => it.type === 'text').map((it) => (it as { content: string }).content);
    expect(texts.some((t) => t.includes('…') || t.includes('...'))).toBe(false);
    expect(texts).toContain('recognises it');
  });
});
