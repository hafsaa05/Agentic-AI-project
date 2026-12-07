// Place the trimmed VO lines on the timeline and render one voice stem.
// Lesson lines keep near-natural pace; promo lines get a light 1.06x lift.
// A cue may carry [from, to] seconds to place one phrase of a longer line.
// Usage: node scripts/voice-track.mjs  -> assets/audio/vo-track.wav
import { spawnSync } from "node:child_process";

const LEN = 64.6875;
export const CUES = [
  // the heart lesson is in Urdu; "No human drew that." lands over the finished heart
  ["u01", 0.25, 1], ["u02", 3.3, 1.08], ["u03", 6.95, 1.08], ["u04", 12.05, 1.08],
  ["l06", 17.35, 1.06, 0, 1.66], ["l06", 18.65, 1.06, 1.95, 3.9], ["l06", 20.6, 1.06, 4.24], ["l07", 21.25, 1.06], ["l08", 25.4, 1.06], ["l09", 32.05, 1.06],
  ["l10a", 35.78, 1.06], ["l10b", 39.47, 1.06], ["l10c", 43.22, 1.06],
  ["l11", 47.0, 1.06], ["l12", 53.15, 1.06], ["l13", 57.6, 1.06],
];
const inputs = [], parts = [], labels = [];
CUES.forEach(([id, t, tempo, from, to], i) => {
  inputs.push("-i", `assets/audio/vo/trim/${id}.wav`);
  const ms = Math.round(t * 1000);
  const cut = from === undefined ? "" : `atrim=${from}${to ? `:${to}` : ""},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,`;
  parts.push(`[${i}:a]${cut}aresample=48000,atempo=${tempo},highpass=f=90,equalizer=f=3200:t=q:w=1.2:g=2.5,acompressor=threshold=-20dB:ratio=3:attack=5:release=80:makeup=2,adelay=${ms}|${ms}[v${i}]`);
  labels.push(`[v${i}]`);
});
const graph = `${parts.join(";")};${labels.join("")}amix=inputs=${labels.length}:normalize=0,apad,atrim=0:${LEN},aformat=channel_layouts=stereo[o]`;
const r = spawnSync("ffmpeg", ["-hide_banner", "-v", "error", "-y", ...inputs, "-filter_complex", graph, "-map", "[o]", "-c:a", "pcm_s16le", "-ar", "48000", "assets/audio/vo-track.wav"], { encoding: "utf8" });
if (r.status !== 0) { console.error(r.stderr); process.exit(1); }
console.log("assets/audio/vo-track.wav");
