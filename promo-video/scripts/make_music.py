"""Synthesize the promo music bed, locked to the video's 128 BPM beat grid.

Every section boundary below is a beat index shared with index.html (B(n) = n * P),
so drum hits, gaps and impacts land exactly on the visual cuts. The bed is bright
(C major, I-V-vi-IV) to match the warm light theme; the voiceover ducks it in the mix.

    lesson  0-34   warm groove under the tutor's heart lesson
    build   34-44  riser + snare roll, silent half beat before the drop
    drop    44-118 full kit, supersaw chords, rolling bass, lead in two phrases
    flurry  118-122 stutter, snare roll, riser
    outro   122-138 impact, anthem chords with fading kit, final hit at 134

Usage: python make_music.py out.wav
"""

import sys

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

SR = 48000
BPM = 128
P = 60 / BPM  # seconds per beat
BEATS = 138
LEN = BEATS * P  # 60.0 s
N = int(LEN * SR) + SR  # one second of tail headroom

rng = np.random.default_rng(7)


def bt(n: float) -> int:
    """Beat index to sample index."""
    return int(round(n * P * SR))


def note(name: str) -> float:
    """Note name like 'A3' or 'C#4' to frequency in Hz."""
    names = {"C": -9, "C#": -8, "D": -7, "D#": -6, "E": -5, "F": -4, "F#": -3,
             "G": -2, "G#": -1, "A": 0, "A#": 1, "B": 2}
    pitch, octave = name[:-1], int(name[-1])
    return 440.0 * 2 ** ((names[pitch] + (octave - 4) * 12) / 12)


def lp(x: np.ndarray, hz: float, order: int = 2) -> np.ndarray:
    return sosfilt(butter(order, min(hz, SR / 2 - 100), "low", fs=SR, output="sos"), x)


def hp(x: np.ndarray, hz: float, order: int = 2) -> np.ndarray:
    return sosfilt(butter(order, hz, "high", fs=SR, output="sos"), x)


def bp(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    return sosfilt(butter(2, [lo, hi], "band", fs=SR, output="sos"), x)


def saw(freq: float, n: int, phase: float = 0.0) -> np.ndarray:
    t = np.arange(n) / SR
    return 2 * ((t * freq + phase) % 1.0) - 1


def env_ad(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / SR
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    return a * np.exp(-np.maximum(t - attack, 0) / decay)


def add(buf: np.ndarray, sig: np.ndarray, at: int, gain: float = 1.0) -> None:
    if at >= len(buf):
        return
    end = min(len(buf), at + len(sig))
    buf[at:end] += sig[: end - at] * gain


# ---------------------------------------------------------------- drum voices

def kick(punch: float = 1.0) -> np.ndarray:
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    f = 46 + 130 * np.exp(-t / 0.035)
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t / 0.22)
    click = hp(rng.standard_normal(n), 3000) * np.exp(-t / 0.004) * 0.35
    return np.tanh((body + click) * 1.6 * punch) * 0.95


def clap() -> np.ndarray:
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    noise = bp(rng.standard_normal(n), 900, 4200)
    e = np.zeros(n)
    for off in (0.0, 0.011, 0.022):
        e += np.exp(-np.maximum(t - off, 0) / 0.006) * (t >= off)
    e += np.exp(-np.maximum(t - 0.03, 0) / 0.09) * (t >= 0.03) * 0.7
    return noise * e * 0.55


def snare() -> np.ndarray:
    n = int(0.25 * SR)
    t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * 190 * t) * np.exp(-t / 0.05) * 0.5
    noise = hp(rng.standard_normal(n), 1500) * np.exp(-t / 0.07) * 0.5
    return tone + noise


def hat(open_: bool = False) -> np.ndarray:
    n = int((0.3 if open_ else 0.06) * SR)
    t = np.arange(n) / SR
    noise = hp(rng.standard_normal(n), 7500, 4)
    return noise * np.exp(-t / (0.11 if open_ else 0.014)) * (0.22 if open_ else 0.18)


def impact() -> np.ndarray:
    n = int(3.5 * SR)
    t = np.arange(n) / SR
    f = 32 + 70 * np.exp(-t / 0.12)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.9)
    crash = lp(hp(rng.standard_normal(n), 2500), 12000) * np.exp(-t / 0.8) * 0.35
    return np.tanh(boom * 1.8) * 0.9 + crash


def riser(seconds: float) -> np.ndarray:
    n = int(seconds * SR)
    t = np.arange(n) / SR
    k = t / seconds
    noise = rng.standard_normal(n)
    out = np.zeros(n)
    blocks = 48
    for i in range(blocks):  # stepped highpass sweep reads as a rising whoosh
        a, b = i * n // blocks, (i + 1) * n // blocks
        cut = 300 * (40 ** (i / blocks))
        out[a:b] = hp(noise[a:b], cut)
    sweep = np.sin(2 * np.pi * np.cumsum(200 + 1400 * k ** 2) / SR) * 0.15
    return (out * 0.35 + sweep) * k ** 2.2


