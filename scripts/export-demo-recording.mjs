#!/usr/bin/env node
/**
 * Export ONE admin replay recording into frontend/public/demo-lesson/ so that
 * dev/cheap mode (VITE_APP_MODE=dev) can replay it at zero AI cost.
 *
 * It reads the existing admin replay API (no backend changes needed), strips
 * the student's PII (name, mic transcript, chat) from the ReplayDoc, and writes:
 *   frontend/public/demo-lesson/recording.json
 *   frontend/public/demo-lesson/audio.webm
 *
 * Usage (from the repo root, Node 18+):
 *   # list available recordings
 *   node scripts/export-demo-recording.mjs --api https://api.sirjee.com --admin <ADMIN_PASSWORD>
 *   # export a specific one
 *   node scripts/export-demo-recording.mjs --api https://api.sirjee.com --admin <ADMIN_PASSWORD> --id <recording_id>
 *
 * Flags (or env vars): --api (API_BASE), --admin (ADMIN), --id (RECORDING_ID),
 * --days (default 0 = all time).
 */
import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const OUT_DIR = resolve(__dirname, '..', 'frontend', 'public', 'demo-lesson');

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith('--')) out[a.slice(2)] = argv[i + 1]?.startsWith('--') || argv[i + 1] === undefined ? true : argv[++i];
  }
  return out;
}

const args = parseArgs(process.argv.slice(2));
const API_BASE = (args.api || process.env.API_BASE || '').replace(/\/+$/, '');
const ADMIN = args.admin || process.env.ADMIN || '';
const RECORDING_ID = args.id || process.env.RECORDING_ID || '';
const DAYS = Number(args.days ?? process.env.DAYS ?? 0);

if (!API_BASE) {
  console.error('Missing --api <backend base url>  (e.g. https://api.sirjee.com or http://64.227.153.36:8000)');
  process.exit(1);
}

const headers = { Authorization: `Bearer ${ADMIN}` };
const escapeRegExp = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

function fmtBytes(n) {
  if (!n) return '0';
  const units = ['B', 'KB', 'MB'];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(1)}${units[i]}`;
}

async function listRecordings() {
  const res = await fetch(`${API_BASE}/api/admin/replays?days=${DAYS}`, { headers });
  if (!res.ok) throw new Error(`list failed: HTTP ${res.status} — ${await res.text()}`);
  const data = await res.json();
  const rows = data.recordings || [];
  if (!rows.length) {
    console.log('No recordings found. Run a lesson in production first (it records automatically).');
    return;
  }
  console.log(`\n${rows.length} recording(s) — total audio ${fmtBytes(data.storage_total_bytes)}:\n`);
  console.log('  id                              status   dur   audio    quiz  topic');
  console.log('  ------------------------------  -------  ----  -------  ----  -----------------------------');
  for (const r of rows) {
    const id = String(r.recording_id).padEnd(30).slice(0, 30);
    const status = String(r.status).padEnd(7);
    const dur = `${Math.round(r.duration || 0)}s`.padStart(4);
    const audio = fmtBytes(r.audio_bytes).padStart(7);
    const quiz = (r.quiz_score == null ? '-' : `${r.quiz_score}%`).padStart(4);
    console.log(`  ${id}  ${status}  ${dur}  ${audio}  ${quiz}  ${String(r.topic || '').slice(0, 40)}`);
  }
  console.log('\nRe-run with --id <recording_id> to export one. Pick a "ready" recording with audio and a quiz.\n');
}

function stripPii(doc) {
  const learner = String(doc.learner_name || '').trim();
  const clean = { ...doc, learner_name: 'Learner' };

  // Drop the student's spoken transcript + typed chat; keep tutor + control events.
  clean.events = (doc.events || []).filter(
    (ev) => !(ev.type === 'chat' || (ev.type === 'transcript' && ev.data && ev.data.role === 'user')),
  );

  // Best-effort: scrub the learner's name out of narration + scene titles.
  const names = learner.toLowerCase() === 'learner' ? [] : learner.split(/\s+/).filter((w) => w.length >= 3);
  if (names.length && clean.lesson && Array.isArray(clean.lesson.steps)) {
    const scrub = (s) => {
      if (typeof s !== 'string') return s;
      return names.reduce((acc, n) => acc.replace(new RegExp(`\\b${escapeRegExp(n)}\\b`, 'gi'), 'there'), s);
    };
    clean.lesson = {
      ...clean.lesson,
      steps: clean.lesson.steps.map((st) => ({ ...st, narration: scrub(st.narration), scene_title: scrub(st.scene_title) })),
    };
  }
  return clean;
}

async function exportOne(id) {
  console.log(`Fetching recording ${id} …`);
  const docRes = await fetch(`${API_BASE}/api/admin/replay/${encodeURIComponent(id)}`, { headers });
  if (!docRes.ok) throw new Error(`replay doc failed: HTTP ${docRes.status} — ${await docRes.text()}`);
  const doc = await docRes.json();

  const audioRes = await fetch(`${API_BASE}/api/admin/replay/${encodeURIComponent(id)}/audio`, { headers });
  let audioBuf = null;
  if (audioRes.ok) {
    audioBuf = Buffer.from(await audioRes.arrayBuffer());
  } else {
    console.warn(`  ! no audio for this recording (HTTP ${audioRes.status}) — replay will be silent`);
  }

  const clean = stripPii(doc);
  await mkdir(OUT_DIR, { recursive: true });
  await writeFile(resolve(OUT_DIR, 'recording.json'), JSON.stringify(clean));
  if (audioBuf) await writeFile(resolve(OUT_DIR, 'audio.webm'), audioBuf);

  const steps = clean.lesson?.steps?.length ?? 0;
  const quizzes = clean.lesson?.quizzes?.length ?? 0;
  console.log('\n✓ Installed demo lesson:');
  console.log(`    recording.json  (${steps} steps, ${quizzes} quiz scene(s), ${clean.events.length} events)`);
  if (audioBuf) console.log(`    audio.webm      (${fmtBytes(audioBuf.length)})`);
  console.log(`    → ${OUT_DIR}`);
  console.log('\nSet VITE_APP_MODE=dev in the root .env and start the app to replay it.');
  if (doc.learner_name && doc.learner_name !== 'Learner') {
    console.log(`\nNote: audio may speak the original learner name ("${doc.learner_name}"). Fine for local dev;`);
    console.log('      choose a generic-name session if you deploy this mode publicly.');
  }
}

try {
  if (RECORDING_ID) await exportOne(RECORDING_ID);
  else await listRecordings();
} catch (err) {
  console.error(`\nExport failed: ${err.message}`);
  process.exit(1);
}
