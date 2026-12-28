"""High-level anime cinematography camera rig driven by declarative JSON presets."""
from __future__ import annotations

import math
from typing import Optional, Sequence, Tuple
import bpy
from mathutils import Vector


def create_cine_camera(
    scene: bpy.types.Scene,
    name: str = "AMEA_CineCam",
    lens_mm: float = 35.0,
    dof_fstop: float = 2.8,
) -> bpy.types.Object:
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens_mm
    cam_data.clip_start = 0.08
    cam_data.clip_end = 500.0
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = dof_fstop
    cam_obj = bpy.data.objects.new(name, cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj
    return cam_obj


def _aim(cam_obj: bpy.types.Object, target: Vector, roll_deg: float = 0.0) -> None:
    direction = target - cam_obj.location
    rot = direction.to_track_quat("-Z", "Y").to_euler()
    rot.rotate_axis("Z", math.radians(roll_deg))
    cam_obj.rotation_euler = rot


def apply_camera_preset(
    cam_obj: bpy.types.Object,
    preset: str,
    frame_start: int,
    frame_end: int,
    target: Sequence[float] = (0.0, 0.0, 1.25),
    distance: float = 6.2,
    height: float = 1.65,
    lens_mm: Optional[float] = None,
    roll_deg: float = 0.0,
) -> None:
    """Apply high-level anime camera move preset: whip_pan, dolly_zoom, dutch_angle, orbital_fight, rack_focus."""
    tgt = Vector(tuple(float(x) for x in target))
    cd = cam_obj.data
    steps = 5

    if preset == "dolly_zoom":
        # Classic Vertigo push-in while widening lens so subject size stays constant!
        f_start = lens_mm or 62.0
        f_end = 22.0
        c_fov = distance * (18.0 / f_start)
        for i in range(steps):
            u = i / (steps - 1)
            f = int(round(frame_start + u * (frame_end - frame_start)))
            cur_lens = f_start + (f_end - f_start) * u
            cur_d = c_fov * (cur_lens / 18.0)
            cam_obj.location = (tgt.x, tgt.y - cur_d, height)
            _aim(cam_obj, tgt, roll_deg=roll_deg * u)
            cd.lens = cur_lens
            cam_obj.keyframe_insert("location", frame=f)
            cam_obj.keyframe_insert("rotation_euler", frame=f)
            cd.keyframe_insert("lens", frame=f)
    elif preset == "orbital_fight":
        for i in range(steps + 3):
            u = i / (steps + 2)
            f = int(round(frame_start + u * (frame_end - frame_start)))
            ang = math.radians(-55.0 + 150.0 * u)
            cam_obj.location = (tgt.x + math.sin(ang) * distance, tgt.y - math.cos(ang) * distance, height + math.sin(u * math.pi) * 0.65)
            _aim(cam_obj, tgt, roll_deg=roll_deg + math.sin(u * math.pi) * 6.0)
            cd.lens = lens_mm or 32.0
            cam_obj.keyframe_insert("location", frame=f)
            cam_obj.keyframe_insert("rotation_euler", frame=f)
            cd.keyframe_insert("lens", frame=f)
    elif preset == "whip_pan":
        cam_obj.location = (tgt.x, tgt.y - distance, height)
        for i, (u, dx, rl) in enumerate(((0.0, -3.6, -6.0), (0.35, -0.4, -2.0), (0.6, 0.2, 2.0), (1.0, 2.8, 5.0))):
            f = int(round(frame_start + u * (frame_end - frame_start)))
            _aim(cam_obj, tgt + Vector((dx, 0.0, 0.0)), roll_deg=roll_deg + rl)
            cd.lens = lens_mm or 38.0
            cam_obj.keyframe_insert("location", frame=f)
            cam_obj.keyframe_insert("rotation_euler", frame=f)
            cd.keyframe_insert("lens", frame=f)
    elif preset == "rack_focus":
        cam_obj.location = (tgt.x + 1.1, tgt.y - distance, height)
        _aim(cam_obj, tgt, roll_deg=roll_deg)
        cd.lens = lens_mm or 55.0
        cd.dof.use_dof = True
        cd.dof.aperture_fstop = 1.8
        for u, fd in ((0.0, distance * 0.45), (0.5, distance), (1.0, distance * 1.45)):
            f = int(round(frame_start + u * (frame_end - frame_start)))
            cd.dof.focus_distance = fd
            cam_obj.keyframe_insert("location", frame=f)
            cam_obj.keyframe_insert("rotation_euler", frame=f)
            cd.dof.keyframe_insert("focus_distance", frame=f)
    else:  # dutch_angle / establishing default
        r = roll_deg if abs(roll_deg) > 0.1 else (-11.0 if preset == "dutch_angle" else 0.0)
        for u, d_mul, h_off in ((0.0, 1.08, 0.35), (1.0, 0.88, -0.10)):
            f = int(round(frame_start + u * (frame_end - frame_start)))
            cam_obj.location = (tgt.x - 0.8 * (1.0 - u), tgt.y - distance * d_mul, height + h_off)
            _aim(cam_obj, tgt, roll_deg=r)
            cd.lens = lens_mm or 35.0
            cam_obj.keyframe_insert("location", frame=f)
            cam_obj.keyframe_insert("rotation_euler", frame=f)
            cd.keyframe_insert("lens", frame=f)
