"""Master & web H.264/AAC encoding via FFmpeg (fixes silent-AAC VSE muxing issues cleanly)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Sequence, Tuple


def _ffmpeg_bin() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError("ffmpeg not found on PATH")


def mix_audio_cues_to_wav(
    cues: Sequence[Tuple[str | Path, float, float]],
    out_wav: str | Path,
    duration_s: float,
    *,
    sample_rate: int = 48000,
) -> Path:
    """Mix multiple `(wav_path, start_seconds, volume)` stems into a single stereo 48kHz WAV via FFmpeg."""
    out = Path(out_wav).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd: List[str] = [_ffmpeg_bin(), "-y"]
    if not cues:
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r={sample_rate}:cl=stereo", "-t", f"{duration_s:.3f}", str(out)]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        return out

    filters = []
    labels = []
    for idx, (wp, start_s, vol) in enumerate(cues):
        cmd += ["-i", str(Path(wp).resolve())]
        delay_ms = max(0, int(round(float(start_s) * 1000.0)))
        filters.append(f"[{idx}:a]aresample={sample_rate},aformat=channel_layouts=stereo,volume={float(vol):.3f},adelay={delay_ms}|{delay_ms}[a{idx}]")
        labels.append(f"[a{idx}]")
    f_graph = ";".join(filters) + f";{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,alimiter=limit=0.92,apad,atrim=0:{duration_s:.3f}[out]"
    cmd += ["-filter_complex", f_graph, "-map", "[out]", "-ar", str(sample_rate), "-ac", "2", str(out)]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return out


def encode_mp4_from_frames(
    frame_pattern: str,
    out_mp4: str | Path,
    *,
    fps: int = 24,
    audio_wav: Optional[str | Path] = None,
    crf: int = 16,
    preset: str = "slow",
) -> Path:
    """Encode PNG sequence + optional 48kHz stereo WAV into broadcast-quality bt709 H.264 MP4."""
    out = Path(out_mp4).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        _ffmpeg_bin(), "-y",
        "-framerate", str(int(fps)),
        "-i", str(frame_pattern),
    ]
    if audio_wav is not None and Path(audio_wav).is_file():
        cmd += ["-i", str(Path(audio_wav).resolve()), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest"]
    else:
        cmd += ["-an"]
    cmd += [
        "-c:v", "libx264",
        "-preset", preset,
        "-crf", str(int(crf)),
        "-pix_fmt", "yuv420p",
        "-profile:v", "high",
        "-movflags", "+faststart",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        "-colorspace", "bt709",
        str(out),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return out


def mux_audio_into_mp4(
    video_mp4: str | Path,
    audio_wav: str | Path,
    out_mp4: Optional[str | Path] = None,
) -> Path:
    """Replace or attach audible AAC stereo track onto an existing MP4 without re-encoding video."""
    src_v = Path(video_mp4).resolve()
    dst = Path(out_mp4).resolve() if out_mp4 else src_v.with_name(src_v.stem + "_muxed.mp4")
    cmd = [
        _ffmpeg_bin(), "-y",
        "-i", str(src_v),
        "-i", str(Path(audio_wav).resolve()),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-shortest",
        "-movflags", "+faststart",
        str(dst),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if out_mp4 is None:
        dst.replace(src_v)
        return src_v
    return dst
