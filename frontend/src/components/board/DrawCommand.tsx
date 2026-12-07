import { useRef, useState, useEffect } from 'react';
import { measureTextWidth, BOARD_FONT_STACK, BOARD_DISPLAY_STACK } from '../../board/measure';
import { resolveStroke, resolveFill, resolveText } from '../../board/roles';
import type {
  DrawPath,
  DrawLine,
  DrawArrow,
  DrawCircle,
  DrawEllipse,
  DrawRect,
  DrawText,
  DrawAnnotation,
  DrawBrace,
  DrawCommand,
} from '../../types/lesson';

/* Color resolution (roles + legacy dark-board remap) lives in board/roles.ts —
   the DSL may name colors by role ("water") or legacy hex ("#5ba3e6"). */

/** Stroke color with the DSL's "#e8e4d9" default, remapped to ink. */
const strokeC = (c?: string) => resolveStroke(c || '#e8e4d9');
/** Fill color: honor 'none', otherwise resolve role/remap. */
const fillC = (f?: string) => (f && f !== 'none' ? resolveFill(f) : 'none');

/* ── AnimPath ─────────────────────────────────────────── */

function AnimPath({ d, stroke, fill, strokeWidth, progress }: DrawPath & { progress: number }) {
  const ref = useRef<SVGPathElement>(null);
  const [len, setLen] = useState(1000);

  useEffect(() => {
    if (ref.current) {
      try {
        const l = ref.current.getTotalLength();
        if (l > 0) setLen(l);
      } catch {
        /* ignore */
      }
    }
  }, [d]);

  if (!d || progress <= 0) return null;
  const p = Math.min(progress, 1);
  const offset = len * (1 - p);
  const fOp = fill && fill !== 'none' ? Math.max(0, (p - 0.5) / 0.5) : 0;

  return (
    <path
      ref={ref}
      d={d}
      stroke={strokeC(stroke)}
      strokeWidth={strokeWidth || 2}
      strokeLinecap="round"
      strokeLinejoin="round"
      fill={fillC(fill)}
      fillOpacity={fOp}
      strokeDasharray={len}
      strokeDashoffset={offset}
    />
  );
}

/* ── AnimLine ─────────────────────────────────────────── */

function AnimLine({ x1, y1, x2, y2, stroke, strokeWidth, dash, progress }: DrawLine & { progress: number }) {
  if (progress <= 0) return null;
  const p = Math.min(progress, 1);
  const ex = x1 + (x2 - x1) * p;
  const ey = y1 + (y2 - y1) * p;
  return (
    <line
      x1={x1}
      y1={y1}
      x2={ex}
      y2={ey}
      stroke={strokeC(stroke)}
      strokeWidth={strokeWidth || 2}
      strokeLinecap="round"
      strokeDasharray={dash ? '6 4' : 'none'}
      opacity={Math.min(p * 3, 1)}
    />
  );
}

/* ── AnimArrow ────────────────────────────────────────── */

function AnimArrow({ x1, y1, x2, y2, stroke, strokeWidth, dash, progress }: DrawArrow & { progress: number }) {
  if (progress <= 0) return null;
  const p = Math.min(progress, 1);
  const ex = x1 + (x2 - x1) * p;
  const ey = y1 + (y2 - y1) * p;
  const angle = Math.atan2(y2 - y1, x2 - x1);
  const hs = 9;
  const c = strokeC(stroke);
  const w = strokeWidth || 2;
  return (
    <g opacity={Math.min(p * 3, 1)}>
      <line
        x1={x1}
        y1={y1}
        x2={ex}
        y2={ey}
        stroke={c}
        strokeWidth={w}
        strokeLinecap="round"
        strokeDasharray={dash ? '6 4' : 'none'}
      />
      {p > 0.85 && (
        <>
          <line
            x1={ex}
            y1={ey}
            x2={ex - hs * Math.cos(angle - 0.4)}
            y2={ey - hs * Math.sin(angle - 0.4)}
            stroke={c}
            strokeWidth={w}
            strokeLinecap="round"
          />
          <line
            x1={ex}
            y1={ey}
            x2={ex - hs * Math.cos(angle + 0.4)}
            y2={ey - hs * Math.sin(angle + 0.4)}
            stroke={c}
            strokeWidth={w}
            strokeLinecap="round"
          />
        </>
      )}
    </g>
  );
}

