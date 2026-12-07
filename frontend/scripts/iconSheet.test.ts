/* Icon sheet — every icon in the library, plus sample `groups` diagrams, on one
   html page. The authoring loop for icons: draw blind and you guess; look here.

   Run:  npm run icons    (writes frontend/icon-sheet.html) */

import { describe, expect, it } from 'vitest';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { ICON_NAMES, drawIcon } from '../src/board/icons';
import { compileDiagram } from '../src/board/diagrams';
import type { DiagramBlock } from '../src/types/lesson';
import { esc, toSvg } from './svgSerialize';

const ALL: Record<string, string[]> = JSON.parse(
  readFileSync(resolve(process.cwd(), '../backend/models/mui_icon_paths.json'), 'utf8'),
);

const block = (groups: DiagramBlock['groups']): DiagramBlock => ({
  block: 'diagram', placement: 'full', width: 0, height: 0, items: [], kind: 'groups', groups,
});

const SAMPLES: DiagramBlock[] = [
  block([
    { text: 'Democrats', icon: 'donkey', role: 'water', points: ['Bigger federal role', 'Expand healthcare', 'Liberal / left'] },
    { text: 'Republicans', icon: 'elephant', role: 'heat', points: ['Smaller government', 'Lower taxes', 'Conservative / right'] },
  ]),
  block([
    { text: 'Legislative', icon: 'government_building', role: 'water', points: ['Makes laws'] },
    { text: 'Executive', icon: 'flag', role: 'heat', points: ['Enforces laws'] },
    { text: 'Judicial', icon: 'gavel', role: 'plant', points: ['Interprets laws'] },
  ]),
  {
    block: 'diagram', placement: 'full', width: 0, height: 0, items: [], kind: 'picture', linked: true,
    tiles: [
      { text: 'Bill written', icon: 'document' },
      { text: 'Congress votes', icon: 'government_building', role: 'water' },
      { text: 'President signs', icon: 'flag', role: 'heat', note: 'or vetoes' },
      { text: 'Becomes law', icon: 'gavel', role: 'plant' },
    ],
  },
  {
    block: 'diagram', placement: 'full', width: 0, height: 0, items: [], kind: 'picture',
    tiles: [
      { text: 'Volcano', icon: 'volcano', role: 'heat' },
      { text: 'Tsunami', icon: 'tsunami', role: 'water' },
      { text: 'Earthquake', icon: 'landslide', role: 'energy' },
    ],
    icon_paths: Object.fromEntries(['volcano', 'tsunami', 'landslide'].map((n) => [n, ALL[n]])),
  },
];

describe('icon sheet', () => {
  it('draws every icon and the sample group diagrams', () => {
    const cells = ICON_NAMES.map((name) => {
      const items = drawIcon(name, 8, 8, 64, '#2A2320', '#F5F1E8');
      expect(items.length).toBeGreaterThan(0);
      return `<figure><svg viewBox="0 0 80 80" width="80">${items.map(toSvg).join('')}</svg><figcaption>${esc(name)}</figcaption></figure>`;
    });
    const big = ['donkey', 'elephant'].map((name) =>
      `<svg viewBox="0 0 260 260" width="260" style="background:#F5F1E8">${drawIcon(name, 10, 10, 240, '#2F6FB0', '#F1EAE0').map(toSvg).join('')}</svg>`);
    const diagrams = SAMPLES.map((b) => {
      const c = compileDiagram(b)!;
      expect(c).not.toBeNull();
      return `<svg viewBox="-10 -10 ${c.width + 20} ${c.height + 20}" width="${c.width + 20}" style="background:#F5F1E8">${c.items.map(toSvg).join('')}</svg>`;
    });
    writeFileSync(resolve(process.cwd(), 'icon-sheet.html'), `<!doctype html><meta charset="utf-8"><title>icons</title>
<style>body{font:12px system-ui;background:#EFEAE0;padding:20px}figure{display:inline-block;margin:6px;text-align:center;background:#F5F1E8}</style>
<div>${big.join(' ')}</div><div>${diagrams.join('<br>')}</div><div>${cells.join('')}</div>`);
  });
});
