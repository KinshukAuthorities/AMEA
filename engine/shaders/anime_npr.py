"""ArcSys / Dragon Ball Super-style NPR cel shading, inverted-hull ink outlines, spherical face normals & flaming auras.

Works identically in BOTH Cycles GPU (analytic N·L vector math — zero muddy PBR!) and EEVEE.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Optional, Sequence, Tuple
import bpy
import numpy as np

from engine.core.blender_utils import NT, new_mat, rgb


def build_ink_outline_mat(name: str = "Mat_Anime_Ink", color_hex: str = "#160a14") -> bpy.types.Material:
    """Backface-culled colored ink material visible ONLY to Camera Rays (never blocks AO or shadows!)."""
    m, t = new_mat(name)
    m.use_backface_culling = True
    geom = t.n("ShaderNodeNewGeometry")
    lp = t.n("ShaderNodeLightPath")
    # Ink ONLY on frontface of flipped shell AND only for Camera Rays!
    is_front = t.math("SUBTRACT", 1.0, geom.outputs["Backfacing"])
    show_ink = t.math("MULTIPLY", is_front, lp.outputs["Is Camera Ray"])
    tr = t.n("ShaderNodeBsdfTransparent")
    em = t.n("ShaderNodeEmission", Color=rgb(color_hex), Strength=1.0)
    mx = t.n("ShaderNodeMixShader")
    t.set(mx, 0, show_ink)
    t.link(tr.outputs["BSDF"], mx.inputs[1])
    t.link(em.outputs["Emission"], mx.inputs[2])
    t.link(mx.outputs["Shader"], t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def attach_inverted_hull_outline(
    obj: bpy.types.Object,
    ink_mat: bpy.types.Material,
    *,
    thickness: float = 0.0045,
) -> bpy.types.Modifier:
    """Attach crisp variable-silhouette inverted-hull anime outline (Cycles + EEVEE compatible!)."""
    if ink_mat.name not in [m.name for m in obj.data.materials if m]:
        obj.data.materials.append(ink_mat)
    mat_idx = len(obj.data.materials) - 1
    mod = obj.modifiers.get("AnimeInk") or obj.modifiers.new("AnimeInk", "SOLIDIFY")
    mod.thickness = float(thickness)
    mod.offset = 1.0
    mod.use_even_offset = False
    mod.thickness_clamp = 1.5
    mod.use_flip_normals = True
    mod.use_rim = False
    mod.use_quality_normals = True
    mod.material_offset = mat_idx
    return mod


def apply_spherical_face_normals(mesh_obj: bpy.types.Object, center_local: Sequence[float] = (0.0, 0.015, 0.115)) -> None:
    """Override vertex loop normals radially from head center (ArcSys/Genshin clean 2D anime shadow terminator!)."""
    me = mesh_obj.data
    cx, cy, cz = [float(v) for v in center_local]
    norms = []
    for poly in me.polygons:
        poly.use_smooth = True
        for li in poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            dx, dy, dz = co.x - cx, co.y - cy, co.z - cz
            ln = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
            norms.append((dx / ln, dy / ln, dz / ln))
    if hasattr(me, "normals_split_custom_set") and norms:
        try:
            me.normals_split_custom_set(norms)
        except Exception:
            pass


def build_npr_cel_mat(
    name: str,
    base_hex: str,
    shadow_hex: str,
    *,
    rim_hex: Optional[str] = "#b8f2ff",
    rim_strength: float = 0.85,
    rim_pos: float = 0.72,
    light_dir: Sequence[float] = (-0.55, -0.58, 0.60),
    shadow_threshold: float = 0.12,
    feather: float = 0.016,
    ao_ink_dark: float = 0.35,
    ao_dist: float = 0.18,
    spec_band: bool = False,
    hair_wave: bool = False,
    use_vertex_color: bool = False,
    vertex_color_name: str = "AO_Grad",
    directional_rim: bool = True,
) -> bpy.types.Material:
    """Pure Cycles+EEVEE analytic anime cel shader v2 (vertex-color gradients + directional rim + crisp ink creases!)."""
    m, t = new_mat(name)
    geom = t.n("ShaderNodeNewGeometry")
    ld = np.asarray(light_dir, dtype=np.float64)
    ld = ld / max(float(np.linalg.norm(ld)), 1e-8)

    ndotl = t.vmath("DOT_PRODUCT", geom.outputs["Normal"], tuple(float(x) for x in ld))
    nl01 = t.maprange(ndotl, -1.0, 1.0, 0.0, 1.0, smooth=False)

    th01 = 0.5 + shadow_threshold * 0.5
    fe = max(0.004, float(feather))
    stops = [
        (max(0.02, th01 - fe), rgb(shadow_hex)),
        (min(0.96, th01 + fe), rgb(base_hex)),
    ]
    if spec_band:
        hi = rgb(base_hex)
        stops.append((0.83, hi))
        stops.append((0.86, (min(1.0, hi[0] * 1.38 + 0.22), min(1.0, hi[1] * 1.38 + 0.22), min(1.0, hi[2] * 1.38 + 0.22), 1.0)))
    cel_col = t.ramp(nl01, stops)

    # Multiply baked root-to-tip hair / inner-lining coat gradient cleanly into cel color!
    if use_vertex_color:
        attr = t.n("ShaderNodeAttribute", {"attribute_name": vertex_color_name})
        cel_col = t.mix(1.0, cel_col, attr.outputs["Color"], blend="MULTIPLY")

    # Crisp anime muscle/cloth crease ink via Geometry Pointiness (zero conflict with Solidify ink shells!)
    if ao_ink_dark > 0.01:
        pt_step = t.maprange(geom.outputs["Pointiness"], 0.455, 0.488, 0.0, 1.0, smooth=False)
        ink_col = (rgb(shadow_hex)[0] * (1.0 - ao_ink_dark), rgb(shadow_hex)[1] * (1.0 - ao_ink_dark), rgb(shadow_hex)[2] * (1.0 - ao_ink_dark), 1.0)
        cel_col = t.mix(pt_step, ink_col, cel_col)

    # Anisotropic horizontal anime hair highlight ("angel ring")
    if hair_wave:
        sep_n = t.n("ShaderNodeSeparateXYZ")
        t.set(sep_n, 0, geom.outputs["Normal"])
        wv = t.n("ShaderNodeTexWave", {"wave_type": "BANDS", "bands_direction": "X"}, Vector=geom.outputs["Position"], Scale=14.0, Distortion=1.8)
        band_f = t.math("MULTIPLY_ADD", wv.outputs["Fac"], 0.12, sep_n.outputs["Z"])
        band_m = t.ramp(band_f, [(0.0, (0, 0, 0, 1)), (0.60, (0, 0, 0, 1)), (0.62, (0.95, 0.95, 0.95, 1)), (0.74, (0.95, 0.95, 0.95, 1)), (0.76, (0, 0, 0, 1))])
        hi_c = rgb(rim_hex or "#eef6ff")
        cel_col = t.mix(band_m, cel_col, hi_c)

    # Sharp Fresnel rim light gated toward opposite/back silhouette edge (never wraps front face like plastic!)
    if rim_hex and rim_strength > 0.01:
        lw = t.n("ShaderNodeLayerWeight", Blend=0.34)
        rim_m = t.maprange(lw.outputs["Facing"], rim_pos, min(0.98, rim_pos + 0.05), 0.0, rim_strength, smooth=False)
        if directional_rim:
            rim_d = t.vmath("DOT_PRODUCT", geom.outputs["Normal"], (float(-ld[0]), float(ld[1] * 0.20), float(max(0.35, ld[2]))))
            rim_gate = t.maprange(rim_d, -0.05, 0.30, 0.0, 1.0, smooth=True)
            rim_m = t.math("MULTIPLY", rim_m, rim_gate)
        cel_col = t.mix(rim_m, cel_col, rgb(rim_hex), blend="ADD")

    em = t.n("ShaderNodeEmission", Color=cel_col, Strength=1.0)
    t.link(em.outputs["Emission"], t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def build_npr_face_mat(
    name: str,
    face_col_png: Path,
    face_emit_png: Path,
    skin_hex: str,
    shadow_hex: str,
    *,
    light_dir: Sequence[float] = (-0.55, -0.58, 0.60),
    rim_hex: str = "#b8f2ff",
) -> bpy.types.Material:
    """Cel-shaded anime face blending opaque painted eyes/brows/mouth with edited spherical normals."""
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    sep = t.n("ShaderNodeSeparateXYZ")
    t.set(sep, 0, tc)
    uu = t.maprange(sep.outputs["X"], -0.106, 0.106, 0.0, 1.0, smooth=False)
    vv = t.maprange(sep.outputs["Z"], 0.005, 0.215, 0.0, 1.0, smooth=False)
    cmb = t.n("ShaderNodeCombineXYZ")
    t.set(cmb, 0, uu)
    t.set(cmb, 1, vv)
    tx_c = t.n("ShaderNodeTexImage")
    tx_c.image = bpy.data.images.load(str(face_col_png), check_existing=False)
    tx_c.extension = "EXTEND"
    t.set(tx_c, "Vector", cmb.outputs[0])
    tx_e = t.n("ShaderNodeTexImage")
    tx_e.image = bpy.data.images.load(str(face_emit_png), check_existing=False)
    tx_e.extension = "EXTEND"
    t.set(tx_e, "Vector", cmb.outputs[0])

    front_m = t.maprange(sep.outputs["Y"], -0.015, -0.045, 0.0, 1.0, smooth=True)
    geom = t.n("ShaderNodeNewGeometry")
    ld = np.asarray(light_dir, dtype=np.float64)
    ld = ld / max(float(np.linalg.norm(ld)), 1e-8)
    nl01 = t.maprange(t.vmath("DOT_PRODUCT", geom.outputs["Normal"], tuple(float(x) for x in ld)), -1.0, 1.0, 0.0, 1.0, smooth=False)
    sh_fac = t.maprange(nl01, 0.48, 0.51, 0.0, 1.0, smooth=False)
    # Apply warm cel shadow ONLY to skin, keeping painted eye ink/sclera/iris crisp!
    base_skin = t.mix(sh_fac, rgb(shadow_hex), rgb(skin_hex))
    face_lit = t.mix(sh_fac, t.mix(0.45, tx_c.outputs["Color"], rgb(shadow_hex), blend="MULTIPLY"), tx_c.outputs["Color"])
    col = t.mix(front_m, base_skin, face_lit)

    lw = t.n("ShaderNodeLayerWeight", Blend=0.36)
    rim_m = t.maprange(lw.outputs["Facing"], 0.74, 0.785, 0.0, 0.65, smooth=False)
    col = t.mix(rim_m, col, rgb(rim_hex), blend="ADD")

    em_strength = t.math("ADD", 1.0, t.math("MULTIPLY", t.math("MULTIPLY", tx_e.outputs["Color"], front_m), 1.6))
    em = t.n("ShaderNodeEmission", Color=col, Strength=em_strength)
    t.link(em.outputs["Emission"], t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def build_flaming_aura_mat(
    name: str,
    inner_hex: str = "#ffffff",
    mid_hex: str = "#22d8ff",
    outer_hex: str = "#1a52ff",
    *,
    strength: float = 12.0,
) -> Tuple[bpy.types.Material, bpy.types.Node]:
    """DBS/Ufotable upward-licking anime ki/flame aura shader with animatable Time node!"""
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    sep = t.n("ShaderNodeSeparateXYZ")
    t.set(sep, 0, tc)
    time_nd = t.n("ShaderNodeValue")
    time_nd.name = "AuraTime"
    time_nd.outputs[0].default_value = 0.0

    # Scroll noise rapidly upward (+Z) with vertical flame stretching!
    z_shift = t.math("SUBTRACT", sep.outputs["Z"], t.math("MULTIPLY", time_nd.outputs[0], 3.2))
    v_str = t.n("ShaderNodeCombineXYZ")
    t.set(v_str, 0, t.math("MULTIPLY", sep.outputs["X"], 2.4))
    t.set(v_str, 1, t.math("MULTIPLY", sep.outputs["Y"], 2.4))
    t.set(v_str, 2, t.math("MULTIPLY", z_shift, 0.85))
    nz = t.noise(v_str.outputs[0], scale=2.6, detail=5.5, rough=0.65, dist=1.15).outputs[0]

    # Soft upward-licking DBS/JJK flame aura framing the fighter silhouette (clean center!)
    geom = t.n("ShaderNodeNewGeometry")
    sep_n = t.n("ShaderNodeSeparateXYZ")
    t.set(sep_n, 0, geom.outputs["Normal"])
    vert_wall = t.maprange(t.math("ABSOLUTE", sep_n.outputs["Z"]), 0.78, 0.25, 0.0, 1.0, smooth=True)
    lw = t.n("ShaderNodeLayerWeight", Blend=0.45)
    h_bot = t.maprange(sep.outputs["Z"], 0.08, 0.45, 0.0, 1.0, smooth=True)
    h_top = t.maprange(sep.outputs["Z"], 1.15, 2.30, 1.0, 0.0, smooth=True)
    h_env = t.math("MULTIPLY", t.math("MULTIPLY", h_bot, h_top), vert_wall)
    edge_bias = t.math("POWER", lw.outputs["Facing"], 1.65)
    flames = t.math("MULTIPLY", t.math("ADD", t.math("MULTIPLY", nz, 0.95), t.math("MULTIPLY", edge_bias, 1.0)), h_env)
    alpha = t.maprange(flames, 0.56, 0.70, 0.0, 0.85, smooth=False)
    col = t.ramp(flames, [
        (0.54, rgb(outer_hex)),
        (0.74, rgb(mid_hex)),
        (0.94, rgb(inner_hex)),
    ])
    tr = t.n("ShaderNodeBsdfTransparent")
    em = t.n("ShaderNodeEmission", Color=col, Strength=float(strength))
    mx = t.n("ShaderNodeMixShader")
    t.set(mx, 0, alpha)
    t.link(tr.outputs["BSDF"], mx.inputs[1])
    t.link(em.outputs["Emission"], mx.inputs[2])
    t.link(mx.outputs["Shader"], t.n("ShaderNodeOutputMaterial").inputs[0])
    return m, time_nd
