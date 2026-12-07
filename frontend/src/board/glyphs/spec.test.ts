/* The spec interpreter is what stands between a synthesised glyph and the
   board, so it has to reject rather than improvise. Every case here is a shape
   a model plausibly emits. */

import { describe, expect, it } from 'vitest';
import { auditDiagram } from '../diagrams/audit';
import { specToGlyph, validateSpec, type GlyphSpec } from './spec';

const base = (over: Partial<GlyphSpec> = {}): GlyphSpec => ({
  name: 'thing',
  width: 200,
  height: 200,
  defaults: ['body'],
  anchors: { body: [100, 100], top: [100, 20], side: [180, 100] },
  shapes: [{ op: 'circle', at: [100, 100], r: 60, role: 'ink', fill: true }],
  ...over,
});

describe('validateSpec', () => {
  it('accepts a well-formed spec', () => {
    expect(validateSpec(base())).toEqual([]);
  });

  it('rejects an anchor outside the box', () => {
    const bad = validateSpec(base({ anchors: { body: [100, 100], top: [100, 20], off: [900, 4] } }));
    expect(bad.join()).toContain('off');
  });

  it('rejects defaults naming an anchor that does not exist', () => {
    expect(validateSpec(base({ defaults: ['ghost'] })).join()).toContain('ghost');
  });

  it('rejects a glyph nobody could label', () => {
    const bad = validateSpec(base({ anchors: { only: [10, 10] }, defaults: ['only'] }));
    expect(bad.join()).toContain('at least 3 anchors');
  });

  it('rejects a canvas larger than the board can place', () => {
    expect(validateSpec(base({ width: 4000 })).join()).toContain('width');
  });

  it('rejects a name that is not snake_case', () => {
    expect(validateSpec(base({ name: 'Jet Engine' })).join()).toContain('snake_case');
  });
});

describe('specToGlyph', () => {
  it('builds one draw command per shape, in order', () => {
    const glyph = specToGlyph(base({
      shapes: [
        { op: 'rect', at: [10, 10], size: [40, 20], role: 'structure', fill: true },
        { op: 'line', from: [0, 0], to: [50, 50], role: 'ink' },
      ],
    }));
    const items = glyph.build();
    expect(items.map((i) => i.type)).toEqual(['rect', 'line']);
  });

  it('refuses an op that does not exist rather than skipping it', () => {
    const spec = base({ shapes: [{ op: 'sparkle', at: [1, 1], r: 2, role: 'ink' } as never] });
    expect(() => specToGlyph(spec)).toThrow(/unknown op/);
  });

  it('refuses a hex colour — roles only', () => {
    const spec = base({ shapes: [{ op: 'circle', at: [50, 50], r: 10, role: '#ff0000' as never }] });
    expect(() => specToGlyph(spec)).toThrow(/unknown role/);
  });

  it('refuses a shape missing its geometry', () => {
    const spec = base({ shapes: [{ op: 'tube', points: [[1, 1], [2, 2]], role: 'water' } as never] });
    expect(() => specToGlyph(spec)).toThrow(/positive width/);
  });

  it('refuses NaN coordinates', () => {
    const spec = base({ shapes: [{ op: 'circle', at: [Number.NaN, 5], r: 10, role: 'ink' }] });
    expect(() => specToGlyph(spec)).toThrow();
  });

  it('produces geometry the board auditor accepts', () => {
    const glyph = specToGlyph(base());
    expect(auditDiagram({
      width: glyph.width, height: glyph.height, items: glyph.build(), rightEligible: false,
    })).toEqual([]);
  });

  it('surfaces out-of-box geometry to the auditor instead of hiding it', () => {
    // The interpreter does not clamp: a synthesised glyph that overflows must
    // FAIL the audit loudly, not be quietly trimmed into something different.
    const glyph = specToGlyph(base({ shapes: [{ op: 'circle', at: [100, 100], r: 400, role: 'ink' }] }));
    expect(auditDiagram({
      width: glyph.width, height: glyph.height, items: glyph.build(), rightEligible: false,
    }).length).toBeGreaterThan(0);
  });
});

/* tube() used to spline across its own end caps, so a long tube described in
   few points bulged far outside the box and was silently deleted by the
   containment repair. Synthesised glyphs describe shafts and belts in exactly
   that way, so this is the shape the pipeline leans on hardest. */
describe('tube caps', () => {
  it('stays within half a width of its centreline, however few points it has', () => {
    for (const points of [
      [[20, 100], [420, 100]],
      [[20, 100], [220, 100], [420, 100]],
      [[20, 100], [120, 100], [220, 100], [320, 100], [420, 100]],
    ] as Array<Array<[number, number]>>) {
      const glyph = specToGlyph(base({
        width: 460, height: 200,
        shapes: [{ op: 'tube', points, width: 22, role: 'process', fill: true }],
      }));
      expect(auditDiagram({
        width: glyph.width, height: glyph.height, items: glyph.build(), rightEligible: false,
      }), `${points.length} points`).toEqual([]);
    }
  });

  it('still bounds a tube that runs to the very edge of its box', () => {
    const glyph = specToGlyph(base({
      width: 200, height: 200,
      shapes: [{ op: 'tube', points: [[14, 100], [186, 100]], width: 24, role: 'water', fill: true }],
    }));
    expect(auditDiagram({
      width: glyph.width, height: glyph.height, items: glyph.build(), rightEligible: false,
    })).toEqual([]);
  });
});
