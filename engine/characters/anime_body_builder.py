"""Heroic 8-head shonen anime fighter builder: muscular SDF anatomy, 5-finger fists, blade hair & ink outlines.

Zero boxy cubes, zero round sausage hair, zero ball mittens, zero plastic doll shading:
  - Continuous V-tapered sculpted torso (pecs, lats, abs, oblique waist taper)
  - Muscular tapered limbs (deltoid -> bicep -> elbow; quad -> knee -> calf -> ankle)
  - Articulated 5-finger clenched FIST (knuckle ridge + folded thumb) AND open palm
  - Sharp diamond-profile flat anime hair blades forming dramatic spiked clusters
  - Edited spherical face normals + opaque painted eyes/brows/mouth + inverted-hull ink outlines!
  - Driven directly by engine.animation.ik_solver for 0.0% limb drift & zero-slide planted feet!
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
import bpy
import numpy as np

from engine.animation.ik_solver import apply_ik_chain_world, basis_from_aim, euler_xyz_mat, mat3_to_euler_xyz
from engine.core.blender_utils import get_or_create_collection, make_empty, mesh_obj, rgb, tube_obj
from engine.core.sdf_geo import sd_cone_capsule, sd_ellipsoid, sd_sphere, sdf_mesh, smax, smin, sstep
from engine.shaders.anime_npr import (
    apply_spherical_face_normals,
    attach_inverted_hull_outline,
    build_flaming_aura_mat,
    build_ink_outline_mat,
    build_npr_cel_mat,
    build_npr_face_mat,
)


def _sculpt_blade_lock(
    name: str,
    spine: Sequence[Tuple[float, float, float]],
    *,
    width: float = 0.052,
    thickness: float = 0.022,
    mat: bpy.types.Material,
    ink_mat: bpy.types.Material,
    parent: bpy.types.Object,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Create a razor-sharp 4-facet flat diamond-blade anime hair chunk (NOT a round sausage!)."""
    pts = [np.asarray(p, dtype=np.float64) for p in spine]
    n = len(pts)
    V: List[Tuple[float, float, float]] = []
    # Interpolate smooth quadratic Bezier samples across spine
    us = np.linspace(0.0, 1.0, 9)
    for u in us:
        # Piecewise linear or quadratic de Casteljau for 3+ pts
        if n == 3:
            p = (1 - u) ** 2 * pts[0] + 2 * (1 - u) * u * pts[1] + u ** 2 * pts[2]
            t = 2 * (1 - u) * (pts[1] - pts[0]) + 2 * u * (pts[2] - pts[1])
        else:
            p = pts[0] * (1 - u) + pts[-1] * u
            t = pts[-1] - pts[0]
        tn = np.linalg.norm(t)
        tu = t / tn if tn > 1e-6 else np.array([0.0, 0.0, 1.0])
        ref = np.array([0.0, 0.0, 1.0]) if abs(tu[2]) < 0.85 else np.array([1.0, 0.0, 0.0])
        side = np.cross(tu, ref)
        side /= max(np.linalg.norm(side), 1e-6)
        up = np.cross(side, tu)
        # Taper root full -> razor-sharp needle tip!
        tap = math.sin(min(1.0, u * 0.88 + 0.12) * math.pi * 0.5) if u < 0.15 else (1.0 - ((u - 0.15) / 0.85) ** 1.35)
        w = max(0.002, width * tap)
        th = max(0.001, thickness * tap)
        # 4-point crisp diamond cross-section (center ridge catches sharp anime cel highlight!)
        for sx, sy in ((w, 0.0), (0.0, th), (-w, 0.0), (0.0, -th)):
            v = p + side * sx + up * sy
            V.append((float(v[0]), float(v[1]), float(v[2])))
    F: List[Tuple[int, int, int, int]] = []
    for i in range(len(us) - 1):
        b0, b1 = i * 4, (i + 1) * 4
        for j in range(4):
            j2 = (j + 1) % 4
            F.append((b0 + j, b0 + j2, b1 + j2, b1 + j))
    ob = mesh_obj(name, np.asarray(V, np.float32), np.asarray(F, np.int32), smooth=False, coll=col, mats=[mat])
    ob.parent = parent
    attach_inverted_hull_outline(ob, ink_mat, thickness=0.0026)
    return ob


