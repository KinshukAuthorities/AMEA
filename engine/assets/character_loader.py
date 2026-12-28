"""Universal rigged anime character loader (.vrm, .glb, .gltf, .fbx, .blend) + AMEA NPR stylizer.

Imports real artist-sculpted humanoid geometry (5-finger hands, layered hair cards, painted 2K UV textures,
blend shapes, full humanoid armature) natively in Blender 5.2+ — zero AI video models!
"""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
try:
    import bpy
except ImportError:  # Allow pure-Python metadata reads outside Blender
    bpy = None  # type: ignore[assignment]

if bpy is not None:
    from engine.core.blender_utils import get_or_create_collection, rgb
    from engine.shaders.anime_npr import attach_inverted_hull_outline, build_ink_outline_mat

# Unified bone alias lookup supporting VRM 0/1, VRoid, Mixamo, Rigify & MakeHuman!
BONE_ALIASES: Dict[str, Tuple[str, ...]] = {
    "hips": ("J_Bip_C_Hips", "hips", "Hips", "mixamorig:Hips", "pelvis", "root"),
    "spine": ("J_Bip_C_Spine", "spine", "Spine", "mixamorig:Spine"),
    "chest": ("J_Bip_C_Chest", "chest", "Chest", "mixamorig:Spine1", "J_Bip_C_UpperChest"),
    "neck": ("J_Bip_C_Neck", "neck", "Neck", "mixamorig:Neck"),
    "head": ("J_Bip_C_Head", "head", "Head", "mixamorig:Head"),
    "shoulder_L": ("J_Bip_L_Shoulder", "leftShoulder", "LeftShoulder", "mixamorig:LeftShoulder"),
    "upper_arm_L": ("J_Bip_L_UpperArm", "leftUpperArm", "LeftUpperArm", "mixamorig:LeftArm"),
    "lower_arm_L": ("J_Bip_L_LowerArm", "leftLowerArm", "LeftForeArm", "mixamorig:LeftForeArm"),
    "hand_L": ("J_Bip_L_Hand", "leftHand", "LeftHand", "mixamorig:LeftHand"),
    "shoulder_R": ("J_Bip_R_Shoulder", "rightShoulder", "RightShoulder", "mixamorig:RightShoulder"),
    "upper_arm_R": ("J_Bip_R_UpperArm", "rightUpperArm", "RightUpperArm", "mixamorig:RightArm"),
    "lower_arm_R": ("J_Bip_R_LowerArm", "rightLowerArm", "RightForeArm", "mixamorig:RightForeArm"),
    "hand_R": ("J_Bip_R_Hand", "rightHand", "RightHand", "mixamorig:RightHand"),
    "upper_leg_L": ("J_Bip_L_UpperLeg", "leftUpperLeg", "LeftUpLeg", "mixamorig:LeftUpLeg"),
    "lower_leg_L": ("J_Bip_L_LowerLeg", "leftLowerLeg", "LeftLeg", "mixamorig:LeftLeg"),
    "foot_L": ("J_Bip_L_Foot", "leftFoot", "LeftFoot", "mixamorig:LeftFoot"),
    "upper_leg_R": ("J_Bip_R_UpperLeg", "rightUpperLeg", "RightUpLeg", "mixamorig:RightUpLeg"),
    "lower_leg_R": ("J_Bip_R_LowerLeg", "rightLowerLeg", "RightLeg", "mixamorig:RightLeg"),
    "foot_R": ("J_Bip_R_Foot", "rightFoot", "RightFoot", "mixamorig:RightFoot"),
}


