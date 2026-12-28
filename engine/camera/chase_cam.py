"""Third-person lagging chase camera with roof-floor clearance, dynamic FOV & unwrapped Eulers."""
from __future__ import annotations

import math
from typing import Dict, Optional, Sequence

import numpy as np


def build_third_person_chase_cam(
    scene,
    clip,
    target_x: np.ndarray,
    target_y: np.ndarray,
    target_z: np.ndarray,
    *,
    frame_end: int,
    dist_back: np.ndarray,
    elev_off: np.ndarray,
    side_sw: np.ndarray,
    lens_arr: np.ndarray,
    floor_zones: Sequence[Dict[str, float]] = (),
    shake: Optional[np.ndarray] = None,
    look_ahead_y: float = 3.2,
    look_z_bias: Optional[np.ndarray] = None,
    lag_hz_y: float = 1.65,
    lag_hz_x: float = 2.2,
    lag_hz_z: float = 1.8,
    name: str = "ThirdPersonCam",
):
    """Build a trailing back-chase camera using `Clip.spring()` lag so fast runners surge ahead into open space."""
    import bpy
    from mathutils import Vector

    from engine.animation.keypose_rig import unwrap_euler_deg
    from engine.core.motion_clip import bake, bake_euler_deg

    cd = bpy.data.cameras.new(name)
    cd.sensor_width = 36.0
    cd.clip_start = 0.08
    cd.clip_end = 420.0
    cam = bpy.data.objects.new(name, cd)
    scene.collection.objects.link(cam)
    scene.camera = cam

    idx0 = np.where((clip.f >= 1) & (clip.f <= frame_end))[0]
    frames = clip.f[idx0].astype(np.float64)
    lag_x = clip.spring(target_x, hz=lag_hz_x, zeta=0.82)
    lag_y = clip.spring(target_y, hz=lag_hz_y, zeta=0.78)
    lag_z = clip.spring(target_z, hz=lag_hz_z, zeta=0.82)

    sh_n = np.random.default_rng(19).normal(0.0, 1.0, (clip.n, 3))
    locs = np.zeros((len(frames), 3))
    euls = np.zeros((len(frames), 3))
    lenses = np.zeros(len(frames))

    for k, gi in enumerate(idx0):
        kx, ky, kz = float(target_x[gi]), float(target_y[gi]), float(target_z[gi])
        cx = float(lag_x[gi]) + float(side_sw[gi])
        cy = float(lag_y[gi]) - float(dist_back[gi])
        cz = float(lag_z[gi]) + float(elev_off[gi])
        for b in floor_zones:
            if b["x0"] <= cx <= b["x1"] and (b["y0"] - 0.5) <= cy <= (b["y1"] + 0.5):
                cz = max(cz, b["z"] + 0.85)
        cam_p = Vector((cx, cy, cz))
        if shake is not None:
            cam_p = cam_p + Vector(tuple(sh_n[gi] * float(shake[gi])))
        lz = float(look_z_bias[gi]) if look_z_bias is not None else 0.78
        look_t = Vector((kx * 0.82, ky + float(look_ahead_y), kz + lz))
        q = (look_t - cam_p).to_track_quat("-Z", "Y")
        locs[k] = tuple(cam_p)
        euls[k] = tuple(math.degrees(a) for a in q.to_euler("XYZ"))
        lenses[k] = float(lens_arr[gi])

    euls = unwrap_euler_deg(euls)
    bake(cam, "location", frames, locs)
    bake_euler_deg(cam, frames, euls[:, 0], euls[:, 1], euls[:, 2])
    bake(cd, "lens", frames, lenses)
    return cam