def _build_shonen_fist_sdf(inward: float, open_palm: bool = False):
    """Articulated SDF 5-finger clenched martial-arts fist (knuckle bar + folded thumb!) or splayed ki-palm."""
    def f(p):
        d = sd_ellipsoid(p, (0.0, -0.006, -0.042), (0.040, 0.026, 0.042))
        if open_palm:
            for k, xi in enumerate((-0.030, -0.010, 0.010, 0.030)):
                L = 0.056 + (0.010 if k in (1, 2) else 0.0)
                d = smin(d, sd_cone_capsule(p, (xi, -0.004, -0.072), (xi * 1.25, -0.014, -0.072 - L), 0.0105, 0.008), 0.005)
            d = smin(d, sd_cone_capsule(p, (inward * 0.034, -0.008, -0.036), (inward * 0.068, -0.020, -0.068), 0.013, 0.010), 0.006)
        else:
            # Rolled finger knuckles + flat striking front plane!
            d = smin(d, sd_cone_capsule(p, (-0.032, -0.024, -0.078), (0.032, -0.024, -0.078), 0.020, 0.020), 0.008)
            for xi in (-0.026, -0.009, 0.009, 0.026):
                d = smin(d, sd_sphere(p, (xi, -0.030, -0.076), 0.015), 0.004)
            # Thumb wrapped firmly across curled index/middle!
            d = smin(d, sd_cone_capsule(p, (inward * 0.035, -0.016, -0.036), (inward * 0.002, -0.044, -0.068), 0.016, 0.014), 0.006)
        return d
    return f


