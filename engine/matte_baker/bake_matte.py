"""Render heavy procedural environment once to a high-res matte and project onto a curved 2.5D card.

Solves local VRAM and render-speed bottlenecks for stationary or panning shots by hiding the
baked background collection during foreground character animation.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, Optional
import bpy
import bmesh


def bake_environment_matte(
    scene: bpy.types.Scene,
    env_collection: bpy.types.Collection,
    output_path: str | Path,
    *,
    width: int = 1280,
    height: int = 720,
    card_distance: float = 24.0,
    arc_deg: float = 72.0,
    hide_source_after_bake: bool = True,
) -> Dict[str, object]:
    """Render `env_collection` once, create a curved 2.5D background card textured with the bake."""
    out = Path(output_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    cam = scene.camera
    if cam is None:
        raise RuntimeError("Active camera required to bake 2.5D environment matte")

    # Save previous render settings
    prev_rx, prev_ry = scene.render.resolution_x, scene.render.resolution_y
    prev_fmt = scene.render.image_settings.file_format
    prev_media = getattr(scene.render.image_settings, "media_type", "IMAGE")
    prev_fp = scene.render.filepath

    # Hide non-environment objects during matte bake
    hidden_objs = []
    env_names = {o.name for o in env_collection.all_objects}
    for obj in scene.objects:
        if obj.type in ("MESH", "CURVE", "GREASEPENCIL") and obj.name not in env_names and not obj.hide_render:
            obj.hide_render = True
            hidden_objs.append(obj)

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)

    # Restore foreground visibility & render settings
    for obj in hidden_objs:
        obj.hide_render = False
    scene.render.resolution_x, scene.render.resolution_y = prev_rx, prev_ry
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = prev_media
    scene.render.image_settings.file_format = prev_fmt
    scene.render.filepath = prev_fp

    # Build curved 2.5D card aligned perpendicular to camera forward vector!
    aspect = width / max(1, height)
    fov_y = cam.data.angle_y if hasattr(cam.data, "angle_y") else 0.78
    half_h = math.tan(fov_y * 0.5) * card_distance * 1.12
    half_w = half_h * aspect
    arc_r = math.radians(arc_deg)

    mesh = bpy.data.meshes.new("AMEA_Matte_Card_25D")
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    segs = 12
    verts_bot, verts_top = [], []
    for i in range(segs + 1):
        u = i / segs
        ang = (u - 0.5) * arc_r
        x = math.sin(ang) * (half_w / max(0.05, math.sin(arc_r * 0.5)))
        z_curve = -(1.0 - math.cos(ang)) * card_distance * 0.18
        verts_bot.append(bm.verts.new((x, -half_h, z_curve)))
        verts_top.append(bm.verts.new((x, half_h, z_curve)))
    for i in range(segs):
        f = bm.faces.new((verts_bot[i], verts_bot[i + 1], verts_top[i + 1], verts_top[i]))
        u0, u1 = i / segs, (i + 1) / segs
        for loop, uv in zip(f.loops, ((u0, 0.0), (u1, 0.0), (u1, 1.0), (u0, 1.0))):
            loop[uv_layer].uv = uv
    bm.to_mesh(mesh)
    bm.free()

    card = bpy.data.objects.new("AMEA_Matte_Card_25D", mesh)
    scene.collection.objects.link(card)
    # Place card directly along camera view ray in world space
    mat_cam = cam.matrix_world.copy()
    card.matrix_world = mat_cam @ cam.matrix_world.Translation((0.0, 0.0, -card_distance))

    img = bpy.data.images.load(str(out), check_existing=True)
    img.pack()
    mat = bpy.data.materials.new("AMEA_Matte_Card_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    em = nt.nodes.new("ShaderNodeEmission")
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out_n.inputs["Surface"])
    card.data.materials.append(mat)

    if hide_source_after_bake:
        for obj in env_collection.all_objects:
            obj.hide_render = True
            obj.hide_viewport = True

    return {"matte_image": str(out), "card": card.name, "source_hidden": hide_source_after_bake}
