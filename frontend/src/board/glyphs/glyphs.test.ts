/* Glyphs are code-owned art, so these tests hold them to a stricter standard
   than model-authored figures: nothing may rely on the audit's repair pass,
   because repair DROPS what escapes the box and a silently missing vessel
   still audits clean afterwards. */

import { describe, expect, it } from 'vitest';
import { auditDiagram, itemBBox } from '../diagrams/audit';
import { compileFigure } from '../diagrams/compileFigure';
import { GLYPH_NAMES, normalizePart, resolveAnchor, resolveAnchorName, resolveGlyph } from './index';
import { OFFERED, REGISTRY } from './registry';
import type { DiagramBlock } from '../../types/lesson';

const block = (over: Partial<DiagramBlock> = {}): DiagramBlock => ({
  block: 'diagram', placement: 'full', width: 0, height: 0, items: [], kind: 'figure', ...over,
});

describe('registry', () => {
  it('offers every finished glyph, and no draft', () => {
    // GLYPH_NAMES is what the prompt advertises, so it tracks OFFERED, not the
    // whole registry. Drafts render — the sheets and the gate need them — but a
    // name the model can pick has to be art we are willing to ship.
    expect(GLYPH_NAMES).toEqual(Object.keys(OFFERED).sort());
    expect(GLYPH_NAMES.length).toBeGreaterThan(0);
  });

  it('keeps drafts renderable but unadvertised', () => {
    const drafts = Object.keys(REGISTRY).filter((n) => !(n in OFFERED));
    for (const name of drafts) {
      expect(REGISTRY[name].build().length, name).toBeGreaterThan(0);
      expect(GLYPH_NAMES, name).not.toContain(name);
    }
  });

  it('lets no alias shadow another glyph, or two glyphs claim one alias', () => {
    /* The INDEX in index.ts is a flat map built by iterating the registry, so a
       collision does not throw — the later entry silently wins and one glyph
       becomes unreachable by its own name. Real case: `earth_layers` carried
       the alias "earth", and adding an `earth` globe made which one you got
       depend on key order in the registry object. */
    const owner = new Map<string, string>();
    const clashes: string[] = [];
    for (const [name, glyph] of Object.entries(REGISTRY)) {
      for (const key of [name, ...(glyph.aliases ?? [])].map(normalizePart)) {
        const held = owner.get(key);
        if (held && held !== name) clashes.push(`"${key}" claimed by both ${held} and ${name}`);
        // A glyph's own name outranks any alias, so record it as the owner.
        if (!held || key === normalizePart(name)) owner.set(key, name);
      }
    }
    expect(clashes).toEqual([]);
  });

  it('resolves names the way a model writes them', () => {
    expect(resolveGlyph('heart')).toBe(REGISTRY.heart);
    expect(resolveGlyph(' The Heart ')).toBe(REGISTRY.heart);
    expect(resolveGlyph('Heart Anatomy')).toBe(REGISTRY.heart);
  });

  it('returns null for art we do not have rather than a near miss', () => {
    expect(resolveGlyph('flux_capacitor')).toBeNull();
    expect(resolveGlyph('')).toBeNull();
    expect(resolveGlyph(null)).toBeNull();
  });
});

