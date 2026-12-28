"""Impact frames (2-frame B&W flash), radial GPv3 speed lines, and procedural camera-shake curves."""
from __future__ import annotations

import math
from array import array
from typing import Tuple
import bpy
import bmesh


def create_impact_flash(
    scene: bpy.types.Scene,
    frame: int,
    duration: int = 2,
    invert_second: bool = True,
) -> bpy.types.Object:
    """Create a 2-frame high-contrast black-and-white anime impact plane locked right ahead of camera."""
    cam = scene.camera
    mesh = bpy.data.meshes.new(f"ImpactFlash_{frame}")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=2.4)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(f"ImpactFlash_{frame}", mesh)
    scene.collection.objects.link(obj)
    if cam is not None:
        obj.parent = cam
        obj.location = (0.0, 0.0, -1.2)

    mat = bpy.data.materials.new(f"ImpactFlashMat_{frame}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 3.0
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    obj.data.materials.append(mat)

    # Toggle visibility cleanly only across [frame, frame + duration - 1]
    obj.hide_render = True
    obj.keyframe_insert("hide_render", frame=max(1, frame - 1))
    obj.hide_render = False
    em.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    em.inputs["Color"].keyframe_insert("default_value", frame=frame)
    obj.keyframe_insert("hide_render", frame=frame)
    if duration >= 2 and invert_second:
        em.inputs["Color"].default_value = (0.02, 0.02, 0.03, 1.0)
        em.inputs["Color"].keyframe_insert("default_value", frame=frame + 1)
    obj.hide_render = True
    obj.keyframe_insert("hide_render", frame=frame + duration)
    return obj


def create_radial_speed_lines(
    scene: bpy.types.Scene,
    frame_start: int,
    frame_end: int,
    line_count: int = 36,
    color: Tuple[float, float, float, float] = (1.0, 0.96, 0.90, 1.0),
) -> bpy.types.Object:
    """Create camera-parented Grease Pencil v3 radial manga speed lines around screen border."""
    gp = bpy.data.grease_pencils.new(f"SpeedLines_{frame_start}")
    gp.stroke_depth_order = "2D"
    obj = bpy.data.objects.new(f"SpeedLines_{frame_start}", gp)
    scene.collection.objects.link(obj)
    if scene.camera is not None:
        obj.parent = scene.camera
        obj.location = (0.0, 0.0, -1.5)

    mat = bpy.data.materials.new(f"SpeedLinesMat_{frame_start}")
    bpy.data.materials.create_gpencil_data(mat)
    mat.grease_pencil.show_stroke = True
    mat.grease_pencil.show_fill = False
    mat.grease_pencil.color = color
    gp.materials.append(mat)

    layer = gp.layers.new("SpeedLines", set_active=True)
    layer.use_lights = False
    drawing = layer.frames.new(frame_start).drawing
    drawing.add_strokes([2] * line_count)
    pos = array("f")
    rads = array("f")
    for i in range(line_count):
        ang = (i / line_count) * 2.0 * math.pi + ((i * 7) % 5) * 0.015
        r_in = 0.56 + (i % 4) * 0.08
        r_out = 1.48
        pos.extend((math.cos(ang) * r_in, math.sin(ang) * r_in, 0.0))
        pos.extend((math.cos(ang) * r_out, math.sin(ang) * r_out, 0.0))
        w = 0.004 + (i % 3) * 0.004
        rads.append(0.001)
        rads.append(w)
    drawing.attributes["position"].data.foreach_set("vector", pos)
    r_attr = drawing.attributes.get("radius") or drawing.attributes.new("radius", "FLOAT", "POINT")
    r_attr.data.foreach_set("value", rads)
    drawing.tag_positions_changed()
    layer.frames.new(frame_end + 1)
    return obj


def add_camera_shake(
    cam_obj: bpy.types.Object,
    impact_frame: int,
    amplitude: float = 0.14,
    duration: int = 8,
) -> None:
    """Insert decaying procedural camera-shake offsets on top of the active camera animation path."""
    scene = bpy.context.scene
    prev_f = scene.frame_current
    # Sample existing animated camera locations FIRST so we preserve orbital/pan moves!
    sampled = {}
    for k in range(duration):
        f = impact_frame + k
        scene.frame_set(f)
        sampled[f] = tuple(cam_obj.location)
    for k in range(duration):
        fade = 1.0 - (k / max(1, duration))
        f = impact_frame + k
        bx, by, bz = sampled[f]
        cam_obj.location = (
            bx + math.sin(k * 2.7 + 0.5) * amplitude * fade,
            by + math.cos(k * 3.1) * amplitude * 0.4 * fade,
            bz + math.sin(k * 4.3) * amplitude * 0.75 * fade,
        )
        cam_obj.keyframe_insert("location", frame=f)
    scene.frame_set(prev_f)