/* ── AnimCircle ───────────────────────────────────────── */

function AnimCircle({ cx, cy, r, stroke, fill, strokeWidth, progress }: DrawCircle & { progress: number }) {
  if (progress <= 0) return null;
  const p = Math.min(progress, 1);
  const circumference = 2 * Math.PI * r;
  const fOp = fill && fill !== 'none' ? Math.max(0, (p - 0.5) / 0.5) : 0;
  return (
    <circle
      cx={cx}
      cy={cy}
      r={r}
      stroke={strokeC(stroke)}
      strokeWidth={strokeWidth || 2}
      fill={fillC(fill)}
      fillOpacity={fOp}
      strokeLinecap="round"
      strokeDasharray={circumference}
      strokeDashoffset={circumference * (1 - p)}
    />
  );
}

/* ── AnimEllipse ─────────────────────────────────────── */

function AnimEllipse({ cx, cy, rx, ry, stroke, fill, strokeWidth, progress }: DrawEllipse & { progress: number }) {
  if (progress <= 0) return null;
  const p = Math.min(progress, 1);
  // Approximate circumference of ellipse (Ramanujan)
  const h = ((rx - ry) ** 2) / ((rx + ry) ** 2);
  const circumference = Math.PI * (rx + ry) * (1 + (3 * h) / (10 + Math.sqrt(4 - 3 * h)));
  const fOp = fill && fill !== 'none' ? Math.max(0, (p - 0.5) / 0.5) : 0;
  return (
    <ellipse
      cx={cx}
      cy={cy}
      rx={rx}
      ry={ry}
      stroke={strokeC(stroke)}
      strokeWidth={strokeWidth || 2}
      fill={fillC(fill)}
      fillOpacity={fOp}
      strokeLinecap="round"
      strokeDasharray={circumference}
      strokeDashoffset={circumference * (1 - p)}
    />
  );
}

/* ── AnimRect ─────────────────────────────────────────── */

function AnimRect({ x, y, w, h, stroke, fill, strokeWidth, rx, progress }: DrawRect & { progress: number }) {
  if (progress <= 0) return null;
  const p = Math.min(progress, 1);
  const perim = 2 * (w + h);
  const fOp = fill && fill !== 'none' ? Math.max(0, (p - 0.5) / 0.5) : 0;
  return (
    <rect
      x={x}
      y={y}
      width={w}
      height={h}
      rx={rx || 0}
      stroke={strokeC(stroke)}
      strokeWidth={strokeWidth || 1}
      fill={fillC(fill)}
      fillOpacity={fOp}
      strokeLinecap="round"
      strokeDasharray={perim}
      strokeDashoffset={perim * (1 - p)}
    />
  );
}

/* ── AnimText ─────────────────────────────────────────── */

function AnimText({ x, y, content, color, fontSize, anchor, font, progress }: DrawText & { progress: number }) {
  if (progress <= 0) return null;
  const p = Math.min(progress, 1);
  const chars = Math.ceil((content || '').length * p);
  const isDisplay = font === 'display';
  return (
    <text
      x={x}
      y={y}
      fill={resolveText(color || '#e8e4d9')}
      fontSize={fontSize || 20}
      fontFamily={isDisplay ? BOARD_DISPLAY_STACK : BOARD_FONT_STACK}
      fontWeight={isDisplay ? 700 : 500}
      letterSpacing={isDisplay ? '-0.01em' : '0'}
      textAnchor={anchor || 'middle'}
      opacity={Math.min(p * 3, 1)}
    >
      {(content || '').slice(0, chars)}
    </text>
  );
}

/* ── AnimAnnotation ───────────────────────────────────── */

