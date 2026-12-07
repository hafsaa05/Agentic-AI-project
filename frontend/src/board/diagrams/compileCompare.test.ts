import { describe, expect, it } from 'vitest';
import type { DiagramBlock } from '../../types/lesson';
import { boundsViolations, textOverlaps } from '../testGeometry';
import { compileCompare } from './compileCompare';

const compare = (columns: unknown[]): DiagramBlock => ({
  block: 'diagram',
  placement: 'full',
  width: 300,
  height: 220,
  items: [],
  kind: 'compare',
  columns: columns as DiagramBlock['columns'],
});

describe('compileCompare', () => {
  it('renders header pills, dividers and rows for 2 columns', () => {
    const c = compileCompare(compare([
      { header: 'Ionic', role: 'water', rows: ['electron transfer', 'metal + non-metal', 'high m.p.'] },
      { header: 'Covalent', role: 'heat', rows: ['electron sharing', 'non-metals only', 'low m.p.'] },
    ]))!;
    expect(c).not.toBeNull();
    expect(c.items.filter((i) => i.type === 'rect')).toHaveLength(2);
    // 1 divider + 6 row dash markers.
    expect(c.items.filter((i) => i.type === 'line')).toHaveLength(7);
    expect(boundsViolations(c)).toEqual([]);
    expect(textOverlaps(c.items)).toEqual([]);
  });

  it('truncates over-long rows with an ellipsis to fit the column', () => {
    const long = 'a very long row of text that cannot possibly fit inside one narrow column';
    const c = compileCompare(compare([
      { header: 'A', rows: [long] },
      { header: 'B', rows: ['short'] },
    ]))!;
    const rowText = c.items.find((i) => i.type === 'text' && i.content.endsWith('…'));
    expect(rowText).toBeDefined();
    expect(boundsViolations(c)).toEqual([]);
  });

  /* The backend hands rows to the board already trimmed to a CHARACTER budget
     (_COMPARE_ROW_CHARS in backend/models/lesson.py), and the board then re-fits
     them to real PIXELS. If the char budget is the looser of the two, every row
     written to it gets ellipsised here anyway — the wording is lost twice and
     the model is told a width it never had. These pin the two numbers to the
     columns they were measured for. */
  it.each([
    // Ordinary prose at the exact budget, not a worst-case string: these run on
    // the width ESTIMATE (jsdom has no canvas), so a row of Ws would prove the
    // estimator fits its own arithmetic and nothing about the real font.
    [2, 'conducts electricity when molten', ['Ionic', 'Covalent']],
    [2, 'very high melting and boiling pt', ['Ionic', 'Covalent']],
    [3, 'sea of free electrons', ['Ionic', 'Covalent', 'Metallic']],
    [3, 'metal plus non-metal', ['Ionic', 'Covalent', 'Metallic']],
  ])('draws a %i-column row of "%s" without ellipsising it', (n, row, headers) => {
    expect(row.length).toBeLessThanOrEqual(n === 2 ? 40 : 24);  // the backend budget
    const c = compileCompare(compare(headers.map((header) => ({ header, rows: [row] }))))!;
    expect(c).not.toBeNull();
    const drawn = c.items
      .filter((i) => i.type === 'text')
      .map((i) => i.content)
      .filter((t) => t !== '' && !headers.includes(t));
    expect(drawn).toEqual(headers.map(() => row));
    expect(boundsViolations(c)).toEqual([]);
  });

  it.each([
    [2, 'Pulmonary Circuit', ['Systemic Circuit']],
    [2, 'Anaerobic respiration', ['Aerobic']],
    [3, 'Metallic bonding', ['Ionic', 'Covalent']],
  ])('draws a %i-column header "%s" in full', (_n, header, others) => {
    const headers = [header, ...others];
    const c = compileCompare(compare(headers.map((h) => ({ header: h, rows: ['x'] }))))!;
    expect(c).not.toBeNull();
    expect(c.items.some((i) => i.type === 'text' && i.content === header)).toBe(true);
    expect(boundsViolations(c)).toEqual([]);
  });

  it('still ellipsises a header no column width could hold', () => {
    const c = compileCompare(compare([
      { header: 'a header far longer than any column on this board could ever be', rows: ['x'] },
      { header: 'B', rows: ['y'] },
    ]))!;
    expect(c.items.some((i) => i.type === 'text' && i.content.endsWith('…'))).toBe(true);
    expect(boundsViolations(c)).toEqual([]);
  });

  it('caps rows at 4 and columns at 3', () => {
    const c = compileCompare(compare([
      { header: 'One', rows: ['r1', 'r2', 'r3', 'r4', 'r5', 'r6'] },
      { header: 'Two', rows: ['r1'] },
      { header: 'Three', rows: ['r1'] },
      { header: 'Four', rows: ['r1'] },
    ]))!;
    expect(c.items.filter((i) => i.type === 'rect')).toHaveLength(3);
    const oneRows = c.items.filter((i) => i.type === 'text' && /^r\d$/.test(i.content));
    expect(oneRows.length).toBeLessThanOrEqual(4 + 2);
  });

  it('rejects fewer than 2 usable columns', () => {
    expect(compileCompare(compare([{ header: 'Solo', rows: ['x'] }]))).toBeNull();
    expect(compileCompare(compare([{ header: '', rows: ['x'] }, { header: 'B', rows: [] }]))).toBeNull();
  });

  it('is deterministic and stable', () => {
    const block = compare([
      { header: 'Mitosis', role: 'plant', rows: ['2 daughter cells', 'identical DNA'] },
      { header: 'Meiosis', role: 'biology', rows: ['4 daughter cells', 'half the DNA'] },
    ]);
    expect(compileCompare(block)).toEqual(compileCompare(block));
    expect(compileCompare(block)).toMatchSnapshot();
  });
});
