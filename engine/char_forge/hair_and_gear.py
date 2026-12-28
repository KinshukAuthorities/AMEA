"""Procedural anime hair, hooded trench coat & weapon builders for AMEA Character Forge v2.

Upgrades over v1:
- Parallel-transport 7-vert rounded-arch Bezier hair ribbons (12 segs — zero ribbon twisting or pinching!).
- Baked `AO_Grad` vertex-color gradients (darker hair roots -> sunlit tips, darker coat inner lining -> crisp outer navy).
- Blended anime hair normals (0.72 spherical + 0.28 strand normal) for silky highlights WITH crisp lock separation.
- Additional `build_katana()` curved anime sword generator alongside `build_serrated_dagger()`.
"""
from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple
import bpy
import bmesh
from mathutils import Matrix, Vector


def _bind_to_single_bone(ob: bpy.types.Object, arm: bpy.types.Object, bone_name: str) -> None:
    ob.parent = arm
    vg = ob.vertex_groups.new(name=bone_name)
    vg.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
    ob.modifiers.new("Armature", "ARMATURE").object = arm


def _bake_vertex_ao_layer(me: bpy.types.Mesh, grad_per_vert: List[float], layer_name: str = "AO_Grad") -> None:
    """Attach a per-vertex grayscale multiplier color attribute read by build_npr_cel_mat(use_vertex_color=True)."""
    if not grad_per_vert or len(grad_per_vert) != len(me.vertices):
        return
    attr = me.color_attributes.get(layer_name) or me.color_attributes.new(
        name=layer_name, type="BYTE_COLOR", domain="CORNER"
    )
    for pl in me.polygons:
        for li in pl.loop_indices:
            vi = me.loops[li].vertex_index
            v = max(0.0, min(1.0, float(grad_per_vert[vi])))
            attr.data[li].color = (v, v, v, 1.0)


def _apply_blended_hair_normals(me: bpy.types.Mesh, center: Vector, sphere_weight: float = 0.72) -> None:
    """Blend spherical head normals with lock curvature so cel shading looks silky AND shows crisp strands!"""
    me.update()
    norms = []
    sw = max(0.0, min(1.0, float(sphere_weight)))
    lw = 1.0 - sw
    for pl in me.polygons:
        pl.use_smooth = True
        for li in pl.loop_indices:
            v = me.vertices[me.loops[li].vertex_index]
            dv = (v.co - center)
            sn = dv.normalized() if dv.length > 1e-6 else Vector((0.0, 0.0, 1.0))
            ln = v.normal.normalized() if v.normal.length > 1e-6 else sn
            bn = sn * sw + ln * lw
            if bn.length < 1e-6:
                bn = sn
            bn.normalize()
            norms.append((bn.x, bn.y, bn.z))
    if hasattr(me, "normals_split_custom_set") and norms:
        try:
            me.normals_split_custom_set(norms)
        except Exception:
            pass


