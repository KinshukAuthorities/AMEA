"""Modular stylized quad-topology anime body, Rigify-compatible armature & facial shape keys."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import bpy
import bmesh
from mathutils import Matrix, Quaternion

from engine.shaders.cel_shader import build_cel_material, build_hair_material, build_skin_material
from engine.world_builder.kitbash_factory import build_hair_lock, build_parametric_blade
from .physics_rig import attach_spring_bone_rig

POSES_PATH = Path(__file__).resolve().parent / "poses.json"


def load_pose_library(path: Optional[Path] = None) -> dict:
    return json.loads((path or POSES_PATH).read_text(encoding="utf-8"))


def _build_body_mesh(name: str, materials: List[bpy.types.Material]) -> Tuple[bpy.types.Object, Dict[str, List[int]]]:
    """Construct clean stylized anime body mesh (~1.76m tall, facing -Y) with guaranteed vertex-group IDs."""
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    grp_layer = bm.verts.layers.int.new("amea_grp")
    grp_names: List[str] = []
    grp_lookup: Dict[str, int] = {}

    def gid(gname: str) -> int:
        if gname not in grp_lookup:
            grp_lookup[gname] = len(grp_names)
            grp_names.append(gname)
        return grp_lookup[gname]

    def add_part(center: Tuple[float, float, float], size: Tuple[float, float, float], mat_idx: int, group: str, kind: str = "box") -> None:
        sub = bmesh.new()
        if kind == "sphere":
            bmesh.ops.create_uvsphere(sub, u_segments=14, v_segments=10, radius=1.0)
        else:
            bmesh.ops.create_cube(sub, size=1.0)
            bmesh.ops.bevel(sub, geom=list(sub.edges), offset=0.14, segments=1, affect="EDGES", clamp_overlap=True)
        for v in sub.verts:
            if group == "head" and v.co.z < -0.15:
                # Subtle crisp anime chin/jaw taper
                taper = max(0.35, 1.0 + v.co.z * 0.56)
                v.co.x *= taper
                v.co.y *= taper * 0.92
            v.co.x = v.co.x * size[0] + center[0]
            v.co.y = v.co.y * size[1] + center[1]
            v.co.z = v.co.z * size[2] + center[2]
        g_id = gid(group)
        v_map_local = [bm.verts.new(v.co) for v in sub.verts]
        for nv in v_map_local:
            nv[grp_layer] = g_id
        sub.verts.index_update()
        # Clean copy using updated indices
        for f in sub.faces:
            try:
                nf = bm.faces.new([v_map_local[v.index] for v in f.verts])
                nf.material_index = mat_idx
                nf.smooth = True
            except ValueError:
                pass
        sub.free()

    # Exact ~1.76m athletic anime proportions (sizes are FULL diameters/extents!)
    # Material slots: 0=skin, 1=coat, 2=pants, 3=accent/boots, 4=hair
    add_part((0.0, 0.0, 0.92), (0.28, 0.19, 0.20), 2, "pelvis")
    add_part((0.0, 0.0, 1.12), (0.26, 0.18, 0.24), 1, "spine")
    add_part((0.0, 0.0, 1.34), (0.36, 0.22, 0.25), 1, "chest")
    add_part((0.0, 0.0, 1.49), (0.095, 0.095, 0.12), 0, "neck")
    add_part((0.0, -0.01, 1.63), (0.12, 0.13, 0.145), 0, "head", kind="sphere")

    # Left & Right arms/legs (exact joint coordinates matching armature!)
    for side, s in (("L", 1.0), ("R", -1.0)):
        add_part((s * 0.25, 0.0, 1.28), (0.11, 0.11, 0.26), 1, f"upper_arm.{side}")
        add_part((s * 0.29, -0.01, 1.04), (0.088, 0.088, 0.24), 0, f"forearm.{side}")
        add_part((s * 0.31, -0.02, 0.89), (0.070, 0.080, 0.095), 3, f"hand.{side}")
        add_part((s * 0.11, 0.0, 0.67), (0.13, 0.14, 0.44), 2, f"thigh.{side}")
        add_part((s * 0.11, 0.01, 0.28), (0.10, 0.11, 0.40), 3, f"shin.{side}")
        add_part((s * 0.11, -0.06, 0.05), (0.11, 0.22, 0.10), 3, f"foot.{side}")

    # Flowing cape skirt behind pelvis
    add_part((0.0, 0.13, 0.72), (0.38, 0.045, 0.48), 3, "cape_0")

    bm.verts.index_update()
    vmap: Dict[str, List[int]] = {gn: [] for gn in grp_names}
    for v in bm.verts:
        vmap[grp_names[v[grp_layer]]].append(v.index)

    bm.to_mesh(mesh)
    bm.free()
    for m in materials:
        mesh.materials.append(m)
    obj = bpy.data.objects.new(name, mesh)
    return obj, vmap


def _add_facial_shape_keys(obj: bpy.types.Object) -> None:
    """Create anime facial & lip-sync blend shapes: eyes, brows, and A/I/U/E/O phonemes."""
    obj.shape_key_add(name="Basis", from_mix=False)
    sk_names = [
        "eye_blink_L", "eye_blink_R", "brow_angry", "brow_surprised",
        "phoneme_A", "phoneme_I", "phoneme_U", "phoneme_E", "phoneme_O",
    ]
    basis = obj.data.shape_keys.key_blocks["Basis"].data
    for name in sk_names:
        sk = obj.shape_key_add(name=name, from_mix=False)
        for i, bv in enumerate(basis):
            co = bv.co
            if not (1.49 <= co.z <= 1.76 and co.y < -0.02):
                continue
            dx, dy, dz = 0.0, 0.0, 0.0
            if name == "eye_blink_L" and co.x > 0.01 and 1.60 <= co.z <= 1.67:
                dz = -0.018
            elif name == "eye_blink_R" and co.x < -0.01 and 1.60 <= co.z <= 1.67:
                dz = -0.018
            elif name == "brow_angry" and 1.66 <= co.z <= 1.73:
                dz = -0.018 * (1.0 - min(1.0, abs(co.x) / 0.10))
            elif name == "brow_surprised" and 1.66 <= co.z <= 1.73:
                dz = 0.020
            elif co.z <= 1.60 and abs(co.x) < 0.075:
                if name == "phoneme_A":
                    dz = -0.026
                elif name == "phoneme_I":
                    dx = math.copysign(0.016, co.x)
                    dz = -0.008
                elif name == "phoneme_U":
                    dx = -co.x * 0.25
                    dy = -0.018
                elif name == "phoneme_E":
                    dx = math.copysign(0.010, co.x)
                    dz = -0.015
                elif name == "phoneme_O":
                    dx = -co.x * 0.18
                    dz = -0.022
                    dy = -0.012
            sk.data[i].co = (co.x + dx, co.y + dy, co.z + dz)


def _build_armature(name: str, col: bpy.types.Collection) -> bpy.types.Object:
    """Create a Rigify-compatible humanoid anime skeleton with hair & cape spring bones."""
    arm_data = bpy.data.armatures.new(f"{name}_Armature")
    arm_obj = bpy.data.objects.new(f"{name}_Rig", arm_data)
    col.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def mk(bname, head, tail, parent=None):
        b = eb.new(bname)
        b.head = head
        b.tail = tail
        if parent is not None:
            b.parent = eb[parent]
        return b

    mk("root", (0, 0, 0), (0, 0.25, 0))
    mk("pelvis", (0, 0, 0.88), (0, 0, 1.02), "root")
    mk("spine", (0, 0, 1.02), (0, 0, 1.24), "pelvis")
    mk("chest", (0, 0, 1.24), (0, 0, 1.46), "spine")
    mk("neck", (0, 0, 1.46), (0, 0, 1.54), "chest")
    mk("head", (0, 0, 1.54), (0, 0, 1.76), "neck")

    for side, s in (("L", 1.0), ("R", -1.0)):
        mk(f"shoulder.{side}", (s * 0.08, 0, 1.40), (s * 0.22, 0, 1.40), "chest")
        mk(f"upper_arm.{side}", (s * 0.25, 0, 1.38), (s * 0.29, 0, 1.15), f"shoulder.{side}")
        mk(f"forearm.{side}", (s * 0.29, 0, 1.15), (s * 0.31, -0.02, 0.94), f"upper_arm.{side}")
        mk(f"hand.{side}", (s * 0.31, -0.02, 0.94), (s * 0.31, -0.03, 0.85), f"forearm.{side}")
        mk(f"thigh.{side}", (s * 0.11, 0, 0.88), (s * 0.11, 0, 0.46), "pelvis")
        mk(f"shin.{side}", (s * 0.11, 0, 0.46), (s * 0.11, 0.02, 0.08), f"thigh.{side}")
        mk(f"foot.{side}", (s * 0.11, 0.02, 0.08), (s * 0.11, -0.16, 0.02), f"shin.{side}")

    mk("hair_back_0", (0, 0.11, 1.66), (0, 0.20, 1.50), "head")
    mk("hair_back_1", (0, 0.20, 1.50), (0, 0.26, 1.34), "hair_back_0")
    mk("cape_0", (0, 0.12, 0.94), (0, 0.20, 0.72), "pelvis")
    mk("cape_1", (0, 0.20, 0.72), (0, 0.26, 0.48), "cape_0")

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj


def _parent_to_bone_preserve_world(child: bpy.types.Object, arm_obj: bpy.types.Object, bone_name: str) -> None:
    """Attach `child` cleanly to `bone_name` preserving exact armature-rest-space placement."""
    child.parent = arm_obj
    child.parent_type = "BONE"
    child.parent_bone = bone_name
    pb = arm_obj.data.bones[bone_name]
    # Bone parenting transforms from bone TAIL in armature space -> invert tail translation cleanly!
    rest_mat = pb.matrix_local @ Matrix.Translation((0.0, pb.length, 0.0))
    child.matrix_parent_inverse = rest_mat.inverted()


def build_anime_character(
    name: str,
    location: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_z_deg: float = 0.0,
    palette: Optional[dict] = None,
    weapon: str = "katana",
    collection: Optional[bpy.types.Collection] = None,
    render_style: str = "studio_pbr",
) -> Dict[str, object]:
    """Build a complete rigged anime character with hair locks, weapon & spring bones (PBR default; 'cel' opt-in)."""
    col = collection or bpy.context.scene.collection
    pal = palette or {}
    if render_style == "cel":
        mat_skin = build_skin_material(f"{name}_Skin", skin_color=pal.get("skin", (0.96, 0.80, 0.72)))
        mat_coat = build_cel_material(f"{name}_Coat", base_color=pal.get("coat", (0.14, 0.15, 0.25)), rim_color=pal.get("rim", (1.0, 0.48, 0.40)))
        mat_pants = build_cel_material(f"{name}_Pants", base_color=pal.get("pants", (0.12, 0.13, 0.20)), rim_color=pal.get("rim", (1.0, 0.48, 0.40)))
        mat_accent = build_cel_material(f"{name}_Accent", base_color=pal.get("accent", (0.85, 0.16, 0.24)), rim_color=pal.get("rim", (1.0, 0.72, 0.56)))
        mat_hair = build_hair_material(f"{name}_Hair", base_color=pal.get("hair", (0.11, 0.12, 0.22)), highlight_color=pal.get("hair_hi", (0.58, 0.66, 0.98)))
        mat_blade = build_cel_material(f"{name}_Blade", base_color=(0.86, 0.92, 0.98), rim_color=pal.get("rim", (1.0, 0.55, 0.45)), rim_strength=0.75)
    else:
        from engine.materials.pbr_library import anodized_metal_mat, clay_vinyl_mat
        mat_skin = clay_vinyl_mat(f"{name}_Skin", color=pal.get("skin", (0.96, 0.80, 0.72)), rough=0.46, sss=0.28, coat=0.05, clay_wobble=False)
        mat_coat = clay_vinyl_mat(f"{name}_Coat", color=pal.get("coat", (0.14, 0.15, 0.25)), rough=0.62, sss=0.05, coat=0.08, sheen=0.45, clay_wobble=False)
        mat_pants = clay_vinyl_mat(f"{name}_Pants", color=pal.get("pants", (0.12, 0.13, 0.20)), rough=0.68, sss=0.04, coat=0.05, sheen=0.35, clay_wobble=False)
        mat_accent = clay_vinyl_mat(f"{name}_Accent", color=pal.get("accent", (0.85, 0.16, 0.24)), rough=0.36, sss=0.08, coat=0.32, sheen=0.25, clay_wobble=False)
        mat_hair = clay_vinyl_mat(f"{name}_Hair", color=pal.get("hair", (0.11, 0.12, 0.22)), rough=0.32, sss=0.08, coat=0.35, sheen=0.55, clay_wobble=False)
        mat_blade = anodized_metal_mat(f"{name}_Blade", color=(0.86, 0.92, 0.98), rough=0.14, aniso=0.55)

    arm_obj = _build_armature(name, col)
    arm_obj.location = location
    arm_obj.rotation_euler = (0.0, 0.0, math.radians(rotation_z_deg))

    body_obj, vmap = _build_body_mesh(name, [mat_skin, mat_coat, mat_pants, mat_accent, mat_hair])
    col.objects.link(body_obj)
    body_obj.parent = arm_obj

    for gname, idxs in vmap.items():
        if idxs:
            vg = body_obj.vertex_groups.new(name=gname)
            vg.add(idxs, 1.0, "REPLACE")

    arm_mod = body_obj.modifiers.new("Armature", "ARMATURE")
    arm_mod.object = arm_obj
    _add_facial_shape_keys(body_obj)

    # Tapered Bezier anime hair crown spikes anchored cleanly RIGHT ON TOP OF THE HEAD!
    hair_objs = []
    for hi, pts in enumerate([
        [(0.0, 0.04, 1.72), (0.0, 0.14, 1.78), (0.0, 0.24, 1.66)],
        [(0.08, 0.03, 1.70), (0.16, 0.10, 1.73), (0.20, 0.18, 1.60)],
        [(-0.08, 0.03, 1.70), (-0.16, 0.10, 1.73), (-0.20, 0.18, 1.60)],
        [(0.04, -0.04, 1.74), (0.07, -0.14, 1.67), (0.05, -0.15, 1.56)],
        [(-0.04, -0.04, 1.74), (-0.07, -0.14, 1.67), (-0.05, -0.15, 1.56)],
    ]):
        hl = build_hair_lock(f"{name}_HairLock_{hi}", pts, mat=mat_hair, collection=col)
        _parent_to_bone_preserve_world(hl, arm_obj, "head")
        hair_objs.append(hl)

    # Parametric weapon anchored cleanly at hand.R!
    w_obj = None
    if weapon != "none":
        w_len = 1.12 if weapon == "katana" else 1.85
        w_obj = build_parametric_blade(f"{name}_{weapon}", length=w_len, curve_bend=0.07 if weapon == "katana" else 0.01, mat=mat_blade, collection=col)
        _parent_to_bone_preserve_world(w_obj, arm_obj, "hand.R")
        w_obj.location = (-0.31, -0.03, 0.87)
        w_obj.rotation_euler = (math.radians(-68), 0.0, 0.0)

    spring_tgts = attach_spring_bone_rig(arm_obj, collection=col)
    return {
        "name": name,
        "rig": arm_obj,
        "body": body_obj,
        "hair": hair_objs,
        "weapon": w_obj,
        "spring_targets": spring_tgts,
    }


def apply_pose_preset(
    rig_obj: bpy.types.Object,
    pose_name: str,
    frame: int,
    library: Optional[dict] = None,
) -> None:
    lib = library or load_pose_library()
    pose = lib["poses"][pose_name]
    for bname, quat in pose.items():
        pb = rig_obj.pose.bones.get(bname)
        if pb is None:
            continue
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion((float(quat[0]), float(quat[1]), float(quat[2]), float(quat[3]))).normalized()
        pb.keyframe_insert("rotation_quaternion", frame=frame)


def apply_expression(
    body_obj: bpy.types.Object,
    expr_name: str,
    frame: int,
    library: Optional[dict] = None,
) -> None:
    if not body_obj.data.shape_keys:
        return
    lib = library or load_pose_library()
    expr = lib["expressions"].get(expr_name, {})
    for kb in body_obj.data.shape_keys.key_blocks:
        if kb.name == "Basis":
            continue
        kb.value = float(expr.get(kb.name, 0.0))
        kb.keyframe_insert("value", frame=frame)
