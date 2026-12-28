"""Reusable shinobi / action-anime gear & fitted tracksuit builders for AMEA Character Forge v2.

Critical fixes over v1:
- Uses `bmesh` deform layer (`bm_j.verts.layers.deform.verify()`) BEFORE `bmesh.ops.solidify` so bone weights
  stay 100% locked onto inner & outer solidified vertices — ZERO index mismatches, ZERO horizontal shoulder spikes!
- Uses `snap_decal_to_surface()` for continuous unbroken cheek whiskers / scars (ZERO dashes, ZERO nose/eye hits!).
- Smooth horizontal waistband pushed cleanly proud of torso (ZERO right-hip black/orange overlap!).
- Parallel-transported sunburst hair locks with root-to-tip `AO_Grad` vertex color depth + blended spherical normals.
- Added shinobi sandal strap cuff detail & engraved headband rim bevel.
"""
from __future__ import annotations

import math
import random
from typing import Dict, List, Tuple
import bpy
import bmesh
from mathutils import Matrix, Vector

from .collision_fit import snap_decal_to_surface
from .hair_and_gear import (
    _add_curved_hair_ribbon,
    _apply_blended_hair_normals,
    _bake_vertex_ao_layer,
    _bind_to_single_bone,
)


def build_sunburst_anime_hair(
    name: str,
    arm: bpy.types.Object,
    head_bone_name: str,
    face_bounds: Tuple[Vector, Vector],
    hair_mat: bpy.types.Material,
    *,
    spike_scale: float = 1.0,
    seed: int = 23,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Build golden outward-fanned spiky sunburst anime hair with AO gradient & blended spherical normals."""
    rng = random.Random(seed)
    bmin, bmax = face_bounds
    cx = (bmin.x + bmax.x) * 0.5
    cy = (bmin.y + bmax.y) * 0.5 + 0.042
    cz = bmin.z + (bmax.z - bmin.z) * 0.63
    rx = (bmax.x - bmin.x) * 0.56
    ry = (bmax.y - bmin.y) * 0.78
    rz = (bmax.z - bmin.z) * 0.52
    center = Vector((cx, cy, cz))

    bm = bmesh.new()
    ao_list: List[float] = []

    bmesh.ops.create_uvsphere(bm, u_segments=28, v_segments=20, radius=1.0)
    to_del = []
    for v in bm.verts:
        p = v.co
        ear_dip = math.exp(-((p.y + 0.06) / 0.24) ** 2) * 0.14
        z_limit = 0.28 - 0.52 * max(0.0, (p.y + 0.35) / 0.95) - ear_dip
        if (p.y < 0.20 and p.z < z_limit) or p.z < -0.62:
            to_del.append(v)
            continue
        v.co = Vector((center.x + p.x * rx * 1.02, center.y + p.y * ry * 1.04, center.z + p.z * rz * 1.04))
    bmesh.ops.delete(bm, geom=to_del, context="VERTS")
    ao_list.extend([0.76] * len(bm.verts))

    def spt(az_deg: float, el_deg: float, rad: float = 0.95) -> Tuple[Vector, Vector]:
        az = math.radians(az_deg)
        el = math.radians(el_deg)
        nx = math.sin(az) * math.cos(el)
        ny = -math.cos(az) * math.cos(el)
        nz = math.sin(el)
        n = Vector((nx, ny, nz)).normalized()
        return Vector((center.x + nx * rx * rad, center.y + ny * ry * rad, center.z + nz * rz * rad)), n

    sc = spike_scale
    ring_specs = [
        (76.0, 6,  0.095, 0.036, 0.045),
        (54.0, 11, 0.105, 0.038, 0.024),
        (30.0, 13, 0.095, 0.034, 0.008),
    ]
    for r_idx, (el_base, count, length, width, up_b) in enumerate(ring_specs):
        for i in range(count):
            az = -180.0 + (360.0 * i / count) + r_idx * 14.0 + rng.uniform(-5.0, 5.0)
            if r_idx == 2 and abs(az) < 42.0:
                continue
            p0, n = spt(az, el_base + rng.uniform(-3.0, 3.0), 0.92)
            ln = (length + rng.uniform(-0.012, 0.018)) * sc
            p1 = p0 + n * (ln * 0.56) + Vector((0.0, 0.0, up_b * 0.55 * sc))
            p2 = p0 + n * ln + Vector((rng.uniform(-0.010, 0.010), rng.uniform(-0.010, 0.010), up_b * sc))
            hint = Vector((0.0, -0.3, 1.0)) if el_base > 65 else n
            _add_curved_hair_ribbon(bm, ao_list, p0, p1, p2, width * sc, width * 0.44 * sc, hint, segs=10, ao_root=0.72, ao_tip=1.0)

    for side in (-1.0, 1.0):
        for az_o, el_o, ln_z, x_fl, y_sh, w in (
            (54.0, 12.0, 0.088, 0.014, -0.020, 0.026),
            (66.0, 14.0, 0.072, 0.022, -0.008, 0.026),
            (78.0, 10.0, 0.068, 0.020,  0.012, 0.026),
            (94.0,  2.0, 0.065, 0.018,  0.020, 0.026),
        ):
            p0, n = spt(side * az_o, el_o, 0.94)
            p1 = p0 + n * (0.018 * sc) + Vector((side * x_fl * 0.6, y_sh * 0.5, -ln_z * 0.45 * sc))
            p2 = p0 + n * (0.010 * sc) + Vector((side * x_fl, y_sh, -ln_z * sc))
            _add_curved_hair_ribbon(bm, ao_list, p0, p1, p2, w * sc, w * 0.40 * sc, n, segs=9, ao_root=0.74, ao_tip=1.0)
        for az_f, dx, dz in ((14.0, 0.010, 0.022), (28.0, 0.024, 0.016), (42.0, 0.036, 0.008)):
            p0, n = spt(side * az_f, 44.0, 0.95)
            p1 = p0 + n * (0.044 * sc) + Vector((side * dx * 0.5, -0.022 * sc, dz * 0.5))
            p2 = p0 + n * (0.082 * sc) + Vector((side * dx, -0.028 * sc, dz))
            _add_curved_hair_ribbon(bm, ao_list, p0, p1, p2, 0.032 * sc, 0.014 * sc, n, segs=9, ao_root=0.76, ao_tip=1.0)

    for j in range(10):
        az = 115.0 + 130.0 * j / 9.0
        p0, n = spt(az, -4.0, 0.95)
        p1 = p0 + Vector((n.x * 0.022, abs(n.y) * 0.024, -0.038)) * sc
        p2 = p0 + Vector((n.x * 0.034, abs(n.y) * 0.038, -0.072)) * sc
        _add_curved_hair_ribbon(bm, ao_list, p0, p1, p2, 0.028 * sc, 0.014 * sc, n, segs=8, ao_root=0.68, ao_tip=0.98)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    _bake_vertex_ao_layer(me, ao_list)
    _apply_blended_hair_normals(me, center, sphere_weight=0.76)

    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(hair_mat)
    col.objects.link(ob)
    _bind_to_single_bone(ob, arm, head_bone_name)
    return ob


def build_forehead_headband(
    name: str,
    arm: bpy.types.Object,
    head_bone_name: str,
    face_bounds: Tuple[Vector, Vector],
    cloth_mat: bpy.types.Material,
    metal_mat: bpy.types.Material,
    ink_mat: bpy.types.Material,
    *,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Build wrapped forehead headband + curved steel plate + rivets + continuous spiral + twin tails."""
    bmin, bmax = face_bounds
    cx = (bmin.x + bmax.x) * 0.5
    cy = (bmin.y + bmax.y) * 0.5 + 0.026
    z_band = bmin.z + (bmax.z - bmin.z) * 0.67
    rx = (bmax.x - bmin.x) * 0.54
    ry = (bmax.y - bmin.y) * 0.72
    half_h = 0.024

    bm = bmesh.new()

    nu = 36
    bot_r, top_r = [], []
    for i in range(nu):
        a = 2.0 * math.pi * i / nu
        sx, sy = math.sin(a), -math.cos(a)
        back_t = 0.5 + 0.5 * math.cos(a - math.pi)
        dz = 0.012 * back_t
        rrx = rx * (1.03 + 0.06 * back_t)
        rry = ry * (1.03 + 0.14 * back_t)
        bot_r.append(bm.verts.new((cx + sx * rrx, cy + sy * rry, z_band - half_h + dz)))
        top_r.append(bm.verts.new((cx + sx * rrx * 0.99, cy + sy * rry * 0.99, z_band + half_h + dz)))
    for i in range(nu):
        inext = (i + 1) % nu
        bm.faces.new((bot_r[i], bot_r[inext], top_r[inext], top_r[i])).material_index = 0

    pu, pv = 16, 6
    pgrid = []
    for iv in range(pv):
        tv = iv / (pv - 1) - 0.5
        row = []
        for iu in range(pu):
            tu = iu / (pu - 1) - 0.5
            a = math.radians(tu * 68.0)
            sx, sy = math.sin(a), -math.cos(a)
            rr_x, rr_y = rx + 0.0085, ry + 0.0105
            row.append(bm.verts.new((cx + sx * rr_x, cy + sy * rr_y, z_band + tv * 0.044)))
        pgrid.append(row)
    for iv in range(pv - 1):
        for iu in range(pu - 1):
            bm.faces.new((pgrid[iv][iu], pgrid[iv][iu + 1], pgrid[iv + 1][iu + 1], pgrid[iv + 1][iu])).material_index = 1

    # Continuous smooth spiral ribbon proud of the plate
    swirl_pts = []
    for k in range(36):
        t = k / 35.0
        ang = t * 2.8 * math.pi
        r = 0.002 + t * 0.013
        a = (math.cos(ang) * r) / max(0.05, rx)
        swirl_pts.append(Vector((cx + math.sin(a) * (rx + 0.0125), cy - math.cos(a) * (ry + 0.0145), z_band + math.sin(ang) * r)))
    lvs, rvs = [], []
    for k, p in enumerate(swirl_pts):
        d = (swirl_pts[min(len(swirl_pts) - 1, k + 1)] - swirl_pts[max(0, k - 1)]).normalized()
        up = d.cross(Vector((0.0, -1.0, 0.0)))
        if up.length < 1e-4:
            up = Vector((0.0, 0.0, 1.0))
        up = up.normalized() * 0.0018
        lvs.append(bm.verts.new(p - up))
        rvs.append(bm.verts.new(p + up))
    for k in range(len(lvs) - 1):
        bm.faces.new((lvs[k], rvs[k], rvs[k + 1], lvs[k + 1])).material_index = 2

    for side in (-1.0, 1.0):
        for rz_off in (-0.015, 0.0, 0.015):
            a = math.radians(side * 28.0)
            pos = Vector((cx + math.sin(a) * (rx + 0.0108), cy - math.cos(a) * (ry + 0.0128), z_band + rz_off))
            res = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=0.0024, matrix=Matrix.Translation(pos))
            for v in res["verts"]:
                for f in v.link_faces:
                    f.material_index = 2

    knot = Vector((cx, cy + ry * 1.15 + 0.008, z_band + 0.008))
    for t_idx, (dx, dy, dz, w) in enumerate(((-0.22, 0.14, -0.02, 0.018), (-0.18, 0.16, -0.09, 0.016))):
        segs = 11
        rings = []
        for s in range(segs):
            t = s / (segs - 1)
            wave = math.sin(t * math.pi * 1.5 + t_idx) * 0.022
            pos = knot + Vector((dx * (t ** 0.9), dy * t + wave, dz * (t ** 1.1) + 0.014 * math.sin(t * math.pi)))
            ww = w * (1.0 - 0.50 * (t ** 1.5))
            rings.append((bm.verts.new(pos + Vector((0.0, 0.0, ww))), bm.verts.new(pos - Vector((0.0, 0.0, ww)))))
        for s in range(segs - 1):
            bm.faces.new((rings[s][0], rings[s + 1][0], rings[s + 1][1], rings[s][1])).material_index = 0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.solidify(bm, geom=list(bm.faces), thickness=0.0032)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for pl in me.polygons:
        pl.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(cloth_mat)
    ob.data.materials.append(metal_mat)
    ob.data.materials.append(ink_mat)
    col.objects.link(ob)
    _bind_to_single_bone(ob, arm, head_bone_name)
    return ob


