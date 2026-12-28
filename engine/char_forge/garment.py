"""One builder for every garment: cut from the body, optionally drape from the hem. Styles are data."""
import math

import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree

STYLE = {"top": "shoulders", "sleeves": 0.90, "opening": 0.045, "back_only": False, "drape_from": "waist",
         "hem": None, "flare": 0.85, "sway": 0.13, "offset": 0.018, "hood": False, "color_hex": None}
PRESETS = {
    "jacket": {},
    "coat": {"hem": 0.2, "hood": True},
    "dress": {"opening": 0.0, "sleeves": 0.3, "hem": 0.4, "sway": 0.0},
    "skirt": {"top": "waist", "sleeves": 0.0, "opening": 0.0, "hem": 0.4, "sway": 0.0},
    "cape": {"back_only": True, "sleeves": 0.0, "opening": 0.0, "drape_from": "chest",
             "hem": 0.25, "flare": 0.6, "offset": 0.022},
}


def resolve_style(spec):
    return {**STYLE, **PRESETS.get(spec.get("type", "jacket"), {}), **spec}


def build_garment(name, arm, body, bone_map, mat, col, style):
    bones = arm.data.bones
    hips = bones[bone_map["hips"]]
    rim = (bones[bone_map["chest"]].head_local.z + 0.03 if style["drape_from"] == "chest"
           else bones[bone_map["spine"]].head_local.z - 0.02)
    shoulder = abs(bones[bone_map["upper_arm_L"]].head_local.x)
    cuff = shoulder + 0.02 + style["sleeves"] * (abs(bones[bone_map["hand_L"]].head_local.x) - shoulder - 0.02)
    keep = {hips.name} | {b.name for b in hips.children_recursive}
    for key in ("neck", "hand_L", "hand_R", "upper_leg_L", "upper_leg_R"):
        root = bones[bone_map[key]]
        keep -= {root.name} | {b.name for b in root.children_recursive}

    ob = body.copy()
    ob.data = body.data.copy()
    ob.name = ob.data.name = name
    col.objects.link(ob)
    groups = {g.index for g in ob.vertex_groups if g.name in keep}
    index = {k: (ob.vertex_groups.get(bone_map[k]) or ob.vertex_groups.new(name=bone_map[k])).index
             for k in ("hips", "chest", "upper_leg_L", "upper_leg_R", "lower_leg_L", "lower_leg_R")}
    pin = ob.vertex_groups.new(name="amea_pin").index
    layer = {i: s.material.name.lower() for i, s in enumerate(ob.material_slots) if s.material}

    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    opening = style["opening"]
    cuts = [((0, 0, rim), (0, 0, 1)), ((cuff, 0, 0), (1, 0, 0)), ((-cuff, 0, 0), (1, 0, 0))]
    cuts += [((x, 0, 0), (1, 0, 0)) for x in (-opening, opening) if opening]
    for co, no in cuts:
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no)
    bm.normal_update()
    deform = bm.verts.layers.deform.verify()

    def wanted(f):
        c, n = f.calc_center_median(), f.normal
        kind = layer.get(f.material_index, "")
        return (("skin" in kind or "tops" in kind) and c.z > rim and abs(c.x) < cuff
                and all(sum(w for g, w in v[deform].items() if g in groups) > 0.5 for v in f.verts)
                and not (abs(c.x) < opening and n.y < -0.2)
                and (style["top"] != "waist" or c.z < rim + 0.07)
                and (not style["back_only"] or n.y > 0.2))

    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not wanted(f)], context="FACES")

    # Remove tiny disconnected collar/armpit sliver islands (< 12 faces) that cause floating red necklace teeth!
    seen_f = set()
    islands = []
    for f in bm.faces:
        if f in seen_f:
            continue
        comp = []
        stack = [f]
        seen_f.add(f)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for e in cur.edges:
                for lf in e.link_faces:
                    if lf not in seen_f:
                        seen_f.add(lf)
                        stack.append(lf)
        islands.append(comp)
    if len(islands) > 1:
        biggest = max(len(c) for c in islands)
        tiny = [f for c in islands if len(c) < min(16, biggest) for f in c]
        if tiny:
            bmesh.ops.delete(bm, geom=tiny, context="FACES")

    # Smooth boundary lapel/collar edges (Laplacian pass) so cut lines stay tailored & crisp!
    for _ in range(3):
        b_verts = [v for v in bm.verts if v.is_boundary]
        moves = {}
        for v in b_verts:
            bn = [e.other_vert(v) for e in v.link_edges if e.is_boundary]
            if len(bn) == 2:
                moves[v] = v.co.lerp((bn[0].co + bn[1].co) * 0.5, 0.42)
        for v, pos in moves.items():
            v.co = pos

    ring = [e for e in bm.edges if e.is_boundary and "tops" in layer.get(e.link_faces[0].material_index, "")
            and all(abs(v.co.z - rim) < 1e-3 for v in e.verts)]
    bm.normal_update()
    for v, n in [(v, v.normal.copy()) for v in bm.verts]:
        # Extra clean clearance at waist hem & sleeves so inner shirt/wrists NEVER tear through during leans!
        off = style["offset"]
        if abs(v.co.x) > shoulder + 0.04:
            off = max(off, 0.017)
        elif v.co.z < rim + 0.07:
            off = max(off, 0.022)
        v.co += n * off
        v[deform][pin] = 1.0
    for f in bm.faces:
        f.material_index, f.smooth = 0, True

    if style["hem"] is not None and ring:
        hem = bones[bone_map["foot_L"]].head_local.z + style["hem"]
        rim_verts = list({v for e in ring for v in e.verts})
        bmesh.ops.remove_doubles(bm, verts=rim_verts, dist=0.012)  # no sliver edges in the cloth
        ring = [e for e in bm.edges if e.is_boundary and all(abs(v.co.z - rim) < 0.016 for v in e.verts)]
        points = [v.co for e in ring for v in e.verts]
        rx = max(abs(p.x) for p in points)
        cy = (max(p.y for p in points) + min(p.y for p in points)) / 2
        left = 1 if bones[bone_map["upper_leg_L"]].head_local.x > 0 else -1
        knee = bones[bone_map["lower_leg_L"]].head_local.z
        rows, previous = 18, 1.0
        # Arms are excluded so the drape only has to clear hips and legs.
        arm_x = shoulder + 0.02
        solid = BVHTree.FromPolygons([v.co for v in body.data.vertices], [
            list(p.vertices) for p in body.data.polygons
            if all(abs(body.data.vertices[i].co.x) < arm_x for i in p.vertices)])
        for j in range(1, rows + 1):
            t = j / rows
            flare = 1 + style["flare"] * t ** 1.3
            new = bmesh.ops.extrude_edge_only(bm, edges=ring)["geom"]
            verts = {v for v in new if isinstance(v, bmesh.types.BMVert)}
            ring = [e for e in new if isinstance(e, bmesh.types.BMEdge) and all(v in verts for v in e.verts)]
            for v in verts:
                v.co.x *= flare / previous
                v.co.y = cy + (v.co.y - cy) * flare / previous + style["sway"] * (t * t - ((j - 1) / rows) ** 2)
                v.co.z -= (v.co.z - hem) / (rows - j + 1)
                out = Vector((v.co.x, v.co.y - cy, 0))
                radius = out.length
                out.normalize()
                hit = solid.ray_cast(Vector((0, cy, v.co.z)) + out, -out, 1.0)[0]
                if hit is not None:  # never start a row inside the body
                    need = Vector((hit.x, hit.y - cy, 0)).length + 0.022
                    if radius < need:
                        v.co.x, v.co.y = out.x * need, cy + out.y * need
                side = max(0.0, min(1.0, 0.5 + left * v.co.x / max(rx, 1e-4)))
                follow = min(0.95 if v.co.y < cy else 0.6, t * 2.2)
                shin = max(0.0, min(1.0, (knee + 0.08 - v.co.z) / 0.16))
                goal = {index["hips"]: 1 - follow}
                for leg, share in (("L", side), ("R", 1 - side)):
                    goal[index["upper_leg_" + leg]] = follow * share * (1 - shin)
                    goal[index["lower_leg_" + leg]] = follow * share * shin
                v[deform].clear()
                for g, w in goal.items():
                    v[deform][g] = w
                v[deform][pin] = max(0.25 - 0.17 * t, 1 - j / 4)  # soft hold on the posed shape, looser at the hem
            previous = flare

    if style["hood"]:
        neck = bones[bone_map["neck"]].head_local
        grid = []
        for j in range(9):
            t, row = j / 8, []
            for i in range(17):
                s = i / 8 - 1
                a, bulge = s * math.radians(105), math.sin(math.pi * t)
                v = bm.verts.new((math.sin(a) * (0.085 + 0.025 * bulge),
                                  neck.y + math.cos(a) * 0.07 + 0.07 * bulge * (1 - s * s) + 0.015 * t,
                                  neck.z + 0.025 - 0.17 * t * (1 - 0.7 * s * s)))
                v[deform][index["chest"]] = v[deform][pin] = 1.0
                row.append(v)
            grid.append(row)
        for a, b in zip(grid, grid[1:]):
            for i in range(16):
                bm.faces.new((a[i], a[i + 1], b[i + 1], b[i])).smooth = True

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    # Add clean garment wall thickness slightly outward so cuffs/lapels look tailored instead of paper-thin!
    sol = ob.modifiers.new("GarmentThick", "SOLIDIFY")
    sol.thickness = 0.0028
    sol.offset = 1.0
    sol.use_even_offset = False
    sol.use_quality_normals = True
    sol.thickness_clamp = 1.5
    if "custom_normal" in ob.data.attributes:
        ob.data.attributes.remove(ob.data.attributes["custom_normal"])
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    return ob


def slim_sleeves(body, arm, bone_map, radius=0.04):
    """Pull loose shirt sleeves in around the upper-arm axis so outer layers can sit over them."""
    slots = {i for i, s in enumerate(body.material_slots) if s.material and "tops" in s.material.name.lower()}
    ends = [arm.data.bones[bone_map[k]].head_local for k in ("upper_arm_L", "upper_arm_R")]
    for i in {i for p in body.data.polygons if p.material_index in slots for i in p.vertices}:
        v = body.data.vertices[i]
        t = min(1.0, max(0.0, (abs(v.co.x) - 0.1) / 0.04))
        axis = next(a for a in ends if a.x * v.co.x >= 0)
        d = Vector((0, v.co.y - axis.y, v.co.z - axis.z))
        if t and d.length > radius and v.co.z > axis.z - 0.09:
            v.co -= d * t * (1 - radius / d.length)
    body.data.update()
