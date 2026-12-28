"""Anime stepped timing curves (CONSTANT on twos/threes) vs smooth camera F-curves.

Compatible with Blender 5.x Slotted Actions (action.layers -> strips -> channelbags -> fcurves).
"""
from __future__ import annotations

from typing import List
import bpy


def get_action_fcurves(action: bpy.types.Action | None) -> List[bpy.types.FCurve]:
    """Return all F-curves across Blender 5.x Slotted Action channelbags (or legacy action.fcurves)."""
    if action is None:
        return []
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    curves: List[bpy.types.FCurve] = []
    for layer in getattr(action, "layers", ()):
        for strip in getattr(layer, "strips", ()):
            for bag in getattr(strip, "channelbags", ()):
                curves.extend(bag.fcurves)
    return curves


def set_character_stepped_timing(
    obj: bpy.types.Object,
    on_frames: int = 2,
) -> int:
    """Set character animation F-curves to CONSTANT stepped interpolation (2 = on twos / 12fps, 3 = on threes / 8fps)."""
    if obj.animation_data is None or obj.animation_data.action is None:
        return 0
    fcs = get_action_fcurves(obj.animation_data.action)
    count = 0
    for fc in fcs:
        for kp in fc.keyframe_points:
            kp.interpolation = "CONSTANT"
            count += 1
        # Add optional Stepped Interpolation modifier so even dense keys snap to twos/threes!
        if on_frames >= 2 and not any(m.type == "STEPPED" for m in fc.modifiers):
            mod = fc.modifiers.new("STEPPED")
            mod.frame_step = float(on_frames)
    # Also apply to shape key animation if present!
    if obj.type == "MESH" and obj.data.shape_keys and obj.data.shape_keys.animation_data:
        for fc in get_action_fcurves(obj.data.shape_keys.animation_data.action):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"
                count += 1
    return count


def set_smooth_camera_timing(cam_obj: bpy.types.Object) -> int:
    """Ensure camera location/rotation/lens F-curves stay silky smooth BEZIER (24/60fps)."""
    count = 0
    for ad in (cam_obj.animation_data, getattr(cam_obj.data, "animation_data", None)):
        if ad is None or ad.action is None:
            continue
        for fc in get_action_fcurves(ad.action):
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"
                kp.handle_left_type = "AUTO_CLAMPED"
                kp.handle_right_type = "AUTO_CLAMPED"
                count += 1
    return count
