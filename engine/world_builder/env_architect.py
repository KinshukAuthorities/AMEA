"""Procedural anime environment architect with architectural detail (windows, curved torii, bevels, warm practicals)."""
from __future__ import annotations

import math
import random
from typing import Dict, List, Tuple
import bpy
import bmesh

from engine.core.blender_utils import bevel_box, get_or_create_collection, lathe_obj, rgb, tube_obj
from engine.materials.pbr_library import (
    anodized_metal_mat,
    botanical_leaf_mat,
    emissive_glass_mat,
    lacquer_wood_mat,
    weathered_concrete_mat,
    wet_concrete_mat,
    wood_mat,
)
from engine.shaders.cel_shader import build_cel_material
from engine.shaders.painterly_shader import build_painterly_material


def _make_scatter_modifier(ground_obj: bpy.types.Object, source_obj: bpy.types.Object, seed: int, density: float, scale_min: float = 0.85, scale_max: float = 1.25) -> None:
    gn_name = f"GN_Scatter_{source_obj.name}"
    ng = bpy.data.node_groups.new(gn_name, "GeometryNodeTree")
    ng.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    n_in = ng.nodes.new("NodeGroupInput")
    n_out = ng.nodes.new("NodeGroupOutput")
    n_dist = ng.nodes.new("GeometryNodeDistributePointsOnFaces")
    n_dist.inputs["Density"].default_value = density
    n_dist.inputs["Seed"].default_value = seed

    n_info = ng.nodes.new("GeometryNodeObjectInfo")
    n_info.inputs["Object"].default_value = source_obj
    n_info.transform_space = "RELATIVE"

    n_inst = ng.nodes.new("GeometryNodeInstanceOnPoints")
    n_rand = ng.nodes.new("FunctionNodeRandomValue")
    n_rand.data_type = "FLOAT"
    val_in = [s for s in n_rand.inputs if s.enabled and s.type == "VALUE"]
    val_in[0].default_value = scale_min
    val_in[1].default_value = scale_max
    n_rand.inputs["Seed"].default_value = seed + 17
    rand_out = [s for s in n_rand.outputs if s.enabled and s.type == "VALUE"][0]

    n_join = ng.nodes.new("GeometryNodeJoinGeometry")
    n_real = ng.nodes.new("GeometryNodeRealizeInstances")

    ng.links.new(n_in.outputs["Geometry"], n_dist.inputs["Mesh"])
    ng.links.new(n_dist.outputs["Points"], n_inst.inputs["Points"])
    ng.links.new(n_info.outputs["Geometry"], n_inst.inputs["Instance"])
    ng.links.new(rand_out, n_inst.inputs["Scale"])
    ng.links.new(n_inst.outputs["Instances"], n_real.inputs["Geometry"])
    ng.links.new(n_in.outputs["Geometry"], n_join.inputs["Geometry"])
    ng.links.new(n_real.outputs["Geometry"], n_join.inputs["Geometry"])
    ng.links.new(n_join.outputs["Geometry"], n_out.inputs["Geometry"])

    mod = ground_obj.modifiers.new(name=f"Scatter_{source_obj.name}", type="NODES")
    mod.node_group = ng


