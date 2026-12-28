"""Dynamic Shinkai-style sky dome & cumulus cloud world shader linked to Sun lamp angle."""
from __future__ import annotations

import math
from typing import Sequence, Tuple
import bpy


def _rgba(color: Sequence[float]) -> Tuple[float, float, float, float]:
    return (float(color[0]), float(color[1]), float(color[2]), 1.0)


def build_shinkai_sky(
    scene: bpy.types.Scene,
    sun_elevation_deg: float = 16.0,
    sun_azimuth_deg: float = -35.0,
    zenith_color: Sequence[float] = (0.06, 0.09, 0.28),
    horizon_color: Sequence[float] = (0.95, 0.42, 0.36),
    cloud_color: Sequence[float] = (1.0, 0.88, 0.84),
    cloud_scale: float = 3.6,
) -> bpy.types.Object:
    """Create a Sun lamp + layered procedural World shader (Shinkai gradient, god rays, cumulus clouds)."""
    sun_data = bpy.data.lights.get("AMEA_Sun") or bpy.data.lights.new("AMEA_Sun", type="SUN")
    sun_data.energy = 3.8
    sun_data.color = (1.0, 0.86, 0.72)
    sun_data.angle = math.radians(1.2)
    sun_obj = bpy.data.objects.get("AMEA_Sun") or bpy.data.objects.new("AMEA_Sun", sun_data)
    if sun_obj.name not in scene.collection.objects:
        scene.collection.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(90.0 - sun_elevation_deg), 0.0, math.radians(sun_azimuth_deg))
    sun_obj.location = (0.0, 0.0, 12.0)

    world = scene.world or bpy.data.worlds.new("AMEA_Shinkai_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-960, 0)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-740, 140)
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    # Sky vertical gradient ramp
    grad = nt.nodes.new("ShaderNodeValToRGB")
    grad.color_ramp.elements[0].position = 0.0
    grad.color_ramp.elements[0].color = _rgba(horizon_color)
    grad.color_ramp.elements[1].position = 0.62
    grad.color_ramp.elements[1].color = _rgba(zenith_color)
    mid = grad.color_ramp.elements.new(0.20)
    mid.color = (
        (horizon_color[0] * 0.65 + zenith_color[0] * 0.35),
        (horizon_color[1] * 0.50 + zenith_color[1] * 0.50),
        (horizon_color[2] * 0.45 + zenith_color[2] * 0.55),
        1.0,
    )
    grad.location = (-460, 220)
    nt.links.new(sep.outputs["Z"], grad.inputs["Factor"])

    # Layered Noise + Wave cumulus clouds!
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = cloud_scale
    noise.inputs["Detail"].default_value = 7.0
    noise.inputs["Roughness"].default_value = 0.60
    noise.location = (-720, -140)
    nt.links.new(tc.outputs["Generated"], noise.inputs["Vector"])

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "Z"
    wave.inputs["Scale"].default_value = 0.85
    wave.inputs["Distortion"].default_value = 12.0
    wave.location = (-720, -340)
    nt.links.new(tc.outputs["Generated"], wave.inputs["Vector"])

    c_mix = nt.nodes.new("ShaderNodeMath")
    c_mix.operation = "MULTIPLY"
    c_mix.location = (-460, -220)
    nt.links.new(noise.outputs["Factor"], c_mix.inputs[0])
    nt.links.new(wave.outputs["Factor"], c_mix.inputs[1])

    c_ramp = nt.nodes.new("ShaderNodeValToRGB")
    c_ramp.color_ramp.elements[0].position = 0.28
    c_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    c_ramp.color_ramp.elements[1].position = 0.66
    c_ramp.color_ramp.elements[1].color = (0.34, 0.30, 0.36, 1.0)
    c_ramp.location = (-240, -200)
    nt.links.new(c_mix.outputs["Value"], c_ramp.inputs["Factor"])

    sky_clouds = nt.nodes.new("ShaderNodeMix")
    sky_clouds.data_type = "RGBA"
    sky_clouds.inputs[7].default_value = _rgba(cloud_color)
    sky_clouds.location = (60, 80)
    nt.links.new(c_ramp.outputs["Color"], sky_clouds.inputs[0])
    nt.links.new(grad.outputs["Color"], sky_clouds.inputs[6])

    # God-ray sun disc aligned with Sun lamp direction!
    el_r = math.radians(sun_elevation_deg)
    az_r = math.radians(sun_azimuth_deg)
    sun_dir = (-math.sin(az_r) * math.cos(el_r), math.cos(az_r) * math.cos(el_r), math.sin(el_r))
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = sun_dir
    dot.location = (-460, -40)
    nt.links.new(tc.outputs["Generated"], dot.inputs[0])

    sun_r = nt.nodes.new("ShaderNodeValToRGB")
    sun_r.color_ramp.elements[0].position = 0.90
    sun_r.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    sun_r.color_ramp.elements[1].position = 0.992
    sun_r.color_ramp.elements[1].color = (1.0, 0.92, 0.72, 1.0)
    sun_r.location = (-220, -20)
    nt.links.new(dot.outputs["Value"], sun_r.inputs["Factor"])

    add_sun = nt.nodes.new("ShaderNodeMix")
    add_sun.data_type = "RGBA"
    add_sun.blend_type = "ADD"
    add_sun.inputs[0].default_value = 0.85
    add_sun.location = (300, 80)
    nt.links.new(sky_clouds.outputs[2], add_sun.inputs[6])
    nt.links.new(sun_r.outputs["Color"], add_sun.inputs[7])

    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.05
    bg.location = (540, 80)
    nt.links.new(add_sun.outputs[2], bg.inputs["Color"])

    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (760, 80)
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Atmospheric mist pass parameters for compositor depth haze (calibrated for open-world depth!)
    world.mist_settings.use_mist = True
    world.mist_settings.start = 14.0
    world.mist_settings.depth = 140.0
    return sun_obj
