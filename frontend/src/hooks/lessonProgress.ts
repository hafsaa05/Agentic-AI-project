/* Live lesson-preparation progress, built from the backend's NDJSON stream
   (POST /api/generate-lesson/stream — see backend/lesson_progress.py).

   Every event is real: which stage the generator is in, and each scene title,
   heading and diagram the moment the lesson model has written it. The loading
   screen renders this as a board plan filling in while Sir Jee "thinks". */

export type PrepStage = 'research' | 'lesson' | 'quiz';
export type PrepStageStatus = 'pending' | 'active' | 'done' | 'skipped';

export interface PrepVisual {
  scene: number;
  kind: string;
  caption: string;
}

export interface PrepPoint {
  scene: number;
  text: string;
}

export interface LessonProgress {
  stages: Record<PrepStage, PrepStageStatus>;
  /** Date.now() when the currently active stage began — drives the progress bar. */
  stageStartedAt: number;
  title: string | null;
  scenes: string[];
  points: PrepPoint[];
  visuals: PrepVisual[];
  facts: string[];
}

export type ProgressEvent =
  | { type: 'stage'; stage: PrepStage | 'cache'; status: 'start' | 'done'; skipped?: boolean }
  | { type: 'facts'; items: string[] }
  | { type: 'title'; text: string }
  | { type: 'scene'; index: number; title: string }
  | { type: 'point'; scene: number; text: string }
  | { type: 'visual'; scene: number; kind: string; caption: string };

export function initialProgress(includeQuiz: boolean): LessonProgress {
  return {
    stages: { research: 'pending', lesson: 'pending', quiz: includeQuiz ? 'pending' : 'skipped' },
    stageStartedAt: Date.now(),
    title: null,
    scenes: [],
    points: [],
    visuals: [],
    facts: [],
  };
}

export function applyProgressEvent(p: LessonProgress, ev: ProgressEvent): LessonProgress {
  switch (ev.type) {
    case 'stage': {
      if (ev.stage === 'cache') {
        // A cached lesson: every stage is already done.
        const done = (s: PrepStageStatus) => (s === 'skipped' ? s : 'done');
        return { ...p, stages: { research: done(p.stages.research), lesson: 'done', quiz: done(p.stages.quiz) } };
      }
      const status: PrepStageStatus =
        ev.status === 'start' ? 'active' : ev.skipped ? 'skipped' : 'done';
      return {
        ...p,
        stages: { ...p.stages, [ev.stage]: status },
        stageStartedAt: ev.status === 'start' ? Date.now() : p.stageStartedAt,
      };
    }
    case 'facts':
      return { ...p, facts: ev.items };
    case 'title':
      return { ...p, title: ev.text };
    case 'scene': {
      if (ev.index < p.scenes.length) return p;
      return { ...p, scenes: [...p.scenes, ev.title] };
    }
    case 'point':
      return { ...p, points: [...p.points, { scene: ev.scene, text: ev.text }] };
    case 'visual':
      return { ...p, visuals: [...p.visuals, { scene: ev.scene, kind: ev.kind, caption: ev.caption }] };
    default:
      return p;
  }
}

// Where each stage sits on the progress bar, and how fast it eases toward its
// end. Writing the lesson is the long pole (25-55s), so it owns most of the bar.
const STAGE_SPAN: Record<PrepStage, { from: number; to: number; tauSec: number }> = {
  research: { from: 0, to: 15, tauSec: 12 },
  lesson: { from: 15, to: 85, tauSec: 22 },
  quiz: { from: 85, to: 97, tauSec: 8 },
};

/** 0-100. Real stage boundaries, eased within a stage so it never stalls or lies. */
export function progressPercent(p: LessonProgress, now: number): number {
  const active = (Object.keys(STAGE_SPAN) as PrepStage[]).find((s) => p.stages[s] === 'active');
  if (!active) {
    const allDone = (Object.keys(STAGE_SPAN) as PrepStage[]).every((s) => p.stages[s] !== 'active' && p.stages[s] !== 'pending');
    return allDone ? 100 : 2;
  }
  const { from, to, tauSec } = STAGE_SPAN[active];
  const secs = Math.max(0, (now - p.stageStartedAt) / 1000);
  return from + (to - from) * (1 - Math.exp(-secs / tauSec));
}
