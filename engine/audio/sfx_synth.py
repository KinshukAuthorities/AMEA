"""Pure-stdlib offline Foley SFX synthesizer (wave, math, struct, random) + Blender VSE placer."""
from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path
from typing import Dict, List, Sequence

SR = 44100


def _write_wav(path: Path, samples: List[float], sr: int = SR) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = max((abs(s) for s in samples), default=1.0)
    norm = (0.92 / peak) if peak > 0.95 else 1.0
    buf = bytearray()
    for s in samples:
        v = int(max(-32767, min(32767, round(s * norm * 32767.0))))
        buf.extend(struct.pack("<h", v))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(buf)
    return path


def _one_pole_lp(data: List[float], alpha: float) -> List[float]:
    out: List[float] = []
    prev = 0.0
    for x in data:
        prev = prev + alpha * (x - prev)
        out.append(prev)
    return out


def synth_event_wav(event_type: str, out_path: str | Path, duration: float = 0.65, seed: int = 1) -> Path:
    """Synthesize whoosh, impact, footstep, clang, or wind SFX using only Python stdlib."""
    rng = random.Random(seed)
    n = max(1, int(SR * duration))
    samples: List[float] = [0.0] * n

    if event_type == "whoosh":
        raw = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        filt = _one_pole_lp(raw, 0.22)
        for i in range(n):
            u = i / n
            env = math.sin(u * math.pi) ** 1.5
            samples[i] = filt[i] * env * 1.4
    elif event_type == "impact":
        phase = 0.0
        raw = _one_pole_lp([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.14)
        for i in range(n):
            t = i / SR
            f = 38.0 + 140.0 * math.exp(-t * 14.0)
            phase += 2.0 * math.pi * f / SR
            samples[i] = math.tanh((math.sin(phase) * math.exp(-t * 3.8) + raw[i] * math.exp(-t * 6.5) * 0.65) * 1.4)
    elif event_type == "footstep":
        raw = _one_pole_lp([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.35)
        for i in range(n):
            t = i / SR
            samples[i] = (math.sin(2 * math.pi * (115.0 * math.exp(-t * 18.0)) * t) * math.exp(-t * 36.0) * 0.8 + raw[i] * math.exp(-t * 50.0) * 0.5)
    elif event_type == "clang":
        freqs = (920.0, 1510.0, 2340.0, 3180.0)
        raw = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        for i in range(n):
            t = i / SR
            ring = sum(math.sin(2 * math.pi * f * t) * math.exp(-t * (5.0 + k * 2.2)) * (0.35 / (1 + k * 0.3)) for k, f in enumerate(freqs))
            samples[i] = math.tanh((ring + raw[i] * math.exp(-t * 40.0) * 0.45) * 1.3)
    else:  # ambient wind
        raw = _one_pole_lp([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.08)
        for i in range(n):
            t = i / SR
            samples[i] = raw[i] * (0.45 + 0.35 * math.sin(t * 0.9))

    return _write_wav(Path(out_path), samples)


def place_sfx_on_vse(
    scene,
    audio_cues: Sequence[Dict[str, object]],
    work_dir: str | Path,
) -> List[str]:
    """Generate WAV SFX cues and place them onto Blender's VSE timeline at exact timestamps."""
    out_dir = Path(work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    se = scene.sequence_editor or scene.sequence_editor_create()
    placed: List[str] = []
    for idx, cue in enumerate(audio_cues):
        etype = str(cue.get("type", "whoosh"))
        frame = max(1, int(cue.get("frame", 1)))
        dur = float(cue.get("duration", 0.55 if etype != "wind" else max(1.0, (scene.frame_end - frame + 1) / max(1, scene.render.fps))))
        vol = float(cue.get("volume", 0.85))
        wav_path = out_dir / f"sfx_{idx:02d}_{etype}_f{frame}.wav"
        synth_event_wav(etype, wav_path, duration=dur, seed=idx + 101)
        strip = se.strips.new_sound(name=f"SFX_{idx}_{etype}", filepath=str(wav_path), channel=min(8, (idx % 6) + 1), frame_start=frame)
        strip.volume = vol
        placed.append(str(wav_path))
    return placed
