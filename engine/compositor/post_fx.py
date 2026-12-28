"""Blender 5.2 compositor post-FX chain: Glare, Defocus, Mist haze, Chromatic Aberration & crisp color looks."""
from __future__ import annotations

import bpy


def build_compositor_pipeline(
    scene: bpy.types.Scene,
    *,
    view_transform: str = "AgX",
    look: str | None = None,
    exposure: float | None = None,
    bloom_strength: float = 0.22,
    bloom_threshold: float = 1.05,
    chromatic_aberration: float = 0.004,
    mist_strength: float = 0.0,
    mist_color: tuple[float, float, float, float] = (0.14, 0.16, 0.28, 1.0),
    enable_defocus: bool = False,
) -> bpy.types.NodeTree:
    """Build scene.compositing_node_group using Blender 5.2+ API with vivid non-washed-out grading."""
    scene.view_settings.view_transform = view_transform
    chosen_look = look
    if chosen_look is None:
        if view_transform == "AgX":
            chosen_look = "AgX - Medium High Contrast"
        elif view_transform == "Standard":
            chosen_look = "Medium High Contrast"
        else:
            chosen_look = "Medium High Contrast"
    try:
        scene.view_settings.look = chosen_look
    except Exception:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = float(exposure) if exposure is not None else (-0.10 if view_transform == "AgX" else 0.0)

    vl = scene.view_layers[0]
    vl.use_pass_mist = mist_strength > 0.01
    vl.use_pass_z = enable_defocus

    ng = bpy.data.node_groups.get("AMEA_Compositor") or bpy.data.node_groups.new("AMEA_Compositor", "CompositorNodeTree")
    ng.nodes.clear()
    if not any(s.name == "Image" and s.in_out == "OUTPUT" for s in ng.interface.items_tree):
        ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    scene.compositing_node_group = ng

    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.location = (-720, 0)
    cur = rl.outputs["Image"]

    if mist_strength > 0.01 and "Mist" in rl.outputs:
        mist_mul = ng.nodes.new("ShaderNodeMath")
        mist_mul.operation = "MULTIPLY"
        mist_mul.inputs[1].default_value = mist_strength
        mist_mul.location = (-460, -240)
        ng.links.new(rl.outputs["Mist"], mist_mul.inputs[0])

        mist_mix = ng.nodes.new("ShaderNodeMix")
        mist_mix.data_type = "RGBA"
        mist_mix.inputs[7].default_value = mist_color
        mist_mix.location = (-260, 0)
        ng.links.new(mist_mul.outputs["Value"], mist_mix.inputs[0])
        ng.links.new(cur, mist_mix.inputs[6])
        cur = mist_mix.outputs[2]

    if enable_defocus and "Depth" in rl.outputs:
        df = ng.nodes.new("CompositorNodeDefocus")
        df.use_zbuffer = True
        df.f_stop = 2.4
        df.location = (-40, 0)
        ng.links.new(cur, df.inputs["Image"])
        ng.links.new(rl.outputs["Depth"], df.inputs["Z"])
        cur = df.outputs["Image"]

    if bloom_strength > 0.005:
        glare = ng.nodes.new("CompositorNodeGlare")
        glare.inputs["Type"].default_value = "Fog Glow"
        glare.inputs["Quality"].default_value = "Medium"
        glare.inputs["Threshold"].default_value = bloom_threshold
        glare.inputs["Strength"].default_value = bloom_strength
        glare.location = (180, 0)
        ng.links.new(cur, glare.inputs["Image"])
        cur = glare.outputs["Image"]

    if chromatic_aberration > 0.0005:
        ld = ng.nodes.new("CompositorNodeLensdist")
        ld.inputs["Distortion"].default_value = 0.0
        ld.inputs["Dispersion"].default_value = chromatic_aberration
        ld.inputs["Fit"].default_value = True
        ld.location = (400, 0)
        ng.links.new(cur, ld.inputs["Image"])
        cur = ld.outputs["Image"]

    cb = ng.nodes.new("CompositorNodeColorBalance")
    cb.inputs["Type"].default_value = "Lift/Gamma/Gain"
    cb.inputs[4].default_value = (0.985, 0.985, 1.015, 1.0)  # Subtle cool deep shadows
    cb.inputs[6].default_value = (1.005, 1.000, 1.000, 1.0)  # Clean neutral mids
    cb.inputs[8].default_value = (1.030, 1.005, 0.975, 1.0)  # Warm hero highlights
    cb.location = (620, 0)
    ng.links.new(cur, cb.inputs["Image"])
    cur = cb.outputs["Image"]

    out = ng.nodes.new("NodeGroupOutput")
    out.location = (860, 0)
    ng.links.new(cur, out.inputs["Image"])
    return ng