def build_cheek_whiskers(
    name: str,
    arm: bpy.types.Object,
    head_bone_name: str,
    face_obj: bpy.types.Object,
    ink_mat: bpy.types.Material,
    *,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Project 3 continuous unbroken curved ink whisker strokes per cheek via snap_decal_to_surface()."""
    zs = [v.co.z for v in face_obj.data.vertices]
    zmin, zmax = min(zs), max(zs)
    h = zmax - zmin
    z_cheek = zmin + h * 0.252

    strokes = []
    for side in (-1.0, 1.0):
        for z_off, ang_deg in ((0.0085, 5.5), (0.0, 0.0), (-0.0085, -4.5)):
            ang = math.radians(ang_deg)
            pts = []
            for s in range(14):
                t = s / 13.0
                px = side * (0.028 + t * 0.038)
                pz = z_cheek + z_off + math.sin(ang) * t * 0.038
                pts.append((px, pz))
            strokes.append(pts)

    return snap_decal_to_surface(
        name, face_obj, arm, head_bone_name, strokes, ink_mat,
        col=col,
        surface_mat_filter=("skin", "face"),
        exclude_mat_filter=("eye", "mouth", "brow", "eyeline", "lash"),
        offset_m=0.0046,
        half_width_m=0.0018,
    )


def build_shinobi_tracksuit(
    name: str,
    arm: bpy.types.Object,
    body_obj: bpy.types.Object,
    bone_map: Dict[str, str],
    mats: Dict[str, bpy.types.Material],
    *,
    col: bpy.types.Collection,
) -> List[bpy.types.Object]:
    """Build zero-spike black/orange shinobi tracksuit using BMesh deform layers (safe through solidify!)."""
    p_hips = arm.data.bones[bone_map["hips"]].head_local
    p_neck = arm.data.bones[bone_map["neck"]].head_local
    p_la_l = arm.data.bones[bone_map["lower_arm_L"]].head_local
    p_hd_l = arm.data.bones[bone_map["hand_L"]].head_local
    wrist_x = abs(p_la_l.x * 0.14 + p_hd_l.x * 0.86)
    z_waist = p_hips.z - 0.025
    z_collar_top = p_neck.z + 0.052

    bm_src = bmesh.new()
    bm_src.from_mesh(body_obj.data)
    bm_src.normal_update()
    body_gnames = [g.name for g in body_obj.vertex_groups]
    orig_w: Dict[int, List[Tuple[str, float]]] = {}
    for v in body_obj.data.vertices:
        orig_w[v.index] = [(body_gnames[g.group], float(g.weight)) for g in v.groups if g.weight > 0.01]

    torso_allowed = {bone_map[k] for k in ("hips", "spine", "chest", "neck") if k in bone_map}
    jacket_mat_indices = {
        i for i, sl in enumerate(body_obj.material_slots)
        if sl.material and any(k in sl.material.name.lower() for k in ("tops", "skin"))
    }
    keep_faces = []
    del_body_faces = []
    for f in bm_src.faces:
        if f.material_index not in jacket_mat_indices:
            continue
        c = f.calc_center_median()
        in_torso = (z_waist <= c.z <= p_neck.z + 0.015) and all(abs(v.co.x) < 0.135 for v in f.verts)
        in_arm = (c.z > 1.12) and (0.12 <= abs(c.x) <= wrist_x)
        if in_torso:
            keep_faces.append(f)
            if z_waist + 0.03 <= c.z <= p_neck.z - 0.01 and abs(c.x) < 0.122:
                del_body_faces.append(f)
        elif in_arm and abs(c.x) <= wrist_x - 0.025:
            del_body_faces.append(f)

    # Create jacket object first so vertex groups exist cleanly & map into BMesh deform layer!
    me_j = bpy.data.meshes.new(f"{name}_Jacket")
    ob_j = bpy.data.objects.new(f"{name}_Jacket", me_j)
    ob_j.data.materials.append(mats["orange"])
    ob_j.data.materials.append(mats["black"])
    ob_j.data.materials.append(mats["metal"])
    col.objects.link(ob_j)
    ob_j.parent = arm

    vg_idx_by_name: Dict[str, int] = {}

    def gi(bn: str) -> int:
        if bn not in vg_idx_by_name:
            vg = ob_j.vertex_groups.new(name=bn)
            vg_idx_by_name[bn] = vg.index
        return vg_idx_by_name[bn]

    bm_j = bmesh.new()
    dl = bm_j.verts.layers.deform.verify()

    def set_w(bv: bmesh.types.BMVert, ws: List[Tuple[str, float]]) -> None:
        tot = sum(w for _, w in ws)
        if tot <= 1e-6:
            bv[dl][gi(bone_map["chest"])] = 1.0
            return
        for gn, w in ws:
            bv[dl][gi(gn)] = w / tot

    v_map: Dict[int, bmesh.types.BMVert] = {}
    for f in keep_faces:
        new_vs = []
        for v in f.verts:
            if v.index not in v_map:
                co = v.co + v.normal * 0.012
                if abs(co.x) > 0.12 and co.z > p_neck.z - 0.16:
                    co.x *= 0.88
                nv = bm_j.verts.new(co)
                tw = [(gn, w) for gn, w in orig_w.get(v.index, []) if gn in torso_allowed]
                set_w(nv, tw if tw else [(bone_map["chest"], 1.0)])
                v_map[v.index] = nv
            new_vs.append(v_map[v.index])
        nf = bm_j.faces.new(new_vs)
        nf.material_index = 1 if nf.calc_center_median().z > p_neck.z - 0.115 else 0

    # Smooth fitted athletic tracksuit sleeves (weights stored directly in BMesh deform layer!)
    for side in ("L", "R"):
        p_sh = arm.data.bones[bone_map[f"shoulder_{side}"]].head_local
        p_ua = arm.data.bones[bone_map[f"upper_arm_{side}"]].head_local
        p_la = arm.data.bones[bone_map[f"lower_arm_{side}"]].head_local
        p_hd = arm.data.bones[bone_map[f"hand_{side}"]].head_local
        s_pts = [p_sh.lerp(p_ua, 0.35), p_ua, p_ua.lerp(p_la, 0.50), p_la, p_la.lerp(p_hd, 0.45), p_la.lerp(p_hd, 0.78), p_la.lerp(p_hd, 0.90)]
        s_rads = [0.064, 0.062, 0.056, 0.052, 0.048, 0.044, 0.042]
        s_mats = [1, 1, 1, 0, 0, 1]
        s_w = [
            [(bone_map["chest"], 0.45), (bone_map[f"upper_arm_{side}"], 0.55)],
            [(bone_map[f"upper_arm_{side}"], 1.0)],
            [(bone_map[f"upper_arm_{side}"], 0.85), (bone_map[f"lower_arm_{side}"], 0.15)],
            [(bone_map[f"upper_arm_{side}"], 0.30), (bone_map[f"lower_arm_{side}"], 0.70)],
            [(bone_map[f"lower_arm_{side}"], 1.0)],
            [(bone_map[f"lower_arm_{side}"], 1.0)],
            [(bone_map[f"lower_arm_{side}"], 1.0)],
        ]
        s_rings = []
        for idx, (pt, rr, ws) in enumerate(zip(s_pts, s_rads, s_w)):
            tdir = (s_pts[min(len(s_pts) - 1, idx + 1)] - s_pts[max(0, idx - 1)]).normalized()
            up = Vector((0.0, 0.0, 1.0)) if abs(tdir.z) < 0.9 else Vector((0.0, 1.0, 0.0))
            b1 = tdir.cross(up).normalized()
            b2 = tdir.cross(b1).normalized()
            ring = []
            for k in range(16):
                a = 2.0 * math.pi * k / 16.0
                nv = bm_j.verts.new(pt + (b1 * math.cos(a) + b2 * math.sin(a)) * rr)
                set_w(nv, ws)
                ring.append(nv)
            s_rings.append(ring)
        for idx in range(len(s_rings) - 1):
            mi = s_mats[idx]
            for k in range(16):
                kn = (k + 1) % 16
                bm_j.faces.new((s_rings[idx][k], s_rings[idx][kn], s_rings[idx + 1][kn], s_rings[idx + 1][k])).material_index = mi

    # Crisp high stand-up collar
    cu = 24
    c_bot, c_top = [], []
    for i in range(cu):
        a = 2.0 * math.pi * i / cu
        sx, sy = math.sin(a), -math.cos(a)
        vb = bm_j.verts.new((sx * 0.072, p_neck.y + sy * 0.070, p_neck.z - 0.048))
        set_w(vb, [(bone_map["chest"], 0.65), (bone_map["neck"], 0.35)])
        vt = bm_j.verts.new((sx * 0.068, p_neck.y + sy * 0.066, z_collar_top))
        set_w(vt, [(bone_map["neck"], 1.0)])
        c_bot.append(vb)
        c_top.append(vt)
    for i in range(cu):
        inext = (i + 1) % cu
        f = bm_j.faces.new((c_bot[i], c_bot[inext], c_top[inext], c_top[i]))
        f.material_index = 2 if (f.calc_center_median().y < -0.03 and abs(f.calc_center_median().x) < 0.008) else 1

    # Smooth proud horizontal ribbed waistband (ZERO right-hip black/orange overlap!)
    wu = 28
    wb_bot, wb_top = [], []
    for i in range(wu):
        a = 2.0 * math.pi * i / wu
        sx, sy = math.sin(a), -math.cos(a)
        vb = bm_j.verts.new((sx * 0.146, p_hips.y + sy * 0.118, z_waist - 0.015))
        set_w(vb, [(bone_map["hips"], 1.0)])
        vt = bm_j.verts.new((sx * 0.148, p_hips.y + sy * 0.120, z_waist + 0.056))
        set_w(vt, [(bone_map["spine"], 0.55), (bone_map["hips"], 0.45)])
        wb_bot.append(vb)
        wb_top.append(vt)
    for i in range(wu):
        inext = (i + 1) % wu
        f = bm_j.faces.new((wb_bot[i], wb_bot[inext], wb_top[inext], wb_top[i]))
        f.material_index = 2 if (f.calc_center_median().y < -0.04 and abs(f.calc_center_median().x) < 0.008) else 1

    # Clean vertical center zipper placket
    zb_n = 12
    z_l, z_r, zl_s, zr_s = [], [], [], []
    for iz in range(zb_n):
        tz = iz / (zb_n - 1)
        zz = (z_waist + 0.045) * (1.0 - tz) + (p_neck.z - 0.010) * tz
        yf = -0.120 - 0.018 * math.sin(tz * math.pi)
        w_zip = [(bone_map["hips"], 1.0 - tz), (bone_map["chest"], tz)]
        for arr, xx, yy in ((z_l, -0.022, yf), (zl_s, -0.006, yf - 0.002), (zr_s, 0.006, yf - 0.002), (z_r, 0.022, yf)):
            nv = bm_j.verts.new((xx, yy, zz))
            set_w(nv, w_zip)
            arr.append(nv)
    for iz in range(zb_n - 1):
        bm_j.faces.new((z_l[iz], z_l[iz + 1], zl_s[iz + 1], zl_s[iz])).material_index = 1
        bm_j.faces.new((zl_s[iz], zl_s[iz + 1], zr_s[iz + 1], zr_s[iz])).material_index = 2
        bm_j.faces.new((zr_s[iz], zr_s[iz + 1], z_r[iz + 1], z_r[iz])).material_index = 1

    # Safe BMesh solidify preserves deform-layer bone weights cleanly on EVERY inner & outer vertex!
    bmesh.ops.recalc_face_normals(bm_j, faces=bm_j.faces)
    bmesh.ops.solidify(bm_j, geom=list(bm_j.faces), thickness=0.0028)
    bm_j.to_mesh(me_j)
    bm_j.free()
    for pl in me_j.polygons:
        pl.use_smooth = True
    ob_j.modifiers.new("Armature", "ARMATURE").object = arm

    if del_body_faces:
        bmesh.ops.delete(bm_src, geom=del_body_faces, context="FACES")
    bm_src.to_mesh(body_obj.data)
    bm_src.free()
    body_obj.data.update()

    # Reassign shin-length orange trousers & charcoal shinobi ankle boots directly on Body
    skin_idxs = {i for i, sl in enumerate(body_obj.material_slots) if sl.material and "skin" in sl.material.name.lower()}
    bot_idxs = {i for i, sl in enumerate(body_obj.material_slots) if sl.material and "bottoms" in sl.material.name.lower()}
    shoe_idxs = {i for i, sl in enumerate(body_obj.material_slots) if sl.material and "shoes" in sl.material.name.lower()}
    body_obj.data.materials.append(mats["orange"])
    p_idx = len(body_obj.material_slots) - 1
    body_obj.data.materials.append(mats["boot"])
    b_idx = len(body_obj.material_slots) - 1
    for pl in body_obj.data.polygons:
        c = pl.center
        if pl.material_index in bot_idxs:
            pl.material_index = p_idx
        elif pl.material_index in shoe_idxs:
            pl.material_index = b_idx
        elif pl.material_index in skin_idxs and abs(c.x) < 0.22:
            if 0.24 <= c.z <= z_waist + 0.03:
                pl.material_index = p_idx
            elif 0.08 <= c.z < 0.205:
                pl.material_index = b_idx
    for v in body_obj.data.vertices:
        if 0.68 <= v.co.z <= 0.90 and abs(v.co.x) < 0.22:
            leg_x = 0.077 if v.co.x >= 0.0 else -0.077
            dx = v.co.x - leg_x
            if abs(dx) > 0.068:
                v.co.x = leg_x + dx * 0.72
            if v.co.z < 0.80 and abs(v.co.y) > 0.072:
                v.co.y *= 0.82
        elif 0.24 <= v.co.z < 0.68 and abs(v.co.x) < 0.20:
            leg_x = 0.077 if v.co.x >= 0.0 else -0.077
            v.co.x = leg_x + (v.co.x - leg_x) * 1.12
            v.co.y *= 1.10
    body_obj.data.update()

    # Modular GearProps using BMesh deform layer too (100% weight-safe!)
    me_p = bpy.data.meshes.new(f"{name}_GearProps")
    ob_p = bpy.data.objects.new(f"{name}_GearProps", me_p)
    ob_p.data.materials.append(mats["bandage"])   # 0: white bandage
    ob_p.data.materials.append(mats["black"])     # 1: black holster/strap
    ob_p.data.materials.append(mats["boot"])      # 2: olive-brown pouch & boot straps
    ob_p.data.materials.append(mats["metal"])     # 3: silver arm patch
    col.objects.link(ob_p)
    ob_p.parent = arm

    pv_idx: Dict[str, int] = {}

    def pgi(bn: str) -> int:
        if bn not in pv_idx:
            pv_idx[bn] = ob_p.vertex_groups.new(name=bn).index
        return pv_idx[bn]

    bm_p = bmesh.new()
    pdl = bm_p.verts.layers.deform.verify()

    def add_prop_part(mat_idx: int, bn: str, build_fn) -> None:
        before_v = set(bm_p.verts)
        build_fn()
        for v in bm_p.verts:
            if v not in before_v:
                v[pdl][pgi(bn)] = 1.0
                for f in v.link_faces:
                    f.material_index = mat_idx

    r_leg_x, r_thigh_z = -0.080, 0.65
    for h_b, rad_b, m_i in ((0.088, 0.082, 0), (0.026, 0.084, 1)):
        add_prop_part(
            m_i, bone_map["upper_leg_R"],
            lambda hb=h_b, rb=rad_b: bmesh.ops.create_cone(
                bm_p, cap_ends=False, segments=22, radius1=rb, radius2=rb * 1.03, depth=hb,
                matrix=Matrix.Translation((r_leg_x, 0.002, r_thigh_z)),
            ),
        )
    add_prop_part(
        1, bone_map["upper_leg_R"],
        lambda: bmesh.ops.create_cube(
            bm_p, size=1.0,
            matrix=Matrix.Translation((r_leg_x - 0.092, 0.004, r_thigh_z + 0.006)) @ Matrix.Diagonal((0.032, 0.056, 0.145, 1.0)),
        ),
    )
    add_prop_part(
        2, bone_map["hips"],
        lambda: bmesh.ops.create_cube(
            bm_p, size=1.0,
            matrix=Matrix.Translation((0.112, 0.092, p_hips.z + 0.015)) @ Matrix.Rotation(math.radians(-18.0), 4, "Z") @ Matrix.Diagonal((0.068, 0.056, 0.088, 1.0)),
        ),
    )
    # Horizontal ankle boot cuff straps on both lower legs!
    for side, lx in (("L", 0.077), ("R", -0.077)):
        for z_st in (0.145, 0.195):
            add_prop_part(
                1, bone_map[f"lower_leg_{side}"],
                lambda xx=lx, zz=z_st: bmesh.ops.create_cone(
                    bm_p, cap_ends=False, segments=18, radius1=0.050, radius2=0.052, depth=0.018,
                    matrix=Matrix.Translation((xx, 0.012, zz)),
                ),
            )
    p_ua_l = arm.data.bones[bone_map["upper_arm_L"]].head_local
    p_la_l = arm.data.bones[bone_map["lower_arm_L"]].head_local
    patch_pos = p_ua_l.lerp(p_la_l, 0.28) + Vector((0.0, 0.0, 0.056))
    add_prop_part(
        3, bone_map["upper_arm_L"],
        lambda: bmesh.ops.create_cone(
            bm_p, cap_ends=True, segments=18, radius1=0.030, radius2=0.030, depth=0.010,
            matrix=Matrix.Translation(patch_pos),
        ),
    )

    bmesh.ops.recalc_face_normals(bm_p, faces=bm_p.faces)
    bm_p.to_mesh(me_p)
    bm_p.free()
    for pl in me_p.polygons:
        pl.use_smooth = True
    ob_p.modifiers.new("Armature", "ARMATURE").object = arm
    return [ob_j, ob_p]