def build_ghibli_tree(
    name: str,
    location: Tuple[float, float, float],
    col: bpy.types.Collection,
    seed: int = 1,
    scale: float = 1.0,
    render_style: str = "studio_pbr",
) -> bpy.types.Object:
    """Multi-cluster tree with tapered curved trunk & spherical normals (Cycles-safe PBR by default)."""
    rng = random.Random(seed)
    if render_style == "cel":
        trunk_mat = build_painterly_material("Mat_Bark_Ghibli", base_color=(0.24, 0.16, 0.12), shadow_color=(0.10, 0.07, 0.09), brush_scale=16.0)
        leaf_mat = build_painterly_material("Mat_Leaf_Ghibli", base_color=(0.20, 0.50, 0.28), shadow_color=(0.08, 0.22, 0.24), brush_scale=24.0)
    else:
        trunk_mat = wood_mat("Mat_Bark_Studio", dark="#261810", mid="#3b2619", light="#523724", rough=0.82)
        leaf_mat = botanical_leaf_mat("Mat_Leaf_Studio", base="#18422b", tip="#2f6e44")

    trunk = tube_obj(
        f"{name}_Trunk",
        [(0.0, 0.0, 0.0), (rng.uniform(-0.12, 0.12) * scale, rng.uniform(-0.10, 0.10) * scale, 1.15 * scale), (0.0, 0.0, 2.35 * scale)],
        0.24 * scale,
        radii=[1.0, 0.68, 0.34],
        mat=trunk_mat,
        coll=col,
        spline_type="BEZIER",
    )
    trunk.location = location

    mesh_c = bpy.data.meshes.new(f"{name}_Canopy")
    bm = bmesh.new()
    centers = [(0.0, 0.0, 2.45 * scale, 1.18 * scale)]
    for i in range(6):
        a = i * (math.pi * 2.0 / 6.0) + rng.uniform(-0.28, 0.28)
        r = rng.uniform(0.58, 1.05) * scale
        centers.append((math.cos(a) * r, math.sin(a) * r, rng.uniform(1.85, 2.85) * scale, rng.uniform(0.56, 0.88) * scale))
    for cx, cy, cz, rad in centers:
        ret = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=rad)
        for v in ret["verts"]:
            v.co.x += cx
            v.co.y += cy
            v.co.z += cz
    bm.to_mesh(mesh_c)
    bm.free()
    for poly in mesh_c.polygons:
        poly.use_smooth = True

    if hasattr(mesh_c, "normals_split_custom_set"):
        center_z = 2.35 * scale
        custom_norms = []
        for poly in mesh_c.polygons:
            for li in poly.loop_indices:
                v = mesh_c.vertices[mesh_c.loops[li].vertex_index].co
                dx, dy, dz = v.x, v.y, (v.z - center_z)
                ln = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
                custom_norms.append((dx / ln, dy / ln, dz / ln))
        try:
            mesh_c.normals_split_custom_set(custom_norms)
        except Exception:
            pass

    canopy = bpy.data.objects.new(f"{name}_Canopy", mesh_c)
    canopy.parent = trunk
    canopy.data.materials.append(leaf_mat)
    col.objects.link(canopy)
    return trunk


