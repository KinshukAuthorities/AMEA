"""Voronoi brush-stroke distortion shader for hand-painted Ghibli/Shinkai gouache surfaces.

Warps object coordinates through high-detail Voronoi noise before color ramping, then modulates
crevices and edges with Ambient Occlusion and Geometry Pointiness.
"""
from __future__ import annotations

from typing import Optional, Sequence, Tuple
import bpy


def _rgba(color: Sequence[float]) -> Tuple[float, float, float, float]:
    return (float(color[0]), float(color[1]), float(color[2]), float(color[3]) if len(color) > 3 else 1.0)


def build_painterly_material(
    name: str,
    base_color: Sequence[float] = (0.34, 0.44, 0.36),
    shadow_color: Optional[Sequence[float]] = None,
    crevice_color: Optional[Sequence[float]] = None,
    brush_scale: float = 18.0,
    brush_strength: float = 0.22,
    ao_distance: float = 0.65,
) -> bpy.types.Material:
    """Create a gouache/watercolor painterly anime material driven purely by procedural nodes."""
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    bc = _rgba(base_color)
    sc = _rgba(shadow_color) if shadow_color is not None else (bc[0] * 0.48, bc[1] * 0.46, bc[2] * 0.60, 1.0)
    cc = _rgba(crevice_color) if crevice_color is not None else (bc[0] * 0.28, bc[1] * 0.26, bc[2] * 0.38, 1.0)

    # 1. Object coords warped through high-detail Voronoi noise (breaks smooth CG gradients into brush dabs!)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-860, 80)

    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "F1"
    vor.inputs["Scale"].default_value = brush_scale
    vor.inputs["Detail"].default_value = 6.0
    vor.inputs["Roughness"].default_value = 0.65
    vor.location = (-640, -60)
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])

    warp_mix = nt.nodes.new("ShaderNodeMix")
    warp_mix.data_type = "VECTOR"
    warp_mix.inputs[0].default_value = brush_strength
    warp_mix.location = (-400, 60)
    nt.links.new(tc.outputs["Object"], warp_mix.inputs[4])
    nt.links.new(vor.outputs["Position"], warp_mix.inputs[5])

    brush_noise = nt.nodes.new("ShaderNodeTexNoise")
    brush_noise.inputs["Scale"].default_value = brush_scale * 0.45
    brush_noise.inputs["Detail"].default_value = 5.0
    brush_noise.inputs["Roughness"].default_value = 0.7
    brush_noise.location = (-180, -80)
    nt.links.new(warp_mix.outputs[1], brush_noise.inputs["Vector"])

    # 2. Lighting -> ShaderToRGB perturbed by brush noise
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    diff.location = (-400, 260)
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    s2r.location = (-180, 260)
    nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])

    perturb = nt.nodes.new("ShaderNodeMath")
    perturb.operation = "MULTIPLY_ADD"
    perturb.inputs[1].default_value = 0.28
    perturb.location = (60, 160)
    nt.links.new(brush_noise.outputs["Factor"], perturb.inputs[0])
    nt.links.new(s2r.outputs["Color"], perturb.inputs[2])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.34
    ramp.color_ramp.elements[0].color = sc
    ramp.color_ramp.elements[1].position = 0.52
    ramp.color_ramp.elements[1].color = bc
    el_p = ramp.color_ramp.elements.new(0.86)
    el_p.color = (min(1.0, bc[0] * 1.15), min(1.0, bc[1] * 1.14), min(1.0, bc[2] * 1.08), 1.0)
    ramp.location = (260, 160)
    nt.links.new(perturb.outputs["Value"], ramp.inputs["Factor"])

    # 3. Ambient Occlusion + Pointiness crevice darkening (hand-inked contact wash!)
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    ao.inputs["Distance"].default_value = ao_distance
    ao.location = (60, -180)

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    geom.location = (-180, -340)
    pt_ramp = nt.nodes.new("ShaderNodeValToRGB")
    pt_ramp.color_ramp.elements[0].position = 0.44
    pt_ramp.color_ramp.elements[0].color = (0.35, 0.35, 0.35, 1.0)
    pt_ramp.color_ramp.elements[1].position = 0.56
    pt_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    pt_ramp.location = (60, -340)
    nt.links.new(geom.outputs["Pointiness"], pt_ramp.inputs["Factor"])

    crevice_mul = nt.nodes.new("ShaderNodeMath")
    crevice_mul.operation = "MULTIPLY"
    crevice_mul.location = (300, -240)
    nt.links.new(ao.outputs["AO"], crevice_mul.inputs[0])
    nt.links.new(pt_ramp.outputs["Color"], crevice_mul.inputs[1])

    mix_crev = nt.nodes.new("ShaderNodeMix")
    mix_crev.data_type = "RGBA"
    mix_crev.inputs[6].default_value = cc
    mix_crev.location = (560, 80)
    nt.links.new(crevice_mul.outputs["Value"], mix_crev.inputs[0])
    nt.links.new(ramp.outputs["Color"], mix_crev.inputs[7])

    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (780, 80)
    nt.links.new(mix_crev.outputs[2], em.inputs["Color"])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (980, 80)
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat
