"""Main Character Forge pipeline: DNA JSON -> fully customized rigged .vrm + styled .blend."""
from __future__ import annotations

import math
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List
import bpy
import bmesh
from mathutils import Vector

from engine.assets.character_loader import _resolve_bone_map, read_vrm_metadata, _upgrade_material_to_anime_cel
from engine.core.blender_utils import get_or_create_collection, rgb
from engine.shaders.anime_npr import attach_inverted_hull_outline, build_ink_outline_mat, build_npr_cel_mat

from .character_qa import audit_character
from .collision_fit import measure_penetrations, push_outside_body, transfer_nearest_weights
from .dna_schema import load_character_dna
from .cloth_physics import add_cloth_physics, add_floor, body_proxy
from .garment import build_garment, resolve_style, slim_sleeves
from .ik_rig import add_ik_rig
from .skin_fix import bake_helper_weights
from .hair_and_gear import build_hooded_trench_coat, build_katana, build_serrated_dagger, build_spiky_anime_hair
from .shinobi_gear import (
    build_cheek_whiskers,
    build_forehead_headband,
    build_shinobi_tracksuit,
    build_sunburst_anime_hair,
)
from .texture_painter import paint_brows, paint_eye_iris, paint_solid_tee, recolor_cloth_preserving_detail, recolor_skin
from .vrm_exporter import export_custom_vrm


def _make_emissive_edge_mat(name: str, core_hex: str, strength: float = 3.2) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = rgb(core_hex)
    em.inputs["Strength"].default_value = strength
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return m


def _morph_face_sharp_jaw(face_obj: bpy.types.Object, jaw_taper: float, chin_drop: float, eye_narrow: float) -> None:
    """Sculpt a sleek anime male jawline, cleaner side-profile nose bridge & sharper eye line across all shape keys."""
    me = face_obj.data
    if not me.vertices:
        return
    zs = [v.co.z for v in me.vertices]
    zmin, zmax = min(zs), max(zs)
    h = max(0.05, zmax - zmin)
    z_jaw_top = zmin + h * 0.44
    z_eye_mid = zmin + h * 0.48
    z_eye_half = h * 0.08
    z_nose_bot = zmin + h * 0.24
    z_nose_top = zmin + h * 0.44

    deltas: List[Vector] = []
    for v in me.vertices:
        p = v.co
        dx, dy, dz = 0.0, 0.0, 0.0
        if p.z < z_jaw_top:
            t = max(0.0, min(1.0, (z_jaw_top - p.z) / (z_jaw_top - zmin)))
            # Smooth jawline taper (zero extreme V-triangle!)
            dx = p.x * (jaw_taper - 1.0) * (t ** 1.15)
            if abs(p.x) < 0.048:
                ct = (1.0 - abs(p.x) / 0.048) ** 1.4
                dz -= chin_drop * t * ct
                # Pull chin gently forward into a stronger balanced anime male profile
                dy -= chin_drop * 0.65 * t * ct
        # Refine side-profile nose bridge cleanly (slightly straighter/longer anime bridge, less button-nose pinch!)
        if p.y < -0.055 and abs(p.x) < 0.018 and z_nose_bot <= p.z <= z_nose_top:
            nt_z = (p.z - z_nose_bot) / max(1e-4, z_nose_top - z_nose_bot)
            nt_x = (1.0 - abs(p.x) / 0.018) ** 1.5
            # Pull bridge forward slightly at mid-height while keeping tip crisp
            dy -= 0.0048 * math.sin(nt_z * math.pi) * nt_x
        if p.y < -0.025 and abs(p.z - z_eye_mid) < z_eye_half:
            et = 1.0 - abs(p.z - z_eye_mid) / z_eye_half
            dz -= (p.z - z_eye_mid) * (1.0 - eye_narrow) * 0.35 * et
        deltas.append(Vector((dx, dy, dz)))

    if me.shape_keys and me.shape_keys.key_blocks:
        for kb in me.shape_keys.key_blocks:
            for i, d in enumerate(deltas):
                if d.length_squared > 0.0:
                    kb.data[i].co += d
    else:
        for i, d in enumerate(deltas):
            if d.length_squared > 0.0:
                me.vertices[i].co += d
    me.update()


