/* Four-stroke (Otto) engine — one cylinder, cut away, that actually runs.

   It replaces the old four-panel spec, which drew the four strokes as four
   frozen cylinders side by side. One cylinder that moves teaches what four
   stills cannot: the crank turns TWICE per cycle, the piston's travel is set
   by the crank, and each valve opens on exactly one stroke.

   Layout (local units): the mechanism on the left (x < 200) and a stroke
   panel on the right. Every anchor sits on the mechanism, so compileFigure
   routes every label into the LEFT gutter and no leader line crosses the
   panel.

   Kinematics are real, not tweened: an inline crank-slider with crank radius
   22 and rod 80, crank centre (110, 214). Rest pose = top dead centre at the
   start of intake (phase 0), which is also what the static PDF export draws.

   Colour follows the charge: blue fresh mixture, deeper blue compressed, fire
   on the power stroke, grey exhaust. The intake valve is `water`, the exhaust
   valve `heat`, matching the inlet/outlet convention used elsewhere. */

import type { DrawCommand } from '../../types/lesson';
import { ROLES } from '../roles';
import { crankSlider, wrap01 } from '../rigs/motion';
import type { Rig, RigPose } from '../rigs/types';
import type { Glyph } from './types';

const RIG = 'four_stroke_engine';

/* Designed in 400×262 units, drawn 1.3× larger. The board never upscales a
   diagram, and at design size the stroke panel's text came out smaller than
   the lesson's body text beside it. Scaling here — coordinates, anchors and
   poses alike, never stroke widths — keeps the design numbers readable. */
const S = 1.3;
const sc = (n: number) => Math.round(n * S * 100) / 100;

/* Mechanism geometry. */
const CX = 110;
const CY = 214;
const CRANK_R = 22;
const ROD_L = 80;
/** Wrist pin height at rest (TDC): CY - (CRANK_R + ROD_L). */
const WRIST0 = CY - (CRANK_R + ROD_L);
/** Wrist pin sits this far below the piston crown. */
const PIN_DROP = 30;
/** Underside of the cylinder head — the gas column starts here. */
const ROOF = 70;
/** Gas column height at rest: crown (WRIST0 - PIN_DROP) minus ROOF. */
const GAS0 = WRIST0 - PIN_DROP - ROOF;

/* Stroke panel. */
const PANEL_X = 240;
const ROW0 = 70;
const ROW_H = 36;
const STROKES = ['1 · Intake', '2 · Compression', '3 · Power', '4 · Exhaust'];

const ink = ROLES.ink.stroke;
const muted = ROLES.muted.stroke;

/** Gas colour by stroke: fresh charge, compressed charge, burning, exhaust. */
const GAS_FILL = ['#D6E6F6', '#B4CFEC', '#F5B56A', '#DDD4C8'];

function tag<T extends DrawCommand>(part: string, cmd: T): T {
  return { ...cmd, anim: { rig: RIG, part } };
}

