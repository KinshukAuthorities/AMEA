"""Pure-NumPy procedural stereo soundtrack & beat-synced Foley mixer (48kHz 16-bit WAV, zero external assets)."""
from __future__ import annotations

import math
import wave
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np


SR = 48000


def _add_stereo(buf: np.ndarray, sig: np.ndarray, t0_s: float, gain: float = 1.0, pan: float = 0.0) -> None:
    """Pan ∈ [-1, 1] constant-power placement into stereo float32 buffer."""
    i0 = int(round(t0_s * SR))
    if i0 >= len(buf) or i0 + len(sig) <= 0:
        return
    s0 = max(0, -i0)
    d0 = max(0, i0)
    n = min(len(sig) - s0, len(buf) - d0)
    ang = (max(-1.0, min(1.0, pan)) + 1.0) * (math.pi * 0.25)
    gl, gr = math.cos(ang) * gain, math.sin(ang) * gain
    buf[d0:d0 + n, 0] += sig[s0:s0 + n] * gl
    buf[d0:d0 + n, 1] += sig[s0:s0 + n] * gr


def _pluck(freq: float, dur_s: float = 0.65, bright: float = 0.5) -> np.ndarray:
    t = np.arange(int(SR * dur_s), dtype=np.float64) / SR
    env = (1.0 - np.exp(-t * 220.0)) * np.exp(-t * (4.2 + 2.5 * (1.0 - bright)))
    sig = (
        0.72 * np.sin(2.0 * math.pi * freq * t)
        + (0.28 * bright) * np.sin(2.0 * math.pi * freq * 2.0 * t) * np.exp(-t * 8.0)
        + (0.14 * bright) * np.sin(2.0 * math.pi * freq * 3.0 * t) * np.exp(-t * 14.0)
    )
    return (sig * env).astype(np.float32)


def _kick(dur_s: float = 0.28) -> np.ndarray:
    t = np.arange(int(SR * dur_s), dtype=np.float64) / SR
    f = 48.0 + 132.0 * np.exp(-t * 26.0)
    ph = 2.0 * math.pi * np.cumsum(f) / SR
    env = np.exp(-t * 11.5)
    return np.tanh(np.sin(ph) * env * 1.45).astype(np.float32)


def _pop(freq: float = 480.0, dur_s: float = 0.11) -> np.ndarray:
    t = np.arange(int(SR * dur_s), dtype=np.float64) / SR
    f = freq * (1.0 + 1.15 * np.exp(-t * 42.0))
    ph = 2.0 * math.pi * np.cumsum(f) / SR
    return (np.sin(ph) * np.exp(-t * 28.0)).astype(np.float32)