def _remove_base_hair_polys(body_obj: bpy.types.Object) -> None:
    """Delete HairBack_00_HAIR polygons from Body so old long brown hair never clips under custom spiky hair."""
    hair_slot_idxs = {
        i for i, sl in enumerate(body_obj.material_slots)
        if sl.material and "hair" in sl.material.name.lower()
    }
    if not hair_slot_idxs:
        return
    bm = bmesh.new()
    bm.from_mesh(body_obj.data)
    del_faces = [f for f in bm.faces if f.material_index in hair_slot_idxs]
    if del_faces:
        bmesh.ops.delete(bm, geom=del_faces, context="FACES")
    bm.to_mesh(body_obj.data)
    bm.free()
    body_obj.data.update()


def _convert_legs_to_pants(
    body_obj: bpy.types.Object,
    pants_mat: bpy.types.Material,
    top_z: float,
    bottom_z: float,
) -> int:
    """Re-assign leg skin polygons inside [bottom_z, top_z] to slim dark trousers (zero z-fighting, exact skin weights!)."""
    skin_slot_idxs = {
        i for i, sl in enumerate(body_obj.material_slots)
        if sl.material and "skin" in sl.material.name.lower()
    }
    if not skin_slot_idxs:
        return 0
    bottom_slot_idxs = {
        i for i, sl in enumerate(body_obj.material_slots)
        if sl.material and "bottoms" in sl.material.name.lower()
    }
    body_obj.data.materials.append(pants_mat)
    pants_idx = len(body_obj.material_slots) - 1
    changed = 0
    # Reassign shorts + bare legs to seamless slim trousers AND smoothly tuck flared shorts hem!
    for pl in body_obj.data.polygons:
        if pl.material_index in bottom_slot_idxs:
            pl.material_index = pants_idx
            changed += 1
        elif pl.material_index in skin_slot_idxs:
            c = pl.center
            if bottom_z <= c.z <= top_z and abs(c.x) < 0.24:
                pl.material_index = pants_idx
                changed += 1
    # Taper outward shorts flare radially toward thigh axis so waist-to-ankle trousers read sleek & continuous!
    for v in body_obj.data.vertices:
        if 0.68 <= v.co.z <= 0.90 and abs(v.co.x) < 0.22:
            # Find closest leg center (+0.077 or -0.077)
            leg_x = 0.077 if v.co.x >= 0.0 else -0.077
            dx = v.co.x - leg_x
            if abs(dx) > 0.068:
                v.co.x = leg_x + dx * 0.78
            if v.co.z < 0.80 and abs(v.co.y) > 0.072:
                v.co.y *= 0.84
    body_obj.data.update()
    return changed


def _shade(hex_color: str, k: float = 0.65) -> str:
    h = hex_color.lstrip("#")
    return "#" + "".join(f"{int(int(h[i:i + 2], 16) * k):02x}" for i in (0, 2, 4))


def _trim_tee_under_coat(
    body_obj: bpy.types.Object,
    shoulder_x: float = 0.145,
    trim_back_and_sides: bool = False,
    hem_z: float = 0.90,
) -> int:
    """Remove baggy underlying tee polygons hidden beneath jacket sleeves, back, flanks & waist hem."""
    top_idxs = {
        i for i, sl in enumerate(body_obj.material_slots)
        if sl.material and "tops" in sl.material.name.lower()
    }
    if not top_idxs:
        return 0
    bm = bmesh.new()
    bm.from_mesh(body_obj.data)
    del_f = []
    for f in bm.faces:
        if f.material_index not in top_idxs:
            continue
        c = f.calc_center_median()
        if abs(c.x) > shoulder_x:
            del_f.append(f)
        elif trim_back_and_sides and (c.y > -0.015 or abs(c.x) > 0.072 or c.z < hem_z):
            del_f.append(f)
    n_del = len(del_f)
    if del_f:
        bmesh.ops.delete(bm, geom=del_f, context="FACES")
    bm.to_mesh(body_obj.data)
    bm.free()
    body_obj.data.update()
    return n_del