describe.each(GLYPH_NAMES)('%s', (name) => {
  const glyph = REGISTRY[name];

  it('draws something', () => {
    expect(glyph.build().length).toBeGreaterThan(0);
  });

  it('holds the board contract BEFORE any repair', () => {
    const items = glyph.build();
    const violations = auditDiagram({ width: glyph.width, height: glyph.height, items, rightEligible: false });
    expect(violations).toEqual([]);
  });

  it('keeps every anchor inside its own box', () => {
    for (const [part, [x, y]] of Object.entries(glyph.anchors)) {
      expect(x, part).toBeGreaterThanOrEqual(0);
      expect(x, part).toBeLessThanOrEqual(glyph.width);
      expect(y, part).toBeGreaterThanOrEqual(0);
      expect(y, part).toBeLessThanOrEqual(glyph.height);
    }
  });

  it('puts every anchor ON the drawing, not in empty space beside it', () => {
    // A leader line ending in blank cream points at nothing, and teaches the
    // wrong thing more confidently than no label at all. Checked against item
    // bounding boxes, which is loose on purpose: the failure this catches is an
    // anchor left behind after its part moved, not a few pixels of drift.
    const boxes = glyph.build().map(itemBBox).filter((b): b is NonNullable<typeof b> => !!b);
    for (const [part, [x, y]] of Object.entries(glyph.anchors)) {
      const hit = boxes.some((b) => x >= b.x0 - 6 && x <= b.x1 + 6 && y >= b.y0 - 6 && y <= b.y1 + 6);
      expect(hit, `anchor "${part}" at ${x},${y} sits on nothing`).toBe(true);
    }
  });

  it('offers enough parts for the prompt to ask for 6', () => {
    // The prompt tells the model to name 6-10 real parts. A glyph with four
    // anchors makes that instruction unfollowable and the extra labels are
    // silently dropped, so the lesson quietly gets a thinner figure.
    expect(Object.keys(glyph.anchors).length).toBeGreaterThanOrEqual(6);
  });

  it('names only anchors it actually has as defaults', () => {
    expect(glyph.defaults.length).toBeGreaterThan(0);
    expect(glyph.defaults.length).toBeLessThanOrEqual(10); // compileFigure's cap
    for (const part of glyph.defaults) expect(glyph.anchors[part], part).toBeDefined();
  });

  it('does not stack two default labels on one point', () => {
    // Defaults are what a bare {"glyph":"x"} draws, so a duplicated position
    // there is two dots and two leader lines on the same pixel, every time.
    const seen = glyph.defaults.map((p) => glyph.anchors[p].join(','));
    expect(new Set(seen).size).toBe(seen.length);
  });

  it('keeps default anchors far enough apart to tell their labels apart', () => {
    /* Gutter labels are 20px apart, so two leaders that LAND within a few
       pixels of each other are unreadable however they are routed: the reader
       cannot say which label owns which dot. No layout can fix that — it is a
       property of the art — so the defaults have to name parts that are
       actually distinguishable, and anything closer belongs in `anchors` for
       the model to ask for by name, not in the set drawn every time.

       Measured before this existed: 32 such pairs across 26 glyphs, worst 4px
       (`earth` labelled the north pole and the arctic circle on one dot). */
    const close: string[] = [];
    const parts = glyph.defaults;
    for (let i = 0; i < parts.length; i++) {
      for (let j = i + 1; j < parts.length; j++) {
        const [ax, ay] = glyph.anchors[parts[i]];
        const [bx, by] = glyph.anchors[parts[j]];
        const d = Math.hypot(ax - bx, ay - by);
        if (d < 16) close.push(`${parts[i]}/${parts[j]} are ${d.toFixed(0)}px apart`);
      }
    }
    expect(close).toEqual([]);
  });

  it('draws a sane number of strokes for an animated board', () => {
    // The board reveals primitives one at a time, so the count is a budget and
    // not just a curiosity — and a glyph that collapsed to three shapes is
    // usually a construction that silently returned nothing.
    const n = glyph.build().length;
    expect(n).toBeGreaterThan(3);
    expect(n).toBeLessThan(110);
  });

  it('is still labelled when the model names no parts', () => {
    const compiled = compileFigure(block({ glyph: name }));
    expect(compiled).not.toBeNull();
    // Art may carry its own text (the engine's stroke panel); only the labels
    // compileFigure added on top are counted.
    const own = glyph.build().filter((i) => i.type === 'text').length;
    const texts = compiled!.items.filter((i) => i.type === 'text');
    expect(texts.length - own).toBe(Math.min(glyph.defaults.length, 10));
  });

  it('never crosses one leader line over another', () => {
    /* A crossed leader is the one label defect the eye cannot recover from:
       the line you follow out of a label is not the line that reaches the
       part, so the figure teaches the wrong thing with full confidence.
       compileFigure searches slot orders to avoid this; the assertion is here
       because the search is only as good as the art it is given. */
    const compiled = compileFigure(block({ glyph: name }))!;
    const leaders = compiled.items.filter(
      (i): i is Extract<typeof i, { type: 'line' }> => i.type === 'line' && i.strokeWidth === 1.25,
    );
    const side = (px: number, py: number, qx: number, qy: number, rx: number, ry: number) =>
      Math.sign((qx - px) * (ry - py) - (qy - py) * (rx - px));
    const crossed: string[] = [];
    for (let i = 0; i < leaders.length; i++) {
      for (let j = i + 1; j < leaders.length; j++) {
        const a = leaders[i];
        const b = leaders[j];
        if (side(a.x1, a.y1, a.x2, a.y2, b.x1, b.y1) !== side(a.x1, a.y1, a.x2, a.y2, b.x2, b.y2)
          && side(b.x1, b.y1, b.x2, b.y2, a.x1, a.y1) !== side(b.x1, b.y1, b.x2, b.y2, a.x2, a.y2)) {
          crossed.push(`leader ${i} crosses leader ${j}`);
        }
      }
    }
    expect(crossed).toEqual([]);
  });

  it('holds the contract WITH its labels on, before any repair', () => {
    /* The other containment test audits the art alone. This one audits what a
       lesson actually renders: art plus gutter text, leader lines and anchor
       dots, in the widened box compileFigure reports. Overlapping labels and
       gutter text running off the top only exist after that step. */
    const compiled = compileFigure(block({ glyph: name }));
    expect(auditDiagram(compiled!)).toEqual([]);
  });
});