def _add_curved_hair_ribbon(
    bm: bmesh.types.BMesh,
    ao_list: List[float],
    p0: Vector,
    p1: Vector,
    p2: Vector,
    width: float,
    depth: float,
    out_hint: Vector,
    segs: int = 12,
    ao_root: float = 0.62,
    ao_tip: float = 1.0,
) -> None:
    """Create a parallel-transported 7-vert rounded-arch anime hair lock with baked root-to-tip AO."""
    rings: List[List[bmesh.types.BMVert]] = []
    prev_tan: Optional[Vector] = None
    prev_out: Optional[Vector] = None

    for i in range(segs):
        t = i / (segs - 1)
        mt = 1.0 - t
        pos = p0 * (mt * mt) + p1 * (2.0 * mt * t) + p2 * (t * t)
        tan = (p1 - p0) * (2.0 * mt) + (p2 - p1) * (2.0 * t)
        if tan.length < 1e-6:
            tan = prev_tan.copy() if prev_tan is not None else Vector((0.0, 0.0, -1.0))
        tan.normalize()

        if prev_out is None:
            out = out_hint - tan * out_hint.dot(tan)
            if out.length < 1e-4:
                out = tan.cross(Vector((1.0, 0.0, 0.0)))
            out.normalize()
        else:
            # Parallel transport eliminates ribbon twist/pinch across high-curvature locks!
            dq = prev_tan.rotation_difference(tan)  # type: ignore[union-attr]
            out = (dq @ prev_out)
            out -= tan * out.dot(tan)
            if out.length < 1e-4:
                out = out_hint - tan * out_hint.dot(tan)
            out.normalize()

        prev_tan = tan
        prev_out = out
        side = tan.cross(out).normalized()

        ao_val = ao_root + (ao_tip - ao_root) * (t ** 0.72)
        rem = max(0.0, 1.0 - t)
        w = max(0.0005, width * (0.94 + 0.24 * math.sin(min(1.0, t * 2.1) * math.pi * 0.5)) * (rem ** 0.76))
        d = max(0.0004, depth * (rem ** 0.84))

        if i == segs - 1:
            rings.append([bm.verts.new(pos)])
            ao_list.append(ao_val)
        else:
            # 7-point silky parabolic dome outer face + tucked flat inner underside
            pts = [
                pos - side * w,
                pos - side * (w * 0.66) + out * (d * 0.64),
                pos - side * (w * 0.28) + out * (d * 0.94),
                pos + out * d,
                pos + side * (w * 0.28) + out * (d * 0.94),
                pos + side * (w * 0.66) + out * (d * 0.64),
                pos + side * w,
                pos - out * (d * 0.36),
            ]
            rings.append([bm.verts.new(q) for q in pts])
            # Underside darker slightly for crisp overlapping lock shadow!
            ao_list.extend([ao_val * 0.96, ao_val, ao_val, ao_val, ao_val, ao_val, ao_val * 0.96, ao_val * 0.78])

    n_side = 8
    for i in range(len(rings) - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        if len(r1) == 1:
            vt = r1[0]
            for j in range(n_side):
                try:
                    bm.faces.new((r0[j], r0[(j + 1) % n_side], vt))
                except ValueError:
                    pass
        else:
            for j in range(n_side):
                jn = (j + 1) % n_side
                try:
                    bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
                except ValueError:
                    pass
    if len(rings[0]) == n_side:
        try:
            bm.faces.new(tuple(reversed(rings[0])))
        except ValueError:
            pass


def build_spiky_anime_hair(
    name: str,
    arm: bpy.types.Object,
    head_bone_name: str,
    face_bounds: Tuple[Vector, Vector],
    hair_mat: bpy.types.Material,
    *,
    spike_scale: float = 1.0,
    seed: int = 7,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Build studio-grade sculpted messy anime hair with curved ear-arch hairline, AO gradient & blended normals."""
    rng = random.Random(seed)
    bmin, bmax = face_bounds
    cx = (bmin.x + bmax.x) * 0.5
    cy = (bmin.y + bmax.y) * 0.5 + 0.036
    cz = bmin.z + (bmax.z - bmin.z) * 0.63
    rx = (bmax.x - bmin.x) * 0.55
    ry = (bmax.y - bmin.y) * 0.73
    rz = (bmax.z - bmin.z) * 0.52
    center = Vector((cx, cy, cz))

    bm = bmesh.new()
    ao_list: List[float] = []

    # 1. Contoured inner scalp shell with smooth ear-arch opening (ZERO boxy square ear hole!)
    bmesh.ops.create_uvsphere(bm, u_segments=28, v_segments=20, radius=1.0)
    to_del = []
    for v in bm.verts:
        p = v.co
        ear_dip = math.exp(-((p.y + 0.08) / 0.24) ** 2) * 0.16
        z_limit = 0.24 - 0.56 * max(0.0, (p.y + 0.35) / 0.95) - ear_dip
        if (p.y < 0.22 and p.z < z_limit) or p.z < -0.66:
            to_del.append(v)
            continue
        v.co = Vector((center.x + p.x * rx * 1.03, center.y + p.y * ry * 1.05, center.z + p.z * rz * 1.04))
    bmesh.ops.delete(bm, geom=to_del, context="VERTS")
    ao_list.extend([0.62] * len(bm.verts))

    def spt(az_deg: float, el_deg: float, rad: float = 1.0) -> Tuple[Vector, Vector]:
        az = math.radians(az_deg)
        el = math.radians(el_deg)
        nx = math.sin(az) * math.cos(el)
        ny = -math.cos(az) * math.cos(el)
        nz = math.sin(el)
        n = Vector((nx, ny, nz)).normalized()
        return Vector((center.x + nx * rx * rad, center.y + ny * ry * rad, center.z + nz * rz * rad)), n

    sc = spike_scale

    # 2. Flowing layered forehead bangs with natural gravity curve
    bang_specs = [
        (-48, 36, -0.032, -0.034, -0.115, 0.030),
        (-36, 46, -0.022, -0.044, -0.128, 0.032),
        (-24, 52, -0.014, -0.052, -0.118, 0.029),
        (-12, 56,  0.008, -0.058, -0.132, 0.027),
        (  0, 56,  0.018, -0.058, -0.112, 0.027),
        ( 12, 54,  0.026, -0.054, -0.126, 0.030),
        ( 24, 50,  0.034, -0.048, -0.116, 0.030),
        ( 36, 44,  0.038, -0.042, -0.120, 0.030),
        ( 48, 36,  0.038, -0.030, -0.108, 0.028),
        (-30, 64, -0.044, -0.050, -0.072, 0.028),
        ( -4, 68,  0.022, -0.056, -0.078, 0.028),
        ( 20, 64,  0.044, -0.048, -0.072, 0.028),
    ]
    for az, el, dx, dy, dz, w in bang_specs:
        p0, n = spt(az, el, 0.96)
        p1 = p0 + n * (0.020 * sc) + Vector((dx * 0.48, dy * 0.72, dz * 0.36))
        p2 = p0 + n * (0.008 * sc) + Vector((dx, dy, dz * sc))
        _add_curved_hair_ribbon(bm, ao_list, p0, p1, p2, w * sc, w * 0.36 * sc, n, segs=12, ao_root=0.68, ao_tip=1.0)

    # 3. Sculpted sideburns & cheek/ear-framing ribbons
    for side in (-1.0, 1.0):
        for k, (az_off, el_off, len_z, w, y_shift) in enumerate((
            (54.0, 32.0, 0.132, 0.028, -0.022),
            (66.0, 26.0, 0.120, 0.030, -0.008),
            (76.0, 36.0, 0.112, 0.030,  0.006),
            (88.0, 28.0, 0.118, 0.032,  0.016),
            (98.0, 22.0, 0.115, 0.032,  0.022),
            (64.0, 50.0, 0.095, 0.030,  0.004),
            (84.0, 48.0, 0.098, 0.032,  0.016),
        )):
            p0, n = spt(side * az_off, el_off, 0.96)
            p1 = p0 + n * (0.024 * sc) + Vector((side * 0.010, y_shift * 0.5, -len_z * 0.45 * sc))
            p2 = p0 + n * (0.016 * sc) + Vector((-side * 0.006 if k < 2 else side * 0.018, y_shift, -len_z * sc))
            _add_curved_hair_ribbon(bm, ao_list, p0, p1, p2, w * sc, w * 0.36 * sc, n, segs=10, ao_root=0.64, ao_tip=0.98)

    # 4. Sleek tousled crown layers with subtle asymmetric flow
    for i in range(28):
        az = -170.0 + (340.0 * i / 27.0) + rng.uniform(-6.0, 6.0)
        el = 46.0 + (i % 3) * 14.0 + rng.uniform(-3.0, 3.0)
        p0, n = spt(az, el, 0.95)
        flow = Vector((0.032 + rng.uniform(-0.022, 0.028), rng.uniform(-0.018, 0.028), -0.024 + rng.uniform(-0.016, 0.020))) * sc
        out_l = 0.024 + rng.uniform(0.0, 0.022)
        p1 = p0 + n * (out_l * sc) + flow * 0.52
        p2 = p0 + n * (out_l * 0.65 * sc) + flow * 1.15
        _add_curved_hair_ribbon(bm, ao_list, p0, p1, p2, rng.uniform(0.028, 0.038) * sc, 0.011 * sc, n, segs=10, ao_root=0.70, ao_tip=1.0)

    # 5. Full curved back-of-head & nape silhouette (4 overlapping tiers!)
    for el_base, count, drop, flare in (
        (64.0, 10, 0.092, 0.028),
        (42.0, 12, 0.118, 0.032),
        (18.0, 12, 0.128, 0.030),
        (-10.0, 10, 0.112, 0.024),
    ):
        for j in range(count):
            az = 100.0 + (160.0 * j / max(1, count - 1)) + rng.uniform(-4.0, 4.0)
            p0, n = spt(az, el_base + rng.uniform(-3.0, 3.0), 0.96)
            out_dir = Vector((n.x, abs(n.y) * 0.85, 0.0)).normalized()
            p1 = p0 + out_dir * (flare * sc) + Vector((rng.uniform(-0.008, 0.008), 0.016 * sc, -drop * 0.44 * sc))
            p2 = p0 + out_dir * (flare * 0.82 * sc) + Vector((rng.uniform(-0.012, 0.012), 0.024 * sc, -drop * sc))
            _add_curved_hair_ribbon(bm, ao_list, p0, p1, p2, rng.uniform(0.032, 0.042) * sc, 0.012 * sc, n, segs=10, ao_root=0.58, ao_tip=0.96)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    _bake_vertex_ao_layer(me, ao_list)
    _apply_blended_hair_normals(me, center, sphere_weight=0.72)

    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(hair_mat)
    col.objects.link(ob)
    _bind_to_single_bone(ob, arm, head_bone_name)
    return ob


def build_hooded_trench_coat(
    name: str,
    arm: bpy.types.Object,
    bone_map: Dict[str, str],
    coat_mat: bpy.types.Material,
    *,
    billow_side: float = 1.0,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Build sleek open-front billowing hooded trench coat with darkened inner lining vertex-color AO."""
    def bh(k: str) -> Vector:
        return arm.data.bones[bone_map[k]].head_local.copy()

    p_hips = bh("hips")
    p_chest = bh("chest")
    p_neck = bh("neck")
    p_sh_l = bh("shoulder_L")
    p_sh_r = bh("shoulder_R")
    p_ua_l = bh("upper_arm_L")
    p_la_l = bh("lower_arm_L")
    p_h_l = bh("hand_L")
    p_ua_r = bh("upper_arm_R")
    p_la_r = bh("lower_arm_R")
    p_h_r = bh("hand_R")
    p_foot = bh("foot_L")

    sh_w = abs(p_ua_l.x - p_ua_r.x) * 0.64
    z_top = p_neck.z + 0.008
    z_hem = p_foot.z + 0.14
    y_center = p_chest.y

    bm = bmesh.new()

    nu, nv = 44, 30
    grid: List[List[bmesh.types.BMVert]] = []
    for iv in range(nv):
        tv = iv / (nv - 1)
        z = z_top * (1.0 - tv) + z_hem * tv
        if tv < 0.34:
            ut = tv / 0.34
            rx = sh_w * (0.94 + 0.14 * math.sin(ut * math.pi * 0.65))
            ry_f = 0.132 + 0.018 * ut
            ry_b = 0.142 + 0.022 * ut
            front_gap_deg = 22.0 + 18.0 * (ut ** 0.85)
        else:
            st = (tv - 0.34) / 0.66
            rx = sh_w * (1.08 + 0.96 * (st ** 1.06))
            ry_f = 0.150 + 0.095 * (st ** 1.12)
            ry_b = 0.164 + 0.150 * (st ** 1.08)
            front_gap_deg = 40.0 + 18.0 * (st ** 0.88)

        wind_x = billow_side * (0.20 * max(0.0, (tv - 0.36) / 0.64) ** 1.30)
        wind_y = 0.09 * max(0.0, (tv - 0.42) / 0.58) ** 1.25

        row: List[bmesh.types.BMVert] = []
        for iu in range(nu):
            tu = iu / (nu - 1)
            ang_deg = front_gap_deg + tu * (360.0 - 2.0 * front_gap_deg)
            ang = math.radians(ang_deg)
            sx, sy = math.sin(ang), -math.cos(ang)
            pleat = 1.0 + (0.070 * math.sin(tu * math.pi * 6.0) * max(0.0, (tv - 0.40) / 0.60))
            tail_pull = max(0.0, sx * billow_side) * max(0.0, (tv - 0.44) / 0.56) ** 1.20 * 0.18
            z_off = 0.0
            if tv < 0.10:
                edge_dist = min(tu, 1.0 - tu)
                z_off -= 0.024 * (1.0 - tv / 0.10) * math.exp(-((edge_dist) / 0.14) ** 2)
            if tv > 0.72:
                edge_dist = min(tu, 1.0 - tu)
                arch = math.sin(min(1.0, (tv - 0.72) / 0.28) * math.pi * 0.5)
                z_off += 0.13 * arch * (math.sin(tu * math.pi) ** 1.35)
                if edge_dist < 0.16:
                    z_off -= 0.055 * arch * (1.0 - edge_dist / 0.16)
            px = p_hips.x + sx * rx * pleat + wind_x + billow_side * tail_pull
            ry = ry_f if sy < 0.0 else ry_b
            py = y_center + sy * ry * pleat + wind_y
            pz = z + z_off
            if tv < 0.46 and (tu < 0.08 or tu > 0.92):
                lap = (0.08 - min(tu, 1.0 - tu)) / 0.08
                py -= 0.016 * lap * math.sin(min(1.0, tv / 0.46) * math.pi * 0.85)
                px += (0.014 if tu < 0.5 else -0.014) * lap
            row.append(bm.verts.new(Vector((px, py, pz))))
        grid.append(row)

    for iv in range(nv - 1):
        for iu in range(nu - 1):
            bm.faces.new((grid[iv][iu], grid[iv + 1][iu], grid[iv + 1][iu + 1], grid[iv][iu + 1]))

    # Relaxed contoured teardrop hood
    hu, hv = 22, 12
    hood_grid: List[List[bmesh.types.BMVert]] = []
    for iv in range(hv):
        tv = iv / (hv - 1)
        hrow = []
        for iu in range(hu):
            tu = iu / (hu - 1)
            ang = math.radians(66.0 + tu * 228.0)
            sx, sy = math.sin(ang), -math.cos(ang)
            dome = math.sin(tv * math.pi * 0.78)
            rad = 0.072 + 0.052 * dome
            pz = p_neck.z + 0.010 + 0.022 * math.sin(tv * math.pi) - 0.135 * (tv ** 1.35)
            py = p_neck.y + 0.048 + sy * rad + 0.095 * (tv ** 1.15)
            px = p_neck.x + sx * rad * (1.06 - 0.24 * (tv ** 1.5))
            hrow.append(bm.verts.new(Vector((px, py, pz))))
        hood_grid.append(hrow)
    for iv in range(hv - 1):
        for iu in range(hu - 1):
            bm.faces.new((hood_grid[iv][iu], hood_grid[iv + 1][iu], hood_grid[iv + 1][iu + 1], hood_grid[iv][iu + 1]))

    # Smooth pushed-up 3/4 sleeves with subtle cloth folds
    def add_sleeve(p_sh: Vector, p_ua: Vector, p_la: Vector, p_hd: Vector) -> None:
        end_p = p_la.lerp(p_hd, 0.56)
        pts = [p_sh.lerp(p_ua, 0.08), p_ua, p_ua.lerp(p_la, 0.55), p_la, end_p]
        rads = [0.098, 0.094, 0.078, 0.068, 0.058]
        s_rings = []
        for idx, (pt, rr) in enumerate(zip(pts, rads)):
            tdir = (pts[min(len(pts) - 1, idx + 1)] - pts[max(0, idx - 1)]).normalized()
            up = Vector((0.0, 0.0, 1.0)) if abs(tdir.z) < 0.9 else Vector((0.0, 1.0, 0.0))
            b1 = tdir.cross(up).normalized()
            b2 = tdir.cross(b1).normalized()
            ring = []
            for k in range(18):
                a = 2.0 * math.pi * k / 18.0
                wrinkle = 1.0 + (0.045 * math.sin(a * 3.0) if idx in (2, 3) else 0.0)
                ring.append(bm.verts.new(pt + (b1 * math.cos(a) + b2 * math.sin(a)) * rr * wrinkle))
            s_rings.append(ring)
        for idx in range(len(s_rings) - 1):
            for k in range(18):
                kn = (k + 1) % 18
                bm.faces.new((s_rings[idx][k], s_rings[idx][kn], s_rings[idx + 1][kn], s_rings[idx + 1][k]))

    add_sleeve(p_sh_l, p_ua_l, p_la_l, p_h_l)
    add_sleeve(p_sh_r, p_ua_r, p_la_r, p_h_r)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    outer_face_set = set(bm.faces)
    bmesh.ops.solidify(bm, geom=list(bm.faces), thickness=0.0044)
    # Mark inner lining faces darker in AO_Grad for crisp anime cloth depth!
    bm.verts.ensure_lookup_table()
    v_ao = [1.0] * len(bm.verts)
    for f in bm.faces:
        if f not in outer_face_set:
            for v in f.verts:
                v_ao[v.index] = min(v_ao[v.index], 0.68)

    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for pl in me.polygons:
        pl.use_smooth = True
    _bake_vertex_ao_layer(me, v_ao)

    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(coat_mat)
    col.objects.link(ob)
    ob.parent = arm
    return ob


def build_serrated_dagger(
    name: str,
    arm: bpy.types.Object,
    hand_bone_name: str,
    mats: Tuple[bpy.types.Material, bpy.types.Material, bpy.types.Material, bpy.types.Material],
    *,
    length_m: float = 0.48,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Build curved serrated crimson-and-gold assassin dagger seated dead-center in palm bone."""
    bm = bmesh.new()
    s = length_m / 0.48

    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=12,
        radius1=0.015 * s, radius2=0.013 * s, depth=0.135 * s,
        matrix=Matrix.Translation((0.0, 0.0, -0.068 * s)),
    )
    for f in bm.faces:
        f.material_index = 3
    for i in range(6):
        z = (-0.018 - i * 0.019) * s
        res = bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=False, segments=12,
            radius1=0.0168 * s, radius2=0.0162 * s, depth=0.007 * s,
            matrix=Matrix.Translation((0.0, 0.0, z)) @ Matrix.Rotation(math.radians(14.0), 4, "X"),
        )
        for v in res["verts"]:
            for f in v.link_faces:
                f.material_index = 3

    pom_pts = [
        (0.0, 0.0, -0.132 * s, 0.017 * s),
        (0.0, -0.010 * s, -0.155 * s, 0.014 * s),
        (0.0, -0.028 * s, -0.172 * s, 0.009 * s),
        (0.0, -0.044 * s, -0.180 * s, 0.003 * s),
    ]
    prings = [[bm.verts.new((x + math.cos(a) * r * 0.72, y + math.sin(a) * r, z)) for a in (i * 2.0 * math.pi / 10 for i in range(10))] for x, y, z, r in pom_pts]
    for i in range(len(prings) - 1):
        for k in range(10):
            kn = (k + 1) % 10
            bm.faces.new((prings[i][k], prings[i][kn], prings[i + 1][kn], prings[i + 1][k])).material_index = 2
    bm.faces.new(prings[-1]).material_index = 2

    for side_y in (-1.0, 1.0):
        g_pts = [
            (0.0, side_y * 0.002 * s, 0.002 * s, 0.022 * s, 0.016 * s),
            (0.0, side_y * 0.032 * s, 0.005 * s, 0.018 * s, 0.014 * s),
            (0.0, side_y * 0.062 * s, 0.018 * s, 0.012 * s, 0.010 * s),
            (0.0, side_y * 0.078 * s, 0.038 * s, 0.003 * s, 0.004 * s),
        ]
        grings = [[bm.verts.new((x + math.cos(a) * rx, y, z + math.sin(a) * rz)) for a in (i * 2.0 * math.pi / 8 for i in range(8))] for x, y, z, rx, rz in g_pts]
        for i in range(len(grings) - 1):
            for k in range(8):
                kn = (k + 1) % 8
                bm.faces.new((grings[i][k], grings[i][kn], grings[i + 1][kn], grings[i + 1][k])).material_index = 2

    prof = [
        (0.00, -0.024, 0.028, 0.0095), (0.10, -0.028, 0.034, 0.0090), (0.17, -0.024, 0.046, 0.0086),
        (0.24, -0.020, 0.026, 0.0082), (0.32, -0.018, 0.050, 0.0078), (0.40, -0.012, 0.028, 0.0074),
        (0.49, -0.006, 0.056, 0.0070), (0.57,  0.002, 0.032, 0.0066), (0.66,  0.010, 0.054, 0.0060),
        (0.75,  0.018, 0.030, 0.0052), (0.84,  0.024, 0.046, 0.0040), (0.92,  0.028, 0.032, 0.0024),
        (1.00,  0.034, 0.035, 0.0004),
    ]
    b_len = 0.345 * s
    brings = []
    for zf, ys, ye, ht in prof:
        z = 0.010 + zf * b_len
        ym = ys * 0.65 + ye * 0.35
        y_glow = ys * 0.25 + ye * 0.75
        if zf >= 0.999:
            brings.append([bm.verts.new((0.0, ye * s, z))])
        else:
            brings.append([
                bm.verts.new((0.0, ys * s, z)),
                bm.verts.new((-ht * s, ym * s, z)),
                bm.verts.new((-ht * 0.42 * s, y_glow * s, z)),
                bm.verts.new((0.0, ye * s, z)),
                bm.verts.new((ht * 0.42 * s, y_glow * s, z)),
                bm.verts.new((ht * s, ym * s, z)),
            ])
    for i in range(len(brings) - 1):
        r0, r1 = brings[i], brings[i + 1]
        if len(r1) == 1:
            vt = r1[0]
            for j in range(6):
                bm.faces.new((r0[j], r0[(j + 1) % 6], vt)).material_index = 1 if j in (2, 3) else 0
        else:
            for j in range(6):
                jn = (j + 1) % 6
                bm.faces.new((r0[j], r0[jn], r1[jn], r1[j])).material_index = 1 if j in (2, 3) else 0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for pl in me.polygons:
        pl.use_smooth = False

    ob = bpy.data.objects.new(name, me)
    for m in mats:
        ob.data.materials.append(m)
    col.objects.link(ob)

    h_head = arm.data.bones[hand_bone_name].head_local.copy()
    is_r = "_R_" in hand_bone_name or "right" in hand_bone_name.lower()
    me.transform(Matrix.Translation((0.0, 0.0, 0.068 * s)))
    palm_offset = Vector((-0.068 if is_r else 0.068, -0.022, -0.016))
    rot = Matrix.Rotation(math.radians(52.0 if is_r else -52.0), 4, "Z") @ Matrix.Rotation(math.radians(-156.0), 4, "X") @ Matrix.Rotation(math.radians(-30.0 if is_r else 30.0), 4, "Y")
    me.transform(Matrix.Translation(h_head + palm_offset) @ rot)
    me.update()
    _bind_to_single_bone(ob, arm, hand_bone_name)
    return ob


def build_katana(
    name: str,
    arm: bpy.types.Object,
    hand_bone_name: str,
    mats: Tuple[bpy.types.Material, bpy.types.Material, bpy.types.Material, bpy.types.Material],
    *,
    length_m: float = 0.96,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Build curved anime katana (diamond-wrapped tsuka grip + oval tsuba + glowing hamon curved blade)."""
    bm = bmesh.new()
    s = length_m / 0.96

    # Tsuka (grip)
    bmesh.ops.create_cone(
        bm, cap_ends=True, segments=10, radius1=0.013 * s, radius2=0.0115 * s, depth=0.22 * s,
        matrix=Matrix.Translation((0.0, 0.0, -0.11 * s)),
    )
    for f in bm.faces:
        f.material_index = 3
    # Oval tsuba guard
    res = bmesh.ops.create_cone(
        bm, cap_ends=True, segments=18, radius1=0.042 * s, radius2=0.042 * s, depth=0.008 * s,
        matrix=Matrix.Translation((0.0, 0.0, 0.004 * s)) @ Matrix.Diagonal((0.72, 1.0, 1.0, 1.0)),
    )
    for v in res["verts"]:
        for f in v.link_faces:
            f.material_index = 2

    # Curved single-edge blade with glowing hamon strip
    n_seg = 16
    b_len = 0.74 * s
    rings = []
    for i in range(n_seg):
        t = i / (n_seg - 1)
        z = 0.008 * s + t * b_len
        curve_y = -0.042 * s * (t ** 1.85)
        w = 0.019 * s * (1.0 - 0.35 * (t ** 1.6))
        ht = 0.0052 * s * (1.0 - 0.45 * t)
        if i == n_seg - 1:
            rings.append([bm.verts.new((0.0, curve_y + w * 0.6, z + 0.025 * s))])
        else:
            rings.append([
                bm.verts.new((0.0, curve_y - w * 0.55, z)),
                bm.verts.new((-ht, curve_y, z)),
                bm.verts.new((-ht * 0.32, curve_y + w * 0.42, z)),
                bm.verts.new((0.0, curve_y + w * 0.65, z)),
                bm.verts.new((ht * 0.32, curve_y + w * 0.42, z)),
                bm.verts.new((ht, curve_y, z)),
            ])
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        if len(r1) == 1:
            for j in range(6):
                bm.faces.new((r0[j], r0[(j + 1) % 6], r1[0])).material_index = 1 if j in (2, 3) else 0
        else:
            for j in range(6):
                jn = (j + 1) % 6
                bm.faces.new((r0[j], r0[jn], r1[jn], r1[j])).material_index = 1 if j in (2, 3) else 0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    for m in mats:
        ob.data.materials.append(m)
    col.objects.link(ob)

    h_head = arm.data.bones[hand_bone_name].head_local.copy()
    is_r = "_R_" in hand_bone_name or "right" in hand_bone_name.lower()
    me.transform(Matrix.Translation((0.0, 0.0, 0.11 * s)))
    rot = Matrix.Rotation(math.radians(38.0 if is_r else -38.0), 4, "Z") @ Matrix.Rotation(math.radians(-145.0), 4, "X")
    me.transform(Matrix.Translation(h_head + Vector((-0.055 if is_r else 0.055, -0.018, -0.014))) @ rot)
    me.update()
    _bind_to_single_bone(ob, arm, hand_bone_name)
    return ob
