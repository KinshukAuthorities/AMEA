"""Reusable open-world city builder, rooftop geometry & dynamic swinging-rope primitives."""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np


def build_rooftop_building(
    name: str,
    bounds: Dict[str, float],
    mat_wall,
    mat_roof,
    mat_trim,
    col,
    *,
    street_z: float = -28.0,
    lip_hex: str = "#ffaa44",
) -> None:
    """Create a full-height skyscraper shaft dropping to `street_z`, wet deck at `bounds['z']`, parapets & glowing lips."""
    from engine.core.blender_utils import bevel_box
    from engine.materials.pbr_library import studio_emissive_mat

    cx = (bounds["x0"] + bounds["x1"]) * 0.5
    cy = (bounds["y0"] + bounds["y1"]) * 0.5
    sx = bounds["x1"] - bounds["x0"]
    sy = bounds["y1"] - bounds["y0"]
    h = bounds["z"] - street_z
    bevel_box(f"{name}_Tower", (sx, sy, h - 0.12), (cx, cy, street_z + (h - 0.12) * 0.5), mat=mat_wall, coll=col, bevel=0.06, segments=1)
    bevel_box(f"{name}_Deck", (sx + 0.18, sy + 0.18, 0.24), (cx, cy, bounds["z"] - 0.12), mat=mat_roof, coll=col, bevel=0.03, segments=2)
    for sgn, side_x in ((-1, bounds["x0"] + 0.22), (1, bounds["x1"] - 0.22)):
        bevel_box(f"{name}_SideWall_{sgn}", (0.42, sy, 0.85), (side_x, cy, bounds["z"] + 0.42), mat=mat_trim, coll=col, bevel=0.025)
    m_lip = studio_emissive_mat(f"{name}_LipGlow", lip_hex, 3.4)
    bevel_box(f"{name}_FrontLip", (sx * 0.72, 0.14, 0.06), (cx, bounds["y1"] - 0.18, bounds["z"] + 0.01), mat=m_lip, coll=col, bevel=0.0, segments=1)
    bevel_box(f"{name}_BackLip", (sx * 0.72, 0.14, 0.06), (cx, bounds["y0"] + 0.18, bounds["z"] + 0.01), mat=m_lip, coll=col, bevel=0.0, segments=1)


def build_city_canyon(
    scene,
    *,
    corridor_x: float = 18.0,
    y_min: float = -25.0,
    y_max: float = 155.0,
    street_z: float = -28.0,
    tower_count: int = 52,
    seed: int = 2026,
    add_landmark_spire: bool = True,
    spire_xy: Tuple[float, float] = (6.0, 152.0),
) -> Dict[str, Any]:
    """Populate a sprawling illuminated skyscraper district around an open central action corridor."""
    import bpy

    from engine.core.blender_utils import bevel_box, get_or_create_collection
    from engine.materials.pbr_library import (
        anodized_metal_mat,
        emissive_glass_mat,
        lacquer_wood_mat,
        skyscraper_window_mat,
        weathered_concrete_mat,
    )

    col = get_or_create_collection("OpenWorld_CityCanyon", scene.collection)
    m_steel = anodized_metal_mat("Mat_City_Steel", "#626d7f", rough=0.32, aniso=0.35)
    m_red = lacquer_wood_mat("Mat_City_SpireRed", "#b8241e", coat=0.36)
    m_warm = skyscraper_window_mat("Mat_CityTower_Warm", "#161926", "#ffcc78", cyan_mix=False)
    m_cool = skyscraper_window_mat("Mat_CityTower_Cool", "#121828", "#6cd4ff", cyan_mix=True)
    m_glass = skyscraper_window_mat("Mat_CityTower_Glass", "#121a2d", "#ffd894", cyan_mix=True)
    m_cyan = emissive_glass_mat("Mat_CityNeon_Cyan", "#70ebff", "#2cd8ff", strength=5.0)
    m_mag = emissive_glass_mat("Mat_CityNeon_Coral", "#ff8496", "#ff3454", strength=4.8)
    m_gold = emissive_glass_mat("Mat_CityNeon_Amber", "#ffdf8c", "#ffaa30", strength=4.6)
    m_street = weathered_concrete_mat("Mat_CityStreet_Dark", "#0d1018")

    bevel_box("CityGround", (260.0, 320.0, 0.5), (0.0, 80.0, street_z - 0.25), mat=m_street, coll=col, bevel=0.0, segments=1)
    for ay in (14.7, 36.5, 61.7):
        bevel_box(f"AvenueGlow_{ay}", (180.0, 1.4, 0.08), (0.0, ay, street_z + 0.05), mat=m_gold, coll=col, bevel=0.0, segments=1)
    for ax in (-corridor_x, corridor_x):
        bevel_box(f"CrossRoadGlow_{ax}", (1.1, 240.0, 0.08), (ax, 70.0, street_z + 0.05), mat=m_cyan, coll=col, bevel=0.0, segments=1)

    rng = random.Random(seed)
    for i in range(int(tower_count)):
        side = rng.choice(["L", "R", "FAR", "BACK"])
        if side == "L":
            bx = rng.uniform(-76.0, -(corridor_x + 3.0))
            by = rng.uniform(y_min, y_max)
            bh = rng.uniform(22.0, 62.0)
        elif side == "R":
            bx = rng.uniform(corridor_x + 3.0, 76.0)
            by = rng.uniform(y_min, y_max)
            bh = rng.uniform(22.0, 64.0)
        elif side == "FAR":
            bx = rng.uniform(-90.0, 90.0)
            by = rng.uniform(108.0, 188.0)
            bh = rng.uniform(26.0, 74.0)
        else:
            bx = rng.uniform(-45.0, 45.0)
            by = rng.uniform(-52.0, y_min + 3.0)
            bh = rng.uniform(22.0, 48.0)
        bw, bd = rng.uniform(8.5, 16.5), rng.uniform(8.5, 16.5)
        bevel_box(f"CityTower_{i}", (bw, bd, bh), (bx, by, street_z + bh * 0.5), mat=rng.choice((m_warm, m_cool, m_glass)), coll=col, bevel=0.08, segments=1)
        if i % 3 == 0:
            bevel_box(f"CityNeon_{i}", (bw * 0.72, 0.25, 0.9), (bx, by - bd * 0.51, street_z + bh - 4.5), mat=rng.choice((m_cyan, m_mag, m_gold)), coll=col, bevel=0.0, segments=1)

    if add_landmark_spire:
        sx, sy = float(spire_xy[0]), float(spire_xy[1])
        for lv, (rb, rt, z0, z1, ms) in enumerate([
            (9.0, 5.2, street_z, street_z + 38.0, m_red),
            (5.2, 2.8, street_z + 38.0, street_z + 66.0, m_steel),
            (2.8, 0.9, street_z + 66.0, street_z + 92.0, m_red),
            (0.9, 0.15, street_z + 92.0, street_z + 114.0, m_steel),
        ]):
            bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=rb, radius2=rt, depth=z1 - z0, location=(sx, sy, (z0 + z1) * 0.5))
            sp = bpy.context.object
            sp.name = f"LandmarkSpire_{lv}"
            sp.data.materials.append(ms)
            for oc in list(sp.users_collection):
                oc.objects.unlink(sp)
            col.objects.link(sp)
        bevel_box("SpireGlowRing", (7.4, 7.4, 1.4), (sx, sy, street_z + 66.0), mat=m_gold, coll=col, bevel=0.2)

    return {"collection": col, "materials": {"warm": m_warm, "cool": m_cool, "glass": m_glass, "steel": m_steel, "red": m_red}}