function buildDesign(): DrawCommand[] {
  const s = ROLES.structure.stroke;
  const out: DrawCommand[] = [];

  // Crank disc behind everything that moves over it.
  out.push({ type: 'circle', cx: CX, cy: CY, r: 32, stroke: muted, fill: ROLES.muted.fill, strokeWidth: 1.6 });

  // Gas column (stroke matches fill so a scaled outline never shows).
  out.push(tag('gas', {
    type: 'rect', x: 62, y: ROOF, w: 96, h: GAS0, rx: 0, stroke: GAS_FILL[0], fill: GAS_FILL[0], strokeWidth: 0.5,
  }));

  // Cylinder walls and head.
  out.push({ type: 'path', d: `M 64 ${ROOF} L 60 ${ROOF} L 60 194`, stroke: s, fill: 'none', strokeWidth: 2.8 });
  out.push({ type: 'path', d: `M 156 ${ROOF} L 160 ${ROOF} L 160 194`, stroke: s, fill: 'none', strokeWidth: 2.8 });
  out.push({ type: 'line', x1: 94, y1: ROOF, x2: 126, y2: ROOF, stroke: s, strokeWidth: 2.8 });

  // Intake port (left) and exhaust port (right), each a bent channel.
  out.push({ type: 'path', d: 'M 10 28 L 62 28 L 94 70', stroke: s, fill: 'none', strokeWidth: 2.2 });
  out.push({ type: 'path', d: 'M 10 50 L 48 50 L 64 70', stroke: s, fill: 'none', strokeWidth: 2.2 });
  out.push({ type: 'path', d: 'M 210 28 L 158 28 L 126 70', stroke: s, fill: 'none', strokeWidth: 2.2 });
  out.push({ type: 'path', d: 'M 210 50 L 172 50 L 156 70', stroke: s, fill: 'none', strokeWidth: 2.2 });

  // Spark plug.
  out.push({ type: 'line', x1: 110, y1: 22, x2: 110, y2: 30, stroke: ink, strokeWidth: 2 });
  out.push({ type: 'rect', x: 102, y: 30, w: 16, h: 22, rx: 3, stroke: ROLES.energy.stroke, fill: ROLES.energy.fill, strokeWidth: 1.8 });
  out.push({ type: 'line', x1: 110, y1: 52, x2: 110, y2: 68, stroke: ink, strokeWidth: 2 });

  // Valves: stem + head, each one part.
  const w = ROLES.water.stroke;
  const h = ROLES.heat.stroke;
  out.push(tag('valve_in', { type: 'line', x1: 79, y1: 18, x2: 79, y2: 66, stroke: w, strokeWidth: 2.4 }));
  out.push(tag('valve_in', { type: 'line', x1: 67, y1: 68, x2: 91, y2: 68, stroke: w, strokeWidth: 3.2 }));
  out.push(tag('valve_ex', { type: 'line', x1: 141, y1: 4, x2: 141, y2: 66, stroke: h, strokeWidth: 2.4 }));
  out.push(tag('valve_ex', { type: 'line', x1: 129, y1: 68, x2: 153, y2: 68, stroke: h, strokeWidth: 3.2 }));

  // Piston with two ring grooves.
  const crown = WRIST0 - PIN_DROP;
  out.push(tag('piston', { type: 'rect', x: 64, y: crown, w: 92, h: 50, rx: 3, stroke: ink, fill: ROLES.muted.fill, strokeWidth: 2.2 }));
  out.push(tag('piston', { type: 'line', x1: 64, y1: crown + 10, x2: 156, y2: crown + 10, stroke: muted, strokeWidth: 1.2 }));
  out.push(tag('piston', { type: 'line', x1: 64, y1: crown + 17, x2: 156, y2: crown + 17, stroke: muted, strokeWidth: 1.2 }));

  // Connecting rod (rest: straight down from the wrist pin to the crank pin).
  out.push(tag('rod', { type: 'line', x1: CX, y1: WRIST0, x2: CX, y2: WRIST0 + ROD_L, stroke: muted, strokeWidth: 6 }));
  out.push(tag('piston', { type: 'circle', cx: CX, cy: WRIST0, r: 4, stroke: ink, fill: ink, strokeWidth: 1 }));

  // Crank web, crank pin, main bearing.
  out.push(tag('crank', { type: 'line', x1: CX, y1: CY, x2: CX, y2: CY - CRANK_R, stroke: ink, strokeWidth: 6 }));
  out.push(tag('crank', { type: 'circle', cx: CX, cy: CY - CRANK_R, r: 5, stroke: ROLES.highlight.stroke, fill: ROLES.highlight.stroke, strokeWidth: 1 }));
  out.push({ type: 'circle', cx: CX, cy: CY, r: 6, stroke: ink, fill: ink, strokeWidth: 1 });

  // Spark burst at the plug tip.
  out.push(tag('spark', { type: 'circle', cx: 110, cy: 77, r: 9, stroke: ROLES.energy.stroke, fill: ROLES.energy.fill, strokeWidth: 1.4 }));
  out.push(tag('spark', {
    type: 'path', d: 'M 110 71 L 110 83 M 104 77 L 116 77 M 106 73 L 114 81 M 114 73 L 106 81',
    stroke: ROLES.highlight.stroke, fill: 'none', strokeWidth: 1.8,
  }));

  // Gas flow through the ports.
  out.push(tag('flow_in', { type: 'path', d: 'M 12 39 L 52 39 L 72 64 L 86 96', stroke: w, fill: 'none', strokeWidth: 2 }));
  out.push(tag('flow_ex', { type: 'path', d: 'M 132 100 L 136 70 L 164 39 L 208 39', stroke: muted, fill: 'none', strokeWidth: 2 }));

  // Stroke panel: title, sliding selector, four rows, crank-angle readout.
  out.push({ type: 'text', x: PANEL_X, y: 34, content: 'Four-stroke cycle', color: muted, fontSize: 13, anchor: 'start' });
  out.push(tag('selector', {
    type: 'rect', x: PANEL_X, y: ROW0 - 20, w: 156, h: 30, rx: 8,
    stroke: ROLES.highlight.stroke, fill: ROLES.highlight.fill, strokeWidth: 1.8,
  }));
  STROKES.forEach((label, i) => {
    out.push(tag(`stroke_${i}`, {
      type: 'text', x: PANEL_X + 12, y: ROW0 + i * ROW_H, content: label, color: ink, fontSize: 15, anchor: 'start',
    }));
  });
  out.push({ type: 'text', x: PANEL_X, y: 214, content: 'crank angle', color: muted, fontSize: 12, anchor: 'start' });
  out.push(tag('readout', {
    type: 'text', x: PANEL_X, y: 240, content: '0°', color: ROLES.highlight.stroke, fontSize: 22, anchor: 'start', font: 'display',
  }));

  return out;
}