def downlifter(seconds: float = 1.6) -> np.ndarray:
    return riser(seconds)[::-1] * 0.7


# ---------------------------------------------------------------- tonal voices

CHORDS = [  # one chord per bar: C G Am F
    ("C3", ["C4", "E4", "G4", "C5"]),
    ("G2", ["G3", "B3", "D4", "G4"]),
    ("A2", ["A3", "C4", "E4", "A4"]),
    ("F2", ["F3", "A3", "C4", "F4"]),
]


def chord_at(beat: float):
    return CHORDS[int(beat // 4) % 4]


def supersaw(freqs, n: int, cutoff: float, voices: int = 5) -> np.ndarray:
    out = np.zeros(n)
    for f in freqs:
        for v in range(voices):
            det = (v - (voices - 1) / 2) * 0.006
            out += saw(f * (1 + det), n, phase=rng.random())
    return lp(out / (len(freqs) * voices), cutoff, 2)


def pluck(freq: float, n: int, bright: float = 4000) -> np.ndarray:
    raw = saw(freq, n) + saw(freq * 1.005, n) * 0.6
    return lp(raw, bright) * env_ad(n, 0.002, 0.11)


def lead(freq: float, n: int) -> np.ndarray:
    t = np.arange(n) / SR
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5.5 * t) * np.clip(t / 0.2, 0, 1)
    ph = np.cumsum(freq * vib) / SR
    sq = np.sign(np.sin(2 * np.pi * ph)) * 0.5 + (2 * (ph % 1) - 1) * 0.5
    e = np.clip(t / 0.01, 0, 1) * np.clip((n / SR - t) / 0.04, 0, 1)
    return lp(sq, 3200) * e


# ---------------------------------------------------------------- arrangement

drums = np.zeros(N)
bass = np.zeros(N)
music = np.zeros(N)
fx = np.zeros(N)
duck = np.ones(N)  # sidechain envelope applied to bass + music


def sidechain(at: int, depth: float = 0.65, rel: float = 0.16) -> None:
    n = int(rel * 2.5 * SR)
    t = np.arange(n) / SR
    curve = 1 - depth * np.exp(-t / rel * 2.2)
    end = min(N, at + n)
    duck[at:end] = np.minimum(duck[at:end], curve[: end - at])


K, KS = kick(1.0), kick(0.7)


def groove(b0: int, b1: int, level: float, full: bool) -> None:
    """Four-on-floor between beats b0 and b1."""
    for b in range(b0, b1):
        add(drums, K, bt(b), 0.92 * level)
        sidechain(bt(b), 0.7 if full else 0.45)
        if b % 2 == 1:
            add(drums, clap(), bt(b), 0.8 * level)
        add(drums, hat(), bt(b + 0.5), 0.9 * level)
        if full:
            add(drums, hat(True), bt(b + 0.5), 0.45)
            add(drums, hat(), bt(b + 0.25), 0.4)
            add(drums, hat(), bt(b + 0.75), 0.4)


def chords(b0: int, b1: int, cutoff: float, gain: float) -> None:
    for bar in range(b0, b1, 4):
        _, tones = chord_at(bar)
        n = bt(min(bar + 4, b1)) - bt(bar)
        add(music, supersaw([note(x) for x in tones], n, cutoff), bt(bar), gain)


def rolling_bass(b0: int, b1: int) -> None:
    for s in np.arange(b0, b1, 0.25):
        if (s % 1) == 0:
            continue
        root, _ = chord_at(s)
        m = int(P * 0.25 * SR)
        raw = saw(note(root), m) + np.sin(2 * np.pi * note(root) / 2 * np.arange(m) / SR)
        add(bass, lp(raw, 420) * env_ad(m, 0.003, 0.07), bt(s), 0.8)


# lesson 0-34: warm and light under the tutor. Pad + plucks from the first frame,
# kick enters at 2, claps and sub at 8.
chords(0, 34, 1400, 0.35)
for s in np.arange(0, 34, 0.5):
    _, tones = chord_at(s)
    k = s / 34
    add(music, pluck(note(tones[int(s * 2) % 4]) * 2, int(0.25 * SR), 1600 + 3000 * k), bt(s), 0.16)
for b in range(2, 34):
    add(drums, K, bt(b), 0.55 if b < 8 else 0.75)
    sidechain(bt(b), 0.4)
    if b >= 8 and b % 2 == 1:
        add(drums, clap(), bt(b), 0.5)
    add(drums, hat(), bt(b + 0.5), 0.6)
for b in range(8, 34):
    root, _ = chord_at(b)
    n = int(P * 0.5 * SR)
    t = np.arange(n) / SR
    add(bass, np.sin(2 * np.pi * note(root) * t) * env_ad(n, 0.005, 0.18), bt(b + 0.5), 0.7)

# build 34-44: kick keeps time, chords open up, roll + riser, half-beat gap at 43.5
for b in range(34, 44):
    add(drums, K, bt(b), 0.75)
    sidechain(bt(b), 0.5)
n = bt(43.5) - bt(34)
add(music, supersaw([note(x) for x in ["G3", "B3", "D4", "G4"]], n, 1600) * np.linspace(0.3, 1, n), bt(34), 0.45)
roll = [40 + i * 0.5 for i in range(4)] + [42 + i * 0.25 for i in range(4)] + [43 + i * 0.125 for i in range(4)]
for i, s in enumerate(roll):
    add(drums, snare(), bt(s), 0.25 + i * 0.05)
add(fx, riser(7.5 * P), bt(36), 0.75)

# drop 44-118
add(fx, impact(), bt(44), 0.85)
groove(44, 118, 1.0, full=True)
chords(44, 100, 4200, 0.8)
chords(100, 118, 5200, 0.8)
rolling_bass(44, 118)

MELODY = [  # (beat offset within an 8-beat phrase, note, length in beats)
    (0, "E5", 0.5), (0.5, "D5", 0.5), (1, "C5", 0.75), (2, "A4", 0.5), (2.75, "C5", 0.5),
    (3.5, "D5", 0.5), (4, "E5", 1.0), (5, "G5", 0.5), (5.5, "E5", 0.5), (6, "D5", 1.5),
]
for phrase in list(range(76, 100, 8)) + [102, 110]:
    for off, nm, ln in MELODY:
        add(music, lead(note(nm), int(ln * P * SR)), bt(phrase + off), 0.15)
for turn in (54, 68, 76, 100):
    add(fx, downlifter(1.2), bt(turn), 0.3)

# flurry 118-122
for b in range(118, 122):
    add(drums, K, bt(b), 0.9)
    add(drums, K, bt(b + 0.5), 0.7)
    sidechain(bt(b), 0.75)
for i, s in enumerate(np.arange(118, 122, 0.25)):
    add(drums, snare(), bt(s), 0.2 + i * 0.03)
for b in range(118, 122):
    _, tones = chord_at(b)
    add(music, supersaw([note(x) for x in tones], int(P * 0.5 * SR), 3600 + (b - 118) * 900), bt(b), 0.5)
add(fx, riser(4 * P), bt(118), 0.7)

# outro 122-138: impact, anthem chords with fading kit to 132, swell, final hit 134
add(fx, impact(), bt(122), 1.0)
chords(122, 132, 3600, 0.9)
for b in range(122, 132):
    fade_k = 1 - (b - 122) / 14
    add(drums, K, bt(b), 0.9 * fade_k)
    sidechain(bt(b), 0.55)
    if b % 2 == 1:
        add(drums, clap(), bt(b), 0.6 * fade_k)
    add(drums, hat(), bt(b + 0.5), 0.7)
n = bt(134) - bt(132)
add(music, supersaw([note(x) for x in ["C3", "G3", "C4", "E4", "G4"]], n, 3000) * np.linspace(0.4, 1.0, n), bt(132), 1.3)
add(fx, riser(2 * P), bt(132), 0.5)
add(fx, impact(), bt(134), 0.9)
add(drums, K, bt(134), 1.0)
n = bt(138) - bt(134) + SR // 2
ring = supersaw([note(x) for x in ["C3", "C4", "E4", "G4", "C5"]], n, 2400) * np.exp(-np.arange(n) / SR / 1.6)
add(music, ring, bt(134), 1.6)

# ---------------------------------------------------------------- mix

bass = lp(bass, 900) * duck
music = music * duck

wet_src = music * 0.6 + fx * 0.3
ir_n = int(2.2 * SR)
ir = rng.standard_normal(ir_n) * np.exp(-np.arange(ir_n) / SR / 0.55)
ir = lp(ir, 6000)
ir /= np.sqrt(np.sum(ir ** 2))
wet = fftconvolve(wet_src, ir)[:N] * 0.35

mono = drums * 0.9 + bass * 0.9 + music * 0.8 + fx * 0.7 + wet

# cheap stereo: haas-delayed music/wet on the right, drums+bass centered
d = int(0.012 * SR)
side = np.zeros(N)
side[d:] = (music * 0.8 + wet)[:-d]
left = mono
right = drums * 0.9 + bass * 0.9 + fx * 0.7 + side

stereo = np.stack([left, right], axis=1)
stereo = stereo[: int(LEN * SR)]
fade = int(0.04 * SR)
stereo[-fade:] *= np.linspace(1, 0, fade)[:, None]
stereo = np.tanh(stereo / np.max(np.abs(stereo)) * 1.4) * 0.89

out = sys.argv[1] if len(sys.argv) > 1 else "music-bed.wav"
wavfile.write(out, SR, (stereo * 32767).astype(np.int16))
print(f"{out}: {LEN:.2f}s @ {BPM} BPM, beat {P:.5f}s")