def _soften_face_cel_normals(face_obj: bpy.types.Object, mat: bpy.types.Material, light_dir: tuple[float, float, float]) -> None:
    """Upgrade face skin shader with softer cheek-wrap spherical normal blending so zero harsh diagonal nose notch appears!"""
    if not mat or not mat.use_nodes:
        return
    nt = mat.node_tree
    geom = next((n for n in nt.nodes if n.type == "NEW_GEOMETRY"), None)
    dot = next((n for n in nt.nodes if n.type == "VECT_MATH" and n.operation == "DOT_PRODUCT"), None)
    mr = next((n for n in nt.nodes if n.type == "MAP_RANGE"), None)
    if geom is None or dot is None:
        return
    # Blend surface normal softly toward forward head direction (classic Guilty Gear / ufotable clean anime face trick!)
    mix_n = nt.nodes.new("ShaderNodeMix")
    mix_n.data_type = "VECTOR"
    mix_n.inputs[0].default_value = 0.58
    nt.links.new(geom.outputs["Normal"], mix_n.inputs[4])
    mix_n.inputs[5].default_value = (0.0, -0.96, 0.24)
    nt.links.new(mix_n.outputs[1], dot.inputs[0])
    if mr is not None:
        mr.inputs["From Min"].default_value = -0.10
        mr.inputs["From Max"].default_value = 0.14


