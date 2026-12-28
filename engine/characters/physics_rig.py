"""Spring-bone secondary motion rig using DAMPED_TRACK constraints for hair, capes, and skirts."""
from __future__ import annotations

from typing import List, Sequence, Tuple
import bpy


def attach_spring_bone_rig(
    armature_obj: bpy.types.Object,
    chain_names: Sequence[str] = ("hair_back", "cape"),
    stiffness: float = 0.62,
    lag_offset: Tuple[float, float, float] = (0.0, 0.35, -0.15),
    collection: bpy.types.Collection | None = None,
) -> List[bpy.types.Object]:
    """Attach damped-track target empties driven by Copy Location + slow influence for automatic lag.

    When the character body accelerates or turns, each secondary bone chain trails smoothly behind
    the parent bone via DAMPED_TRACK without external physics caches.
    """
    col = collection or bpy.context.scene.collection
    targets: List[bpy.types.Object] = []

    bpy.context.view_layer.objects.active = armature_obj
    bpy.ops.object.mode_set(mode="POSE")
    try:
        for bone in armature_obj.pose.bones:
            if not any(bone.name.startswith(prefix) for prefix in chain_names):
                continue
            tgt_name = f"{armature_obj.name}_{bone.name}_SpringTgt"
            tgt = bpy.data.objects.new(tgt_name, None)
            tgt.empty_display_type = "SPHERE"
            tgt.empty_display_size = 0.05
            col.objects.link(tgt)

            # Follow parent world space softly (lag creates natural inertia/trail!)
            tail_world = armature_obj.matrix_world @ bone.tail
            tgt.location = (tail_world.x + lag_offset[0], tail_world.y + lag_offset[1], tail_world.z + lag_offset[2])

            follow = tgt.constraints.new("COPY_LOCATION")
            follow.target = armature_obj
            follow.subtarget = bone.parent.name if bone.parent else "root"
            follow.use_offset = True
            follow.influence = max(0.2, min(0.95, stiffness))

            dt_c = bone.constraints.new("DAMPED_TRACK")
            dt_c.name = "Spring_DampedTrack"
            dt_c.target = tgt
            dt_c.track_axis = "TRACK_Y"
            dt_c.influence = max(0.15, min(0.88, 1.0 - stiffness * 0.45))

            targets.append(tgt)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    return targets
