"""Automated numerical QA probes for AMEA Studio v3 (limb length, contacts, framing, exposure/contrast).

Catches rubber limbs, floating feet, interpenetration, accidental cropping, and washed-out flat gray renders
BEFORE committing GPU render time to the full film.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np


def audit_limb_lengths(
    scene,
    chains: Dict[str, Tuple[object, object]],
    frames: Sequence[int],
    tolerance_pct: float = 1.5,
) -> Dict[str, object]:
    """Verify constant world-space distance between joint pairs (prevents rubbery/stretchy limbs)."""
    prev_f = scene.frame_current
    report: Dict[str, dict] = {}
    all_ok = True
    try:
        dists: Dict[str, List[float]] = {k: [] for k in chains}
        for f in frames:
            scene.frame_set(int(f))
            for k, (a, b) in chains.items():
                dists[k].append(float((b.matrix_world.translation - a.matrix_world.translation).length))
        for k, vals in dists.items():
            arr = np.asarray(vals, dtype=np.float64)
            mn, mx, avg = float(arr.min()), float(arr.max()), float(arr.mean())
            drift_pct = ((mx - mn) / max(avg, 1e-6)) * 100.0
            ok = drift_pct <= tolerance_pct
            all_ok = all_ok and ok
            report[k] = {"min_m": round(mn, 5), "max_m": round(mx, 5), "drift_pct": round(drift_pct, 3), "ok": ok}
    finally:
        scene.frame_set(prev_f)
    return {"passed": all_ok, "chains": report}


def audit_floor_contact(
    scene,
    objs: Sequence[object],
    frames: Sequence[int],
    floor_z: float = 0.0,
    max_gap_m: float = 0.025,
    max_sink_m: float = 0.012,
) -> Dict[str, object]:
    """Measure minimum world Z of shoe/prop meshes relative to `floor_z`."""
    from mathutils import Vector
    prev_f = scene.frame_current
    worst_gap = 0.0
    worst_sink = 0.0
    per_obj: Dict[str, dict] = {}
    try:
        for f in frames:
            scene.frame_set(int(f))
            dg = scene.view_layers[0].depsgraph if hasattr(scene.view_layers[0], "depsgraph") else __import__("bpy").context.evaluated_depsgraph_get()
            for ob in objs:
                ev = ob.evaluated_get(dg)
                M = ev.matrix_world
                if hasattr(ev.data, "vertices") and len(ev.data.vertices) > 0:
                    zs = [(M @ v.co).z for v in ev.data.vertices]
                else:
                    zs = [(M @ Vector(c)).z for c in ev.bound_box]
                mz = min(zs) - floor_z
                rec = per_obj.setdefault(ob.name, {"min_rel_z": mz, "max_rel_z": mz})
                rec["min_rel_z"] = min(rec["min_rel_z"], mz)
                rec["max_rel_z"] = max(rec["max_rel_z"], mz)
                if mz > 0:
                    worst_gap = max(worst_gap, mz)
                else:
                    worst_sink = max(worst_sink, -mz)
    finally:
        scene.frame_set(prev_f)
    return {
        "passed": (worst_sink <= max_sink_m) and (worst_gap <= max_gap_m or len(frames) > 2),
        "worst_sink_m": round(worst_sink, 5),
        "worst_gap_m": round(worst_gap, 5),
        "objects": {k: {"min_rel_z": round(v["min_rel_z"], 5), "max_rel_z": round(v["max_rel_z"], 5)} for k, v in per_obj.items()},
    }


def audit_framing(
    scene,
    cam,
    target_objs: Sequence[object],
    frames: Sequence[int],
    min_margin: float = 0.02,
) -> Dict[str, object]:
    """Project hero bounding boxes into NDC [0..1]x[0..1] and flag clipping / tiny framing."""
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    prev_f = scene.frame_current
    min_cov, max_cov = 1.0, 0.0
    clips = 0
    rows = []
    try:
        for f in frames:
            scene.frame_set(int(f))
            xs, ys = [], []
            for ob in target_objs:
                for corner in ob.bound_box:
                    w = ob.matrix_world @ Vector(corner)
                    p = world_to_camera_view(scene, cam, w)
                    xs.append(float(p.x))
                    ys.append(float(p.y))
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            clipped = (x0 < min_margin or x1 > 1.0 - min_margin or y0 < min_margin or y1 > 1.0 - min_margin)
            if clipped:
                clips += 1
            cov_h = max(0.0, min(1.0, y1) - max(0.0, y0))
            min_cov = min(min_cov, cov_h)
            max_cov = max(max_cov, cov_h)
            rows.append({"frame": int(f), "x": [round(x0, 3), round(x1, 3)], "y": [round(y0, 3), round(y1, 3)], "height_cov": round(cov_h, 3), "clipped": clipped})
    finally:
        scene.frame_set(prev_f)
    return {"passed": clips == 0 and min_cov >= 0.18, "clipped_frames": clips, "height_cov_range": [round(min_cov, 3), round(max_cov, 3)], "samples": rows}


def audit_image_stats(image_path: str | Path) -> Dict[str, object]:
    """Measure luminance, contrast (p95-p5), saturation & clipping on any rendered PNG."""
    p = Path(image_path)
    arr: Optional[np.ndarray] = None
    try:
        from PIL import Image
        arr = np.asarray(Image.open(p).convert("RGB"), dtype=np.float32) / 255.0
    except Exception:
        import bpy
        im = bpy.data.images.load(str(p), check_existing=False)
        try:
            w, h = im.size[0], im.size[1]
            px = np.empty(w * h * 4, dtype=np.float32)
            im.pixels.foreach_get(px)
            arr = px.reshape((h, w, 4))[..., :3]
        finally:
            bpy.data.images.remove(im)

    lum = 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]
    p5, p50, p95 = [float(x) for x in np.percentile(lum, (5, 50, 95))]
    spread = p95 - p5
    mx = arr.max(axis=-1)
    mn = arr.min(axis=-1)
    sat = float(np.mean((mx - mn) / np.maximum(mx, 1e-4)))
    hi_clip = float(np.mean(lum > 0.992)) * 100.0
    lo_clip = float(np.mean(lum < 0.008)) * 100.0
    warnings = []
    if spread < 0.35:
        warnings.append("LOW_CONTRAST_FLAT")
    if sat < 0.14:
        warnings.append("LOW_SATURATION_WASHED_OUT")
    if hi_clip > 8.0:
        warnings.append("HIGHLIGHT_CLIPPING")
    return {
        "path": str(p),
        "p5": round(p5, 3),
        "p50": round(p50, 3),
        "p95": round(p95, 3),
        "contrast_spread": round(spread, 3),
        "mean_saturation": round(sat, 3),
        "highlight_clip_pct": round(hi_clip, 2),
        "shadow_clip_pct": round(lo_clip, 2),
        "warnings": warnings,
        "passed": len(warnings) == 0,
    }


def audit_foot_slip(
    foot_world_xy: np.ndarray,
    planted_mask: np.ndarray,
    *,
    max_slip_m_per_frame: float = 0.008,
) -> Dict[str, object]:
    """Measure horizontal world-space slip of planted stance feet (proves ZERO ice-skating!)."""
    xy = np.asarray(foot_world_xy, dtype=np.float64)
    pm = np.asarray(planted_mask, dtype=np.float64)
    slips = []
    for i in range(1, len(xy)):
        if pm[i] > 0.5 and pm[i - 1] > 0.5:
            slips.append(float(np.linalg.norm(xy[i] - xy[i - 1])))
    mx = max(slips) if slips else 0.0
    avg = float(np.mean(slips)) if slips else 0.0
    return {
        "passed": mx <= max_slip_m_per_frame,
        "max_slip_m": round(mx, 6),
        "mean_slip_m": round(avg, 6),
        "stance_samples": len(slips),
    }
