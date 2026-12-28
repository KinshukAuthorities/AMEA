"""Velocity smear frames: stretch limb vertices along motion vector via keyed Shape Key."""
from __future__ import annotations

from typing import Sequence, Tuple
import bpy


def apply_velocity_smear(
    mesh_obj: bpy.types.Object,
    vertex_group: str = "forearm.R",
    motion_vector: Tuple[float, float, float] = (0.45, -0.35, 0.08),
    peak_frame: int = 24,
    span_frames: int = 2,
    strength: float = 1.0,
) -> bpy.types.ShapeKey | None:
    """Create and keyframe a 2D-style smear shape key stretching `vertex_group` during fast strikes."""
    if mesh_obj.type != "MESH":
        return None
    vg = mesh_obj.vertex_groups.get(vertex_group)
    if vg is None:
        return None
    if not mesh_obj.data.shape_keys:
        mesh_obj.shape_key_add(name="Basis", from_mix=False)

    sk_name = f"Smear_{vertex_group}_{peak_frame}"
    sk = mesh_obj.data.shape_keys.key_blocks.get(sk_name) or mesh_obj.shape_key_add(name=sk_name, from_mix=False)
    basis = mesh_obj.data.shape_keys.key_blocks["Basis"].data
    vg_idx = vg.index

    vx, vy, vz = motion_vector
    for i, v in enumerate(mesh_obj.data.vertices):
        w = 0.0
        for g in v.groups:
            if g.group == vg_idx:
                w = g.weight
                break
        if w > 0.01:
            # Stretch progressively farther toward distal tip (trailing smear arc!)
            sk.data[i].co = (
                basis[i].co.x + vx * w * strength,
                basis[i].co.y + vy * w * strength,
                basis[i].co.z + vz * w * strength,
            )

    sk.value = 0.0
    sk.keyframe_insert("value", frame=max(1, peak_frame - span_frames))
    sk.value = 1.0
    sk.keyframe_insert("value", frame=peak_frame)
    sk.value = 0.0
    sk.keyframe_insert("value", frame=peak_frame + span_frames)
    return sk
