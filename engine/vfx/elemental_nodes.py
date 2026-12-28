"""4D-noise displaced elemental Geometry Nodes + Fresnel emission ramps (fire, lightning, water, aura)."""
from __future__ import annotations

from typing import Dict, Tuple
import bpy
import bmesh

ELEMENT_PRESETS: Dict[str, dict] = {
    "fire": {"core": (1.0, 0.78, 0.25, 1.0), "edge": (1.0, 0.14, 0.06, 1.0), "strength": 3.2, "scale": 4.5, "amp": 0.24},
    "lightning": {"core": (0.85, 0.98, 1.0, 1.0), "edge": (0.08, 0.62, 1.0, 1.0), "strength": 4.0, "scale": 10.5, "amp": 0.34},
    "water": {"core": (0.55, 0.88, 1.0, 1.0), "edge": (0.05, 0.30, 0.82, 1.0), "strength": 2.4, "scale": 3.8, "amp": 0.20},
    "aura": {"core": (1.0, 0.55, 0.60, 1.0), "edge": (0.90, 0.10, 0.22, 1.0), "strength": 2.8, "scale": 4.2, "amp": 0.22},
}


def build_elemental_material(name: str, element: str = "aura") -> bpy.types.Material:
    p = ELEMENT_PRESETS.get(element, ELEMENT_PRESETS["aura"])
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.42
    lw.location = (-520, 120)

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.28
    ramp.color_ramp.elements[0].color = p["core"]
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = p["edge"]
    ramp.location = (-260, 120)
    nt.links.new(lw.outputs["Fresnel"], ramp.inputs["Factor"])

    # Animated alpha breakup via 4D noise driver
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.noise_dimensions = "4D"
    noise.inputs["Scale"].default_value = p["scale"]
    noise.location = (-520, -140)
    drv = noise.inputs["W"].driver_add("default_value").driver
    drv.expression = "frame * 0.08"

    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = p["strength"]
    em.location = (60, 120)
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])

    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    trans.location = (60, -80)

    a_ramp = nt.nodes.new("ShaderNodeValToRGB")
    a_ramp.color_ramp.elements[0].position = 0.60
    a_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    a_ramp.color_ramp.elements[1].position = 0.78
    a_ramp.color_ramp.elements[1].color = (0.82, 0.82, 0.82, 1.0)
    a_ramp.location = (-260, -140)
    nt.links.new(noise.outputs["Factor"], a_ramp.inputs["Factor"])

    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    mix_sh.location = (320, 40)
    nt.links.new(a_ramp.outputs["Color"], mix_sh.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(em.outputs["Emission"], mix_sh.inputs[2])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (560, 40)
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_elemental_effect(
    name: str,
    element: str = "aura",
    location: Tuple[float, float, float] = (0.0, 0.0, 1.1),
    radius: float = 0.65,
    frame_start: int = 1,
    frame_end: int = 48,
    collection: bpy.types.Collection | None = None,
) -> bpy.types.Object:
    """Create a Geometry-Nodes 4D-noise displaced anime elemental mesh (fire/lightning/water/aura)."""
    p = ELEMENT_PRESETS.get(element, ELEMENT_PRESETS["aura"])
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=3, radius=radius)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True

    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.data.materials.append(build_elemental_material(f"{name}_Mat", element=element))
    (collection or bpy.context.scene.collection).objects.link(obj)

    # Geometry Nodes 4D Noise vertex displacement along Normal!
    ng = bpy.data.node_groups.new(f"GN_Elem_{name}", "GeometryNodeTree")
    ng.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    n_in = ng.nodes.new("NodeGroupInput")
    n_out = ng.nodes.new("NodeGroupOutput")
    n_pos = ng.nodes.new("GeometryNodeSetPosition")
    n_norm = ng.nodes.new("GeometryNodeInputNormal")
    n_noise = ng.nodes.new("ShaderNodeTexNoise")
    n_noise.noise_dimensions = "4D"
    n_noise.inputs["Scale"].default_value = p["scale"] * 0.6
    drv = n_noise.inputs["W"].driver_add("default_value").driver
    drv.expression = "frame * 0.14"

    n_sub = ng.nodes.new("ShaderNodeMath")
    n_sub.operation = "SUBTRACT"
    n_sub.inputs[1].default_value = 0.5
    n_scale = ng.nodes.new("ShaderNodeVectorMath")
    n_scale.operation = "SCALE"
    n_mul = ng.nodes.new("ShaderNodeMath")
    n_mul.operation = "MULTIPLY"
    n_mul.inputs[1].default_value = p["amp"]

    ng.links.new(n_in.outputs["Geometry"], n_pos.inputs["Geometry"])
    ng.links.new(n_noise.outputs["Factor"], n_sub.inputs[0])
    ng.links.new(n_sub.outputs["Value"], n_mul.inputs[0])
    ng.links.new(n_norm.outputs["Normal"], n_scale.inputs[0])
    ng.links.new(n_mul.outputs["Value"], n_scale.inputs["Scale"])
    ng.links.new(n_scale.outputs["Vector"], n_pos.inputs["Offset"])
    ng.links.new(n_pos.outputs["Geometry"], n_out.inputs["Geometry"])

    mod = obj.modifiers.new("ElementalDisplace", type="NODES")
    mod.node_group = ng

    # Active visibility window
    obj.hide_render = True
    obj.keyframe_insert("hide_render", frame=max(1, frame_start - 1))
    obj.hide_render = False
    obj.keyframe_insert("hide_render", frame=frame_start)
    obj.hide_render = True
    obj.keyframe_insert("hide_render", frame=frame_end + 1)
    return obj