function AnimAnnotation({ x, y, content, color, fontSize, progress }: DrawAnnotation & { progress: number }) {
  if (progress <= 0.1) return null;
  const p = Math.min(progress, 1);
  const c = resolveText(color || '#e8e4d9');
  const fs = fontSize || 18;
  const textLen = measureTextWidth(content || '', fs, 600);
  const pad = 9;
  const bw = textLen + pad * 2;
  const bh = fs + pad * 2;
  return (
    <g opacity={Math.min((p - 0.1) * 3, 1)}>
      <rect
        x={x - bw / 2}
        y={y - bh / 2}
        width={bw}
        height={bh}
        rx={7}
        fill="#FFF7EA"
        stroke={c}
        strokeWidth={1.25}
        strokeOpacity={0.55}
      />
      <text
        x={x}
        y={y + fs * 0.35}
        fill={c}
        fontSize={fs}
        fontFamily={BOARD_FONT_STACK}
        fontWeight={600}
        textAnchor="middle"
      >
        {content}
      </text>
    </g>
  );
}

/* ── AnimBrace ────────────────────────────────────────── */

function AnimBrace({ x, y, height, side, label, color, progress }: DrawBrace & { progress: number }) {
  if (progress <= 0) return null;
  const p = Math.min(progress, 1);
  const c = resolveText(color || '#e8e4d9');
  const dir = side === 'left' ? -1 : 1;
  const mid = y + height / 2;
  const d = `M${x} ${y} C${x + 12 * dir} ${y}, ${x + 12 * dir} ${mid - 8}, ${x + 18 * dir} ${mid} C${x + 12 * dir} ${mid + 8}, ${x + 12 * dir} ${y + height}, ${x} ${y + height}`;
  return (
    <g opacity={Math.min(p * 2, 1)}>
      <AnimPath d={d} stroke={c} fill="none" strokeWidth={1.5} progress={p} type="path" />
      {p > 0.6 && label && (
        <text
          x={x + 24 * dir}
          y={mid + 5}
          fill={c}
          fontSize={16}
          fontFamily={BOARD_FONT_STACK}
          fontWeight={600}
          textAnchor={side === 'left' ? 'end' : 'start'}
          opacity={Math.min((p - 0.6) * 4, 1)}
        >
          {label}
        </text>
      )}
    </g>
  );
}

/* ── Dispatcher ───────────────────────────────────────── */

export function RenderDrawCommand({ cmd, progress, rigInst }: { cmd: DrawCommand; progress: number; rigInst?: string }) {
  if (!cmd || !cmd.type) return null;
  const el = (() => {
    switch (cmd.type) {
      case 'path':
        return <AnimPath {...cmd} progress={progress} />;
      case 'line':
        return <AnimLine {...cmd} progress={progress} />;
      case 'arrow':
        return <AnimArrow {...cmd} progress={progress} />;
      case 'circle':
        return <AnimCircle {...cmd} progress={progress} />;
      case 'ellipse':
        return <AnimEllipse {...cmd} progress={progress} />;
      case 'rect':
        return <AnimRect {...cmd} progress={progress} />;
      case 'text':
        return <AnimText {...cmd} progress={progress} />;
      case 'annotation':
        return <AnimAnnotation {...cmd} progress={progress} />;
      case 'brace':
        return <AnimBrace {...cmd} progress={progress} />;
      default:
        return null;
    }
  })();
  /* A moving part of a rig gets its own wrapper INSIDE the layout transform, so
     the animator can pose it in the glyph's local coordinates. The wrapper has
     no transform/style props on purpose: the animator owns those attributes
     and React must never reset them. */
  const posed = cmd.anim && rigInst ? (
    <g
      data-rig-inst={rigInst}
      data-part={cmd.anim.part}
      data-follow={cmd.anim.follow}
      data-x2={cmd.anim.follow && cmd.type === 'line' ? cmd.x2 : undefined}
      data-y2={cmd.anim.follow && cmd.type === 'line' ? cmd.y2 : undefined}
    >
      {/* Ambient motion (rigs/ambient.ts) gets a wrapper of its own inside the
          part's, so a spinning icon still lifts with its member. */}
      {cmd.anim.amb ? <g data-amb={cmd.anim.amb}>{el}</g> : el}
    </g>
  ) : el;
  // Layout-engine diagrams arrive in local coordinates plus one shared transform.
  return cmd.transform ? <g transform={cmd.transform}>{posed}</g> : posed;
}
