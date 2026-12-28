"""Render 16 evenly spaced keyframes at 360p in EEVEE and stitch into a 4x4 PNG grid via Blender+numpy.

Zero external Python dependencies (uses Blender's bundled numpy & bpy.data.images).
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Dict, List
import bpy
import numpy as np


def generate_contact_sheet(
    scene: bpy.types.Scene,
    output_path: str | Path,
    *,
    cell_width: int = 320,
    cell_height: int = 180,
    cols: int = 4,
    rows: int = 4,
    samples: int = 4,
) -> Dict[str, object]:
    """Render cols*rows evenly spaced frames and stitch them into a single PNG contact sheet."""
    t0 = time.monotonic()
    out = Path(output_path).resolve()
    tmp_dir = out.parent / "_critic_frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)

    count = cols * rows
    f0, f1 = int(scene.frame_start), int(scene.frame_end)
    if f1 <= f0:
        frames = [f0] * count
    else:
        frames = [int(round(f0 + (i / (count - 1)) * (f1 - f0))) for i in range(count)]

    # Save settings (always restore engine so critic preview never downgrades Cycles -> EEVEE!)
    prev_engine = scene.render.engine
    prev_rx, prev_ry = scene.render.resolution_x, scene.render.resolution_y
    prev_pct = scene.render.resolution_percentage
    prev_fmt = scene.render.image_settings.file_format
    prev_media = getattr(scene.render.image_settings, "media_type", "IMAGE")
    prev_color_mode = getattr(scene.render.image_settings, "color_mode", "RGBA")
    prev_fp = scene.render.filepath
    prev_samples = getattr(scene.eevee, "taa_render_samples", None)
    prev_cycles_samples = getattr(scene.cycles, "samples", None) if hasattr(scene, "cycles") else None
    prev_frame = scene.frame_current

    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = cell_width
    scene.render.resolution_y = cell_height
    scene.render.resolution_percentage = 100
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    if prev_samples is not None:
        scene.eevee.taa_render_samples = samples

    grid = np.zeros((rows * cell_height, cols * cell_width, 4), dtype=np.float32)
    cell_files: List[str] = []

    try:
        for idx, f in enumerate(frames):
            scene.frame_set(f)
            fp = tmp_dir / f"cell_{idx:02d}_f{f:04d}.png"
            scene.render.filepath = str(fp)
            bpy.ops.render.render(write_still=True)
            cell_files.append(str(fp))

            img = bpy.data.images.load(str(fp), check_existing=False)
            try:
                px = np.empty(cell_width * cell_height * 4, dtype=np.float32)
                img.pixels.foreach_get(px)
                px = px.reshape((cell_height, cell_width, 4))
                # Blender pixel buffer is bottom-to-top, so row 0 of grid goes at the TOP!
                r = idx // cols
                c = idx % cols
                y0 = (rows - 1 - r) * cell_height
                grid[y0:y0 + cell_height, c * cell_width:(c + 1) * cell_width, :] = px
            finally:
                bpy.data.images.remove(img)

        sheet_w, sheet_h = cols * cell_width, rows * cell_height
        out_img = bpy.data.images.new("AMEA_Critic_Grid", width=sheet_w, height=sheet_h, alpha=True)
        try:
            out_img.pixels.foreach_set(grid.ravel())
            out_img.filepath_raw = str(out)
            out_img.file_format = "PNG"
            out_img.save()
        finally:
            bpy.data.images.remove(out_img)
    finally:
        scene.render.engine = prev_engine
        scene.render.resolution_x, scene.render.resolution_y = prev_rx, prev_ry
        scene.render.resolution_percentage = prev_pct
        if hasattr(scene.render.image_settings, "media_type"):
            scene.render.image_settings.media_type = prev_media
        scene.render.image_settings.file_format = prev_fmt
        if hasattr(scene.render.image_settings, "color_mode"):
            scene.render.image_settings.color_mode = prev_color_mode
        scene.render.filepath = prev_fp
        if prev_samples is not None:
            scene.eevee.taa_render_samples = prev_samples
        if prev_cycles_samples is not None and hasattr(scene, "cycles"):
            scene.cycles.samples = prev_cycles_samples
        scene.frame_set(prev_frame)

    return {
        "grid_path": str(out),
        "frames": frames,
        "resolution": [cols * cell_width, rows * cell_height],
        "elapsed_seconds": round(time.monotonic() - t0, 2),
        "cell_count": count,
    }
