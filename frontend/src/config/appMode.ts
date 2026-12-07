/**
 * App run mode — toggles between a zero-cost replay build and the live backend.
 *
 * Set VITE_APP_MODE in the PROJECT ROOT .env (vite.config envDir: '..'):
 *   dev        → DEV/cheap mode. /board replays ONE fixed pre-recorded lesson
 *                (frontend/public/demo-lesson/*) — real Sir Jee audio + quiz —
 *                and never calls the backend, so NO research / lesson / quiz
 *                tokens are spent. The typed topic is ignored: the same lesson
 *                plays every time. Until a recording is installed it falls back
 *                to the built-in sample lesson with on-device speech. Use it to
 *                build and polish the app against a realistic lesson for free.
 *   production → LIVE (default). Real lesson generation + voice narration.
 */
const raw = (import.meta.env.VITE_APP_MODE ?? 'production').toString().trim().toLowerCase();

export const APP_MODE: 'dev' | 'production' = raw === 'dev' ? 'dev' : 'production';

/**
 * True in the zero-cost dev/replay mode (VITE_APP_MODE=dev). Named IS_PREVIEW
 * for historical reasons — it gates every "never touch the backend" code path.
 */
export const IS_PREVIEW = APP_MODE === 'dev';