def _generate_shonen_face(out_dir: Path, stem: str, *, skin_hex: str, eye_hex: str, brow_hex: str, expression: str = "fierce") -> Tuple[Path, Path]:
    """Crisp DBS/JJK high-contrast inked anime face (sharp thick angry brows, fierce eyes, grit teeth / shout!)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cp = out_dir / f"{stem}_{expression}_col.png"
    ep = out_dir / f"{stem}_{expression}_emit.png"
    W = H = 512
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u = xx / (W - 1.0) - 0.5
    v = yy / (H - 1.0) - 0.5

    def hx(h: str) -> np.ndarray:
        h = h.lstrip("#")
        return np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)], dtype=np.float32)

    skin, eye_c, brow_c = hx(skin_hex), hx(eye_hex), hx(brow_hex)
    ink = np.array([0.06, 0.03, 0.06], dtype=np.float32)
    img = np.broadcast_to(skin[None, None, :], (H, W, 3)).copy()
    emit = np.zeros((H, W), dtype=np.float32)

    # Sharp comic brow-furrow & nose ridge ink lines (key DBS facial tension!)
    nose_l = (1.0 - sstep(0.004, 0.009, np.abs(u + 0.008))) * (1.0 - sstep(0.035, 0.060, np.abs(v + 0.065)))
    nose_b = (1.0 - sstep(0.004, 0.009, np.abs(v + 0.115))) * (1.0 - sstep(0.006, 0.018, np.abs(u - 0.006)))
    img = img * (1.0 - np.clip(nose_l + nose_b, 0.0, 1.0)[..., None] * 0.72) + ink * (np.clip(nose_l + nose_b, 0.0, 1.0)[..., None] * 0.72)

    # Angry under-eye & forehead tension lines!
    for sg in (-1.0, 1.0):
        ex, ey = sg * 0.175, 0.035
        dx = (u - ex) * sg
        dy = v - ey
        tilt = 0.22 * dx if expression != "calm" else 0.04 * dx
        dy_t = dy - tilt
        # Crisp angular shonen eye trapezoid!
        eye_h = 0.042 if expression != "shout" else 0.048
        scl = (1.0 - sstep(0.092, 0.100, np.abs(dx))) * (1.0 - sstep(eye_h, eye_h + 0.008, np.abs(dy_t)))
        img = img * (1.0 - scl[..., None]) + np.array([0.99, 0.99, 1.0], dtype=np.float32) * scl[..., None]
        # Glowing fierce silver/crimson/cyan iris + tiny sharp pupil!
        ir_d = np.hypot((dx + 0.004) / 0.036, dy_t / 0.042)
        iris = (1.0 - sstep(0.86, 1.0, ir_d)) * scl
        img = img * (1.0 - iris[..., None]) + eye_c * iris[..., None]
        pup = (1.0 - sstep(0.32, 0.42, ir_d)) * iris
        img = img * (1.0 - pup[..., None]) + ink * pup[..., None]
        hi = (1.0 - sstep(0.009, 0.014, np.hypot(dx + 0.016, dy_t - 0.016))) * iris
        img = img * (1.0 - hi[..., None]) + hi[..., None]
        emit = np.maximum(emit, iris * 0.65 + hi * 0.85)
        # Bold razor-sharp black upper eyelid + subtle lower lash
        ulash = (1.0 - sstep(0.012, 0.018, np.abs(dy_t - eye_h))) * (1.0 - sstep(0.096, 0.112, np.abs(dx)))
        llash = (1.0 - sstep(0.005, 0.009, np.abs(dy_t + eye_h))) * (1.0 - sstep(0.075, 0.092, np.abs(dx)))
        img = img * (1.0 - np.clip(ulash + llash * 0.8, 0.0, 1.0)[..., None]) + ink * (np.clip(ulash + llash * 0.8, 0.0, 1.0)[..., None])
        # Thick furious angled brow crashing down onto inner bridge!
        brow_y = ey + eye_h + 0.036 + 0.055 * (dx / 0.10)
        brow = (1.0 - sstep(0.014, 0.020, np.abs(v - brow_y))) * (1.0 - sstep(0.105, 0.125, np.abs(dx)))
        img = img * (1.0 - brow[..., None]) + brow_c * brow[..., None]

    # Determined mouth: grit teeth box / battle shout / tight smirk!
    my = -0.220
    if expression == "shout":
        m_box = (1.0 - sstep(0.115, 0.125, np.abs(u))) * (1.0 - sstep(0.055, 0.065, np.abs(v - my)))
        img = img * (1.0 - m_box[..., None]) + np.array([0.48, 0.10, 0.14], dtype=np.float32) * m_box[..., None]
        teeth = m_box * (sstep(0.032, 0.038, np.abs(v - my)))
        img = img * (1.0 - teeth[..., None]) + np.array([0.99, 0.98, 0.98], dtype=np.float32) * teeth[..., None]
    else:
        # Gritted clenched battle teeth!
        m_box = (1.0 - sstep(0.095, 0.105, np.abs(u))) * (1.0 - sstep(0.024, 0.030, np.abs(v - my)))
        img = img * (1.0 - m_box[..., None]) + np.array([0.98, 0.97, 0.98], dtype=np.float32) * m_box[..., None]
        border = (1.0 - sstep(0.004, 0.008, np.abs(np.abs(v - my) - 0.026))) * (1.0 - sstep(0.102, 0.110, np.abs(u)))
        tline = (1.0 - sstep(0.003, 0.006, np.abs(v - my))) * m_box
        for tx in (-0.05, 0.0, 0.05):
            tline = np.maximum(tline, (1.0 - sstep(0.002, 0.005, np.abs(u - tx))) * m_box)
        m_ink = np.clip(border + tline * 0.65, 0.0, 1.0)
        img = img * (1.0 - m_ink[..., None]) + ink * m_ink[..., None]

    for path, arr in ((cp, img), (ep, np.broadcast_to(emit[..., None], (H, W, 3)))):
        rgba = np.ones((H, W, 4), dtype=np.float32)
        rgba[..., :3] = np.clip(arr, 0.0, 1.0)
        im = bpy.data.images.new(f"Tmp_{path.stem}", width=W, height=H, alpha=False)
        try:
            im.pixels.foreach_set(rgba.ravel())
            im.filepath_raw = str(path)
            im.file_format = "PNG"
            im.save()
        finally:
            bpy.data.images.remove(im)
    return cp, ep


def build_shonen_fighter(
    name: str,
    *,
    face_dir: Path,
    location: Sequence[float] = (0.0, 0.0, 0.0),
    skin_hex: str = "#f3c7ae",
    skin_shadow_hex: str = "#b5493a",
    pants_hex: str = "#e85d1a",
    pants_shadow_hex: str = "#7a2010",
    hair_hex: str = "#eef5ff",
    hair_shadow_hex: str = "#5b6da8",
    eye_hex: str = "#d8f6ff",
    aura_inner_hex: str = "#ffffff",
    aura_mid_hex: str = "#26d4ff",
    aura_outer_hex: str = "#1c4cff",
    ink_hex: str = "#180b14",
    bulk: float = 1.0,
    expression: str = "fierce",
    open_palm_R: bool = False,
    light_dir: Sequence[float] = (-0.55, -0.58, 0.60),
    col: Optional[bpy.types.Collection] = None,
) -> Dict[str, object]:
    """Build an 8-head muscular shonen anime fighter with cel/ink NPR, blade hair, 5-finger fists & aura!"""
    c = col or get_or_create_collection(f"ANIME_{name}")
    m_ink = build_ink_outline_mat(f"{name}_Ink", ink_hex)
    m_skin = build_npr_cel_mat(f"{name}_Skin", skin_hex, skin_shadow_hex, rim_hex=aura_mid_hex, rim_strength=0.82, light_dir=light_dir, shadow_threshold=-0.26, ao_ink_dark=0.40, ao_dist=0.14)
    m_pants = build_npr_cel_mat(f"{name}_Pants", pants_hex, pants_shadow_hex, rim_hex=aura_mid_hex, rim_strength=0.72, light_dir=light_dir, shadow_threshold=-0.22, ao_ink_dark=0.38, ao_dist=0.20)
    m_belt = build_npr_cel_mat(f"{name}_Belt", "#1d2754", "#0c1028", rim_hex=aura_mid_hex, rim_strength=0.60, light_dir=light_dir, shadow_threshold=-0.15)
    m_boot = build_npr_cel_mat(f"{name}_Boot", "#1d2444", "#0c0e1e", rim_hex=aura_mid_hex, rim_strength=0.65, light_dir=light_dir, shadow_threshold=-0.15)
    m_hair = build_npr_cel_mat(f"{name}_Hair", hair_hex, hair_shadow_hex, rim_hex="#ffffff", rim_strength=0.95, light_dir=light_dir, shadow_threshold=-0.20, hair_wave=True, ao_ink_dark=0.22)

    fc, fe = _generate_shonen_face(face_dir, name.lower(), skin_hex=skin_hex, eye_hex=eye_hex, brow_hex=hair_shadow_hex, expression=expression)
    m_face = build_npr_face_mat(f"{name}_Face", fc, fe, skin_hex, skin_shadow_hex, light_dir=light_dir, rim_hex=aura_mid_hex)

    # Constant bone lengths (strictly obeyed by engine.animation.ik_solver!)
    TH, SN, UA, FA = 0.46, 0.44, 0.30, 0.28
    root = make_empty(f"{name}_Root", location, col=c, size=0.1)
    pelvis = make_empty(f"{name}_Pelvis", (0.0, 0.0, 0.96), root, col=c)
    spine = make_empty(f"{name}_Spine", (0.0, 0.0, 0.14), pelvis, col=c)
    chest = make_empty(f"{name}_Chest", (0.0, 0.0, 0.24), spine, col=c)
    neck = make_empty(f"{name}_Neck", (0.0, 0.0, 0.20), chest, col=c)
    head_piv = make_empty(f"{name}_HeadPiv", (0.0, 0.0, 0.09), neck, col=c)

    def add_sdf(p_name: str, fn, ctr, mat, par, *, n=28, rmax=0.35, relax=24, outline=0.0042):
        V, F, UV = sdf_mesh(fn, ctr, n=n, rmax=rmax, relax=relax)
        ob = mesh_obj(p_name, V, F, UV, smooth=True, coll=c, mats=[mat])
        ob.parent = par
        if outline > 0.0:
            attach_inverted_hull_outline(ob, m_ink, thickness=outline)
        return ob

    b = float(bulk)
    # 1. V-tapered muscular torso (sculpted pectorals + broad lats + abs tapering into narrow waist!)
    def f_torso(p):
        rib = sd_ellipsoid(p, (0.0, 0.0, 0.12), (0.195 * b, 0.125 * b, 0.165))
        pec_l = sd_ellipsoid(p, (0.082 * b, -0.068 * b, 0.115), (0.092 * b, 0.072 * b, 0.072))
        pec_r = sd_ellipsoid(p, (-0.082 * b, -0.068 * b, 0.115), (0.092 * b, 0.072 * b, 0.072))
        lat_l = sd_ellipsoid(p, (0.145 * b, 0.015, 0.09), (0.095 * b, 0.092 * b, 0.155))
        lat_r = sd_ellipsoid(p, (-0.145 * b, 0.015, 0.09), (0.095 * b, 0.092 * b, 0.155))
        ab = sd_ellipsoid(p, (0.0, -0.018, -0.045), (0.132 * b, 0.098 * b, 0.155))
        trap = sd_cone_capsule(p, (-0.15 * b, 0.01, 0.17), (0.0, 0.02, 0.25), 0.065 * b, 0.062)
        trap2 = sd_cone_capsule(p, (0.15 * b, 0.01, 0.17), (0.0, 0.02, 0.25), 0.065 * b, 0.062)
        return smin(smin(smin(smin(rib, smin(pec_l, pec_r, 0.024), 0.028), smin(lat_l, lat_r, 0.04), 0.04), ab, 0.055), smin(trap, trap2, 0.03), 0.04)

    add_sdf(f"{name}_ChestMuscle", f_torso, (0.0, 0.0, 0.09), m_skin, chest, n=36, rmax=0.45, relax=30, outline=0.0046)
    add_sdf(f"{name}_Waist", lambda p: sd_ellipsoid(p, (0.0, 0.0, 0.08), (0.136 * b, 0.104 * b, 0.135)), (0, 0, 0.08), m_skin, spine, n=22, rmax=0.28, outline=0.0042)
    add_sdf(f"{name}_PelvisPants", lambda p: smin(sd_ellipsoid(p, (0.0, 0.0, 0.02), (0.172 * b, 0.132 * b, 0.135)),
                                                  sd_ellipsoid(p, (0.0, 0.02, -0.05), (0.185 * b, 0.138 * b, 0.105)), 0.04),
            (0.0, 0.0, 0.0), m_pants, pelvis, n=26, rmax=0.35, outline=0.0045)
    # Iconic thick knotted obi sash!
    tube_obj(f"{name}_Obi", [(0.165 * b * math.cos(a), 0.125 * b * math.sin(a), 0.08) for a in np.linspace(0, 2 * math.pi, 32, endpoint=False)],
             0.034, mat=m_belt, parent=pelvis, coll=c, closed=True)
    attach_inverted_hull_outline(bpy.data.objects[f"{name}_Obi"], m_ink, thickness=0.0036)

    # 2. Chiseled Shonen Head + Spherical Face Normals + Sharp Layered Flat-Blade Hair!
    add_sdf(f"{name}_Neck", lambda p: sd_cone_capsule(p, (0, 0, -0.08), (0, -0.008, 0.11), 0.068 * b, 0.050),
            (0, 0, 0.02), m_skin, neck, n=18, rmax=0.20, outline=0.0035)

    def f_skull(p):
        cr = sd_ellipsoid(p, (0.0, 0.014, 0.130), (0.104, 0.112, 0.116))
        jaw = sd_cone_capsule(p, (0.0, -0.020, 0.095), (0.0, -0.044, 0.012), 0.078, 0.022)
        return smin(cr, jaw, 0.036)

    head_ob = add_sdf(f"{name}_Head", f_skull, (0.0, 0.0, 0.11), m_face, head_piv, n=38, rmax=0.28, relax=34, outline=0.0030)
    apply_spherical_face_normals(head_ob, (0.0, 0.012, 0.118))

    # Full rounded hair cap pushed slightly back so clean bangs define the hairline!
    add_sdf(f"{name}_HairCap", lambda p: sd_ellipsoid(p, (0.0, 0.036, 0.156), (0.116, 0.118, 0.105)),
            (0, 0.036, 0.156), m_hair, head_piv, n=26, rmax=0.26, outline=0.0030)
    blade_specs = [
        # Sweeping iconic shonen crown & side spikes!
        ([(0.0, 0.02, 0.22), (0.0, 0.14, 0.34), (0.0, 0.25, 0.38)], 0.078, 0.028),
        ([(-0.04, 0.04, 0.21), (-0.18, 0.12, 0.30), (-0.30, 0.16, 0.31)], 0.070, 0.025),
        ([(0.04, 0.04, 0.21), (0.18, 0.12, 0.30), (0.30, 0.16, 0.31)], 0.070, 0.025),
        ([(-0.08, 0.02, 0.18), (-0.23, 0.06, 0.19), (-0.32, 0.11, 0.14)], 0.062, 0.022),
        ([(0.08, 0.02, 0.18), (0.23, 0.06, 0.19), (0.32, 0.11, 0.14)], 0.062, 0.022),
        ([(-0.06, 0.06, 0.14), (-0.19, 0.15, 0.10), (-0.24, 0.22, 0.02)], 0.056, 0.020),
        ([(0.06, 0.06, 0.14), (0.19, 0.15, 0.10), (0.24, 0.22, 0.02)], 0.056, 0.020),
        # Sharp bangs framing eyebrows & temples without hiding fierce eyes!
        ([(-0.082, -0.072, 0.215), (-0.105, -0.118, 0.155), (-0.086, -0.118, 0.095)], 0.042, 0.016),
        ([(0.082, -0.072, 0.215), (0.105, -0.118, 0.155), (0.086, -0.118, 0.095)], 0.042, 0.016),
        ([(-0.015, -0.086, 0.228), (-0.028, -0.130, 0.175), (0.004, -0.130, 0.118)], 0.040, 0.015),
        ([(0.036, -0.084, 0.226), (0.050, -0.126, 0.172), (0.032, -0.122, 0.115)], 0.036, 0.014),
        # Rear windswept hair blades
        ([(0.0, 0.08, 0.18), (0.0, 0.24, 0.20), (0.0, 0.34, 0.14)], 0.072, 0.024),
        ([(0.0, 0.10, 0.12), (0.0, 0.20, 0.06), (0.0, 0.24, -0.03)], 0.066, 0.022),
    ]
    for hi, (sp, w, th) in enumerate(blade_specs):
        _sculpt_blade_lock(f"{name}_HairBlade_{hi}", sp, width=w, thickness=th, mat=m_hair, ink_mat=m_ink, parent=head_piv, col=c)

    # 3. Muscular Articulated Arms (deltoid cap + bicep peak + tapered forearm + 5-finger clenched FIST!)
    shoulders, elbows, wrists = {}, {}, {}
    for s, sg in (("L", 1.0), ("R", -1.0)):
        sh = make_empty(f"{name}_Shoulder_{s}", (sg * 0.235 * b, 0.0, 0.145), chest, col=c)
        add_sdf(f"{name}_UpperArm_{s}",
                lambda p, b=b: smin(smin(sd_sphere(p, (0, 0, 0.0), 0.082 * b),
                                         sd_ellipsoid(p, (0, -0.012, -UA * 0.45), (0.064 * b, 0.070 * b, 0.115)), 0.028),
                                    sd_cone_capsule(p, (0, 0, -UA * 0.3), (0, 0, -UA), 0.056 * b, 0.046 * b), 0.025),
                (0, 0, -UA * 0.45), m_skin, sh, n=24, rmax=0.32, outline=0.0040)
        el = make_empty(f"{name}_Elbow_{s}", (0.0, 0.0, -UA), sh, col=c)
        add_sdf(f"{name}_Forearm_{s}",
                lambda p, b=b: smin(sd_cone_capsule(p, (0, 0, 0.01), (0, 0, -FA), 0.058 * b, 0.038 * b),
                                    sd_ellipsoid(p, (0, -0.008, -FA * 0.28), (0.056 * b, 0.056 * b, 0.085)), 0.020),
                (0, 0, -FA * 0.45), m_skin, el, n=22, rmax=0.28, outline=0.0038)
        # Signature blue/dark martial-arts wristband!
        add_sdf(f"{name}_WristBand_{s}", lambda p, b=b: sd_cone_capsule(p, (0, 0, -FA + 0.062), (0, 0, -FA + 0.006), 0.047 * b, 0.041 * b),
                (0, 0, -FA + 0.034), m_belt, el, n=18, rmax=0.14, outline=0.0034)
        wr = make_empty(f"{name}_Wrist_{s}", (0.0, 0.0, -FA), el, col=c)
        add_sdf(f"{name}_Hand_{s}", _build_shonen_fist_sdf(sg, open_palm=(open_palm_R and s == "R")),
                (0.0, -0.01, -0.048), m_skin, wr, n=24, rmax=0.18, outline=0.0032)
        shoulders[s], elbows[s], wrists[s] = sh, el, wr

    # 4. Muscular Martial-Arts Legs (flared gi thighs -> sculpted calves -> grounded combat boots!)
    hips, knees, ankles = {}, {}, {}
    for s, sg in (("L", 1.0), ("R", -1.0)):
        hp = make_empty(f"{name}_Hip_{s}", (sg * 0.125 * b, 0.0, -0.02), pelvis, col=c)
        add_sdf(f"{name}_Thigh_{s}",
                lambda p, b=b: smin(sd_ellipsoid(p, (0, 0, -TH * 0.42), (0.128 * b, 0.132 * b, 0.215)),
                                    sd_cone_capsule(p, (0, 0, 0.02), (0, 0, -TH), 0.105 * b, 0.088 * b), 0.03),
                (0, 0, -TH * 0.45), m_pants, hp, n=24, rmax=0.40, outline=0.0044)
        kn = make_empty(f"{name}_Knee_{s}", (0.0, 0.0, -TH), hp, col=c)
        add_sdf(f"{name}_Shin_{s}",
                lambda p, b=b: smin(sd_ellipsoid(p, (0, 0.018, -SN * 0.36), (0.105 * b, 0.112 * b, 0.165)),
                                    sd_cone_capsule(p, (0, 0, 0.02), (0, 0, -SN + 0.05), 0.088 * b, 0.056 * b), 0.028),
                (0, 0, -SN * 0.44), m_pants, kn, n=22, rmax=0.36, outline=0.0042)
        ak = make_empty(f"{name}_Ankle_{s}", (0.0, 0.0, -SN), kn, col=c)
        add_sdf(f"{name}_Boot_{s}",
                lambda p: smax(smin(sd_ellipsoid(p, (0.0, -0.068, -0.018), (0.060, 0.132, 0.048)),
                                    sd_cone_capsule(p, (0.0, 0.0, 0.095), (0.0, -0.005, -0.01), 0.056, 0.052), 0.018),
                               -p[..., 2] - 0.048, 0.004),
                (0.0, -0.03, 0.0), m_boot, ak, n=22, rmax=0.25, outline=0.0036)
        hips[s], knees[s], ankles[s] = hp, kn, ak

    # 5. Multi-layer animated flaming DBS-style Ki Aura shell (hidden unless aura_active!)
    m_aura, aura_time_nd = build_flaming_aura_mat(f"{name}_AuraMat", aura_inner_hex, aura_mid_hex, aura_outer_hex, strength=9.5)
    Va, Fa, UVa = sdf_mesh(lambda p: smin(sd_ellipsoid(p, (0.0, 0.0, 1.05), (0.48 * b, 0.42 * b, 0.96)),
                                          sd_cone_capsule(p, (0, 0, 1.35), (0, 0, 2.38), 0.46 * b, 0.08), 0.12),
                           (0.0, 0.0, 1.1), n=26, rmax=1.8, relax=16)
    aura_ob = mesh_obj(f"{name}_Aura", Va, Fa, UVa, smooth=True, coll=c, mats=[m_aura])
    # Make aura track fighter XY cleanly wherever pelvis goes!
    aura_ob.parent = root
    aura_ob.visible_shadow = False

    return {
        "collection": c,
        "root": root,
        "pelvis": pelvis,
        "spine": spine,
        "chest": chest,
        "neck": neck,
        "head": head_piv,
        "shoulders": shoulders,
        "elbows": elbows,
        "wrists": wrists,
        "hips": hips,
        "knees": knees,
        "ankles": ankles,
        "aura": aura_ob,
        "aura_time_node": aura_time_nd,
        "ink_mat": m_ink,
        "lengths": {"thigh": TH, "shin": SN, "upper_arm": UA, "forearm": FA},
    }


def apply_ik_pose_frame(
    fighter: dict,
    frame: int,
    *,
    pelvis_pos: Sequence[float],
    pelvis_rot_rad: Sequence[float],
    chest_rot_rad: Sequence[float] = (0.0, 0.0, 0.0),
    head_rot_rad: Sequence[float] = (0.0, 0.0, 0.0),
    foot_targets: Optional[Dict[str, Sequence[float]]] = None,
    foot_pitches_rad: Optional[Dict[str, float]] = None,
    hand_targets: Optional[Dict[str, Sequence[float]]] = None,
    knee_poles: Optional[Dict[str, Sequence[float]]] = None,
    elbow_poles: Optional[Dict[str, Sequence[float]]] = None,
) -> None:
    """Keyframe ONE complete constant-length analytical 2-bone IK pose cleanly onto `fighter`!"""
    pel_p = np.asarray(pelvis_pos, dtype=np.float64)
    R_pel = euler_xyz_mat(*pelvis_rot_rad)
    R_chest_loc = euler_xyz_mat(*chest_rot_rad)
    R_chest_w = R_pel @ R_chest_loc
    R_head_loc = euler_xyz_mat(*head_rot_rad)

    pel = fighter["pelvis"]
    pel.location = tuple(float(v) for v in pel_p)
    pel.rotation_mode = "XYZ"
    pel.rotation_euler = tuple(float(v) for v in pelvis_rot_rad)
    pel.keyframe_insert("location", frame=frame)
    pel.keyframe_insert("rotation_euler", frame=frame)

    for ob, rot in ((fighter["chest"], chest_rot_rad), (fighter["head"], head_rot_rad)):
        ob.rotation_mode = "XYZ"
        ob.rotation_euler = tuple(float(v) for v in rot)
        ob.keyframe_insert("rotation_euler", frame=frame)

    TH = fighter["lengths"]["thigh"]
    SN = fighter["lengths"]["shin"]
    UA = fighter["lengths"]["upper_arm"]
    FA = fighter["lengths"]["forearm"]

    # Local forward = -Y! Rotate pole vectors cleanly with fighter pelvis/chest heading!
    if foot_targets:
        for side, tgt_w in foot_targets.items():
            hp_ob = fighter["hips"][side]
            hip_loc = np.asarray(hp_ob.location[:], dtype=np.float64)
            hip_w = pel_p + R_pel @ hip_loc
            pole = R_pel @ np.asarray(knee_poles[side] if knee_poles and side in knee_poles else (0.08 if side == "L" else -0.08, -1.0, 0.12), dtype=np.float64)
            R1_loc, R2_loc, _, _ = apply_ik_chain_world(hip_w, np.asarray(tgt_w, dtype=np.float64), TH, SN, pole, R_pel)
            hp_ob.rotation_mode = "XYZ"
            hp_ob.rotation_euler = mat3_to_euler_xyz(R1_loc)
            hp_ob.keyframe_insert("rotation_euler", frame=frame)
            kn_ob = fighter["knees"][side]
            kn_ob.rotation_mode = "XYZ"
            kn_ob.rotation_euler = mat3_to_euler_xyz(R2_loc)
            kn_ob.keyframe_insert("rotation_euler", frame=frame)
            # Keep boot flat on ground (compensate shin tilt + requested heel-toe roll!)
            R_shin_w = R_pel @ R1_loc @ R2_loc
            pitch_des = float(foot_pitches_rad[side]) if foot_pitches_rad and side in foot_pitches_rad else 0.0
            yaw_only = math.atan2(R_pel[1, 0], R_pel[0, 0])
            R_foot_w = euler_xyz_mat(pitch_des, 0.0, yaw_only)
            ak_ob = fighter["ankles"][side]
            ak_ob.rotation_mode = "XYZ"
            ak_ob.rotation_euler = mat3_to_euler_xyz(R_shin_w.T @ R_foot_w)
            ak_ob.keyframe_insert("rotation_euler", frame=frame)

    if hand_targets:
        # Spine + chest world origin offset relative to pelvis
        sp_loc = np.asarray(fighter["spine"].location[:], dtype=np.float64)
        ch_loc = np.asarray(fighter["chest"].location[:], dtype=np.float64)
        chest_w = pel_p + R_pel @ (sp_loc + ch_loc)
        for side, tgt_w in hand_targets.items():
            sh_ob = fighter["shoulders"][side]
            sh_w = chest_w + R_chest_w @ np.asarray(sh_ob.location[:], dtype=np.float64)
            sg = 1.0 if side == "L" else -1.0
            pole = R_chest_w @ np.asarray(elbow_poles[side] if elbow_poles and side in elbow_poles else (sg * 0.9, 0.35, -0.45), dtype=np.float64)
            R1_loc, R2_loc, _, _ = apply_ik_chain_world(sh_w, np.asarray(tgt_w, dtype=np.float64), UA, FA, pole, R_chest_w)
            sh_ob.rotation_mode = "XYZ"
            sh_ob.rotation_euler = mat3_to_euler_xyz(R1_loc)
            sh_ob.keyframe_insert("rotation_euler", frame=frame)
            el_ob = fighter["elbows"][side]
            el_ob.rotation_mode = "XYZ"
            el_ob.rotation_euler = mat3_to_euler_xyz(R2_loc)
            el_ob.keyframe_insert("rotation_euler", frame=frame)
