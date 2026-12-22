"""Sonify 24 hours of space weather into four stems and a mix.

The mapping is fixed and stated, so the same sky always gives the same song:

  tempo     median solar-wind speed: 300 km/s -> 84 BPM, 700 km/s -> 140 BPM (clamped 80..150)
  mode      minor when Kp reached 4 or the field averaged southward (Bz < -3 nT), else major; tonic A
  bars      32, each one slice of the 24 h series in time order (about 45 minutes of sky a bar)
  drums     kick on every beat, snare on 2 and 4; hats in 8ths, or 16ths when that slice's wind > 450 km/s
  bass      the chord root in 8ths, louder the further southward Bz points (southward Bz couples the
            solar wind to the magnetosphere, which is what drives storms)
  synth     a 16th-note arpeggio of the chord; register and brightness rise with that slice's Kp
  progression  I-IV-I-V (major) or i-iv-i-V (minor, harmonic), one chord a bar

There is no vocal stem: stemlab marks the vocals channel as estimated from the mix, honestly.
Only numpy and the standard library are used, so this runs anywhere.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 22050
BARS = 32
A4 = 440.0
TONIC = 9  # A, as a pitch class (C = 0)
# the tonic chord on every other bar, so a key finder can tell A major from its neighbour D major
MAJOR_PROG = [(0, "maj"), (5, "maj"), (0, "maj"), (7, "maj")]   # I IV I V, as semitones above tonic
MINOR_PROG = [(0, "min"), (5, "min"), (0, "min"), (7, "maj")]   # i iv i V (harmonic minor: the G# leading tone)


def _series(rows, col):
    """[[time, v1, v2...], ...] -> numpy array of column col, skipping gaps."""
    vals = [r[col] for r in rows if len(r) > col and r[col] is not None]
    return np.array(vals, dtype=float)


def _slices(values: np.ndarray, n: int) -> np.ndarray:
    """Mean of n equal slices, in order; a short series is stretched to fit."""
    if len(values) == 0:
        return np.zeros(n)
    idx = np.linspace(0, len(values), n + 1)
    return np.array([values[int(a):max(int(a) + 1, int(b))].mean() for a, b in zip(idx[:-1], idx[1:])])


def plan(space: dict, made: float | None = None) -> dict:
    """Musical decisions from Yggdrasil's raw space block (feeds.js 'space'), before any audio."""
    wind = _series(space.get("wind") or [], 1)
    bz = _series(space.get("mag") or [], 2)
    made_t = None
    if made:
        import time
        made_t = time.strftime("%Y-%m-%dT%H:%M", time.gmtime(made))
    kp_rows = [r for r in space.get("kp") or [] if r[2] == "o" and (made_t is None or r[0] <= made_t)][-8:]
    kp = np.array([r[1] for r in kp_rows], dtype=float) if kp_rows else np.array([2.0])
    speed = float(np.median(wind)) if len(wind) else 400.0
    bpm = float(np.clip(84 + (speed - 300) * 0.14, 80, 150))
    minor = bool(kp.max() >= 4 or (len(bz) and bz.mean() < -3))
    return {
        "bpm": round(bpm, 2),
        "mode": "minor" if minor else "major",
        "tonic": "A",
        "wind_kms": [round(v, 1) for v in _slices(wind, BARS)],
        "bz_nt": [round(v, 2) for v in _slices(bz, BARS)],
        "kp": [round(v, 2) for v in _slices(kp, BARS)],
        "median_wind_kms": round(speed, 1),
        "kp_max": round(float(kp.max()), 2),
        "bz_mean_nt": round(float(bz.mean()), 2) if len(bz) else None,
    }


def _hz(semis_from_a4: float) -> float:
    return A4 * 2 ** (semis_from_a4 / 12)


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / SR
    return np.minimum(1, t / max(attack, 1e-4)) * np.exp(-t / decay)


def _place(track: np.ndarray, at: int, sound: np.ndarray) -> None:
    end = min(len(track), at + len(sound))
    if at < end:
        track[at:end] += sound[:end - at]


def render(p: dict, seed: int = 1932) -> dict[str, np.ndarray]:
    """Synthesize the stems for plan p. Deterministic: seeded noise, fixed rules."""
    rng = np.random.default_rng(seed)
    beat = 60.0 / p["bpm"]
    n = int(round(BARS * 4 * beat * SR)) + SR  # one second of tail
    drums, bass, synth = (np.zeros(n) for _ in range(3))
    prog = MINOR_PROG if p["mode"] == "minor" else MAJOR_PROG
    bz = np.array(p["bz_nt"])
    south = np.clip(-bz / 10, 0, 1)                      # 0 northward/quiet .. 1 at -10 nT
    kick_t = np.arange(int(0.35 * SR)) / SR
    kick = np.sin(2 * np.pi * (45 * kick_t + 75 / 18 * (1 - np.exp(-18 * kick_t)))) * _env(len(kick_t), 0.002, 0.12)
    snare_n = int(0.2 * SR)
    for bar in range(BARS):
        root, quality = prog[bar % 4]
        third = 3 if quality == "min" else 4
        chord = [root, root + third, root + 7]
        t0 = bar * 4 * beat
        fast = p["wind_kms"][bar] > 450
        for b in range(4):
            at = int((t0 + b * beat) * SR)
            _place(drums, at, 0.9 * kick)
            if b in (1, 3):
                noise = rng.standard_normal(snare_n) * _env(snare_n, 0.001, 0.05)
                tone = np.sin(2 * np.pi * 190 * np.arange(snare_n) / SR) * _env(snare_n, 0.001, 0.03)
                _place(drums, at, 0.35 * noise + 0.3 * tone)
            for h in range(4 if fast else 2):
                hn = int(0.04 * SR)
                hat = np.diff(rng.standard_normal(hn + 1)) * _env(hn, 0.0005, 0.012)  # differenced noise: bright
                _place(drums, at + int(h * beat / (4 if fast else 2) * SR), 0.18 * hat)
            # bass: chord root, two octaves below the tonic octave, in 8ths
            for e in range(2):
                bn = int(beat / 2 * SR)
                f = _hz(TONIC - 9 + root - 24)
                tt = np.arange(bn) / SR
                tone = np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt)
                _place(bass, at + e * bn, (0.25 + 0.45 * south[bar]) * tone * _env(bn, 0.005, 0.25))
            # synth arpeggio: 16ths, register and brightness from Kp
            kp = p["kp"][bar]
            octave = 12 * int(np.clip(round(kp / 3), 0, 2))
            harmonics = 1 + int(np.clip(kp, 0, 6))
            for s in range(4):
                sn = int(beat / 4 * SR)
                note = chord[(b * 4 + s) % 3] + octave
                f = _hz(TONIC - 9 + note)
                tt = np.arange(sn) / SR
                tone = sum(np.sin(2 * np.pi * f * k * tt) / k for k in range(1, harmonics + 1))
                _place(synth, at + s * sn, 0.12 * tone * _env(sn, 0.003, 0.09))
    stems = {"drums": drums, "bass": bass, "synth": synth}
    mix = sum(stems.values())
    peak = np.abs(mix).max() or 1.0
    scale = 0.89 / peak                                  # one gain for all, so stems still sum to the mix
    return {k: v * scale for k, v in {**stems, "mix": mix}.items()}


def write_wav(path: Path, y: np.ndarray) -> None:
    pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