def build_dynamic_rope(
    name: str,
    anchor: Sequence[float],
    total_len: float,
    col,
    mat=None,
    *,
    num_points: int = 14,
    radius: float = 0.042,
):
    """Create a smooth multi-point 3D hanging rope curve anchored at `anchor` (ready for `bake_dynamic_rope`)."""
    import bpy

    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = float(radius)
    cu.bevel_resolution = 6
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY")
    sp.points.add(max(1, int(num_points) - 1))
    ax, ay, az = float(anchor[0]), float(anchor[1]), float(anchor[2])
    for i in range(int(num_points)):
        z = az - (float(total_len) * i / max(1, int(num_points) - 1))
        sp.points[i].co = (ax, ay, z, 1.0)
    if mat is not None:
        cu.materials.append(mat)
    ob = bpy.data.objects.new(name, cu)
    col.objects.link(ob)
    return ob


def bake_dynamic_rope(
    rope_obj,
    anchor: Sequence[float],
    grip_pts: Sequence[Any],
    lock_mask: np.ndarray,
    total_len: float,
    frames: np.ndarray,
    *,
    grip_index: int = 9,
) -> None:
    """Bake Slotted-Action polyline coordinates so the rope passes cleanly through `anchor -> grip_pts -> whipping tail`."""
    from mathutils import Vector

    from engine.core.motion_clip import bake

    n = len(frames)
    n_pts = len(rope_obj.data.splines[0].points)
    anc = Vector(anchor)
    pts_anim = np.zeros((n, n_pts, 3), dtype=np.float64)
    for k, fv in enumerate(frames):
        gp = Vector(grip_pts[k])
        span_len = (gp - anc).length
        tail_rem = max(0.8, float(total_len) - span_len)
        locked = float(lock_mask[k]) > 0.5
        for p_i in range(n_pts):
            if p_i <= grip_index:
                t = p_i / max(1, grip_index)
                sag = 0.04 * math.sin(t * math.pi) * (1.0 if locked else 2.2)
                pt = anc.lerp(gp, t) + Vector((0.0, sag, -sag * 0.5))
            else:
                t = (p_i - grip_index) / max(1, (n_pts - 1) - grip_index)
                whip = 0.28 * t * math.sin(float(fv) * 0.22 - t * 1.4)
                tail_dir = Vector((0.0, -0.18 if locked else 0.0, -1.0)).normalized()
                pt = gp + tail_dir * (tail_rem * t) + Vector((whip * 0.35, whip, 0.0))
            pts_anim[k, p_i] = tuple(pt)
    for p_i in range(n_pts):
        pts4 = np.ones((n, 4), dtype=np.float64)
        pts4[:, :3] = pts_anim[:, p_i, :]
        bake(rope_obj.data, f"splines[0].points[{p_i}].co", frames, pts4)
