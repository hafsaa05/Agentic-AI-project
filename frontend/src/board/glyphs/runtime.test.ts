/* Glyphs that arrive with the lesson instead of with the bundle.

   The risk this file is about is not that a synthesised glyph draws badly — the
   critic upstream owns that. It is that a payload from off the wire reaches
   `specToGlyph`, which is written to THROW, inside a render. */

import { describe, expect, it } from 'vitest';
import { auditDiagram } from '../diagrams/audit';
import { compileFigure } from '../diagrams/compileFigure';
import { REGISTRY } from './registry';
import { runtimeGlyph } from './runtime';
import type { DiagramBlock } from '../../types/lesson';

const SPEC = {
  name: 'cvt',
  width: 240,
  height: 180,
  defaults: ['drive_pulley', 'driven_pulley', 'belt'],
  anchors: {
    drive_pulley: [70, 90],
    driven_pulley: [170, 90],
    belt: [120, 52],
  },
  shapes: [
    { op: 'circle', at: [70, 90], r: 46, role: 'structure', fill: true, w: 2 },
    { op: 'circle', at: [170, 90], r: 26, role: 'structure', fill: true, w: 2 },
    { op: 'line', from: [70, 46], to: [170, 66], role: 'process', w: 3 },
    { op: 'line', from: [70, 134], to: [170, 114], role: 'process', w: 3 },
  ],
};

const block = (over: Partial<DiagramBlock> = {}): DiagramBlock => ({
  block: 'diagram', placement: 'full', width: 0, height: 0, items: [], kind: 'figure', ...over,
});

describe('runtimeGlyph', () => {
  it('builds a glyph from a spec that arrived with the lesson', () => {
    const glyph = runtimeGlyph(SPEC);
    expect(glyph).not.toBeNull();
    expect(glyph!.build().length).toBe(4);
    expect(glyph!.anchors.belt).toEqual([120, 52]);
  });

  it('returns the SAME object for one spec, so a re-render does not rebuild', () => {
    expect(runtimeGlyph(SPEC)).toBe(runtimeGlyph(SPEC));
  });

  it('returns null instead of throwing on a spec the board cannot draw', () => {
    // Every one of these throws inside specToGlyph. At build time that is
    // correct — the build should fail. Mid-render it would blank the lesson.
    expect(runtimeGlyph({ ...SPEC, shapes: [{ op: 'sparkle', role: 'ink' }] })).toBeNull();
    expect(runtimeGlyph({ ...SPEC, shapes: [{ op: 'circle', at: [1, 1], r: 4, role: 'neon' }] })).toBeNull();
    expect(runtimeGlyph({ ...SPEC, anchors: { only_one: [10, 10] }, defaults: ['only_one'] })).toBeNull();
    expect(runtimeGlyph({ ...SPEC, defaults: ['not_an_anchor'] })).toBeNull();
    expect(runtimeGlyph(null)).toBeNull();
    expect(runtimeGlyph('heart')).toBeNull();
  });
});

describe('compileFigure with a runtime spec', () => {
  it('draws and labels it exactly like a shipped glyph', () => {
    const compiled = compileFigure(block({ glyph: 'cvt', glyph_spec: SPEC }));
    expect(compiled).not.toBeNull();
    expect(compiled!.height).toBe(SPEC.height);
    const texts = compiled!.items.filter((i) => i.type === 'text');
    expect(texts.length).toBe(SPEC.defaults.length);
    expect(auditDiagram(compiled!)).toEqual([]);
  });

  it('never lets a wire payload override shipped art', () => {
    /* A synthesised glyph passed a vision critic; a shipped one passed a
       person. If a lesson could send `{glyph:"heart", glyph_spec:...}` and win,
       a reviewed picture would be silently replaced by an unreviewed one. */
    const compiled = compileFigure(block({ glyph: 'heart', glyph_spec: SPEC }));
    expect(compiled!.height).toBe(REGISTRY.heart.height);
  });

  it('falls back to the model’s own items when the spec is unusable', () => {
    const compiled = compileFigure(block({
      glyph: 'cvt',
      glyph_spec: { ...SPEC, shapes: [{ op: 'sparkle', role: 'ink' }] },
      width: 120, height: 90,
      items: [{ type: 'circle', cx: 60, cy: 45, r: 20, stroke: 'ink' }],
    }));
    expect(compiled).not.toBeNull();
    expect(compiled!.width).toBe(120);
  });

  it('returns null when the spec is unusable and there are no items either', () => {
    expect(compileFigure(block({ glyph: 'cvt', glyph_spec: { nope: true } }))).toBeNull();
  });
});
