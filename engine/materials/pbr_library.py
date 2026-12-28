"""Anti-plastic procedural PBR material library for Cycles GPU & EEVEE (zero external textures).

Designed for Pixar/commercial tactile lookdev: multi-scale micro-bump, roughness breakup,
velvet sheen, warm subsurface scattering, AO crevice tinting, and clearcoat separation.
"""
from __future__ import annotations

from typing import Optional, Sequence, Tuple
import bpy

from engine.core.blender_utils import NT, new_mat, rgb


def _col(c: str | Sequence[float]) -> Tuple[float, float, float, float]:
    return rgb(c)


def _ao_tint(t: NT, base_col, dark_factor: float = 0.52, dist: float = 0.14):
    """Darken crevices subtly using Ambient Occlusion so sculptural folds read sharply."""
    ao = t.n("ShaderNodeAmbientOcclusion", {"samples": 8}, Distance=dist)
    ao_r = t.maprange(ao.outputs["AO"], 0.15, 0.95, dark_factor, 1.0)
    return t.mix(ao_r, (0.0, 0.0, 0.0, 1.0), base_col)


def clay_vinyl_mat(
    name: str,
    color: str | Sequence[float] = "#f0e7cf",
    *,
    rough: float = 0.52,
    sss: float = 0.12,
    coat: float = 0.08,
    clay_wobble: bool = True,
    sheen: float = 0.22,
    ao_dark: float = 0.72,
) -> bpy.types.Material:
    """Soft matte collectible vinyl / sculpted clay with warm SSS, velvet sheen & dual-scale wobble."""
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    b = t.n("ShaderNodeBsdfPrincipled")
    base = _col(color)
    if ao_dark < 0.99:
        base_sock = _ao_tint(t, base, dark_factor=ao_dark, dist=0.18)
        t.set(b, "Base Color", base_sock)
    else:
        t.set(b, "Base Color", base)

    if clay_wobble:
        r_val = max(rough, 0.50)
        low = t.noise(tc, scale=9.0, detail=2.0, rough=0.5).outputs[0]
        fine = t.noise(tc, scale=240.0, detail=3.0, rough=0.58).outputs[0]
        rv = t.maprange(t.noise(tc, scale=36.0, detail=2.0, rough=0.5).outputs[0], 0.28, 0.72, r_val - 0.07, r_val + 0.07)
        t.set(b, "Roughness", rv)
        t.set(b, "Sheen Weight", sheen)
        t.set(b, "Sheen Roughness", 0.45)
        t.set(b, "Sheen Tint", (1.0, 0.97, 0.93, 1.0))
        h = t.math("ADD", t.math("MULTIPLY", low, 0.85), t.math("MULTIPLY", fine, 0.15))
        t.set(b, "Normal", t.bump(h, distance=0.0012, strength=0.65))
    else:
        t.set(b, "Roughness", rough)
        fine = t.noise(tc, scale=180.0, detail=2.5, rough=0.55).outputs[0]
        t.set(b, "Normal", t.bump(fine, distance=0.00028, strength=0.45))

    t.set(b, "Subsurface Weight", sss)
    t.set(b, "Subsurface Scale", 0.032)
    t.set(b, "Subsurface Radius", (1.0, 0.80, 0.58))
    t.set(b, "Coat Weight", coat)
    t.set(b, "Coat Roughness", 0.28)
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def anodized_metal_mat(
    name: str,
    color: str | Sequence[float] = "#d8a452",
    *,
    rough: float = 0.26,
    aniso: float = 0.42,
    brush_scale: float = 85.0,
) -> bpy.types.Material:
    """Brushed satin brass / titanium / anodized metal with micro-streak roughness & crevice contrast."""
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    mp = t.n("ShaderNodeMapping")
    t.set(mp, "Vector", tc)
    mp.inputs["Scale"].default_value = (brush_scale, brush_scale * 0.14, brush_scale)
    streak = t.noise(mp.outputs[0], scale=4.0, detail=5.0, rough=0.62).outputs[0]
    fine = t.noise(tc, scale=220.0, detail=3.0, rough=0.55).outputs[0]
    b = t.n("ShaderNodeBsdfPrincipled")
    c_lin = _col(color)
    t.set(b, "Base Color", _ao_tint(t, c_lin, dark_factor=0.55, dist=0.22))
    t.set(b, "Metallic", 1.0)
    t.set(b, "Roughness", t.maprange(streak, 0.28, 0.72, max(0.08, rough - 0.10), min(0.65, rough + 0.14)))
    if "Anisotropic" in b.inputs:
        t.set(b, "Anisotropic", aniso)
    h = t.math("ADD", t.math("MULTIPLY", streak, 0.7), t.math("MULTIPLY", fine, 0.3))
    t.set(b, "Normal", t.bump(h, distance=0.0004, strength=0.42))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def yarn_cord_mat(
    name: str,
    color: str | Sequence[float] = "#e86424",
    *,
    secondary: Optional[str | Sequence[float]] = None,
    fiber_scale: float = 210.0,
) -> bpy.types.Material:
    """Tactile twisted fiber/yarn/rope shader: helical fiber bump, deep velvet sheen & warm bounce."""
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["UV"]
    oc = t.n("ShaderNodeTexCoord").outputs["Object"]
    c1 = _col(color)
    c2 = _col(secondary) if secondary else (c1[0] * 0.62, c1[1] * 0.56, c1[2] * 0.64, 1.0)
    wave = t.n("ShaderNodeTexWave", {"wave_type": "BANDS", "bands_direction": "DIAGONAL"}, Vector=tc, Scale=18.0, Distortion=3.2, Detail=3.0)
    fuzz = t.noise(oc, scale=fiber_scale, detail=6.0, rough=0.72).outputs[0]
    mix_f = t.math("ADD", t.math("MULTIPLY", wave.outputs["Fac"], 0.68), t.math("MULTIPLY", fuzz, 0.32))
    col_var = t.mix(t.maprange(mix_f, 0.25, 0.78), c2, c1)
    col_ao = _ao_tint(t, col_var, dark_factor=0.42, dist=0.14)

    b = t.n("ShaderNodeBsdfPrincipled")
    t.set(b, "Base Color", col_ao)
    t.set(b, "Roughness", t.maprange(fuzz, 0.2, 0.8, 0.76, 0.94))
    t.set(b, "Sheen Weight", 0.72)
    t.set(b, "Sheen Roughness", 0.38)
    t.set(b, "Sheen Tint", (min(1.0, c1[0] * 1.15 + 0.12), min(1.0, c1[1] * 1.15 + 0.12), min(1.0, c1[2] * 1.15 + 0.12), 1.0))
    t.set(b, "Subsurface Weight", 0.18)
    t.set(b, "Subsurface Scale", 0.015)
    t.set(b, "Normal", t.bump(mix_f, distance=0.0045, strength=0.88))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def cyclorama_mat(
    name: str = "Mat_Studio_Cyclorama",
    color: str | Sequence[float] = "#e8dfd0",
    *,
    rough: float = 0.88,
    grain_scale: float = 110.0,
) -> bpy.types.Material:
    """Fine studio paper / plaster sweep that holds soft gradients & crisp contact shadows."""
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    macro = t.noise(tc, scale=1.6, detail=2.0, rough=0.5).outputs[0]
    micro = t.noise(tc, scale=grain_scale, detail=4.0, rough=0.65).outputs[0]
    base = _col(color)
    darker = (base[0] * 0.90, base[1] * 0.88, base[2] * 0.86, 1.0)
    b = t.n("ShaderNodeBsdfPrincipled")
    t.set(b, "Base Color", t.mix(t.maprange(macro, 0.25, 0.75), darker, base))
    t.set(b, "Roughness", t.maprange(micro, 0.2, 0.8, rough - 0.05, min(0.98, rough + 0.05)))
    t.set(b, "Specular IOR Level", 0.22)
    t.set(b, "Normal", t.bump(micro, distance=0.0005, strength=0.35))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def wood_mat(
    name: str,
    dark: str | Sequence[float] = "#3a2414",
    mid: str | Sequence[float] = "#5a381e",
    light: str | Sequence[float] = "#7b4e2b",
    *,
    rough: float = 0.38,
    coat: float = 0.32,
) -> bpy.types.Material:
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    mp = t.n("ShaderNodeMapping")
    t.set(mp, "Vector", tc)
    mp.inputs["Scale"].default_value = (0.35, 3.8, 1.0)
    wv = t.n("ShaderNodeTexWave", {"wave_type": "BANDS"}, Vector=mp.outputs[0], Scale=3.2, Distortion=5.8, Detail=3.5)
    nz = t.noise(mp.outputs[0], scale=8.5, detail=6.0, rough=0.62).outputs[0]
    fac = t.math("ADD", t.math("MULTIPLY", wv.outputs["Fac"], 0.62), t.math("MULTIPLY", nz, 0.38))
    b = t.n("ShaderNodeBsdfPrincipled")
    t.set(b, "Base Color", t.ramp(fac, [(0.0, _col(dark)), (0.5, _col(mid)), (1.0, _col(light))]))
    t.set(b, "Roughness", t.maprange(fac, 0.0, 1.0, rough - 0.06, rough + 0.10))
    t.set(b, "Coat Weight", coat)
    t.set(b, "Coat Roughness", 0.14)
    t.set(b, "Normal", t.bump(fac, distance=0.001, strength=0.45))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def stoneware_mat(
    name: str,
    base: str | Sequence[float] = "#d8cab2",
    speck: str | Sequence[float] = "#5d4c3b",
) -> bpy.types.Material:
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    vo = t.voronoi(tc, scale=155.0)
    spk = t.maprange(vo.outputs["Distance"], 0.09, 0.02)
    nz = t.noise(tc, scale=85.0, detail=4.0, rough=0.6).outputs[0]
    b = t.n("ShaderNodeBsdfPrincipled")
    t.set(b, "Base Color", t.mix(t.math("MULTIPLY", spk, 0.78), _col(base), _col(speck)))
    t.set(b, "Roughness", t.maprange(nz, 0.25, 0.75, 0.62, 0.80))
    t.set(b, "Coat Weight", 0.15)
    t.set(b, "Coat Roughness", 0.32)
    t.set(b, "Normal", t.bump(nz, distance=0.0008, strength=0.5))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def terracotta_mat(name: str = "Mat_Terracotta") -> bpy.types.Material:
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    macro = t.noise(tc, scale=26.0, detail=3.0, rough=0.6).outputs[0]
    pores = t.noise(tc, scale=200.0, detail=4.0, rough=0.65).outputs[0]
    b = t.n("ShaderNodeBsdfPrincipled")
    t.set(b, "Base Color", _ao_tint(t, t.ramp(macro, [(0.25, _col("#944528")), (0.75, _col("#c66c42"))]), 0.58, 0.20))
    t.set(b, "Roughness", 0.86)
    t.set(b, "Sheen Weight", 0.22)
    t.set(b, "Normal", t.bump(pores, distance=0.0018, strength=0.72))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def botanical_leaf_mat(
    name: str = "Mat_Leaf_Studio",
    base: str | Sequence[float] = "#3d7a3b",
    tip: str | Sequence[float] = "#68a34c",
) -> bpy.types.Material:
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    nz = t.noise(tc, scale=18.0, detail=3.0, rough=0.55).outputs[0]
    b = t.n("ShaderNodeBsdfPrincipled")
    t.set(b, "Base Color", t.mix(t.maprange(nz, 0.28, 0.72), _col(base), _col(tip)))
    t.set(b, "Roughness", 0.42)
    t.set(b, "Subsurface Weight", 0.36)
    t.set(b, "Subsurface Scale", 0.025)
    t.set(b, "Subsurface Radius", (0.75, 1.0, 0.35))
    t.set(b, "Coat Weight", 0.22)
    t.set(b, "Coat Roughness", 0.28)
    t.set(b, "Normal", t.bump(t.noise(tc, scale=95.0, detail=3.0).outputs[0], distance=0.0005, strength=0.4))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def glass_visor_mat(
    name: str,
    glass_tint: str | Sequence[float] = "#080b18",
    led_color: str | Sequence[float] = "#48f0ff",
    *,
    image_seq_path: Optional[str] = None,
    frame_count: int = 120,
    bounds_xz: Tuple[float, float, float, float] = (-0.172, 0.172, 0.02, 0.244),
    emission_strength: float = 9.5,
) -> bpy.types.Material:
    """Glossy obsidian visor glass with clearcoat reflections + optional animated dot-matrix LED screen."""
    m, t = new_mat(name)
    b = t.n("ShaderNodeBsdfPrincipled")
    t.set(b, "Base Color", _col(glass_tint))
    t.set(b, "Roughness", 0.11)
    t.set(b, "Specular IOR Level", 0.45)
    t.set(b, "Coat Weight", 0.65)
    t.set(b, "Coat Roughness", 0.04)

    if image_seq_path is not None:
        tc = t.n("ShaderNodeTexCoord").outputs["Object"]
        sep = t.n("ShaderNodeSeparateXYZ")
        t.set(sep, 0, tc)
        x0, x1, z0, z1 = bounds_xz
        uu = t.maprange(sep.outputs["X"], x0, x1, 0.0, 1.0, smooth=False)
        vv = t.maprange(sep.outputs["Z"], z0, z1, 0.0, 1.0, smooth=False)
        cmb = t.n("ShaderNodeCombineXYZ")
        t.set(cmb, 0, uu)
        t.set(cmb, 1, vv)
        im = bpy.data.images.load(str(image_seq_path), check_existing=False)
        im.source = "SEQUENCE"
        tx = t.n("ShaderNodeTexImage")
        tx.image = im
        tx.extension = "CLIP"
        tx.image_user.frame_duration = int(frame_count)
        tx.image_user.frame_start = 1
        tx.image_user.use_auto_refresh = True
        t.set(tx, "Vector", cmb.outputs[0])
        t.set(b, "Emission Color", _col(led_color))
        t.set(b, "Emission Strength", t.math("MULTIPLY", tx.outputs["Color"], emission_strength))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def studio_emissive_mat(
    name: str,
    color: str | Sequence[float] = "#ffe2b0",
    strength: float = 6.0,
) -> bpy.types.Material:
    m, t = new_mat(name)
    em = t.n("ShaderNodeEmission", Color=_col(color), Strength=float(strength))
    t.link(em, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def frosted_glass_mat(
    name: str = "Mat_Frosted_Glass",
    color: str | Sequence[float] = "#dcefff",
    rough: float = 0.22,
) -> bpy.types.Material:
    m, t = new_mat(name)
    b = t.n("ShaderNodeBsdfPrincipled")
    t.set(b, "Base Color", _col(color))
    t.set(b, "Roughness", rough)
    t.set(b, "Transmission Weight", 0.85)
    t.set(b, "IOR", 1.48)
    t.set(b, "Coat Weight", 0.45)
    t.set(b, "Coat Roughness", 0.08)
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def wet_concrete_mat(
    name: str = "Mat_Wet_Concrete",
    base_hex: str | Sequence[float] = "#22252f",
    *,
    puddle_min: float = 0.07,
    dry_max: float = 0.60,
    joint_scale: float = 0.85,
) -> bpy.types.Material:
    """Cycles+EEVEE wet twilight concrete: Voronoi expansion joints, puddles, clearcoat, bump & AO grime."""
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    b = t.n("ShaderNodeBsdfPrincipled")

    puddle = t.noise(tc, scale=0.45, detail=4.0, rough=0.58).outputs[0]
    puddle_m = t.maprange(puddle, 0.36, 0.64, 0.0, 1.0)
    rough = t.maprange(puddle_m, 0.0, 1.0, puddle_min, dry_max)

    grain = t.noise(tc, scale=18.0, detail=6.0, rough=0.65).outputs[0]
    vor = t.n("ShaderNodeTexVoronoi", Vector=tc)
    vor.inputs["Scale"].default_value = float(joint_scale)
    vor.feature = "DISTANCE_TO_EDGE"
    joint = t.maprange(vor.outputs["Distance"], 0.0, 0.025, 0.42, 1.0)

    ao = t.n("ShaderNodeAmbientOcclusion", {"samples": 8}, Distance=0.45)
    ao_f = t.maprange(ao.outputs["AO"], 0.15, 0.95, 0.45, 1.0)
    mul_g = t.math("MULTIPLY", joint, ao_f)
    base_col = t.mix(mul_g, (0.015, 0.016, 0.024, 1.0), _col(base_hex))
    dark_wet = t.mix(puddle_m, (0.012, 0.014, 0.022, 1.0), base_col)

    t.set(b, "Base Color", dark_wet)
    t.set(b, "Roughness", rough)
    t.set(b, "Coat Weight", t.maprange(puddle_m, 0.0, 1.0, 0.65, 0.05))
    t.set(b, "Coat Roughness", 0.06)
    h = t.math("ADD", t.math("MULTIPLY", grain, 0.55), t.math("MULTIPLY", joint, 0.45))
    t.set(b, "Normal", t.bump(h, distance=0.012, strength=0.55))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def weathered_concrete_mat(
    name: str = "Mat_Weathered_Concrete",
    base_hex: str | Sequence[float] = "#2f323d",
) -> bpy.types.Material:
    """Architectural concrete with dual-scale noise roughness, bump & AO crevice grime."""
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    b = t.n("ShaderNodeBsdfPrincipled")
    n1 = t.noise(tc, scale=2.2, detail=5.0, rough=0.60).outputs[0]
    n2 = t.noise(tc, scale=24.0, detail=4.0, rough=0.55).outputs[0]
    ao = t.n("ShaderNodeAmbientOcclusion", {"samples": 8}, Distance=0.55)
    f = t.math("MULTIPLY", t.maprange(ao.outputs["AO"], 0.10, 0.95, 0.38, 1.0), t.maprange(n1, 0.25, 0.78, 0.72, 1.08))
    t.set(b, "Base Color", t.mix(f, (0.02, 0.02, 0.03, 1.0), _col(base_hex)))
    t.set(b, "Roughness", t.maprange(n1, 0.25, 0.75, 0.58, 0.88))
    t.set(b, "Normal", t.bump(n2, distance=0.008, strength=0.65))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def lacquer_wood_mat(
    name: str = "Mat_Lacquer_Vermilion",
    base_hex: str | Sequence[float] = "#a8241c",
    *,
    coat: float = 0.38,
) -> bpy.types.Material:
    """Lacquered painted timber (Torii gates, temple trims) with AO crevices, grain & satin clearcoat."""
    m, t = new_mat(name)
    tc = t.n("ShaderNodeTexCoord").outputs["Object"]
    b = t.n("ShaderNodeBsdfPrincipled")
    n = t.noise(tc, scale=14.0, detail=4.0, rough=0.58).outputs[0]
    ao = t.n("ShaderNodeAmbientOcclusion", {"samples": 8}, Distance=0.40)
    f = t.maprange(ao.outputs["AO"], 0.15, 0.95, 0.48, 1.0)
    c = _col(base_hex)
    t.set(b, "Base Color", t.mix(f, (c[0] * 0.20, c[1] * 0.14, c[2] * 0.16, 1.0), c))
    t.set(b, "Roughness", t.maprange(n, 0.25, 0.75, 0.28, 0.52))
    t.set(b, "Coat Weight", coat)
    t.set(b, "Coat Roughness", 0.22)
    t.set(b, "Normal", t.bump(n, distance=0.002, strength=0.40))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def emissive_glass_mat(
    name: str = "Mat_Window_Warm",
    base_hex: str | Sequence[float] = "#ffdf9a",
    emit_hex: str | Sequence[float] = "#ffca6b",
    *,
    strength: float = 3.8,
) -> bpy.types.Material:
    """Specular architectural window / lantern glass with calibrated emissive glow."""
    m, t = new_mat(name)
    b = t.n("ShaderNodeBsdfPrincipled")
    t.set(b, "Base Color", _col(base_hex))
    t.set(b, "Roughness", 0.16)
    t.set(b, "Coat Weight", 0.60)
    t.set(b, "Coat Roughness", 0.08)
    t.set(b, "Emission Color", _col(emit_hex))
    t.set(b, "Emission Strength", float(strength))
    t.link(b, t.n("ShaderNodeOutputMaterial").inputs[0])
    return m


def skyscraper_window_mat(
    name: str = "Mat_Skyscraper_Glass",
    base_hex: str | Sequence[float] = "#141a2b",
    glow_hex: str | Sequence[float] = "#ffd894",
    *,
    cell_w: float = 1.15,
    cell_h: float = 1.75,
    lit_prob: float = 0.34,
    emission_strength: float = 1.35,
    cyan_mix: bool = False,
) -> bpy.types.Material:
    """Crisp per-room procedural skyscraper curtain-wall grid (EEVEE & Cycles safe, zero stripes)."""
    m, t = new_mat(name)
    nt = m.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    abs_x = nt.nodes.new("ShaderNodeMath"); abs_x.operation = "ABSOLUTE"
    abs_y = nt.nodes.new("ShaderNodeMath"); abs_y.operation = "ABSOLUTE"
    add_u = nt.nodes.new("ShaderNodeMath"); add_u.operation = "ADD"
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["X"], abs_x.inputs[0])
    nt.links.new(sep.outputs["Y"], abs_y.inputs[0])
    nt.links.new(abs_x.outputs["Value"], add_u.inputs[0])
    nt.links.new(abs_y.outputs["Value"], add_u.inputs[1])

    div_u = nt.nodes.new("ShaderNodeMath"); div_u.operation = "DIVIDE"; div_u.inputs[1].default_value = float(cell_w)
    div_z = nt.nodes.new("ShaderNodeMath"); div_z.operation = "DIVIDE"; div_z.inputs[1].default_value = float(cell_h)
    nt.links.new(add_u.outputs["Value"], div_u.inputs[0])
    nt.links.new(sep.outputs["Z"], div_z.inputs[0])

    fr_u = nt.nodes.new("ShaderNodeMath"); fr_u.operation = "FRACT"
    fr_z = nt.nodes.new("ShaderNodeMath"); fr_z.operation = "FRACT"
    nt.links.new(div_u.outputs["Value"], fr_u.inputs[0])
    nt.links.new(div_z.outputs["Value"], fr_z.inputs[0])

    u_lo = nt.nodes.new("ShaderNodeMath"); u_lo.operation = "GREATER_THAN"; u_lo.inputs[1].default_value = 0.16
    u_hi = nt.nodes.new("ShaderNodeMath"); u_hi.operation = "LESS_THAN"; u_hi.inputs[1].default_value = 0.84
    z_lo = nt.nodes.new("ShaderNodeMath"); z_lo.operation = "GREATER_THAN"; z_lo.inputs[1].default_value = 0.22
    z_hi = nt.nodes.new("ShaderNodeMath"); z_hi.operation = "LESS_THAN"; z_hi.inputs[1].default_value = 0.78
    nt.links.new(fr_u.outputs["Value"], u_lo.inputs[0]); nt.links.new(fr_u.outputs["Value"], u_hi.inputs[0])
    nt.links.new(fr_z.outputs["Value"], z_lo.inputs[0]); nt.links.new(fr_z.outputs["Value"], z_hi.inputs[0])
    m_u = nt.nodes.new("ShaderNodeMath"); m_u.operation = "MULTIPLY"
    m_z = nt.nodes.new("ShaderNodeMath"); m_z.operation = "MULTIPLY"
    pane = nt.nodes.new("ShaderNodeMath"); pane.operation = "MULTIPLY"
    nt.links.new(u_lo.outputs["Value"], m_u.inputs[0]); nt.links.new(u_hi.outputs["Value"], m_u.inputs[1])
    nt.links.new(z_lo.outputs["Value"], m_z.inputs[0]); nt.links.new(z_hi.outputs["Value"], m_z.inputs[1])
    nt.links.new(m_u.outputs["Value"], pane.inputs[0]); nt.links.new(m_z.outputs["Value"], pane.inputs[1])

    fl_u = nt.nodes.new("ShaderNodeMath"); fl_u.operation = "FLOOR"
    fl_z = nt.nodes.new("ShaderNodeMath"); fl_z.operation = "FLOOR"
    nt.links.new(div_u.outputs["Value"], fl_u.inputs[0])
    nt.links.new(div_z.outputs["Value"], fl_z.inputs[0])
    cmb_cell = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(fl_u.outputs["Value"], cmb_cell.inputs["X"])
    nt.links.new(fl_z.outputs["Value"], cmb_cell.inputs["Y"])
    wn = nt.nodes.new("ShaderNodeTexWhiteNoise")
    wn.noise_dimensions = "2D"
    nt.links.new(cmb_cell.outputs["Vector"], wn.inputs["Vector"])

    thresh = max(0.05, min(0.95, 1.0 - float(lit_prob)))
    lit_mask = nt.nodes.new("ShaderNodeMath"); lit_mask.operation = "GREATER_THAN"; lit_mask.inputs[1].default_value = thresh
    nt.links.new(wn.outputs["Value"], lit_mask.inputs[0])
    em_m = nt.nodes.new("ShaderNodeMath"); em_m.operation = "MULTIPLY"
    em_v = nt.nodes.new("ShaderNodeMath"); em_v.operation = "MULTIPLY"; em_v.inputs[1].default_value = float(emission_strength)
    nt.links.new(pane.outputs["Value"], em_m.inputs[0])
    nt.links.new(lit_mask.outputs["Value"], em_m.inputs[1])
    nt.links.new(em_m.outputs["Value"], em_v.inputs[0])

    rmp = nt.nodes.new("ShaderNodeValToRGB")
    rmp.color_ramp.elements[0].position = thresh
    rmp.color_ramp.elements[0].color = _col("#7ae2ff" if cyan_mix else glow_hex)
    rmp.color_ramp.elements[1].position = min(0.99, thresh + 0.28)
    rmp.color_ramp.elements[1].color = _col("#ffe8b8" if cyan_mix else "#ff9e52")
    nt.links.new(wn.outputs["Value"], rmp.inputs["Factor"])

    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    b.inputs["Base Color"].default_value = _col(base_hex)
    b.inputs["Roughness"].default_value = 0.36
    b.inputs["Coat Weight"].default_value = 0.32
    nt.links.new(rmp.outputs["Color"], b.inputs["Emission Color"])
    nt.links.new(em_v.outputs["Value"], b.inputs["Emission Strength"])
    nt.links.new(b.outputs["BSDF"], nt.nodes.new("ShaderNodeOutputMaterial").inputs[0])
    return m
