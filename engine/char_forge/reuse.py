"""Reuse existing forged `.blend` characters cleanly (strip prior actions & optionally back-holster weapons)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import numpy as np


def append_character_from_blend(
    blend_path: str | Path,
    collection_name: str,
    scene,
    *,
    char_id: str | None = None,
) -> Dict[str, Any]:
    """Append an existing `FORGE_*` character collection, clear old actions & resolve VRM bone map."""
    import bpy

    bp = Path(blend_path).resolve()
    if not bp.is_file():
        raise FileNotFoundError(f"Character source blend not found: {bp}")
    with bpy.data.libraries.load(str(bp), link=False) as (data_from, data_to):
        if collection_name not in data_from.collections:
            raise RuntimeError(f"Collection {collection_name!r} not found in {bp}")
        data_to.collections = [collection_name]

    col = data_to.collections[0]
    scene.collection.children.link(col)
    objs = list(col.objects)
    arm = next((o for o in objs if o.type == "ARMATURE"), None)
    if arm is None:
        raise RuntimeError(f"Collection {collection_name!r} contains no armature")

    if arm.animation_data:
        arm.animation_data_clear()
    arm.location = (0.0, 0.0, 0.0)
    arm.rotation_euler = (0.0, 0.0, 0.0)

    meshes = [o for o in objs if o.type == "MESH"]
    for m in meshes:
        if m.animation_data:
            m.animation_data_clear()
        if getattr(m.data, "shape_keys", None) and m.data.shape_keys.animation_data:
            m.data.shape_keys.animation_data_clear()
    for pb in arm.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)

    def _find(*cands: str) -> str:
        for c in cands:
            if c in arm.data.bones:
                return c
        raise KeyError(f"Missing humanoid bone from {cands}")

    bm = {
        "hips": _find("J_Bip_C_Hips"),
        "spine": _find("J_Bip_C_Spine"),
        "chest": _find("J_Bip_C_Chest", "J_Bip_C_UpperChest"),
        "neck": _find("J_Bip_C_Neck"),
        "head": _find("J_Bip_C_Head"),
        "shoulder_L": _find("J_Bip_L_Shoulder"),
        "shoulder_R": _find("J_Bip_R_Shoulder"),
        "upper_arm_L": _find("J_Bip_L_UpperArm"),
        "lower_arm_L": _find("J_Bip_L_LowerArm"),
        "hand_L": _find("J_Bip_L_Hand"),
        "upper_arm_R": _find("J_Bip_R_UpperArm"),
        "lower_arm_R": _find("J_Bip_R_LowerArm"),
        "hand_R": _find("J_Bip_R_Hand"),
        "upper_leg_L": _find("J_Bip_L_UpperLeg"),
        "lower_leg_L": _find("J_Bip_L_LowerLeg"),
        "foot_L": _find("J_Bip_L_Foot"),
        "upper_leg_R": _find("J_Bip_R_UpperLeg"),
        "lower_leg_R": _find("J_Bip_R_LowerLeg"),
        "foot_R": _find("J_Bip_R_Foot"),
    }
    bpy.context.view_layer.update()
    custom_objs = [m for m in meshes if any(k in m.name.lower() for k in ("hair", "katana", "dagger", "sword", "tracksuit", "boot", "jacket", "pants"))]
    cid = char_id or collection_name.replace("FORGE_", "")
    return {
        "id": cid,
        "collection": col,
        "armature": arm,
        "meshes": meshes,
        "custom_objects": custom_objs,
        "bone_map": bm,
    }


def holster_weapon_to_back(
    char_dict: Dict[str, Any],
    *,
    keywords: tuple[str, ...] = ("katana", "sword", "blade", "dagger"),
    target_bone_key: str = "chest",
) -> bool:
    """Re-anchor and re-weight a held weapon diagonally across the character's back (freeing both hands!)."""
    from mathutils import Matrix, Vector

    arm = char_dict["armature"]
    bm = char_dict["bone_map"]
    wep = next((m for m in char_dict["meshes"] if any(k in m.name.lower() for k in keywords)), None)
    if wep is None or len(wep.data.vertices) == 0:
        return False
    bone_h = arm.data.bones[bm[target_bone_key]].head_local.copy()
    me = wep.data
    pts = [v.co.copy() for v in me.vertices]
    center = sum(pts, Vector()) / len(pts)
    p_far = pts[int(np.argmax([(p - center).length for p in pts]))]
    cur_dir = (p_far - center).normalized()
    tgt_dir = Vector((0.58, 0.08, -0.81)).normalized()
    q_rot = cur_dir.rotation_difference(tgt_dir)
    anchor = Vector((-0.01, bone_h.y + 0.145, bone_h.z + 0.10))
    me.transform(Matrix.Translation(anchor) @ q_rot.to_matrix().to_4x4() @ Matrix.Translation(-center))
    me.update()
    wep.vertex_groups.clear()
    vg = wep.vertex_groups.new(name=bm[target_bone_key])
    vg.add(list(range(len(me.vertices))), 1.0, "REPLACE")
    return True