def _whoosh(dur_s: float = 0.55, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(SR * dur_s)
    noise = rng.normal(size=n).astype(np.float64)
    out = np.zeros(n, dtype=np.float64)
    y = 0.0
    for i in range(n):
        u = i / max(1, n - 1)
        alpha = 0.03 + 0.20 * math.sin(u * math.pi)
        y += alpha * (noise[i] - y)
        out[i] = y * (math.sin(u * math.pi) ** 1.4)
    return (out * 2.1).astype(np.float32)


def _shimmer_chord(freqs: Sequence[float], dur_s: float = 1.6) -> np.ndarray:
    t = np.arange(int(SR * dur_s), dtype=np.float64) / SR
    env = (1.0 - np.exp(-t * 12.0)) * np.exp(-t * 2.2)
    sig = np.zeros_like(t)
    for f in freqs:
        sig += np.sin(2.0 * math.pi * f * t) + 0.25 * np.sin(2.0 * math.pi * f * 2.003 * t)
    return (sig * env / max(1, len(freqs))).astype(np.float32)


def render_showcase_soundtrack(
    out_wav: str | Path,
    duration_s: float = 12.0,
    *,
    cue_events: Optional[Sequence[Dict[str, float | str]]] = None,
) -> Path:
    """Render an upbeat, tactile Pixar/brand-film stereo soundtrack with beat-synced Foley cues."""
    n = int(round(duration_s * SR))
    buf = np.zeros((n, 2), dtype=np.float32)

    # Warm uplifting studio progression (Fmaj7 -> G6 -> Em7 -> Am9) @ 120 BPM (0.5s beat!)
    chords = [
        (0.0, [174.61, 220.00, 261.63, 329.63]),
        (3.0, [196.00, 246.94, 293.66, 329.63]),
        (6.0, [164.81, 196.00, 246.94, 293.66]),
        (9.0, [220.00, 261.63, 329.63, 392.00]),
    ]
    for t0, freqs in chords:
        if t0 >= duration_s:
            break
        pad = _shimmer_chord(freqs, min(3.2, duration_s - t0))
        _add_stereo(buf, pad, t0, gain=0.18, pan=-0.12)
        _add_stereo(buf, pad, t0 + 0.014, gain=0.18, pan=0.12)
        # Soft bass root + playful marimba arpeggio!
        _add_stereo(buf, _pluck(freqs[0] * 0.5, 1.35, bright=0.2), t0, gain=0.24, pan=0.0)
        for bi in range(6):
            bt = t0 + bi * 0.5
            if bt >= duration_s:
                break
            note = freqs[bi % len(freqs)] * (2.0 if bi >= 4 else 1.0)
            _add_stereo(buf, _pluck(note, 0.42, bright=0.65), bt, gain=0.13, pan=(-0.35 if bi % 2 == 0 else 0.35))
            if bi in (0, 2, 4):
                _add_stereo(buf, _kick(0.24), bt, gain=0.19, pan=0.0)

    # Default beat-synced tactile Foley cues
    default_cues = cue_events or [
        {"kind": "pop", "t": 0.42, "pan": 0.0, "gain": 0.25},
        {"kind": "whoosh", "t": 2.85, "pan": -0.25, "gain": 0.30},
        {"kind": "pop", "t": 4.95, "pan": 0.15, "gain": 0.28},
        {"kind": "whoosh", "t": 6.10, "pan": 0.30, "gain": 0.34},
        {"kind": "kick", "t": 6.42, "pan": 0.0, "gain": 0.38},
        {"kind": "sparkle", "t": 8.95, "pan": 0.0, "gain": 0.30},
        {"kind": "pop", "t": 9.35, "pan": 0.12, "gain": 0.24},
    ]
    for idx, c in enumerate(default_cues):
        k = str(c["kind"])
        t_c = float(c["t"])
        g = float(c.get("gain", 0.28))
        pan = float(c.get("pan", 0.0))
        if k == "whoosh":
            _add_stereo(buf, _whoosh(0.55, seed=idx + 11), t_c, gain=g, pan=pan)
        elif k == "kick":
            _add_stereo(buf, _kick(0.32), t_c, gain=g, pan=pan)
        elif k == "sparkle":
            for si, f in enumerate((880.0, 1108.7, 1318.5, 1760.0)):
                _add_stereo(buf, _pluck(f, 0.85, bright=0.95), t_c + si * 0.06, gain=g * 0.45, pan=(-0.5 + si * 0.33))
        else:
            _add_stereo(buf, _pop(520.0 + (idx % 3) * 80.0), t_c, gain=g, pan=pan)

    # Gentle fade-in / fade-out + soft limiter
    fi = min(int(0.08 * SR), n // 6)
    fo = min(int(0.65 * SR), n // 3)
    buf[:fi] *= np.linspace(0.0, 1.0, fi)[:, None]
    buf[-fo:] *= np.linspace(1.0, 0.0, fo)[:, None]
    peak = float(np.max(np.abs(buf)))
    if peak > 0.01:
        buf = np.tanh(buf / max(peak, 0.85) * 1.1) * 0.86

    out = Path(out_wav).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(buf, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return out
