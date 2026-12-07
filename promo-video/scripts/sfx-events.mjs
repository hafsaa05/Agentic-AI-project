// Beat-placed SFX cues. Times come from the same grid as index.html.
// Usage: node scripts/sfx-events.mjs > assets/audio/events.json
const P = 0.46875;
const B = (n) => n * P;
const sfx = (name) => `assets/sfx/${name}.mp3`;
const ev = [];
const add = (t, name, gain, max) => ev.push({ t: Math.max(0, +t.toFixed(4)), file: sfx(name), gain, ...(max ? { max } : {}) });

// lesson (kept light under the teacher's voice)
add(2.3, "whoosh", 0.18, 1.2);
[5.4, 5.8, 9.6, 14.9].forEach((t) => add(t, "pop", 0.14));
add(7.2, "sparkle", 0.12); add(12.35, "sparkle", 0.12);
// reveal + drop
add(B(38) - 0.28, "whoosh", 0.3, 0.9);
add(17.33, "click", 0.25); add(18.65, "click", 0.25);
add(B(44), "impact-bass-1", 0.55);
add(B(45) - 0.2, "whoosh-short", 0.25); add(21.6, "sparkle", 0.25);
[49, 49.5, 50, 50.5].forEach((b) => add(B(b), "pop", 0.2));
// problem
add(B(54) - 0.28, "whoosh", 0.25, 0.9);
add(B(54.5) + 1.1, "ping", 0.2);
[58, 62].forEach((b) => add(B(b) - 0.2, "whoosh-short", 0.25));
add(B(59.4), "error", 0.15, 0.8);
// how it works
add(B(68) - 0.28, "whoosh", 0.25, 0.9);
[68.4, 69.9, 71.4].forEach((b) => add(B(b), "pop", 0.15));
add(B(68.8), "typing", 0.22, 1.1);
add(B(70.8), "ping", 0.18); add(B(73), "ping", 0.18);
// board montage
add(B(76) - 0.28, "whoosh", 0.25, 0.9);
[84, 92].forEach((b) => add(B(b) - 0.2, "whoosh-short", 0.25));
add(B(80.4), "ping", 0.15); add(B(88), "pop", 0.22); add(B(96), "sparkle", 0.25);
// features + price
add(B(100) - 0.28, "whoosh", 0.25, 0.9);
[0, 1, 2, 3, 4, 5].forEach((i) => add(B(100.25 + i * 0.5), "pop", 0.12));
add(50.0, "chime", 0.18);
add(B(113) - 0.28, "whoosh", 0.25, 0.9);
add(54.2, "chime", 0.25);
// flurry
[118, 118.5, 119, 119.5, 120, 120.5, 121, 121.5].forEach((b) => add(B(b), "click", 0.3));
// lockup
add(B(122) + 0.1, "sparkle", 0.3);
add(59.9, "typing", 0.25, 1.3);
add(61.3, "pop", 0.25);
add(62.2, "chime", 0.18);

console.log(JSON.stringify(ev, null, 1));
