import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { DrawCommand, Lesson } from '../../types/lesson';
import { RenderDrawCommand } from './DrawCommand';
import { layoutLesson } from '../../board/layoutEngine';
import { contentBounds } from '../../board/contentBounds';
import { BOARD_H, BOARD_W, boardViewBox, viewBoxAttr } from '../../board/boardViewBox';
import { useFontsReady } from '../../hooks/useFontsReady';
import { L } from '../../theme/lessonTokens';
import { resolveGlyph } from '../../board/glyphs';
import { resolveDirective } from '../../board/rigs/directive';
import { lookupRig } from '../../board/rigs/rigIndex';
import { useRigAnimator, type LiveRig } from '../../board/rigs/useRigAnimator';

// Ruled-paper grid as a CSS tile so it covers the ENTIRE cream screen uniformly
// — the SVG itself is letterboxed inside a non-4:3 area, so a grid drawn in SVG
// units would only fill the centered band. Same 26px tile the landing hero uses.
const GRID_TILE = `url("data:image/svg+xml,${encodeURIComponent(
  `<svg xmlns='http://www.w3.org/2000/svg' width='26' height='26'><path d='M 26 0 L 0 0 0 26' fill='none' stroke='${L.board.grid}' stroke-width='1'/></svg>`,
)}")`;

interface ChalkboardCanvasProps {
  lesson: Lesson;
  currentStep: number;
  stepProgress: number;
  /**
   * Height to keep clear at the bottom of the drawing area, for chrome that
   * floats over the board (the lesson caption). The grid still tiles the whole
   * screen, so the board looks untouched — only the SVG is letterboxed above
   * the reserved strip, which is what keeps lesson content out from under it.
   * Omitted by the admin replay player, which has nothing floating over it.
   */
  bottomInset?: number;
  /**
   * Board magnification. 1 is the classic framing — the whole 780×680 frame,
   * letterboxed. Above 1 the frame is trimmed toward the scene's own content
   * so the words fill more of the screen; the trim stops at the content, so a
   * dense scene quietly enlarges less rather than losing a line.
   */
  zoom?: number;
  /**
   * Freezes animated figures (rigs) — the lesson's pause, so a running engine
   * stops with the voice instead of turning under a paused lesson.
   */
  paused?: boolean;
}

/** Share of a step's draw-in after which a dry run starts playing. */
const RUN_STARTS_AT = 0.3;