def read_vrm_metadata(vrm_path: str | Path) -> dict:
    """Parse VRM 1.0 or 0.x metadata & humanoid bone map straight from binary GLB header (no Blender needed)."""
    b = Path(vrm_path).read_bytes()
    if b[:4] != b"glTF":
        return {}
    clen, _ = struct.unpack_from("<II", b, 12)
    g = json.loads(b[20:20 + clen])
    ext = g.get("extensions", {})
    if "VRMC_vrm" in ext:
        v = ext["VRMC_vrm"]
        return {"spec": "1.0", "meta": v.get("meta", {}), "humanBones": v.get("humanoid", {}).get("humanBones", {}), "nodes": g.get("nodes", [])}
    if "VRM" in ext:
        v = ext["VRM"]
        return {"spec": "0.x", "meta": v.get("meta", {}), "humanBones": {hb["bone"]: {"node": hb["node"]} for hb in v.get("humanoid", {}).get("humanBones", [])}, "nodes": g.get("nodes", [])}
    return {}


def _resolve_bone_map(armature_obj, vrm_meta: dict) -> Dict[str, str]:
    bones = set(armature_obj.data.bones.keys())
    mapping: Dict[str, str] = {}
    # 1. Exact VRM humanoid mapping (highest fidelity!)
    nodes = vrm_meta.get("nodes", [])
    hb = vrm_meta.get("humanBones", {})
    vrm_key_map = {
        "hips": "hips", "spine": "spine", "chest": "chest", "neck": "neck", "head": "head",
        "leftShoulder": "shoulder_L", "leftUpperArm": "upper_arm_L", "leftLowerArm": "lower_arm_L", "leftHand": "hand_L",
        "rightShoulder": "shoulder_R", "rightUpperArm": "upper_arm_R", "rightLowerArm": "lower_arm_R", "rightHand": "hand_R",
        "leftUpperLeg": "upper_leg_L", "leftLowerLeg": "lower_leg_L", "leftFoot": "foot_L",
        "rightUpperLeg": "upper_leg_R", "rightLowerLeg": "lower_leg_R", "rightFoot": "foot_R",
    }
    for v_k, a_k in vrm_key_map.items():
        if v_k in hb and "node" in hb[v_k]:
            idx = hb[v_k]["node"]
            if 0 <= idx < len(nodes):
                nm = nodes[idx].get("name")
                if nm in bones:
                    mapping[a_k] = nm
    # 2. Fallback alias matching (Mixamo, Rigify, generic names)
    for canon, aliases in BONE_ALIASES.items():
        if canon in mapping:
            continue
        for al in aliases:
            if al in bones:
                mapping[canon] = al
                break
    return mapping


