"""Minimal zero-extension VRM 1.0 exporter for AMEA Character Forge.

Exports rigged Blender meshes (with blend shapes & packed textures) to GLB via Blender's native glTF
exporter, then injects a valid VRMC_vrm 1.0 JSON extension block (humanoid bone map + license metadata)
directly into the binary GLB container chunk — readable offline by load_anime_character & VRM tools!
"""
from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any, Dict

from .rig_expressions import enrich_vrm

# Reverse lookup from AMEA canonical names to VRM 1.0 humanoid bone names
CANON_TO_VRM_HUMANOID: Dict[str, str] = {
    "hips": "hips",
    "spine": "spine",
    "chest": "chest",
    "neck": "neck",
    "head": "head",
    "shoulder_L": "leftShoulder",
    "upper_arm_L": "leftUpperArm",
    "lower_arm_L": "leftLowerArm",
    "hand_L": "leftHand",
    "shoulder_R": "rightShoulder",
    "upper_arm_R": "rightUpperArm",
    "lower_arm_R": "rightLowerArm",
    "hand_R": "rightHand",
    "upper_leg_L": "leftUpperLeg",
    "lower_leg_L": "leftLowerLeg",
    "foot_L": "leftFoot",
    "upper_leg_R": "rightUpperLeg",
    "lower_leg_R": "rightLowerLeg",
    "foot_R": "rightFoot",
}


def _patch_glb_to_vrm1(
    glb_path: Path,
    vrm_path: Path,
    *,
    name: str,
    author: str,
    bone_map: Dict[str, str],
) -> None:
    data = glb_path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("Invalid GLB binary emitted by Blender glTF exporter")
    magic, version, _total_len = struct.unpack_from("<4sII", data, 0)
    json_len, json_type = struct.unpack_from("<II", data, 12)
    if json_type != 0x4E4F534A:  # 'JSON'
        raise ValueError("Missing GLB JSON chunk")
    gltf = json.loads(data[20:20 + json_len].decode("utf-8"))
    rest = data[20 + json_len:]

    node_idx_by_name = {
        nd.get("name"): i for i, nd in enumerate(gltf.get("nodes", [])) if nd.get("name")
    }
    human_bones: Dict[str, Dict[str, int]] = {}
    for canon, vrm_k in CANON_TO_VRM_HUMANOID.items():
        bn = bone_map.get(canon)
        if bn and bn in node_idx_by_name:
            human_bones[vrm_k] = {"node": node_idx_by_name[bn]}

    exts = gltf.setdefault("extensions", {})
    exts["VRMC_vrm"] = {
        "specVersion": "1.0",
        "meta": {
            "name": name,
            "version": "1.0.0",
            "authors": [author],
            "licenseUrl": "https://vrm.dev/licenses/1.0/",
            "avatarPermission": "everyone",
            "commercialUsage": "corporation",
            "creditNotation": "unnecessary",
            "modification": "allowModificationRedistribution",
            "allowRedistribution": True,
            "allowExcessivelyViolentUsage": True,
            "allowPoliticalOrReligiousUsage": True,
            "allowExcessivelySexualUsage": False,
            "allowAntisocialOrHateUsage": False,
        },
        "humanoid": {"humanBones": human_bones},
    }
    used = gltf.setdefault("extensionsUsed", [])
    if "VRMC_vrm" not in used:
        used.append("VRMC_vrm")

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    pad = (4 - (len(json_bytes) % 4)) % 4
    json_bytes += b" " * pad
    total_len = 12 + 8 + len(json_bytes) + len(rest)
    out = struct.pack("<4sII", magic, version, total_len)
    out += struct.pack("<II", len(json_bytes), 0x4E4F534A)
    out += json_bytes
    out += rest
    vrm_path.parent.mkdir(parents=True, exist_ok=True)
    vrm_path.write_bytes(out)


def export_custom_vrm(
    objects: list[Any],
    bone_map: Dict[str, str],
    out_vrm_path: str | Path,
    *,
    name: str,
    author: str = "AMEA Character Forge",
    base_vrm: str | Path | None = None,
) -> Path:
    """Export selected Blender objects (armature + character meshes + accessories) to a valid .vrm 1.0 file."""
    import bpy
    dst = Path(out_vrm_path).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_glb = dst.with_suffix(".tmp.glb")

    bpy.ops.object.select_all(action="DESELECT")
    for ob in objects:
        if ob is not None and ob.name in bpy.data.objects:
            ob.select_set(True)
    # Export from a neutral face, so visemes are not stacked on a baked-in expression.
    posed = [(k, k.value) for ob in objects if ob is not None and ob.type == "MESH"
             and ob.data.shape_keys for k in ob.data.shape_keys.key_blocks]
    for key, _ in posed:
        key.value = 0.0
    bpy.ops.export_scene.gltf(
        filepath=str(tmp_glb),
        export_format="GLB",
        use_selection=True,
        export_apply=False,
        export_yup=True,
        export_skins=True,
        export_morph=True,
        export_morph_normal=False,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
    )
    for key, value in posed:
        key.value = value
    try:
        _patch_glb_to_vrm1(tmp_glb, dst, name=name, author=author, bone_map=bone_map)
        if base_vrm:
            enrich_vrm(dst, base_vrm)
    finally:
        tmp_glb.unlink(missing_ok=True)
    return dst