export default function ChalkboardCanvas({ lesson, currentStep, stepProgress, bottomInset = 0, zoom = 1, paused = false }: ChalkboardCanvasProps) {
  // Positions for v2 (semantic block) lessons are computed here; legacy lessons
  // pass through. Re-layout once fonts load, since text measurement changes.
  const fontsReady = useFontsReady();
  const stepDraws = useMemo(
    () => layoutLesson(lesson),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- fontsReady invalidates measurements
    [lesson, fontsReady],
  );

  // Determine which scene the current step belongs to
  const currentScene = currentStep >= 0 && currentStep < lesson.steps.length
    ? lesson.steps[currentStep].scene
    : -1;

  // Compute visible draws — only from steps in the CURRENT scene
  const allDraws: { cmd: DrawCommand; progress: number; key: string; rigInst?: string }[] = [];
  // Animated figures on the board right now, one per (step, rig).
  const liveRigs = new Map<string, LiveRig>();

  for (let s = 0; s <= Math.min(currentStep, lesson.steps.length - 1); s++) {
    const step = lesson.steps[s];
    const draws = stepDraws[s];
    if (!step || !draws?.length) continue;
    // Only render draws from the same scene as the current step
    if (step.scene !== currentScene) continue;

    const count = draws.length;
    draws.forEach((cmd, i) => {
      const isCurrentStep = s === currentStep;
      let progress = 1;
      if (isCurrentStep) {
        const cmdStart = i / count;
        const cmdEnd = (i + 1) / count;
        progress = Math.max(0, Math.min(1, (stepProgress - cmdStart) / (cmdEnd - cmdStart)));
      }
      let rigInst: string | undefined;
      if (cmd.anim) {
        rigInst = `${s}:${cmd.anim.rig}`;
        if (!liveRigs.has(rigInst)) {
          // Runtime (synthesised) glyphs are in no registry, only in the rig index.
          const rig = lookupRig(cmd.anim.rig) ?? resolveGlyph(cmd.anim.rig)?.rig;
          if (rig) {
            liveRigs.set(rigInst, {
              id: rigInst,
              rig,
              // Motion waits until the figure has finished drawing in. A dry
              // run is posed from its first frame and mostly starts hidden, so
              // it need not wait for the whole ramp: the teacher's first line
              // is often over before a 4.5 s draw-in is.
              running: s < currentStep || stepProgress >= (rig.startsAt ?? (rig.poseAtRest ? RUN_STARTS_AT : 1)),
              directive: resolveDirective(lesson.steps, s, currentStep, rig),
            });
          } else {
            rigInst = undefined;
          }
        }
      }
      allDraws.push({ cmd, progress, key: `${s}-${i}`, rigInst });
    });
  }

  // Framing is measured against the WHOLE scene, not the part drawn so far, so
  // the board holds still while a step draws itself in.
  const bounds = useMemo(() => {
    if (currentScene < 0) return null;
    const scene: DrawCommand[] = [];
    lesson.steps.forEach((step, i) => {
      if (step.scene === currentScene) scene.push(...(stepDraws[i] ?? []));
    });
    return scene.length ? contentBounds(scene) : null;
  }, [lesson, stepDraws, currentScene]);

  // Aspect of the box the SVG actually renders into — the crop is only worth
  // anything if it knows the shape of the screen it is filling.
  const svgRef = useRef<SVGSVGElement>(null);
  const [aspect, setAspect] = useState(BOARD_W / BOARD_H);

  useLayoutEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const read = () => {
      const { width, height } = el.getBoundingClientRect();
      if (width > 0 && height > 0) setAspect(width / height);
    };
    read();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // The inset changes the box height without resizing the window, so re-read.
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const { width, height } = el.getBoundingClientRect();
    if (width > 0 && height > 0) setAspect(width / height);
  }, [bottomInset]);

  const viewBox = useMemo(() => viewBoxAttr(boardViewBox(bounds, aspect, zoom)), [bounds, aspect, zoom]);

  useRigAnimator(svgRef, [...liveRigs.values()], paused);

  return (
    <div
      style={{
        flex: 1,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 12,
        background: L.paper.sunk,
        overflow: 'hidden',
      }}
    >
      {/* Dark bezel — the "smart board" shell, matching the landing hero. */}
      <div
        style={{
          padding: 10,
          borderRadius: 22,
          background: L.board.bezel,
          boxShadow:
            '0 30px 64px rgba(28,24,21,0.26), 0 8px 20px rgba(28,24,21,0.16), inset 0 2px 0 rgba(255,255,255,0.08)',
          width: '100%',
          height: '100%',
          maxWidth: '100%',
          maxHeight: '100%',
          boxSizing: 'border-box',
        }}
      >
        {/* Cream screen — the grid tiles across the whole surface, uniformly. */}
        <div
          style={{
            borderRadius: 13,
            overflow: 'hidden',
            width: '100%',
            height: '100%',
            background: L.board.surface,
            backgroundImage: GRID_TILE,
            paddingBottom: bottomInset,
            boxSizing: 'border-box',
          }}
        >
          <svg
            ref={svgRef}
            viewBox={viewBox}
            preserveAspectRatio="xMidYMid meet"
            style={{ display: 'block', background: 'transparent', width: '100%', height: '100%' }}
          >
            {/* Draw commands */}
            {allDraws.map(({ cmd, progress, key, rigInst }) => (
              <RenderDrawCommand key={key} cmd={cmd} progress={progress} rigInst={rigInst} />
            ))}

            {/* Empty state */}
            {currentStep < 0 && (
              <text
                x={BOARD_W / 2}
                y={BOARD_H / 2}
                textAnchor="middle"
                fill={L.board.ink}
                fontSize={20}
                fontFamily={L.font.display}
                fontWeight={600}
              >
                Press Play to begin...
              </text>
            )}
          </svg>
        </div>
      </div>
    </div>
  );
}