/** One design-unit primitive at drawn scale. */
function scaleCmd(c: DrawCommand): DrawCommand {
  switch (c.type) {
    case 'line':
      return { ...c, x1: sc(c.x1), y1: sc(c.y1), x2: sc(c.x2), y2: sc(c.y2) };
    case 'circle':
      return { ...c, cx: sc(c.cx), cy: sc(c.cy), r: sc(c.r) };
    case 'rect':
      return { ...c, x: sc(c.x), y: sc(c.y), w: sc(c.w), h: sc(c.h), rx: c.rx === undefined ? c.rx : sc(c.rx) };
    case 'path':
      // Only absolute M/L commands are used above, so every number is a coordinate.
      return { ...c, d: c.d.replace(/-?\d+(\.\d+)?/g, (n) => String(sc(Number(n)))) };
    case 'text':
      return { ...c, x: sc(c.x), y: sc(c.y), fontSize: sc(c.fontSize ?? 20) };
    default:
      return c;
  }
}

const build = (): DrawCommand[] => buildDesign().map(scaleCmd);

/** Envelope that fades a flow in and out at the edges of its stroke. */
const edgeFade = (sp: number) => Math.max(0, Math.min(1, sp * 6, (1 - sp) * 6));

function poseDesign(phase: number): RigPose {
  const p = wrap01(phase);
  const theta = p * 4 * Math.PI; // two crank turns per cycle
  const stroke = Math.min(3, Math.floor(p * 4));
  const sp = p * 4 - stroke; // progress through this stroke, 0..1
  const k = crankSlider(CX, CY, CRANK_R, ROD_L, theta);
  const ty = k.wristY - WRIST0;
  const crown = k.wristY - PIN_DROP;
  const lift = (on: boolean) => (on ? Math.sin(sp * Math.PI) * 10 : 0);

  // Power stroke: the charge flares at ignition and cools as it expands.
  const gasFill = stroke === 2 ? (sp < 0.45 ? GAS_FILL[2] : '#EFCB9F') : GAS_FILL[stroke];

  const out: RigPose = {
    piston: { ty },
    rod: { ty, rot: k.rodDeg, ox: CX, oy: WRIST0 },
    crank: { rot: (theta * 180) / Math.PI, ox: CX, oy: CY },
    gas: { sy: (crown - ROOF) / GAS0, ox: CX, oy: ROOF, fill: gasFill, stroke: gasFill },
    valve_in: { ty: lift(stroke === 0) },
    valve_ex: { ty: lift(stroke === 3) },
    spark: { opacity: stroke === 2 ? Math.max(0, 1 - sp * 3.5) : 0 },
    flow_in: { opacity: stroke === 0 ? edgeFade(sp) : 0, dash: '3 7', dashOffset: -p * 800 },
    flow_ex: { opacity: stroke === 3 ? edgeFade(sp) : 0, dash: '3 7', dashOffset: -p * 800 },
    selector: { ty: stroke * ROW_H },
    readout: { text: `${Math.round((theta * 180) / Math.PI) % 720}°` },
  };
  STROKES.forEach((_, i) => {
    out[`stroke_${i}`] = i === stroke
      ? { opacity: 1, fill: ROLES.highlight.onFill }
      : { opacity: 0.45, fill: ink };
  });
  return out;
}