def _upgrade_material_to_anime_cel(mat: bpy.types.Material, light_dir: Sequence[float], rim_hex: str, shadow_tint_hex: str = "#7b729c") -> None:
    """Convert imported glTF/VRM Principled BSDF OR KHR_materials_unlit (MToon) material into crisp Cycles+EEVEE anime cel.

    Preserves the character's original 2K painted textures and any alpha cutouts!
    """
    if not mat or not mat.use_nodes or not mat.node_tree:
        return
    nt = mat.node_tree
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    if out is None:
        return
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    unlit_em = next((n for n in nt.nodes if n.type == "EMISSION"), None)

    base_src = None
    base_val = (1.0, 1.0, 1.0, 1.0)
    alpha_src = None
    if bsdf is not None:
        base_inp = bsdf.inputs["Base Color"]
        alpha_inp = bsdf.inputs["Alpha"]
        base_src = base_inp.links[0].from_socket if base_inp.is_linked else None
        base_val = tuple(base_inp.default_value)
        alpha_src = alpha_inp.links[0].from_socket if alpha_inp.is_linked else None
    elif unlit_em is not None:
        col_inp = unlit_em.inputs["Color"]
        base_src = col_inp.links[0].from_socket if col_inp.is_linked else None
        base_val = tuple(col_inp.default_value)
        # Check if any TEX_IMAGE node's Alpha socket is already wired (e.g., cutout hair/lace/eyeliner)
        for lk in nt.links:
            if lk.from_node.type == "TEX_IMAGE" and lk.from_socket.name == "Alpha":
                alpha_src = lk.from_socket
                break
    else:
        return

    lname = mat.name.lower()
    is_eye_or_emissive = any(k in lname for k in ("eye", "iris", "highlight"))
    is_eyeline_or_brow = any(k in lname for k in ("eyeline", "brow", "lash", "mouth"))
    is_hair = "hair" in lname
    is_face = "face" in lname and not is_eyeline_or_brow
    is_skin = is_face or "skin" in lname
    is_cloth = "cloth" in lname or "top" in lname or "bottom" in lname or "shoe" in lname

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    ln = (light_dir[0] ** 2 + light_dir[1] ** 2 + light_dir[2] ** 2) ** 0.5 or 1.0
    lvec = (light_dir[0] / ln, light_dir[1] / ln, light_dir[2] / ln)
    dot.inputs[1].default_value = lvec
    nt.links.new(geom.outputs["Normal"], dot.inputs[0])

    # Crisp 2-tone cel lighting factor with distinct anime terminator (keeps face gentle, body/clothes dramatic!)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.interpolation_type = "LINEAR"
    if is_eye_or_emissive or is_eyeline_or_brow:
        mr.inputs["From Min"].default_value = -1.0
        mr.inputs["From Max"].default_value = -0.95
    elif is_face:
        mr.inputs["From Min"].default_value = 0.02
        mr.inputs["From Max"].default_value = 0.14
    elif is_hair:
        mr.inputs["From Min"].default_value = 0.08
        mr.inputs["From Max"].default_value = 0.18
    else:
        mr.inputs["From Min"].default_value = 0.14
        mr.inputs["From Max"].default_value = 0.24
    nt.links.new(dot.outputs["Value"], mr.inputs["Value"])

    # Multiply painted base texture by chromatic anime shadow tint (preserves 2K hand-painted eyes/outfit/hair!)
    sh_mul = nt.nodes.new("ShaderNodeMix")
    sh_mul.data_type = "RGBA"
    sh_mul.blend_type = "MULTIPLY"
    if is_eye_or_emissive or is_eyeline_or_brow:
        sh_mul.inputs[0].default_value = 0.08
        sh_tint = "#c0b4cc"
    elif is_skin:
        sh_mul.inputs[0].default_value = 0.80
        sh_tint = "#de9b90"
    elif is_hair:
        sh_mul.inputs[0].default_value = 0.72
        sh_tint = "#6e5575"
    elif is_cloth:
        sh_mul.inputs[0].default_value = 0.88
        sh_tint = "#959bc8"
    else:
        sh_mul.inputs[0].default_value = 0.75
        sh_tint = shadow_tint_hex
    sh_mul.inputs[7].default_value = rgb(sh_tint)
    if base_src is not None:
        nt.links.new(base_src, sh_mul.inputs[6])
    else:
        sh_mul.inputs[6].default_value = base_val

    lit_mix = nt.nodes.new("ShaderNodeMix")
    lit_mix.data_type = "RGBA"
    nt.links.new(mr.outputs["Result"], lit_mix.inputs[0])
    nt.links.new(sh_mul.outputs[2], lit_mix.inputs[6])
    if base_src is not None:
        nt.links.new(base_src, lit_mix.inputs[7])
    else:
        lit_mix.inputs[7].default_value = base_val

    # Subtle anime hair sheen band ("angel ring") for authentic glossy cel hair
    cur_color_sock = lit_mix.outputs[2]
    if is_hair:
        hdot = nt.nodes.new("ShaderNodeVectorMath")
        hdot.operation = "DOT_PRODUCT"
        hdot.inputs[1].default_value = (-0.25, -0.58, 0.78)
        nt.links.new(geom.outputs["Normal"], hdot.inputs[0])
        hband = nt.nodes.new("ShaderNodeMapRange")
        hband.inputs["From Min"].default_value = 0.86
        hband.inputs["From Max"].default_value = 0.90
        hband.inputs["To Min"].default_value = 0.0
        hband.inputs["To Max"].default_value = 0.30
        nt.links.new(hdot.outputs["Value"], hband.inputs["Value"])
        h_add = nt.nodes.new("ShaderNodeMix")
        h_add.data_type = "RGBA"
        h_add.blend_type = "ADD"
        h_add.inputs[7].default_value = rgb("#f6cfa8")
        nt.links.new(hband.outputs["Result"], h_add.inputs[0])
        nt.links.new(cur_color_sock, h_add.inputs[6])
        cur_color_sock = h_add.outputs[2]

    # Directional grazing rim highlight on the shadow/back edge (anime key + cool backlight)
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.30
    rm = nt.nodes.new("ShaderNodeMapRange")
    rm.inputs["From Min"].default_value = 0.74
    rm.inputs["From Max"].default_value = 0.80
    rm.inputs["To Min"].default_value = 0.0
    rm.inputs["To Max"].default_value = 0.0 if (is_eye_or_emissive or is_eyeline_or_brow) else (0.28 if is_skin else (0.62 if is_hair else 0.48))
    nt.links.new(lw.outputs["Facing"], rm.inputs["Value"])

    rim_dir = nt.nodes.new("ShaderNodeVectorMath")
    rim_dir.operation = "DOT_PRODUCT"
    rim_dir.inputs[1].default_value = (-lvec[0], lvec[1] * 0.20, max(0.38, lvec[2]))
    nt.links.new(geom.outputs["Normal"], rim_dir.inputs[0])
    rim_gate = nt.nodes.new("ShaderNodeMapRange")
    rim_gate.inputs["From Min"].default_value = -0.05
    rim_gate.inputs["From Max"].default_value = 0.28
    nt.links.new(rim_dir.outputs["Value"], rim_gate.inputs["Value"])
    rim_fac = nt.nodes.new("ShaderNodeMath")
    rim_fac.operation = "MULTIPLY"
    nt.links.new(rm.outputs["Result"], rim_fac.inputs[0])
    nt.links.new(rim_gate.outputs["Result"], rim_fac.inputs[1])

    rim_add = nt.nodes.new("ShaderNodeMix")
    rim_add.data_type = "RGBA"
    rim_add.blend_type = "ADD"
    rim_add.inputs[7].default_value = rgb(rim_hex)
    nt.links.new(rim_fac.outputs["Value"], rim_add.inputs[0])
    nt.links.new(cur_color_sock, rim_add.inputs[6])

    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = (
        1.06 if is_eye_or_emissive else (0.88 if is_skin else (0.90 if is_cloth else 0.94))
    )
    nt.links.new(rim_add.outputs[2], em.inputs["Color"])

    # Camera-ray-only transparency prevents unlit/emission shells from polluting indirect light or shadows
    lp = nt.nodes.new("ShaderNodeLightPath")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    if alpha_src is not None:
        # Preserve crisp alpha cutout for anime hair cards, lashes, ribbons & lace!
        a_cut = nt.nodes.new("ShaderNodeMath")
        a_cut.operation = "GREATER_THAN"
        a_cut.inputs[1].default_value = 0.38
        nt.links.new(alpha_src, a_cut.inputs[0])
        cam_vis = nt.nodes.new("ShaderNodeMath")
        cam_vis.operation = "MULTIPLY"
        nt.links.new(a_cut.outputs["Value"], cam_vis.inputs[0])
        nt.links.new(lp.outputs["Is Camera Ray"], cam_vis.inputs[1])
        mx = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(cam_vis.outputs["Value"], mx.inputs[0])
        nt.links.new(tr.outputs["BSDF"], mx.inputs[1])
        nt.links.new(em.outputs["Emission"], mx.inputs[2])
        nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])
    else:
        mx = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(lp.outputs["Is Camera Ray"], mx.inputs[0])
        nt.links.new(tr.outputs["BSDF"], mx.inputs[1])
        nt.links.new(em.outputs["Emission"], mx.inputs[2])
        nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])


