"""Procedural 2K anime UV texture painter v2 for AMEA Character Forge (pure numpy on Blender image buffers).

Upgrades over v1:
- `paint_eye_iris()`: adds authentic studio-anime upper-eyelash drop shadow, deep limbal ring, glowing lower crescent
  bounce light & razor-crisp pupil depth.
- `paint_brows()`: darkens/sharpens eyebrow strokes cleanly to match hair color or stoic male characters.
- `recolor_skin()`: smooth warm-fair tone shift + blush softening without muddying lip/nostril contrast.
- `recolor_cloth_preserving_detail()` & `paint_solid_tee()`: luminance-preserving sRGB-friendly recoloring.
"""
from __future__ import annotations

import numpy as np
import bpy


def _hex_to_rgb01(h: str) -> np.ndarray:
    s = h.lstrip("#")
    return np.array([int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0], dtype=np.float32)


def _read_img(img: bpy.types.Image) -> np.ndarray:
    w, h = img.size[0], img.size[1]
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    return buf.reshape((h, w, 4))


def _write_img(img: bpy.types.Image, arr: np.ndarray) -> None:
    arr_c = np.clip(arr, 0.0, 1.0).astype(np.float32)
    img.pixels.foreach_set(arr_c.ravel())
    img.update()
    try:
        img.pack()
    except Exception:
        pass


def paint_eye_iris(
    img: bpy.types.Image,
    primary_hex: str,
    deep_hex: str,
    glow_hex: str,
    *,
    upper_shadow: float = 0.34,
) -> None:
    """Repaint anime iris texture with upper-lash drop shadow, bright lower crescent glow & crisp outer ring."""
    if img is None or img.size[0] == 0:
        return
    px = _read_img(img)
    h, w, _ = px.shape
    rgb = px[:, :, :3]
    alpha = px[:, :, 3]
    lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]

    c_deep = _hex_to_rgb01(deep_hex)
    c_prim = _hex_to_rgb01(primary_hex)
    c_glow = _hex_to_rgb01(glow_hex)

    # Rich 3-stop radial luminance ramp matching high-budget anime eyes
    t = np.clip((lum - 0.06) / 0.72, 0.0, 1.0)
    lo = t < 0.52
    tl = np.clip(t / 0.52, 0.0, 1.0)[:, :, None]
    th = np.clip((t - 0.52) / 0.48, 0.0, 1.0)[:, :, None]
    out_lo = c_deep[None, None, :] * (1.0 - tl) + c_prim[None, None, :] * tl
    out_hi = c_prim[None, None, :] * (1.0 - th) + c_glow[None, None, :] * th
    out = np.where(lo[:, :, None], out_lo, out_hi)

    # Crisp dark pupil & outer limbal ring
    pupil_mask = np.clip((lum - 0.04) / 0.095, 0.0, 1.0)[:, :, None]
    out = out * (0.10 + 0.90 * pupil_mask)

    # Studio anime vertical iris shading: upper lash shadow + bright glowing lower crescent!
    # Compute per-island bbox vertically using alpha > 0.1 rows
    mask = alpha > 0.02
    ys_active = np.where(mask.any(axis=1))[0]
    if ys_active.size > 4:
        y0, y1 = float(ys_active[0]), float(ys_active[-1])
        vn = np.clip((np.arange(h, dtype=np.float32) - y0) / max(1.0, y1 - y0), 0.0, 1.0)[:, None, None]
        # Note: Blender image pixels row 0 = bottom (v=0), row h-1 = top (v=1)
        top_sh = 1.0 - upper_shadow * np.clip((vn - 0.54) / 0.42, 0.0, 1.0)
        bot_glow = 1.0 + 0.22 * np.exp(-((vn - 0.26) / 0.18) ** 2)
        out = np.clip(out * top_sh * bot_glow, 0.0, 1.0)

    px[:, :, :3] = np.where(mask[:, :, None], out, rgb)
    _write_img(img, px)


def paint_brows(img: bpy.types.Image, hair_hex: str, *, darken: float = 0.72) -> None:
    """Tint anime eyebrows cohesively to match forged hair color (slightly darker for readability!)."""
    if img is None or img.size[0] == 0:
        return
    px = _read_img(img)
    alpha = px[:, :, 3]
    hc = _hex_to_rgb01(hair_hex) * float(darken)
    mask = alpha > 0.02
    px[:, :, :3] = np.where(mask[:, :, None], hc[None, None, :], px[:, :, :3])
    _write_img(img, px)


def recolor_skin(img: bpy.types.Image, target_hex: str, reduce_blush: bool = True) -> None:
    """Shift anime skin complexion gently while softening rosy blush for stoic male fighters."""
    if img is None or img.size[0] == 0:
        return
    px = _read_img(img)
    rgb = px[:, :, :3]
    alpha = px[:, :, 3]
    lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    tgt = _hex_to_rgb01(target_hex)
    tgt_lum = float(0.299 * tgt[0] + 0.587 * tgt[1] + 0.114 * tgt[2]) or 0.8

    gray = lum[:, :, None]
    if reduce_blush:
        redness = np.clip((rgb[:, :, 0] - 0.5 * (rgb[:, :, 1] + rgb[:, :, 2])) - 0.045, 0.0, 1.0)
        soft_mix = np.clip(redness * 3.8, 0.0, 0.70)[:, :, None]
        rgb_clean = rgb * (1.0 - soft_mix) + (gray * 0.30 + tgt[None, None, :] * 0.70) * soft_mix
    else:
        rgb_clean = rgb

    tinted = np.clip((lum / tgt_lum)[:, :, None] * tgt[None, None, :], 0.0, 1.0)
    out = rgb_clean * 0.26 + tinted * 0.74
    mask = alpha > 0.02
    px[:, :, :3] = np.where(mask[:, :, None], out, rgb)
    _write_img(img, px)


def recolor_cloth_preserving_detail(
    img: bpy.types.Image,
    target_hex: str,
    accent_hex: str | None = None,
    bright_thresh: float = 0.65,
) -> None:
    """Recolor clothing or shoes preserving painted folds, stitching, laces & rubber soles."""
    if img is None or img.size[0] == 0:
        return
    px = _read_img(img)
    rgb = px[:, :, :3]
    alpha = px[:, :, 3]
    lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]

    tgt = _hex_to_rgb01(target_hex)
    out = np.clip(tgt[None, None, :] * (0.45 + 1.05 * lum[:, :, None]), 0.0, 1.0)
    if accent_hex is not None:
        acc = _hex_to_rgb01(accent_hex)
        acc_m = np.clip((lum - bright_thresh) / 0.18, 0.0, 1.0)[:, :, None]
        acc_col = np.clip(acc[None, None, :] * (0.65 + 0.40 * lum[:, :, None]), 0.0, 1.0)
        out = out * (1.0 - acc_m) + acc_col * acc_m

    mask = alpha > 0.02
    px[:, :, :3] = np.where(mask[:, :, None], out, rgb)
    _write_img(img, px)


def paint_solid_tee(img: bpy.types.Image, top_hex: str) -> None:
    """Paint a crisp clean anime tee preserving subtle fold shading."""
    if img is None or img.size[0] == 0:
        return
    px = _read_img(img)
    rgb = px[:, :, :3]
    alpha = px[:, :, 3]
    lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    tgt = _hex_to_rgb01(top_hex)
    fold = 0.85 + 0.15 * np.clip(lum, 0.0, 1.0)
    out = tgt[None, None, :] * fold[:, :, None]
    mask = alpha > 0.02
    px[:, :, :3] = np.where(mask[:, :, None], out, rgb)
    _write_img(img, px)