describe('part resolution', () => {
  const heart = REGISTRY.heart;

  it('matches exact anchor names', () => {
    expect(resolveAnchor(heart, 'left_ventricle')).toEqual(heart.anchors.left_ventricle);
  });

  it('matches the separators and case a model actually writes', () => {
    expect(resolveAnchor(heart, 'Left Ventricle')).toEqual(heart.anchors.left_ventricle);
    expect(resolveAnchor(heart, 'superior-vena-cava')).toEqual(heart.anchors.superior_vena_cava);
  });

  it('matches a reworded part through its stem', () => {
    expect(resolveAnchor(heart, 'aortic arch')).toEqual(heart.anchors.aorta);
    expect(resolveAnchor(heart, 'ventricle_left')).toEqual(heart.anchors.left_ventricle);
  });

  it('matches the plural a model actually writes', () => {
    // Observed: asked for a plant cell, the model named "mitochondria" against
    // the anchor `mitochondrion`. Both stem to "mito", so it resolves.
    const plant = REGISTRY.plant_cell;
    expect(resolveAnchor(plant, 'mitochondria')).toEqual(plant.anchors.mitochondrion);
    expect(resolveAnchor(plant, 'chloroplasts')).toEqual(plant.anchors.chloroplast);
  });

  it('refuses an AMBIGUOUS part rather than picking a side', () => {
    // Scores identically against superior_ and inferior_vena_cava. Labelling the
    // wrong vessel is worse than labelling neither.
    expect(resolveAnchor(heart, 'vena cava')).toBeNull();
    expect(resolveAnchor(heart, 'ventricle')).toBeNull();
    expect(resolveAnchor(heart, 'atrium')).toBeNull();
  });

  it('refuses a part that belongs to a different object', () => {
    expect(resolveAnchor(heart, 'turbine_blade')).toBeNull();
    expect(resolveAnchor(heart, 'nucleus')).toBeNull();
  });

  it('will not reuse an anchor another label already took', () => {
    const taken = new Set(['right_atrium']);
    expect(resolveAnchorName(heart, 'right_atrium', taken)).toBeNull();
  });

  it('drops a near-miss onto no anchor rather than the next best one', () => {
    // Real model output: it asked for right_atrium AND the typo right_atricle,
    // which scores 1.0 against right_atrium. Promoting it to second place would
    // have labelled right_ventricle "Right atricle".
    const taken = new Set(['right_atrium']);
    expect(resolveAnchorName(heart, 'right_atricle', taken)).toBeNull();
    expect(resolveAnchorName(heart, 'right_atricle')).toBe('right_atrium');
  });
});

describe('compileFigure on a glyph', () => {
  it('ignores model-sent geometry entirely', () => {
    const withJunk = compileFigure(block({
      glyph: 'heart',
      width: 40, height: 40,
      items: [{ type: 'rect', x: -900, y: -900, w: 4000, h: 4000, stroke: 'ink' }],
      labels: [{ text: 'Aorta', part: 'aorta' }],
    }));
    expect(withJunk).not.toBeNull();
    expect(withJunk!.height).toBe(REGISTRY.heart.height);
    expect(auditDiagram(withJunk!)).toEqual([]);
  });

  it('never places two labels on the same anchor', () => {
    const compiled = compileFigure(block({
      glyph: 'heart',
      labels: [
        { text: 'Right atrium', part: 'right_atrium' },
        { text: 'Right atricle', part: 'right_atricle' },
        { text: 'Aorta', part: 'aorta' },
      ],
    }));
    const dots = compiled!.items.filter((i) => i.type === 'circle');
    const seen = new Set(dots.map((d) => `${(d as { cx: number }).cx},${(d as { cy: number }).cy}`));
    expect(seen.size).toBe(dots.length);
    // Order is top-to-bottom by anchor, not the order the model listed them.
    const text = compiled!.items.filter((i) => i.type === 'text').map((i) => (i as { content: string }).content);
    expect(text.sort()).toEqual(['Aorta', 'Right atrium']);
  });

  it('lets the exactly-named label win its anchor over a fuzzy one', () => {
    const compiled = compileFigure(block({
      glyph: 'heart',
      labels: [
        { text: 'fuzzy', part: 'ventricle_left' },
        { text: 'exact', part: 'left_ventricle' },
      ],
    }));
    const text = compiled!.items.filter((i) => i.type === 'text').map((i) => (i as { content: string }).content);
    expect(text).toEqual(['exact']);
  });

  it('drops an unplaceable part instead of guessing a position', () => {
    const compiled = compileFigure(block({
      glyph: 'heart',
      labels: [{ text: 'Aorta', part: 'aorta' }, { text: 'Flux capacitor', part: 'flux_capacitor' }],
    }));
    const text = compiled!.items.filter((i) => i.type === 'text').map((i) => (i as { content: string }).content);
    expect(text).toContain('Aorta');
    expect(text).not.toContain('Flux capacitor');
  });

  it('falls back to model items when the glyph name is unknown', () => {
    const compiled = compileFigure(block({
      glyph: 'flux_capacitor',
      width: 100, height: 80,
      items: [{ type: 'circle', cx: 50, cy: 40, r: 20, stroke: 'ink' }],
    }));
    expect(compiled).not.toBeNull();
    expect(compiled!.width).toBe(100);
  });
});
