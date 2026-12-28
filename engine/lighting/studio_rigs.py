"""Curated cinematic lighting rigs with warm-vs-cool separation, rim contrast & bounce fill."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple
import bpy
from mathutils import Vector

from engine.core.blender_utils import get_or_create_collection, rgb


def _add_area(
    name: str,
    loc: Sequence[float],
    target: Sequence[float],
    size: float,
    energy: float,
    color_hex: str,
    col: bpy.types.Collection,
    *,
    size_y: Optional[float] = None,
    spread_deg: Optional[float] = None,
) -> bpy.types.Object:
    ld = bpy.data.lights.new(name, type="AREA")
    ld.energy = float(energy)
    ld.color = rgb(color_hex)[:3]
    if size_y is not None:
        ld.shape = "RECTANGLE"
        ld.size = float(size)
        ld.size_y = float(size_y)
    else:
        ld.shape = "SQUARE"
        ld.size = float(size)
    if spread_deg is not None and hasattr(ld, "spread"):
        ld.spread = math.radians(float(spread_deg))
    ob = bpy.data.objects.new(name, ld)
    col.objects.link(ob)
    ob.location = tuple(float(v) for v in loc)
    ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    if hasattr(ob, "visible_camera"):
        ob.visible_camera = False
    return ob


def build_studio_lighting(
    scene: bpy.types.Scene,
    preset: str = "studio_editorial",
    *,
    target: Sequence[float] = (0.0, 0.0, 0.45),
    scale: float = 1.0,
) -> Dict[str, bpy.types.Object]:
    """Install a balanced multi-light rig + calibrated World ambient bounce.

    Presets:
      - studio_editorial : Warm cream-gold key vs crisp cool blue-slate rim & fill (Pixar/brand film look)
      - noir_product     : Dramatic high-contrast dark studio with razor warm/cool rim (Higgsfield/ad look)
      - golden_cinema    : Low-angle sunset amber key + indigo cool fill + bright backlit edge
      - neon_cyber       : Moody dark world with magenta/cyan dual edge keys & crisp specular strip
    """
    col = get_or_create_collection("Studio_Lighting", scene.collection)
    t = Vector(tuple(float(v) for v in target))
    e_scale = scale * scale  # inverse-square compensation for scaled sets

    world = scene.world or bpy.data.worlds.new("AMEA_Studio_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    bg = nt.nodes.new("ShaderNodeBackground")
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    lights: Dict[str, bpy.types.Object] = {}
    if preset == "noir_product":
        bg.inputs["Color"].default_value = rgb("#0d111a")
        bg.inputs["Strength"].default_value = 0.22
        lights["key"] = _add_area("Key", t + Vector((-2.1 * scale, -1.5 * scale, 2.2 * scale)), t, 1.8 * scale, 340 * e_scale, "#fff1dc", col, spread_deg=65)
        lights["rim_r"] = _add_area("Rim_R", t + Vector((1.7 * scale, 1.2 * scale, 1.4 * scale)), t, 1.1 * scale, 290 * e_scale, "#8cc4ff", col, size_y=2.4 * scale, spread_deg=55)
        lights["rim_l"] = _add_area("Rim_L", t + Vector((-1.9 * scale, 1.4 * scale, 1.1 * scale)), t, 0.9 * scale, 160 * e_scale, "#ffb074", col, size_y=2.0 * scale, spread_deg=55)
        lights["fill"] = _add_area("Fill", t + Vector((2.6 * scale, -2.2 * scale, 0.9 * scale)), t, 3.2 * scale, 28 * e_scale, "#c8dcff", col)
    elif preset == "golden_cinema":
        bg.inputs["Color"].default_value = rgb("#3a4460")
        bg.inputs["Strength"].default_value = 0.42
        lights["key"] = _add_area("Key", t + Vector((-2.8 * scale, -1.4 * scale, 1.4 * scale)), t, 2.6 * scale, 520 * e_scale, "#ffd49e", col, spread_deg=70)
        lights["rim"] = _add_area("Rim", t + Vector((1.8 * scale, 1.8 * scale, 1.9 * scale)), t, 1.6 * scale, 380 * e_scale, "#b7d7ff", col)
        lights["fill"] = _add_area("Fill", t + Vector((2.4 * scale, -2.4 * scale, 1.1 * scale)), t, 3.8 * scale, 65 * e_scale, "#9ab6e8", col)
        lights["bounce"] = _add_area("Bounce", t + Vector((0.0, -1.3 * scale, 0.04 * scale)), t, 2.0 * scale, 24 * e_scale, "#ffdfb0", col)
    elif preset == "neon_cyber":
        bg.inputs["Color"].default_value = rgb("#0a0c18")
        bg.inputs["Strength"].default_value = 0.18
        lights["key"] = _add_area("Key", t + Vector((-2.2 * scale, -1.6 * scale, 1.9 * scale)), t, 1.6 * scale, 280 * e_scale, "#ff68c2", col, size_y=2.8 * scale)
        lights["rim"] = _add_area("Rim", t + Vector((2.0 * scale, 1.2 * scale, 1.5 * scale)), t, 1.5 * scale, 320 * e_scale, "#3fe8ff", col, size_y=2.8 * scale)
        lights["fill"] = _add_area("Fill", t + Vector((0.0, -2.8 * scale, 0.8 * scale)), t, 3.4 * scale, 45 * e_scale, "#c8d8ff", col)
    else:  # studio_editorial (warm hero / cool depth contrast — calibrated for rich shadows & vibrant colors!)
        bg.inputs["Color"].default_value = rgb("#7e8d9f")
        bg.inputs["Strength"].default_value = 0.24
        lights["key"] = _add_area("Key", t + Vector((-1.9 * scale, -1.8 * scale, 2.5 * scale)), t, 2.6 * scale, 290 * e_scale, "#ffe8c6", col, spread_deg=76)
        lights["fill"] = _add_area("Fill", t + Vector((2.5 * scale, -2.3 * scale, 1.0 * scale)), t, 3.6 * scale, 26 * e_scale, "#d4e4ff", col)
        lights["rim"] = _add_area("Rim", t + Vector((1.5 * scale, 1.2 * scale, 1.55 * scale)), t, 1.25 * scale, 240 * e_scale, "#b8d8ff", col)
        lights["bounce"] = _add_area("Bounce", t + Vector((0.0, -1.3 * scale, 0.03 * scale)), t, 1.8 * scale, 14 * e_scale, "#ffdfb4", col)
        lights["wall"] = _add_area("WallWash", t + Vector((0.2 * scale, 0.9 * scale, 2.7 * scale)), t + Vector((0.0, 2.6 * scale, 0.8 * scale)), 3.2 * scale, 58 * e_scale, "#c8dbf5", col)
    return lights


def apply_light_linking(light_obj: bpy.types.Object, receiver_objects: Sequence[bpy.types.Object], name: str = "LightLinkRecv") -> None:
    """Restrict an accent/glow light so it hits only intended receiver meshes (no muddy spill)."""
    col = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    for ob in receiver_objects:
        if ob.name not in col.objects:
            col.objects.link(ob)
    if hasattr(light_obj, "light_linking"):
        light_obj.light_linking.receiver_collection = col