def build_anime_cityscape(
    scene: bpy.types.Scene,
    seed: int = 42,
    theme: str = "shrine_rooftop",
    radius: float = 18.0,
    render_style: str = "studio_pbr",
) -> Dict[str, object]:
    """Generate rich modular shrine rooftop / cityscape (Cycles-safe PBR default; explicit 'cel' opt-in)."""
    rng = random.Random(seed)
    env_col = get_or_create_collection("World_Environment", scene.collection)
    prop_col = get_or_create_collection("World_Props", env_col)

    if render_style == "cel":
        mat_ground = build_painterly_material("Mat_Plaza_Stone", base_color=(0.14, 0.14, 0.22), shadow_color=(0.05, 0.05, 0.11), brush_scale=14.0)
        mat_bldg = build_painterly_material("Mat_Concrete_Wall", base_color=(0.18, 0.19, 0.30), shadow_color=(0.07, 0.08, 0.16), brush_scale=16.0)
        mat_red = build_cel_material("Mat_Torii_Vermilion", base_color=(0.82, 0.15, 0.18), shadow_color=(0.30, 0.05, 0.10), rim_color=(1.0, 0.65, 0.45))
        mat_dark = build_cel_material("Mat_Obsidian_Trim", base_color=(0.07, 0.08, 0.13), shadow_color=(0.03, 0.03, 0.07), rim_color=(0.55, 0.68, 0.98))
    else:
        mat_ground = wet_concrete_mat("Mat_Plaza_WetConcrete", base_hex="#222531", puddle_min=0.07, dry_max=0.60)
        mat_bldg = weathered_concrete_mat("Mat_Concrete_Wall_PBR", base_hex="#2c303e")
        mat_red = lacquer_wood_mat("Mat_Torii_Vermilion_PBR", base_hex="#a8241c", coat=0.38)
        mat_dark = anodized_metal_mat("Mat_Obsidian_Trim_PBR", color="#1b1f2c", rough=0.30)

    mat_win = emissive_glass_mat("Mat_Window_Warm", base_hex="#ffdf9a", emit_hex="#ffca6b", strength=3.8)
    mat_glow = emissive_glass_mat("Mat_Vending_Glow", base_hex="#9ceeff", emit_hex="#52dcff", strength=4.2)

    mesh_g = bpy.data.meshes.new("Plaza_Ground")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=8, y_segments=8, size=radius)
    bm.to_mesh(mesh_g)
    bm.free()
    ground = bpy.data.objects.new("Plaza_Ground", mesh_g)
    ground.data.materials.append(mat_ground)
    env_col.objects.link(ground)

    # Subtle stone tile grooves on central arena
    for r_i in (-2.5, 0.0, 2.5):
        bevel_box(f"Plaza_StripX_{r_i}", (radius * 1.1, 0.05, 0.015), (0.0, r_i, 0.006), mat=mat_dark, coll=env_col, bevel=0.005, segments=1)
        bevel_box(f"Plaza_StripY_{r_i}", (0.05, radius * 1.1, 0.015), (r_i, 0.0, 0.006), mat=mat_dark, coll=env_col, bevel=0.005, segments=1)

    bldg_objs: List[bpy.types.Object] = []
    for i in range(12):
        ang = (i / 12.0) * math.pi * 2.0
        if abs(math.sin(ang) - 1.0) < 0.28 and theme == "shrine_rooftop":
            continue
        dist = radius * rng.uniform(0.76, 1.08)
        bw, bd, bh = rng.uniform(3.0, 5.4), rng.uniform(3.0, 5.0), rng.uniform(6.5, 16.5)
        bx, by = math.cos(ang) * dist, math.sin(ang) * dist
        bldg = bevel_box(f"Building_{i}", (bw, bd, bh), (bx, by, bh * 0.5 - 0.1), mat=mat_bldg, coll=env_col, bevel=0.08, segments=2, rot=(0.0, 0.0, ang))
        # Roof parapet + lit window bands facing plaza center!
        bevel_box(f"BuildingCap_{i}", (bw + 0.18, bd + 0.18, 0.28), (0.0, 0.0, bh * 0.5 + 0.04), mat=mat_dark, parent=bldg, coll=env_col, bevel=0.04, segments=1)
        for wz in range(2, int(bh) - 1, 2):
            if rng.random() < 0.65:
                bevel_box(f"Win_{i}_{wz}", (0.08, bd * 0.62, 0.38), (-bw * 0.5 - 0.02, 0.0, wz - bh * 0.5), mat=mat_win, parent=bldg, coll=env_col, bevel=0.0, segments=1)
        bldg_objs.append(bldg)

    # Sculpted Hero Vermilion Torii Gate with stone base pedestals & curved Kasagi lintel
    for sx, side in ((-3.1, "L"), (3.1, "R")):
        lathe_obj(f"Torii_Base_{side}", [(0, 0), (0.46, 0), (0.42, 0.55), (0.31, 0.72), (0, 0.72)], segments=20, mat=mat_dark, coll=env_col, subsurf=0).location = (sx, 8.5, 0.0)
        lathe_obj(f"Torii_Pillar_{side}", [(0.29, 0.68), (0.24, 5.65)], segments=24, mat=mat_red, coll=env_col, subsurf=0).location = (sx, 8.5, 0.0)
    bevel_box("Torii_Nuki", (8.4, 0.34, 0.36), (0.0, 8.5, 4.55), mat=mat_red, coll=env_col, bevel=0.04, segments=2)
    bevel_box("Torii_Gakuzuka", (0.58, 0.42, 0.92), (0.0, 8.5, 5.15), mat=mat_dark, coll=env_col, bevel=0.03, segments=1)
    # Curved upward-sweeping top Kasagi beam
    kasagi_pts = [(-5.0 + 10.0 * (i / 12.0), 8.5, 5.65 + 0.58 * (((i / 12.0) * 2.0 - 1.0) ** 2)) for i in range(13)]
    tube_obj("Torii_Kasagi", kasagi_pts, 0.30, mat=mat_dark, coll=env_col, bevel_res=5)

    # Stone lanterns flanking the Torii with warm glowing cores
    for sx, side in ((-4.8, "L"), (4.8, "R")):
        lathe_obj(f"Lantern_{side}", [(0, 0), (0.42, 0), (0.32, 0.25), (0.14, 0.35), (0.14, 1.35), (0.34, 1.48), (0.26, 1.52), (0.0, 1.52)], segments=8, mat=mat_bldg, coll=env_col, subsurf=0).location = (sx, 6.2, 0.0)
        bevel_box(f"LanternGlow_{side}", (0.24, 0.24, 0.32), (sx, 6.2, 1.66), mat=mat_win, coll=env_col, bevel=0.04, segments=1)
        lathe_obj(f"LanternRoof_{side}", [(0.45, 1.82), (0.12, 2.06), (0.0, 2.18)], segments=8, mat=mat_dark, coll=env_col, subsurf=0).location = (sx, 6.2, 0.0)

    vm = bevel_box("Vending_Machine", (1.12, 0.74, 1.98), (-5.8, 3.6, 0.99), mat=mat_red, coll=prop_col, bevel=0.05, segments=2)
    bevel_box("Vending_Screen", (0.86, 0.07, 0.92), (-5.8, 3.22, 1.24), mat=mat_glow, coll=prop_col, bevel=0.02, segments=1)

    pole_a = bevel_box("PowerPole_A", (0.18, 0.18, 7.2), (-7.2, 4.8, 3.6), mat=mat_dark, coll=prop_col, bevel=0.02, segments=1)
    pole_b = bevel_box("PowerPole_B", (0.18, 0.18, 7.2), (7.2, 4.8, 3.6), mat=mat_dark, coll=prop_col, bevel=0.02, segments=1)
    wire = tube_obj("PowerLine", [(-7.2, 4.8, 6.7), (0.0, 4.8, 5.45), (7.2, 4.8, 6.7)], 0.024, mat=mat_dark, coll=prop_col, spline_type="BEZIER")

    proto_mesh = bpy.data.meshes.new("Scatter_Lantern_Proto")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=0.18)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.03, segments=1, affect="EDGES", clamp_overlap=True)
    bm.to_mesh(proto_mesh)
    bm.free()
    proto = bpy.data.objects.new("Scatter_Stone_Proto", proto_mesh)
    proto.location = (999.0, 999.0, -99.0)
    proto.data.materials.append(mat_bldg)
    prop_col.objects.link(proto)
    _make_scatter_modifier(ground, proto, seed=seed, density=0.03, scale_min=0.5, scale_max=1.3)

    t1 = build_ghibli_tree("GhibliTree_L", (-7.8, 8.2, 0.0), env_col, seed=seed + 1, scale=1.18, render_style=render_style)
    t2 = build_ghibli_tree("GhibliTree_R", (7.6, 8.8, 0.0), env_col, seed=seed + 2, scale=1.08, render_style=render_style)

    return {
        "collection": env_col,
        "ground": ground,
        "buildings": bldg_objs,
        "props": [vm, pole_a, pole_b, wire],
        "trees": [t1, t2],
    }