def load_anime_character(
    model_path: str | Path,
    *,
    name: str = "Hero",
    location: Sequence[float] = (0.0, 0.0, 0.0),
    rotation_z_deg: float = 0.0,
    stylize_npr: bool = True,
    add_outline: bool = True,
    outline_thickness: float = 0.0028,
    outline_hex: str = "#1c0e1c",
    rim_hex: str = "#8ce4ff",
    light_dir: Sequence[float] = (-0.52, -0.62, 0.58),
    collection: Optional[bpy.types.Collection] = None,
) -> Dict[str, object]:
    """Import a real sculpted .vrm / .glb / .gltf / .fbx anime rig and apply AMEA cel/ink lookdev."""
    p = Path(model_path).resolve()
    if not p.is_file():
        raise FileNotFoundError(p)

    col = collection or get_or_create_collection(f"CHAR_{name}")
    before = set(bpy.data.objects.keys())
    ext = p.suffix.lower()
    vrm_meta = read_vrm_metadata(p) if ext in (".vrm", ".glb") else {}

    if ext in (".vrm", ".glb", ".gltf"):
        # Note: Blender 5.2 glTF importer rejects unknown '.vrm' extension unless passed via filepath safely or copied as .glb!
        if ext == ".vrm":
            import shutil, tempfile
            with tempfile.NamedTemporaryFile(suffix=".glb", delete=False) as tf:
                tmp_glb = Path(tf.name)
            try:
                shutil.copyfile(p, tmp_glb)
                bpy.ops.import_scene.gltf(filepath=str(tmp_glb))
            finally:
                tmp_glb.unlink(missing_ok=True)
        else:
            bpy.ops.import_scene.gltf(filepath=str(p))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(p))
    else:
        raise ValueError(f"Unsupported model extension: {ext}")

    added = [bpy.data.objects[k] for k in bpy.data.objects.keys() if k not in before]
    for ob in added:
        for old_c in list(ob.users_collection):
            old_c.objects.unlink(ob)
        col.objects.link(ob)

    arm = next((o for o in added if o.type == "ARMATURE"), None)
    all_meshes = [o for o in added if o.type == "MESH"]
    # Strip Blender glTF importer's unskinned bone-shape helper meshes (e.g. Icosphere at origin z=[-1,1]!)
    helper_meshes = []
    meshes = []
    for mo in all_meshes:
        is_skinned = any(m.type == "ARMATURE" for m in mo.modifiers) or (arm is not None and mo.parent == arm)
        if arm is not None and not is_skinned and (mo.name.startswith("Icosphere") or mo.parent is None):
            helper_meshes.append(mo)
        elif not mo.hide_render:
            meshes.append(mo)
    helper_ids = {id(ho) for ho in helper_meshes}
    added = [o for o in added if id(o) not in helper_ids]
    for ho in helper_meshes:
        bpy.data.objects.remove(ho, do_unlink=True)
    # Move root/armature cleanly to target location facing -Y
    top_objs = [o for o in added if o.parent is None]
    for o in top_objs:
        o.location = (float(location[0]), float(location[1]), float(location[2]))
        o.rotation_euler = (o.rotation_euler.x, o.rotation_euler.y, math.radians(rotation_z_deg))

    # Apply crisp cel shader + Camera-Ray-only ink outlines (preserving artist 2K painted textures!)
    ink_mat = build_ink_outline_mat(f"{name}_Ink", outline_hex) if add_outline else None
    seen_mats = set()
    for mo in meshes:
        if stylize_npr:
            for slot in mo.material_slots:
                m = slot.material
                if m and m.name not in seen_mats and (ink_mat is None or m.name != ink_mat.name):
                    seen_mats.add(m.name)
                    _upgrade_material_to_anime_cel(m, light_dir=light_dir, rim_hex=rim_hex)
        if ink_mat is not None and not any(tok in mo.name.lower() for tok in ("lash", "brow", "eyeline", "transparent", "glass", "shadow")):
            attach_inverted_hull_outline(mo, ink_mat, thickness=outline_thickness)

    bone_map = _resolve_bone_map(arm, vrm_meta) if arm else {}
    return {
        "name": name,
        "collection": col,
        "armature": arm,
        "meshes": meshes,
        "objects": added,
        "bone_map": bone_map,
        "vrm_meta": vrm_meta.get("meta", {}),
    }