/** Poses at drawn scale: lengths and pivots scale, ratios and angles do not. */
function pose(phase: number): RigPose {
  const out = poseDesign(phase);
  for (const p of Object.values(out)) {
    if (p.tx !== undefined) p.tx = p.tx * S;
    if (p.ty !== undefined) p.ty = p.ty * S;
    if (p.ox !== undefined) p.ox = p.ox * S;
    if (p.oy !== undefined) p.oy = p.oy * S;
    if (p.dashOffset !== undefined) p.dashOffset = p.dashOffset * S;
  }
  return out;
}

const ANCHORS: Record<string, [number, number]> = {
  inlet_valve: [79, 26],
  // Top of a taller stem, so its leader clears the inlet stem and the plug.
  exhaust_valve: [141, 7],
  spark_plug: [110, 40],
  combustion_chamber: [100, 76],
  piston: [80, 120],
  connecting_rod: [110, 165],
  crankpin: [110, 192],
  crankshaft: [110, 214],
  cylinder: [60, 160],
  intake_port: [24, 50],
  exhaust_port: [196, 50],
};

const rig: Rig = {
  name: RIG,
  period: 4,
  states: {
    intake: { from: 0, to: 0.25, key: 0.125 },
    compression: { from: 0.25, to: 0.5, key: 0.45 },
    power: { from: 0.5, to: 0.75, key: 0.53 },
    exhaust: { from: 0.75, to: 1, key: 0.875 },
  },
  stateAliases: {
    suction: 'intake',
    induction: 'intake',
    inlet: 'intake',
    squeeze: 'compression',
    combustion: 'power',
    ignition: 'power',
    expansion: 'power',
    bang: 'power',
    working: 'power',
    blow: 'exhaust',
    outlet: 'exhaust',
  },
  pose,
  anchorParts: {
    inlet_valve: 'valve_in',
    exhaust_valve: 'valve_ex',
    piston: 'piston',
    connecting_rod: 'rod',
    crankpin: 'crank',
    combustion_chamber: 'gas',
  },
};

export const fourStrokeEngine: Glyph = {
  width: sc(400),
  height: sc(262),
  anchors: Object.fromEntries(Object.entries(ANCHORS).map(([k, [x, y]]) => [k, [sc(x), sc(y)]])),
  defaults: ['inlet_valve', 'exhaust_valve', 'spark_plug', 'piston', 'connecting_rod', 'crankshaft', 'cylinder'],
  aliases: ['four stroke cycle', 'petrol engine', 'internal combustion engine', 'otto cycle', 'otto engine', 'car engine'],
  build,
  rig,
};
