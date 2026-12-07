/* heart_3d exists to state three things a flat drawing cannot. If the camera or
   the anatomy drifts, those claims stop being true while the picture still
   looks broadly like a heart — which is exactly the failure the glyph work
   exists to prevent. So they are assertions, not comments. */

import { describe, expect, it } from 'vitest';
import { auditDiagram } from '../diagrams/audit';
import { itemBBox } from '../diagrams/audit';
import { heart } from './heart';
import { heart3d } from './heart3d';
import { camera, project, type Pt3 } from './kit3';

const CAM_YAW = 13;
const CAM_PITCH = 7;

/** Depth of a world point under the glyph's own camera orientation. Scale and
    offset do not affect ordering, so a bare camera is enough here. */
const depthOf = (p: Pt3): number => project(camera(CAM_YAW, CAM_PITCH, 1, [0, 0]), p)[2];

describe('heart_3d', () => {
  const items = heart3d.build();

  it('satisfies the board contract before repair', () => {
    expect(auditDiagram({
      width: heart3d.width, height: heart3d.height, items, rightEligible: false,
    })).toEqual([]);
  });

  it('keeps every anchor inside its own box', () => {
    for (const [part, [x, y]] of Object.entries(heart3d.anchors)) {
      expect(x, part).toBeGreaterThanOrEqual(0);
      expect(x, part).toBeLessThanOrEqual(heart3d.width);
      expect(y, part).toBeGreaterThanOrEqual(0);
      expect(y, part).toBeLessThanOrEqual(heart3d.height);
    }
  });

  it('puts every anchor ON the drawing, not in empty space beside it', () => {
    // A leader line ending in blank cream points at nothing and teaches the
    // wrong thing more confidently than no label at all.
    const boxes = items.map(itemBBox).filter((b): b is NonNullable<typeof b> => !!b);
    for (const [part, [x, y]] of Object.entries(heart3d.anchors)) {
      const hit = boxes.some((b) => x >= b.x0 - 6 && x <= b.x1 + 6 && y >= b.y0 - 6 && y <= b.y1 + 6);
      expect(hit, `anchor "${part}" at ${x},${y} sits on nothing`).toBe(true);
    }
  });

  it('offers the same parts as the flat heart, so a lesson can swap either in', () => {
    expect(Object.keys(heart3d.anchors).sort()).toEqual(Object.keys(heart.anchors).sort());
    expect(heart3d.defaults).toEqual(heart.defaults);
    expect([heart3d.width, heart3d.height]).toEqual([heart.width, heart.height]);
  });

  /* ── The three claims the third dimension is for ────────────────────────*/

  it('puts the pulmonary trunk IN FRONT of the aortic root', () => {
    // Flat, this crossing is a draw-order convention the author has to
    // remember. Here it has to fall out of the geometry.
    expect(depthOf([-28, -34, 32])).toBeGreaterThan(depthOf([-6, -56, -14]));
  });

  it('sends the aortic arch BACKWARDS as it turns over', () => {
    // Ascending limb is only mildly posterior; the descending limb is deep.
    expect(depthOf([64, -120, -50])).toBeLessThan(depthOf([-6, -56, -14]));
  });

  it('keeps the left atrium posterior to the right atrium', () => {
    expect(depthOf([30, -50, -12])).toBeLessThan(depthOf([-34, -48, 16]));
  });

  it('points the apex forward, toward the viewer', () => {
    // The apex is the most anterior point of the muscle — that is what makes a
    // three-quarter heart read as coming at you rather than lying flat.
    expect(depthOf([-18, 90, 34])).toBeGreaterThan(depthOf([8, -84, -16]));
  });

  it('draws in a sane number of strokes for an animated board', () => {
    // A meshed vessel is hundreds of triangles; the board reveals strokes one
    // at a time, so the budget is the whole reason for the closed-form kit.
    expect(items.length).toBeLessThan(60);
    expect(items.length).toBeGreaterThan(20);
  });
});
