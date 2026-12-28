"""Parametric kitbash & vector decal factory: Bezier hair locks, blades, and SVG -> Grease Pencil."""
from __future__ import annotations

import math
import re
from array import array
from typing import List, Optional, Sequence, Tuple
import bpy


def build_hair_lock(
    name: str,
    points: Sequence[Tuple[float, float, float]],
    radii: Optional[Sequence[float]] = None,
    mat: Optional[bpy.types.Material] = None,
    collection: Optional[bpy.types.Collection] = None,
) -> bpy.types.Object:
    """Extrude a tapered anime hair lock along a smooth 3D Bezier curve."""
    c_data = bpy.data.curves.new(name, type="CURVE")
    c_data.dimensions = "3D"
    c_data.resolution_u = 8
    c_data.bevel_depth = 0.06
    c_data.bevel_resolution = 4
    c_data.use_fill_caps = True

    sp = c_data.splines.new("BEZIER")
    n = len(points)
    sp.bezier_points.add(max(0, n - 1))
    for i, p in enumerate(points):
        bp = sp.bezier_points[i]
        bp.co = p
        bp.handle_left_type = "AUTO"
        bp.handle_right_type = "AUTO"
        bp.radius = radii[i] if radii and i < len(radii) else max(0.05, 1.0 - (i / max(1, n - 1)) ** 1.15)

    obj = bpy.data.objects.new(name, c_data)
    if mat is not None:
        obj.data.materials.append(mat)
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def build_parametric_blade(
    name: str,
    length: float = 1.05,
    curve_bend: float = 0.08,
    width: float = 0.045,
    mat: Optional[bpy.types.Material] = None,
    collection: Optional[bpy.types.Collection] = None,
) -> bpy.types.Object:
    """Extrude a curved, tapered anime katana/blade profile along a Bezier spine."""
    prof = bpy.data.curves.new(f"{name}_Profile", type="CURVE")
    prof.dimensions = "2D"
    sp_p = prof.splines.new("POLY")
    sp_p.use_cyclic_u = True
    sp_p.points.add(3)
    for bp, co in zip(sp_p.points, [(0.0, width * 0.5, 0.0, 1.0), (width * 0.16, 0.0, 0.0, 1.0), (0.0, -width * 0.5, 0.0, 1.0), (-width * 0.16, 0.0, 0.0, 1.0)]):
        bp.co = co
    prof_obj = bpy.data.objects.new(f"{name}_Profile", prof)
    (collection or bpy.context.scene.collection).objects.link(prof_obj)
    prof_obj.hide_render = True
    prof_obj.hide_viewport = True

    pts = [(0.0, -curve_bend * ((i / 4.0) ** 2), length * (i / 4.0)) for i in range(5)]
    blade = build_hair_lock(name, pts, radii=[1.0, 0.96, 0.88, 0.72, 0.02], mat=mat, collection=collection)
    blade.data.bevel_mode = "OBJECT"
    blade.data.bevel_object = prof_obj
    return blade


_SVG_TOK = re.compile(r"[MLZ]|[-+]?(?:\d*\.\d+|\d+\.?\d*)")


def svg_paths_to_grease_pencil(
    name: str,
    svg_paths: Sequence[str],
    stroke_color: Sequence[float] = (0.20, 0.88, 1.0, 1.0),
    line_radius: float = 0.015,
    scale: float = 0.01,
    collection: Optional[bpy.types.Collection] = None,
) -> bpy.types.Object:
    """Convert mathematical SVG M/L/Z paths (magic circles, HUD decals, kimono motifs) into GPv3."""
    gp = bpy.data.grease_pencils.new(name)
    gp.stroke_depth_order = "2D"
    obj = bpy.data.objects.new(name, gp)
    (collection or bpy.context.scene.collection).objects.link(obj)
    layer = gp.layers.new("VectorDecal", set_active=True)
    layer.use_lights = False
    drawing = layer.frames.new(bpy.context.scene.frame_start).drawing

    mat = bpy.data.materials.new(f"{name}_Mat")
    bpy.data.materials.create_gpencil_data(mat)
    mat.grease_pencil.show_stroke = True
    mat.grease_pencil.show_fill = False
    mat.grease_pencil.color = tuple(float(c) for c in (list(stroke_color) + [1.0])[:4])
    gp.materials.append(mat)

    strokes: List[Tuple[List[Tuple[float, float, float]], bool]] = []
    for d in svg_paths:
        toks = _SVG_TOK.findall(d)
        i, cmd, cur = 0, None, []
        while i < len(toks):
            if toks[i].isalpha():
                cmd = toks[i]
                i += 1
            if cmd == "Z":
                if len(cur) >= 2:
                    strokes.append((cur, True))
                cur = []
                continue
            if cmd in ("M", "L") and i + 1 < len(toks):
                x, y = float(toks[i]) * scale, float(toks[i + 1]) * scale
                i += 2
                if cmd == "M" and len(cur) >= 2:
                    strokes.append((cur, False))
                    cur = []
                cur.append((x, 0.0, y))
                cmd = "L"
            else:
                i += 1
        if len(cur) >= 2:
            strokes.append((cur, False))

    if strokes:
        drawing.add_strokes([len(s[0]) for s in strokes])
        pos = array("f")
        rads = array("f")
        cyc = []
        for pts, closed in strokes:
            for p in pts:
                pos.extend(p)
                rads.append(line_radius)
            cyc.append(closed)
        drawing.attributes["position"].data.foreach_set("vector", pos)
        r_attr = drawing.attributes.get("radius") or drawing.attributes.new("radius", "FLOAT", "POINT")
        r_attr.data.foreach_set("value", rads)
        c_attr = drawing.attributes.get("cyclic") or drawing.attributes.new("cyclic", "BOOLEAN", "CURVE")
        c_attr.data.foreach_set("value", cyc)
        drawing.tag_positions_changed()
    return obj