def build_custom_character(
    spec: str | Path | Dict[str, Any],
    *,
    root_dir: str | Path | None = None,
    export_vrm_path: str | Path | None = None,
    stylize_npr: bool = True,
    collection: bpy.types.Collection | None = None,
) -> Dict[str, Any]:
    """Build a fully customized anime character from a JSON DNA spec, optionally exporting a reusable .vrm 1.0."""
    dna = load_character_dna(spec)
    base_root = Path(root_dir) if root_dir else Path(__file__).resolve().parents[2]
    base_vrm = Path(dna["base_vrm"])
    if not base_vrm.is_absolute():
        base_vrm = base_root / base_vrm
    if not base_vrm.is_file():
        raise FileNotFoundError(base_vrm)

    cid = dna["id"]
    col = collection or get_or_create_collection(f"FORGE_{cid}")
    before = set(bpy.data.objects.keys())
    vrm_meta = read_vrm_metadata(base_vrm)

    with tempfile.NamedTemporaryFile(suffix=".glb", delete=False) as tf:
        tmp_glb = Path(tf.name)
    try:
        shutil.copyfile(base_vrm, tmp_glb)
        bpy.ops.import_scene.gltf(filepath=str(tmp_glb))
    finally:
        tmp_glb.unlink(missing_ok=True)

    added = [bpy.data.objects[k] for k in bpy.data.objects.keys() if k not in before]
    for ob in added:
        for old_c in list(ob.users_collection):
            old_c.objects.unlink(ob)
        col.objects.link(ob)

    arm = next((o for o in added if o.type == "ARMATURE"), None)
    if arm is None:
        raise RuntimeError("Base VRM contained no armature")

    # Remove glTF Icosphere helper mesh cleanly
    helpers = [o for o in added if o.type == "MESH" and not any(m.type == "ARMATURE" for m in o.modifiers) and (o.name.startswith("Icosphere") or o.parent is None)]
    helper_ids = {id(h) for h in helpers}
    added = [o for o in added if id(o) not in helper_ids]
    for h in helpers:
        bpy.data.objects.remove(h, do_unlink=True)

    meshes = [o for o in added if o.type == "MESH"]
    body_obj = next((m for m in meshes if "body" in m.name.lower()), None)
    face_obj = next((m for m in meshes if "face" in m.name.lower()), None)
    base_hair_obj = next((m for m in meshes if m.name.lower() == "hair"), None)

    bone_map = _resolve_bone_map(arm, vrm_meta)
    bake_helper_weights(meshes)
    pal = dna["palette"]
    hair_cfg = dna["hair"]
    outfit_cfg = dna["outfit"]
    face_cfg = dna["face_morph"]
    prop_cfg = dna["proportions"]
    wep_cfg = dna["weapon"]
    look_cfg = dna["lookdev"]

    # 1. Remove base hair when forging custom procedural hairstyle
    if hair_cfg.get("remove_base_hair", True):
        if base_hair_obj is not None:
            meshes = [m for m in meshes if id(m) != id(base_hair_obj)]
            added = [o for o in added if id(o) != id(base_hair_obj)]
            bpy.data.objects.remove(base_hair_obj, do_unlink=True)
        if body_obj is not None:
            _remove_base_hair_polys(body_obj)

    # 2. Repaint embedded 2K textures in-place (eyes, skin, tee, shoes, shorts!)
    for img in bpy.data.images:
        nm = img.name.lower()
        if "eyeiris" in nm:
            paint_eye_iris(img, pal["eye_primary_hex"], pal["eye_deep_hex"], pal["eye_glow_hex"], upper_shadow=0.34)
        elif "facebrow" in nm:
            paint_brows(img, pal["hair_hex"], darken=0.72)
        elif "face_00" in nm or "body_00" in nm:
            recolor_skin(img, pal["skin_hex"], reduce_blush=bool(face_cfg.get("reduce_blush", True)))
        elif "tops_" in nm:
            paint_solid_tee(img, pal["top_hex"])
        elif "bottoms_" in nm:
            recolor_cloth_preserving_detail(img, pal["pants_hex"])
        elif "shoes_" in nm:
            recolor_cloth_preserving_detail(img, pal["shoe_upper_hex"], accent_hex=pal["shoe_accent_hex"], bright_thresh=0.62)

    # 3. Sculpt sharp masculine/custom face morph (propagating across all 58 shape keys!)
    if face_obj is not None:
        _morph_face_sharp_jaw(
            face_obj,
            jaw_taper=float(face_cfg.get("jaw_taper", 0.88)),
            chin_drop=float(face_cfg.get("chin_drop", 0.010)),
            eye_narrow=float(face_cfg.get("eye_narrow", 0.78)),
        )
        if face_obj.data.shape_keys:
            kb = face_obj.data.shape_keys.key_blocks
            for ename, eval_ in face_cfg.get("default_expression", {}).items():
                if ename in kb:
                    kb[ename].value = float(eval_)

    # 4. Outfit & trousers routing
    outfit_style = outfit_cfg.get("style", "trench_coat")
    acc_cfg = dna.get("accessories", {})
    if outfit_style != "shinobi_tracksuit":
        pants_mat = build_npr_cel_mat(
            f"{cid}_Pants", pal["pants_hex"], pal["pants_shadow_hex"],
            rim_hex=pal["rim_hex"], rim_strength=0.32,
            light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0,
        )
        if outfit_cfg.get("full_length_pants", True) and body_obj is not None:
            _convert_legs_to_pants(
                body_obj, pants_mat,
                top_z=float(outfit_cfg.get("pants_top_z", 0.88)),
                bottom_z=float(outfit_cfg.get("pants_bottom_z", 0.085)),
            )

    # 5. Apply height/proportion scale on armature root
    hs = float(prop_cfg.get("height_scale", 1.0))
    arm.scale = (hs * float(prop_cfg.get("shoulder_width", 1.0)) * 0.94, hs * 0.96, hs)
    bpy.context.view_layer.update()

    # 6. Build custom procedural anime hair (`spiky_messy` or `spiky_sunburst`!)
    custom_objs: List[bpy.types.Object] = []
    fmin = fmax = None
    if face_obj is not None:
        f_verts = [v.co for v in face_obj.data.vertices]
        fmin = Vector((min(v.x for v in f_verts), min(v.y for v in f_verts), min(v.z for v in f_verts)))
        fmax = Vector((max(v.x for v in f_verts), max(v.y for v in f_verts), max(v.z for v in f_verts)))

    hstyle = hair_cfg.get("style", "spiky_messy")
    if hstyle != "none" and fmin is not None and fmax is not None:
        hair_mat = build_npr_cel_mat(
            f"{cid}_Hair", pal["hair_hex"], pal["hair_shadow_hex"],
            rim_hex=pal["hair_highlight_hex"], rim_strength=0.40,
            light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0,
            hair_wave=False, use_vertex_color=True, directional_rim=True,
        )
        if hstyle == "spiky_sunburst":
            hair_ob = build_sunburst_anime_hair(
                f"{cid}_Hair", arm, bone_map["head"], (fmin, fmax), hair_mat,
                spike_scale=float(hair_cfg.get("spike_scale", 1.0)),
                seed=int(hair_cfg.get("seed", 23)), col=col,
            )
        else:
            hair_ob = build_spiky_anime_hair(
                f"{cid}_SpikyHair", arm, bone_map["head"], (fmin, fmax), hair_mat,
                spike_scale=float(hair_cfg.get("spike_scale", 1.0)),
                seed=int(hair_cfg.get("seed", 7)), col=col,
            )
        custom_objs.append(hair_ob)

    # 6b. Modular accessories (forehead headband + UV-independent cheek whiskers!)
    ink_mat = build_ink_outline_mat(f"{cid}_Ink", pal["ink_hex"])
    if acc_cfg.get("headband") and fmin is not None and fmax is not None:
        m_hb_cloth = build_npr_cel_mat(f"{cid}_BandCloth", pal.get("band_hex", "#312d24"), "#16140f", rim_hex=pal["rim_hex"], rim_strength=0.22, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0)
        m_hb_metal = build_npr_cel_mat(f"{cid}_BandSteel", "#c6ccd6", "#646d7d", rim_hex="#eef6ff", rim_strength=0.55, spec_band=True, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0)
        custom_objs.append(build_forehead_headband(f"{cid}_Headband", arm, bone_map["head"], (fmin, fmax), m_hb_cloth, m_hb_metal, ink_mat, col=col))
    if acc_cfg.get("cheek_marks") and face_obj is not None:
        custom_objs.append(build_cheek_whiskers(f"{cid}_Whiskers", arm, bone_map["head"], face_obj, ink_mat, col=col))

    # 7. Outfit construction (`shinobi_tracksuit` OR `trench_coat`)
    collision_report = {}
    if outfit_style == "shinobi_tracksuit" and body_obj is not None:
        ts_mats = {
            "orange": build_npr_cel_mat(f"{cid}_Orange", pal.get("pants_hex", "#ee8a32"), pal.get("pants_shadow_hex", "#b05018"), rim_hex="#ffca88", rim_strength=0.35, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0),
            "black": build_npr_cel_mat(f"{cid}_Black", pal.get("coat_hex", "#2f2c24"), pal.get("coat_shadow_hex", "#161410"), rim_hex=pal["rim_hex"], rim_strength=0.25, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0),
            "metal": build_npr_cel_mat(f"{cid}_ZipMetal", "#d2d8e2", "#6e7688", rim_hex="#ffffff", rim_strength=0.45, spec_band=True, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0),
            "boot": build_npr_cel_mat(f"{cid}_Boot", pal.get("shoe_upper_hex", "#4a4334"), "#221e16", rim_hex=None, rim_strength=0.0, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0),
            "bandage": build_npr_cel_mat(f"{cid}_Bandage", "#eeece4", "#b2ae9e", rim_hex=None, rim_strength=0.0, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0),
        }
        ts_objs = build_shinobi_tracksuit(cid, arm, body_obj, bone_map, ts_mats, col=col)
        custom_objs.extend(ts_objs)
    # 7b. Data-driven garments (any mix of styles), each with cloth physics.
    specs = dna.get("garments")
    if specs is None and (outfit_style == "long_coat" or outfit_cfg.get("hooded_trench_coat")):
        specs = [{"type": "coat"}]
    garments = []
    if specs and body_obj is not None:
        slim_sleeves(body_obj, arm, bone_map)
        for n, spec in enumerate(specs):
            style = resolve_style(spec)
            mat = build_npr_cel_mat(
                f"{cid}_Cloth{n}", style["color_hex"] or pal["coat_hex"],
                _shade(style["color_hex"]) if style["color_hex"] else pal["coat_shadow_hex"],
                rim_hex=pal["rim_hex"], rim_strength=0.3, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0)
            garments.append(build_garment(f"{cid}_Garment{n}", arm, body_obj, bone_map, mat, col, style))
        if any(resolve_style(g)["sleeves"] >= 0.85 for g in specs):
            spine_z = arm.data.bones[bone_map["spine"]].head_local.z
            _trim_tee_under_coat(body_obj, shoulder_x=0.105, trim_back_and_sides=True, hem_z=spine_z - 0.014)  # flush with jacket hem!
        custom_objs.extend(garments)

    # 8. Build hero weapon (`serrated_dagger` or `katana`) bound cleanly to hand bone!
    if wep_cfg and wep_cfg.get("type") in ("serrated_dagger", "katana"):
        hand_key = "hand_R" if wep_cfg.get("hand", "R").upper() == "R" else "hand_L"
        m_core = build_npr_cel_mat(f"{cid}_BladeCore", wep_cfg["blade_core_hex"], "#1a040c", rim_hex="#ff7048", rim_strength=0.55, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0)
        m_edge = _make_emissive_edge_mat(f"{cid}_BladeGlow", wep_cfg["blade_edge_hex"], strength=3.4)
        m_guard = build_npr_cel_mat(f"{cid}_DaggerGold", wep_cfg["guard_hex"], "#7b5212", rim_hex="#fff0a0", rim_strength=0.65, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0)
        m_grip = build_npr_cel_mat(f"{cid}_DaggerGrip", wep_cfg["grip_hex"], "#241c18", rim_hex=None, rim_strength=0.0, light_dir=tuple(look_cfg["light_dir"]), ao_ink_dark=0.0)
        if wep_cfg["type"] == "katana":
            wep_ob = build_katana(
                f"{cid}_Katana", arm, bone_map[hand_key],
                (m_core, m_edge, m_guard, m_grip),
                length_m=float(wep_cfg.get("length_m", 0.96)),
                col=col,
            )
        else:
            wep_ob = build_serrated_dagger(
                f"{cid}_Dagger", arm, bone_map[hand_key],
                (m_core, m_edge, m_guard, m_grip),
                length_m=float(wep_cfg.get("length_m", 0.48)),
                col=col,
            )
        custom_objs.append(wep_ob)

    # 9. Export clean .vrm BEFORE adding Solidify ink shells (so exported .vrm stays ultra clean and lightweight!)
    all_char_meshes = meshes + custom_objs
    exported_vrm = None
    if export_vrm_path is not None:
        exported_vrm = export_custom_vrm(
            [arm] + all_char_meshes,
            bone_map,
            export_vrm_path,
            name=dna["name"],
            author=dna["author"],
            base_vrm=base_vrm,
        )

    # 10. Apply crisp AMEA NPR cel shaders + Camera-Ray-only ink outlines for Cycles/EEVEE rendering!
    seen_mats = set()
    for mo in meshes:
        if stylize_npr:
            for slot in mo.material_slots:
                m = slot.material
                if m and m.name not in seen_mats and not m.name.startswith(f"{cid}_"):
                    seen_mats.add(m.name)
                    _upgrade_material_to_anime_cel(
                        m,
                        light_dir=tuple(look_cfg["light_dir"]),
                        rim_hex=pal["rim_hex"],
                    )
                    if "face_00_skin" in m.name.lower() and face_obj is not None:
                        _soften_face_cel_normals(face_obj, m, tuple(look_cfg["light_dir"]))
        attach_inverted_hull_outline(mo, ink_mat, thickness=float(look_cfg.get("outline_thickness", 0.0020)))

    for co in custom_objs:
        if "whiskers" in co.name.lower():
            continue  # Whisker strips are already solid ink!
        is_hair_co = "hair" in co.name.lower()
        is_garment_co = "garment" in co.name.lower()
        thick = float(look_cfg.get("outline_thickness", 0.0020)) * (0.62 if (is_hair_co or is_garment_co) else 0.90)
        attach_inverted_hull_outline(co, ink_mat, thickness=thick)

    if dna.get("cloth_physics", True):
        if garments:
            proxy = body_proxy(arm, body_obj, bone_map, col)
            for g in garments:
                add_cloth_physics(g, proxy)
            add_floor(col)

    if dna.get("rig", {}).get("ik", True):
        add_ik_rig(arm, bone_map)

    bpy.context.view_layer.update()
    outer_g = [co for co in custom_objs if "trenchcoat" in co.name.lower()]
    qa_report = audit_character(
        all_char_meshes, arm, bone_map,
        body_obj=body_obj, outer_garments=outer_g, vrm_path=exported_vrm,
    )
    return {
        "id": cid,
        "dna": dna,
        "collection": col,
        "armature": arm,
        "meshes": all_char_meshes,
        "custom_objects": custom_objs,
        "garments": garments,
        "bone_map": bone_map,
        "collision_report": collision_report,
        "qa_report": qa_report,
        "exported_vrm": str(exported_vrm) if exported_vrm else None,
    }
