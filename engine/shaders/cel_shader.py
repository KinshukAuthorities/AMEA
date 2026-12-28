"""Multi-step anime cel shaders using pure Blender node math (Diffuse -> ShaderToRGB -> ColorRamp).

Includes:
  - Stepped cel shader with customizable soft shadow falloff & chromatic shadow tint
  - Warm subsurface-scattering-tinted skin cel shader
  - Sharp anisotropic-band anime hair highlight shader ("angel ring")
"""
from __future__ import annotations

from typing import Optional, Sequence, Tuple
import bpy


def _rgba(color: Sequence[float], alpha: float = 1.0) -> Tuple[float, float, float, float]:
    c = list(color)
    if len(c) == 3:
        return (float(c[0]), float(c[1]), float(c[2]), float(alpha))
    return (float(c[0]), float(c[1]), float(c[2]), float(c[3]))


def _fresh_mat(name: str) -> bpy.types.Material:
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    return mat


def _add_rim_term(nt, base_socket, rim_color, power: float = 3.2, strength: float = 0.55):
    """Layer Weight Fresnel -> stepped crisp anime rim highlight mixed on top of cel result."""
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    lw.location = (220, -240)

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "LINEAR"
    ramp.color_ramp.elements[0].position = min(0.92, max(0.35, 0.55 + power * 0.06))
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = min(0.98, ramp.color_ramp.elements[0].position + 0.06)
    ramp.color_ramp.elements[1].color = (strength, strength, strength, 1.0)
    ramp.location = (400, -240)
    nt.links.new(lw.outputs["Facing"], ramp.inputs["Factor"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "ADD"
    mix.inputs[7].default_value = _rgba(rim_color)
    mix.location = (640, 0)
    nt.links.new(ramp.outputs["Color"], mix.inputs[0])
    nt.links.new(base_socket, mix.inputs[6])
    return mix.outputs[2]


def build_cel_material(
    name: str,
    base_color: Sequence[float] = (0.85, 0.22, 0.26),
    shadow_color: Optional[Sequence[float]] = None,
    highlight_color: Optional[Sequence[float]] = None,
    rim_color: Sequence[float] = (1.0, 0.78, 0.68),
    shadow_pos: float = 0.38,
    softness: float = 0.035,
    rim_strength: float = 0.42,
    roughness: float = 0.85,
) -> bpy.types.Material:
    """Route Diffuse BSDF -> ShaderToRGB -> stepped ColorRamp -> Emission (pure flat anime look)."""
    mat = _fresh_mat(name)
    nt = mat.node_tree
    bc = _rgba(base_color)
    sc = _rgba(shadow_color) if shadow_color is not None else (bc[0] * 0.46, bc[1] * 0.40, bc[2] * 0.56, 1.0)
    hc = _rgba(highlight_color) if highlight_color is not None else (min(1.0, bc[0] * 1.18 + 0.08), min(1.0, bc[1] * 1.16 + 0.06), min(1.0, bc[2] * 1.12 + 0.06), 1.0)

    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    diff.inputs["Roughness"].default_value = roughness
    diff.location = (-360, 80)

    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    s2r.location = (-140, 80)
    nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "LINEAR"
    cr = ramp.color_ramp
    # 3-step anime ramp: deep chromatic shadow -> soft transition -> base mid -> bright specular step
    cr.elements[0].position = max(0.02, shadow_pos - softness)
    cr.elements[0].color = sc
    cr.elements[1].position = min(0.90, shadow_pos + softness)
    cr.elements[1].color = bc
    el_hi = cr.elements.new(0.84)
    el_hi.color = bc
    el_hi2 = cr.elements.new(0.88)
    el_hi2.color = hc
    ramp.location = (80, 80)
    nt.links.new(s2r.outputs["Color"], ramp.inputs["Factor"])

    out_sock = ramp.outputs["Color"]
    if rim_strength > 0.01:
        out_sock = _add_rim_term(nt, out_sock, rim_color, power=3.0, strength=rim_strength)

    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 1.0
    em.location = (860, 40)
    nt.links.new(out_sock, em.inputs["Color"])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1080, 40)
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def build_skin_material(
    name: str,
    skin_color: Sequence[float] = (0.96, 0.80, 0.72),
    sss_warmth: Sequence[float] = (0.92, 0.42, 0.34),
    rim_color: Sequence[float] = (1.0, 0.88, 0.80),
    shadow_pos: float = 0.34,
) -> bpy.types.Material:
    """Cel-shaded anime skin blending Diffuse + warm Subsurface Scattering into a stepped ramp."""
    mat = _fresh_mat(name)
    nt = mat.node_tree
    bc = _rgba(skin_color)
    warm = _rgba(sss_warmth)
    sh = (bc[0] * warm[0] * 0.82, bc[1] * 0.58 + warm[1] * 0.16, bc[2] * 0.56 + warm[2] * 0.12, 1.0)

    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    diff.location = (-520, 140)

    sss = nt.nodes.new("ShaderNodeSubsurfaceScattering")
    sss.inputs["Color"].default_value = warm
    sss.inputs["Scale"].default_value = 0.08
    sss.inputs["Radius"].default_value = (1.0, 0.35, 0.22)
    sss.location = (-520, -60)

    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    mix_sh.inputs["Fac"].default_value = 0.28
    mix_sh.location = (-280, 80)
    nt.links.new(diff.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(sss.outputs["BSSRDF"], mix_sh.inputs[2])

    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    s2r.location = (-80, 80)
    nt.links.new(mix_sh.outputs["Shader"], s2r.inputs["Shader"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = max(0.05, shadow_pos - 0.04)
    ramp.color_ramp.elements[0].color = sh
    ramp.color_ramp.elements[1].position = min(0.85, shadow_pos + 0.045)
    ramp.color_ramp.elements[1].color = bc
    # Subtle warm terminator bleed right between shadow and lit skin!
    mid = ramp.color_ramp.elements.new(shadow_pos)
    mid.color = (min(1.0, (sh[0] + bc[0]) * 0.56), (sh[1] + bc[1]) * 0.44, (sh[2] + bc[2]) * 0.42, 1.0)
    ramp.location = (140, 80)
    nt.links.new(s2r.outputs["Color"], ramp.inputs["Factor"])

    out_sock = _add_rim_term(nt, ramp.outputs["Color"], rim_color, power=3.8, strength=0.30)
    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (860, 60)
    nt.links.new(out_sock, em.inputs["Color"])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1080, 60)
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def build_hair_material(
    name: str,
    base_color: Sequence[float] = (0.11, 0.12, 0.22),
    shadow_color: Optional[Sequence[float]] = None,
    highlight_color: Sequence[float] = (0.55, 0.62, 0.95),
    band_height: float = 0.58,
    band_width: float = 0.08,
) -> bpy.types.Material:
    """Cel-shaded anime hair with sharp anisotropic horizontal 'angel-ring' highlight band."""
    mat = _fresh_mat(name)
    nt = mat.node_tree
    bc = _rgba(base_color)
    sc = _rgba(shadow_color) if shadow_color is not None else (bc[0] * 0.45, bc[1] * 0.45, bc[2] * 0.55, 1.0)
    hc = _rgba(highlight_color)

    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    diff.location = (-440, 180)
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    s2r.location = (-220, 180)
    nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.32
    ramp.color_ramp.elements[0].color = sc
    ramp.color_ramp.elements[1].position = 0.40
    ramp.color_ramp.elements[1].color = bc
    ramp.location = (20, 180)
    nt.links.new(s2r.outputs["Color"], ramp.inputs["Factor"])

    # Anisotropic horizontal angel-ring band driven by view-normal Y + gentle wave break!
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    geom.location = (-660, -180)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-440, -180)
    nt.links.new(geom.outputs["Normal"], sep.inputs["Vector"])

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.inputs["Scale"].default_value = 9.0
    wave.inputs["Distortion"].default_value = 2.5
    wave.location = (-440, -340)
    nt.links.new(geom.outputs["Position"], wave.inputs["Vector"])

    math_mix = nt.nodes.new("ShaderNodeMath")
    math_mix.operation = "MULTIPLY_ADD"
    math_mix.inputs[1].default_value = 0.08
    math_mix.location = (-200, -220)
    nt.links.new(wave.outputs["Factor"], math_mix.inputs[0])
    nt.links.new(sep.outputs["Z"], math_mix.inputs[2])

    band_ramp = nt.nodes.new("ShaderNodeValToRGB")
    band_ramp.color_ramp.interpolation = "CONSTANT"
    lo = max(0.0, band_height - band_width)
    hi = min(1.0, band_height + band_width)
    bcr = band_ramp.color_ramp
    bcr.elements[0].position = 0.0
    bcr.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    bcr.elements[1].position = lo
    bcr.elements[1].color = (0.85, 0.85, 0.85, 1.0)
    bcr.elements.new(hi).color = (0.0, 0.0, 0.0, 1.0)
    band_ramp.location = (20, -220)
    nt.links.new(math_mix.outputs["Value"], band_ramp.inputs["Factor"])

    # Combine cel base with angel ring highlight
    mix_hi = nt.nodes.new("ShaderNodeMix")
    mix_hi.data_type = "RGBA"
    mix_hi.blend_type = "MIX"
    mix_hi.inputs[7].default_value = hc
    mix_hi.location = (340, 60)
    nt.links.new(band_ramp.outputs["Color"], mix_hi.inputs[0])
    nt.links.new(ramp.outputs["Color"], mix_hi.inputs[6])

    out_sock = _add_rim_term(nt, mix_hi.outputs[2], highlight_color, power=3.4, strength=0.35)
    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (860, 60)
    nt.links.new(out_sock, em.inputs["Color"])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1080, 60)
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat
