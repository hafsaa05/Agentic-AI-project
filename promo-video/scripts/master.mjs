// Final mix: (music bed + SFX) ducked under the voiceover, mastered to -14 LUFS.
// Usage: node scripts/master.mjs  -> assets/audio/master.wav
import { spawnSync } from "node:child_process";

const LEN = 64.6875;
const run = (args) => { const r = spawnSync("ffmpeg", ["-hide_banner", ...args], { encoding: "utf8", maxBuffer: 1 << 26 }); if (r.status !== 0) { console.error(r.stderr.slice(-1500)); process.exit(1); } return r.stderr; };

run(["-v", "error", "-y", "-i", "assets/audio/music-bed.wav", "-filter_complex", `atrim=0:${LEN}`, "assets/audio/_bed-trim.wav"]);
const mix = spawnSync("node", ["scripts/mix.mjs", "--bed", "assets/audio/_bed-trim.wav", "--events", "assets/audio/events.json", "--out", "assets/audio/bed-sfx.wav", "--length", String(LEN), "--lufs", "-15", "--bed-gain", "0.85"], { encoding: "utf8" });
if (mix.status !== 0) { console.error(mix.stderr); process.exit(1); }

// Music dips ~9 dB under the voice (sidechain), voice sits on top.
const graph = "[1:a]aformat=channel_layouts=stereo,asplit=2[key][vo];" +
  "[0:a][key]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=320:knee=4[duck];" +
  "[duck][vo]amix=inputs=2:normalize=0:weights='0.75 1.25'[m]";
const tail = (extra) => `${graph};[m]${extra}[o]`;
const m = run(["-i", "assets/audio/bed-sfx.wav", "-i", "assets/audio/vo-track.wav", "-filter_complex", tail("loudnorm=I=-14:TP=-1.2:LRA=11:print_format=json"), "-map", "[o]", "-f", "null", "-"]);
const js = JSON.parse(m.slice(m.lastIndexOf("{"), m.lastIndexOf("}") + 1));
const ln = `loudnorm=I=-14:TP=-1.2:LRA=11:measured_I=${js.input_i}:measured_TP=${js.input_tp}:measured_LRA=${js.input_lra}:measured_thresh=${js.input_thresh}:offset=${js.target_offset}:linear=true,alimiter=limit=0.87:level=false,aresample=48000`;
run(["-v", "error", "-y", "-i", "assets/audio/bed-sfx.wav", "-i", "assets/audio/vo-track.wav", "-filter_complex", tail(ln), "-map", "[o]", "-t", String(LEN), "-c:a", "pcm_s24le", "assets/audio/master.wav"]);
console.log(`assets/audio/master.wav (input ${js.input_i} LUFS -> -14)`);
