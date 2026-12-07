/**
 * Fixed "demo" recording loader for dev/cheap mode (VITE_APP_MODE=dev).
 *
 * The board in dev mode replays ONE bundled, pre-recorded lesson instead of
 * calling the LLM — real Sir Jee audio + real quiz timing, zero AI cost. The
 * recording is a PII-stripped ReplayDoc exported from the admin replay store
 * (see scripts/export-demo-recording.mjs) and dropped into the frontend's
 * public/ folder so it ships as a static asset — no backend call needed:
 *
 *   public/demo-lesson/recording.json  → the ReplayDoc (lesson + events + meta)
 *   public/demo-lesson/audio.webm      → Sir Jee's recorded narration
 *
 * If the files are absent, load() resolves to null and the caller falls back to
 * the built-in sample lesson (on-device browser voice) — so dev mode always
 * works, even before a real recording has been installed.
 */
import type { ReplayDoc } from './types';

export interface DemoRecording {
  doc: ReplayDoc;
  /** Object URL for the recorded audio, or null → silent / on-device replay. */
  audioUrl: string | null;
}

const DEMO_JSON = '/demo-lesson/recording.json';
const DEMO_AUDIO = '/demo-lesson/audio.webm';

// Loaded once per session; the object URL lives for the whole session (the demo
// asset is used the entire time), so there is nothing to revoke.
let cache: Promise<DemoRecording | null> | null = null;

async function fetchDemo(): Promise<DemoRecording | null> {
  try {
    const res = await fetch(DEMO_JSON, { cache: 'force-cache' });
    if (!res.ok) return null;
    const doc = (await res.json()) as ReplayDoc;
    if (!doc?.lesson?.steps?.length) return null;

    let audioUrl: string | null = null;
    try {
      const audioRes = await fetch(DEMO_AUDIO, { cache: 'force-cache' });
      if (audioRes.ok) {
        const blob = await audioRes.blob();
        if (blob.size > 0) audioUrl = URL.createObjectURL(blob);
      }
    } catch {
      /* no audio → silent replay (events still drive the board) */
    }

    return { doc, audioUrl };
  } catch {
    return null;
  }
}

/** Load the bundled demo recording (memoised), or null if none is installed. */
export function loadDemoRecording(): Promise<DemoRecording | null> {
  if (!cache) cache = fetchDemo();
  return cache;
}
