"""16-bit photographic finishing pass (selective bloom + halation + vignette + fine film grain + crisp micro-contrast).

Runs standalone with system Python (cv2 + numpy) OR gracefully via PIL/numpy if cv2 is absent.
Usage:
    python -m engine.finishing.photo_grade <src_dir> <dst_dir> [--bloom-color cyan|warm|pink|none] [--vignette 0.20] [--grain 0.005]
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Tuple
import numpy as np


def _gaussian_blur(arr: np.ndarray, sigma: float) -> np.ndarray:
    try:
        import cv2
        return cv2.GaussianBlur(arr, (0, 0), sigma)
    except Exception:
        from scipy.ndimage import gaussian_filter
        if arr.ndim == 3:
            return gaussian_filter(arr, sigma=(sigma, sigma, 0.0))
        return gaussian_filter(arr, sigma=sigma)


def grade_frame_array(
    img_rgb01: np.ndarray,
    frame_index: int = 1,
    *,
    bloom_mode: str = "cyan_warm",
    bloom_strength: float = 0.55,
    halation: float = 0.032,
    vignette: float = 0.20,
    grain: float = 0.0045,
    contrast: float = 1.04,
) -> np.ndarray:
    """Apply subtle photographed-miniature optical finishing to an sRGB float32 [0..1] RGB image."""
    x = np.clip(img_rgb01.astype(np.float32), 0.0, 1.0)
    lin = np.power(x, 2.2)
    H, W = lin.shape[:2]
    R, G, B = lin[..., 0], lin[..., 1], lin[..., 2]

    # Selective emissive bloom mask (avoids blooming white walls or cream vinyl!)
    if bloom_mode == "cyan_warm":
        cyan_m = np.clip((np.minimum(G, B) - R * 1.15) / 0.22, 0.0, 1.0) * np.clip((B - 0.30) / 0.25, 0.0, 1.0)
        warm_m = np.clip((R - B * 1.45) / 0.28, 0.0, 1.0) * np.clip((R - 0.55) / 0.30, 0.0, 1.0)
        mask = np.clip(np.maximum(cyan_m, warm_m * 0.65), 0.0, 1.0)
    elif bloom_mode == "pink":
        mask = np.clip((np.minimum(R, B) - G * 1.5) / 0.25, 0.0, 1.0) * np.clip((R - 0.35) / 0.30, 0.0, 1.0)
    elif bloom_mode == "highlights":
        lum = 0.2126 * R + 0.7152 * G + 0.0722 * B
        mask = np.clip((lum - 0.78) / 0.22, 0.0, 1.0)
    else:
        mask = np.zeros((H, W), dtype=np.float32)

    if bloom_strength > 0.0 and np.any(mask > 0.01):
        hot = lin * mask[..., None]
        b1 = _gaussian_blur(hot, max(1.2, W / 240.0))
        b2 = _gaussian_blur(hot, max(3.5, W / 64.0))
        lin = lin + b1 * (bloom_strength * 0.72) + b2 * (bloom_strength * 0.32)

    # Subtle overall optical lens halation diffusion
    if halation > 0.0:
        soft = _gaussian_blur(lin, max(2.0, W / 115.0))
        lin = lin * (1.0 - halation) + soft * halation

    # Natural gentle optical vignette
    if vignette > 0.0:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W * 0.5) / (W * 0.62)) ** 2 + ((yy - H * 0.5) / (H * 0.74)) ** 2)
        lin *= (1.0 - vignette * np.clip(r - 0.42, 0.0, 1.0) ** 1.55)[..., None]

    # Mild S-contrast pivot in display space
    y = np.power(np.clip(lin, 0.0, 1.0), 1.0 / 2.2)
    if abs(contrast - 1.0) > 1e-3:
        y = np.clip((y - 0.48) * contrast + 0.48, 0.0, 1.0)

    # Fine photographic luminance grain (anti-banding on smooth cycloramas!)
    if grain > 0.0:
        rng = np.random.default_rng(frame_index + 17)
        noise = rng.normal(size=(H, W)).astype(np.float32)
        noise = _gaussian_blur(noise, 0.55)
        y = np.clip(y + noise[..., None] * grain, 0.0, 1.0)
    return y


def _grade_file(args: Tuple[str, str, str, float, float, float, float, float]) -> int:
    src_p, dst_p, mode, bstr, hal, vig, grn, con = args
    import cv2
    raw = cv2.imread(src_p, cv2.IMREAD_UNCHANGED)
    if raw is None:
        raise FileNotFoundError(src_p)
    is16 = raw.dtype == np.uint16
    scale = 65535.0 if is16 else 255.0
    rgb01 = raw[..., :3][..., ::-1].astype(np.float32) / scale
    digits = "".join(ch for ch in Path(src_p).stem if ch.isdigit())
    idx = int(digits[-4:]) if digits else 1
    out_rgb = grade_frame_array(rgb01, idx, bloom_mode=mode, bloom_strength=bstr, halation=hal, vignette=vig, grain=grn, contrast=con)
    out_bgr = out_rgb[..., ::-1]
    if is16:
        cv2.imwrite(dst_p, (out_bgr * 65535.0 + 0.5).astype(np.uint16))
    else:
        cv2.imwrite(dst_p, (out_bgr * 255.0 + 0.5).astype(np.uint8))
    return idx


def grade_sequence(
    src_dir: str | Path,
    dst_dir: str | Path,
    *,
    pattern: str = "*.png",
    bloom_mode: str = "cyan_warm",
    bloom_strength: float = 0.55,
    halation: float = 0.030,
    vignette: float = 0.20,
    grain: float = 0.0045,
    contrast: float = 1.04,
    workers: int = 4,
) -> int:
    src = Path(src_dir)
    dst = Path(dst_dir)
    dst.mkdir(parents=True, exist_ok=True)
    files = sorted(src.glob(pattern))
    if not files:
        return 0
    jobs = [(str(f), str(dst / f.name), bloom_mode, bloom_strength, halation, vignette, grain, contrast) for f in files]
    if workers > 1 and len(jobs) >= 8:
        with ProcessPoolExecutor(workers) as ex:
            list(ex.map(_grade_file, jobs, chunksize=4))
    else:
        for j in jobs:
            _grade_file(j)
    return len(jobs)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src_dir")
    p.add_argument("dst_dir")
    p.add_argument("--bloom-mode", default="cyan_warm")
    p.add_argument("--bloom-strength", type=float, default=0.55)
    p.add_argument("--halation", type=float, default=0.030)
    p.add_argument("--vignette", type=float, default=0.20)
    p.add_argument("--grain", type=float, default=0.0045)
    p.add_argument("--contrast", type=float, default=1.04)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    n = grade_sequence(
        args.src_dir, args.dst_dir,
        bloom_mode=args.bloom_mode, bloom_strength=args.bloom_strength,
        halation=args.halation, vignette=args.vignette, grain=args.grain,
        contrast=args.contrast, workers=args.workers,
    )
    print(f"GRADED {n} frames -> {args.dst_dir}")


if __name__ == "__main__":
    main()
