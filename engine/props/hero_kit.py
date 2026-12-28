"""High-craft procedural studio props for AMEA Studio v3 (cyclorama, braided sculpture, plants, lamp, 3D titles)."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
import bpy
import numpy as np

from engine.core.blender_utils import bevel_box, get_or_create_collection, lathe_obj, make_empty, mesh_obj, rgb, tube_obj
from engine.core.motion_clip import Clip, bake
from engine.core.sdf_geo import sstep, twisted_rope_mesh
from engine.materials.pbr_library import (
    anodized_metal_mat,
    botanical_leaf_mat,
    clay_vinyl_mat,
    cyclorama_mat,
    frosted_glass_mat,
    stoneware_mat,
    studio_emissive_mat,
    terracotta_mat,
    yarn_cord_mat,
)


def build_cyclorama(
    name: str = "Studio_Cyclorama",
    *,
    width: float = 18.0,
    floor_depth: float = 7.0,
    wall_height: float = 6.5,
    curve_radius: float = 2.4,
    curve_segs: int = 24,
    back_y: float = 3.2,
    floor_color: str = "#e8dfd2",
    col: Optional[bpy.types.Collection] = None,
) -> bpy.types.Object:
    """Seamless infinite curved photography sweep (no harsh horizon seam!)."""
    prof: List[Tuple[float, float]] = [(back_y - floor_depth, 0.0), (back_y - curve_radius, 0.0)]
    cx, cz = back_y - curve_radius, curve_radius
    for i in range(1, curve_segs):
        a = -math.pi * 0.5 + (i / curve_segs) * (math.pi * 0.5)
        prof.append((cx + math.cos(a) * curve_radius, cz + math.sin(a) * curve_radius))
    prof.append((back_y, curve_radius))
    prof.append((back_y, wall_height))

    hw = width * 0.5
    n_x = 12
    xs = np.linspace(-hw, hw, n_x + 1)
    n_p = len(prof)
    V = np.array([(x, y, z) for x in xs for (y, z) in prof], dtype=np.float32)
    F = np.array([
        (i * n_p + j, (i + 1) * n_p + j, (i + 1) * n_p + j + 1, i * n_p + j + 1)
        for i in range(n_x)
        for j in range(n_p - 1)
    ], dtype=np.int32)
    mat = cyclorama_mat(f"{name}_Mat", color=floor_color)
    return mesh_obj(name, V, F, smooth=True, coll=col, mats=[mat])


def build_braided_kinetic_core(
    name: str = "Braided_Kinetic_Core",
    location: Sequence[float] = (0.0, 0.95, 0.72),
    *,
    major_radius: float = 0.56,
    col: Optional[bpy.types.Collection] = None,
) -> Dict[str, bpy.types.Object]:
    """Tactile macro centerpiece: multi-strand braided yarn/cord sculpture intertwined with satin brass rings."""
    c = col or get_or_create_collection("Hero_Props")
    root = make_empty(name, location, col=c, size=0.1)

    m_coral = yarn_cord_mat(f"{name}_Coral", "#e85d24", secondary="#9c2f14")
    m_indigo = yarn_cord_mat(f"{name}_Indigo", "#1d275c", secondary="#0e1230")
    m_teal = yarn_cord_mat(f"{name}_Teal", "#1c8b9c", secondary="#0f4d5e")
    m_gold = anodized_metal_mat(f"{name}_Brass", "#dca34d", rough=0.22)
    m_core = studio_emissive_mat(f"{name}_CoreGlow", "#3fe6ff", strength=4.5)

    # Woven toroidal knot cords (three interlocking harmonic loops of real 3-strand twisted rope!)
    specs = [
        ("Loop_Coral", m_coral, 2, 3, major_radius * 0.96, 0.24, 0.056, 20.0, 0.0),
        ("Loop_Indigo", m_indigo, 3, 2, major_radius * 0.88, 0.22, 0.050, 24.0, 0.9),
        ("Loop_Teal", m_teal, 3, 4, major_radius * 0.76, 0.19, 0.038, 22.0, 1.9),
    ]
    parts: Dict[str, bpy.types.Object] = {"root": root}
    for lname, mat, p, q, R, r_mod, rope_r, turns, phase in specs:
        u = np.linspace(0.0, 2.0 * math.pi, 180, endpoint=False)
        rr = R + r_mod * np.cos(q * u + phase)
        pts = np.stack([rr * np.cos(p * u + phase), rr * np.sin(p * u + phase) * 0.58, r_mod * np.sin(q * u + phase) * 1.45], axis=-1)
        V, F, UV = twisted_rope_mesh(pts, rope_radius=rope_r, strands=3, twist_turns=turns, cross_segs=8, closed=True)
        ob = mesh_obj(f"{name}_{lname}", V, F, UV, smooth=True, coll=c, mats=[mat])
        ob.parent = root
        parts[lname] = ob

    # Machined satin brass outer gyroscope rings
    for idx, (maj, rad, rot) in enumerate([
        (major_radius * 1.24, 0.022, (math.radians(78), 0.0, math.radians(18))),
        (major_radius * 1.08, 0.015, (math.radians(52), math.radians(40), math.radians(-24))),
    ]):
        ring_pts = [(maj * math.cos(a), maj * math.sin(a), 0.0) for a in np.linspace(0.0, 2.0 * math.pi, 96, endpoint=False)]
        rob = tube_obj(f"{name}_BrassRing_{idx}", ring_pts, rad, mat=m_gold, parent=root, coll=c, closed=True, bevel_res=6)
        rob.rotation_euler = rot
        parts[f"ring_{idx}"] = rob

    # Luminous recessed inner pearl sphere
    import bmesh
    me = bpy.data.meshes.new(f"{name}_Orb")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=28, v_segments=18, radius=0.14)
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(me)
    bm.free()
    orb = bpy.data.objects.new(f"{name}_Orb", me)
    orb.parent = root
    orb.data.materials.append(m_core)
    c.objects.link(orb)
    parts["orb"] = orb
    return parts


def build_potted_plant(
    name: str,
    location: Sequence[float],
    clip: Optional[Clip] = None,
    *,
    scale: float = 1.0,
    seed: int = 7,
    col: Optional[bpy.types.Collection] = None,
) -> bpy.types.Object:
    """Terracotta planter with arched V-folded botanical leaves that gently sway."""
    c = col or get_or_create_collection("Hero_Props")
    root = make_empty(name, location, col=c)
    root.scale = (scale, scale, scale)
    m_pot = terracotta_mat(f"{name}_Terracotta")
    m_soil = clay_vinyl_mat(f"{name}_Soil", "#3b2618", rough=0.95, sss=0.0, coat=0.0, clay_wobble=False)
    m_leaf_a = botanical_leaf_mat(f"{name}_LeafA", "#356d37", "#5ea04a")
    m_leaf_b = botanical_leaf_mat(f"{name}_LeafB", "#4d8a3f", "#7ab65c")

    pot = lathe_obj(f"{name}_Pot", [
        (0.0, 0.0), (0.11, 0.0), (0.118, 0.014), (0.142, 0.21), (0.160, 0.215),
        (0.168, 0.265), (0.158, 0.276), (0.145, 0.272), (0.136, 0.22), (0.0, 0.222),
    ], segments=48, mat=m_pot, coll=c, subsurf=1)
    pot.parent = root
    soil = lathe_obj(f"{name}_Soil", [(0.0, 0.238), (0.125, 0.232), (0.136, 0.225)], segments=32, mat=m_soil, coll=c, subsurf=0)
    soil.parent = root

    rng = np.random.default_rng(seed)
    n_leaves = 10
    for k in range(n_leaves):
        az = 360.0 * k / n_leaves + float(rng.uniform(-14.0, 14.0))
        Ll = float(rng.uniform(0.32, 0.48))
        W = float(rng.uniform(0.048, 0.068))
        curl = float(rng.uniform(0.95, 1.55))
        fold = float(rng.uniform(0.24, 0.42))
        nu, nv = 10, 4
        V, UV = [], []
        for i in range(nu + 1):
            u = i / nu
            a = curl * (u ** 1.55)
            cx = Ll * (0.35 * u + 0.65 * u * u) * math.sin(min(a + 0.32, 1.6))
            cz = Ll * u * math.cos(min(a * 0.78, 1.4))
            b = max(0.0, min(1.0, (u - 0.20) / 0.80))
            w = max(W * (math.sin(math.pi * b) ** 0.75) * (1.0 - 0.24 * b), 0.004)
            for j in range(nv + 1):
                v = (j / nv) * 2.0 - 1.0
                V.append((cx - abs(v) * w * fold * 0.28 * math.sin(a), v * w, cz + abs(v) * w * fold))
                UV.append((u, (v + 1.0) * 0.5))
        F = [(i * (nv + 1) + j, (i + 1) * (nv + 1) + j, (i + 1) * (nv + 1) + j + 1, i * (nv + 1) + j + 1)
             for i in range(nu) for j in range(nv)]
        lf = mesh_obj(f"{name}_Leaf_{k}", np.array(V), np.array(F), np.array([UV[idx] for f in F for idx in f]), coll=c, mats=[m_leaf_a if k % 3 else m_leaf_b])
        sol = lf.modifiers.new("Solidify", "SOLIDIFY")
        sol.thickness = 0.0035
        lf.parent = root
        lf.location = (0.02 * math.cos(math.radians(az)), 0.02 * math.sin(math.radians(az)), 0.232)
        tilt = math.radians(float(rng.uniform(-4.0, 10.0)))
        if clip is not None:
            sw = clip.drift(math.radians(2.8), float(rng.uniform(0.32, 0.58)), seed=100 + k + seed)
            tw = clip.drift(math.radians(1.8), float(rng.uniform(0.36, 0.65)), seed=200 + k + seed)
            rot = np.stack([sw * 0.5, tilt + sw, math.radians(az) + tw], axis=-1)
            lf.rotation_mode = "XYZ"
            bake(lf, "rotation_euler", clip.bf, rot)
        else:
            lf.rotation_euler = (0.0, tilt, math.radians(az))
    return root


def build_globe_lamp(
    name: str,
    location: Sequence[float],
    *,
    height: float = 0.78,
    col: Optional[bpy.types.Collection] = None,
) -> bpy.types.Object:
    """Minimalist mid-century architectural pleated-collar warm glass lamp on satin brass stem."""
    c = col or get_or_create_collection("Hero_Props")
    root = make_empty(name, location, col=c)
    m_brass = anodized_metal_mat(f"{name}_Brass", "#d69a3c", rough=0.24)
    m_sage = clay_vinyl_mat(f"{name}_Base", "#345450", rough=0.44, sss=0.05, coat=0.14)
    m_bulb = studio_emissive_mat(f"{name}_Bulb", "#ffbe68", strength=5.0)
    m_glass = frosted_glass_mat(f"{name}_Glass", "#ffdfb2", rough=0.34)

    base = lathe_obj(f"{name}_Base", [(0, 0), (0.14, 0), (0.145, 0.018), (0.125, 0.058), (0.032, 0.075), (0, 0.078)], segments=48, mat=m_sage, coll=c)
    base.parent = root
    stem = tube_obj(f"{name}_Stem", [(0, 0, 0.06), (0, 0, height - 0.06)], 0.018, mat=m_brass, parent=root, coll=c)
    stem.name = f"{name}_Stem"
    # Sculpted sage mid-century dome shade cap crowning the warm glowing orb!
    shade = lathe_obj(f"{name}_Shade", [
        (0.035, height + 0.145), (0.105, height + 0.135), (0.195, height + 0.095),
        (0.225, height + 0.045), (0.215, height + 0.040), (0.185, height + 0.088), (0.035, height + 0.128),
    ], segments=48, mat=m_sage, coll=c)
    shade.parent = root

    import bmesh
    for sname, rad, mat in (("Bulb", 0.070, m_bulb), ("Globe", 0.125, m_glass)):
        me = bpy.data.meshes.new(f"{name}_{sname}")
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=28, v_segments=18, radius=rad)
        for f in bm.faces:
            f.smooth = True
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(f"{name}_{sname}", me)
        ob.parent = root
        ob.location = (0.0, 0.0, height - 0.02)
        ob.data.materials.append(mat)
        c.objects.link(ob)

    ld = bpy.data.lights.new(f"{name}_Point", type="POINT")
    ld.energy = 18.0
    ld.color = rgb("#ffc878")[:3]
    ld.shadow_soft_size = 0.14
    lo = bpy.data.objects.new(f"{name}_Point", ld)
    lo.parent = root
    lo.location = (0.0, 0.0, height - 0.04)
    lo.visible_camera = False
    lo.visible_glossy = False
    c.objects.link(lo)
    return root


def build_ceramic_vessel(
    name: str,
    location: Sequence[float],
    *,
    scale: float = 1.0,
    col: Optional[bpy.types.Collection] = None,
) -> bpy.types.Object:
    c = col or get_or_create_collection("Hero_Props")
    mat = stoneware_mat(f"{name}_Stoneware", "#dbd0bc", "#624f3c")
    ob = lathe_obj(name, [
        (0.0, 0.0), (0.085, 0.0), (0.105, 0.018), (0.128, 0.10), (0.118, 0.21),
        (0.074, 0.28), (0.076, 0.33), (0.068, 0.34), (0.058, 0.33), (0.058, 0.24),
        (0.082, 0.09), (0.0, 0.02),
    ], segments=56, mat=mat, coll=c, subsurf=1)
    ob.location = tuple(float(v) for v in location)
    ob.scale = (scale, scale, scale)
    return ob


def build_3d_title(
    name: str,
    text: str,
    location: Sequence[float],
    *,
    size: float = 0.42,
    extrude: float = 0.055,
    bevel: float = 0.010,
    color: str = "#1b2454",
    accent_bar_color: str = "#f06a1e",
    col: Optional[bpy.types.Collection] = None,
) -> bpy.types.Object:
    """Clean beveled 3D extruded typography for studio packshots & end cards."""
    c = col or get_or_create_collection("Titles")
    cu = bpy.data.curves.new(name, type="FONT")
    cu.body = text
    cu.align_x = "CENTER"
    cu.align_y = "BOTTOM"
    cu.size = float(size)
    cu.extrude = float(extrude)
    cu.bevel_depth = float(bevel)
    cu.bevel_resolution = 4
    cu.space_character = 1.04
    for fp in (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\calibrib.ttf"):
        if Path(fp).is_file():
            try:
                cu.font = bpy.data.fonts.load(fp, check_existing=True)
                break
            except Exception:
                pass
    ob = bpy.data.objects.new(name, cu)
    ob.location = tuple(float(v) for v in location)
    ob.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
    ob.data.materials.append(clay_vinyl_mat(f"{name}_Mat", color, rough=0.38, sss=0.0, coat=0.22, clay_wobble=False))
    c.objects.link(ob)

    # Underline accent bar beneath title (snug width matching glyph span)
    bar_w = max(0.75, len(text) * size * 0.40)
    bar = bevel_box(
        f"{name}_Bar",
        (bar_w, 0.058, 0.036),
        (0.0, -0.042, 0.0),
        mat=clay_vinyl_mat(f"{name}_BarMat", accent_bar_color, rough=0.40, sss=0.04, coat=0.18, clay_wobble=False),
        parent=ob,
        coll=c,
        bevel=0.012,
        segments=3,
    )
    bar.rotation_euler = (0.0, 0.0, 0.0)
    return ob


def generate_led_face_sequence(
    out_dir: str | Path,
    frame_count: int,
    *,
    blink_frames: Sequence[int] = (34, 96, 168, 232),
    happy_ranges: Sequence[Tuple[int, int]] = ((18, 52), (200, 288)),
    wide_ranges: Sequence[Tuple[int, int]] = ((118, 152),),
    gaze_xy: Optional[Tuple[np.ndarray, np.ndarray]] = None,
    dot_pitch: float = 0.0056,
    vbx: float = 0.168,
    vbz: float = 0.108,
    px_per_cell: int = 8,
) -> Path:
    """Generate a crisp dot-matrix LED face PNG sequence (pure NumPy + bpy.data.images)."""
    fd = Path(out_dir)
    fd.mkdir(parents=True, exist_ok=True)
    gw = int(2.0 * vbx / dot_pitch)
    gh = int(2.0 * vbz / dot_pitch)
    xs = (np.arange(gw) + 0.5) * dot_pitch - vbx
    zs = (np.arange(gh) + 0.5) * dot_pitch - vbz
    X, Z = np.meshgrid(xs, zs, indexing="xy")

    yy, xx = np.mgrid[0:px_per_cell, 0:px_per_cell] + 0.5
    dot = np.clip(1.0 - (np.hypot(xx - px_per_cell * 0.5, yy - px_per_cell * 0.5) - px_per_cell * 0.34) / 1.0, 0.0, 1.0)
    k1 = np.exp(-np.linspace(-2.0, 2.0, 9) ** 2)
    k1 /= k1.sum()

    # Subtle diagonal cheek indicator ticks
    XP, ZP = np.meshgrid(
        (np.arange(gw * px_per_cell) + 0.5) * (dot_pitch / px_per_cell) - vbx,
        (np.arange(gh * px_per_cell) + 0.5) * (dot_pitch / px_per_cell) - vbz,
        indexing="xy",
    )
    blush = np.zeros_like(XP)
    for sg in (-1.0, 1.0):
        for k in range(3):
            bx, bz = sg * 0.104 + (k - 1) * 0.012, -0.052
            a = math.radians(64.0)
            along = (XP - bx) * math.cos(a) + (ZP - bz) * math.sin(a)
            across = -(XP - bx) * math.sin(a) + (ZP - bz) * math.cos(a)
            blush = np.maximum(blush, (1.0 - sstep(0.0022, 0.0032, np.abs(across))) * (1.0 - sstep(0.009, 0.011, np.abs(along))))

    img = bpy.data.images.new("AMEA_FaceBuf", width=gw * px_per_cell, height=gh * px_per_cell, alpha=False)
    try:
        for fr in range(1, frame_count + 1):
            happy = any(a <= fr <= b for a, b in happy_ranges)
            wide = any(a <= fr <= b for a, b in wide_ranges)
            blink = 1.0
            for bf in blink_frames:
                d = abs(fr - bf)
                if d <= 2:
                    blink = min(blink, 0.08 if d == 0 else (0.42 if d == 1 else 0.78))
            gx = float(gaze_xy[0][fr - 1]) if gaze_xy is not None else 0.0
            gz = float(gaze_xy[1][fr - 1]) if gaze_xy is not None else 0.0

            o = np.zeros_like(X)
            for sg in (-1.0, 1.0):
                ex, ez = sg * 0.072 + gx, 0.014 + gz
                if wide:
                    r_ = 0.036
                    eye = 1.0 - sstep(0.84, 1.04, (np.abs(X - ex) / r_) ** 0.60 + (np.abs(Z - ez) / r_) ** 0.60)
                elif happy and blink > 0.5:
                    rr = np.hypot(X - ex, (Z - (ez - 0.016)) / 1.12)
                    eye = (1.0 - sstep(0.008, 0.013, np.abs(rr - 0.030))) * sstep(-0.004, 0.004, Z - (ez - 0.016))
                else:
                    hh = 0.040 * blink
                    eye = 1.0 - sstep(0.90, 1.05, np.hypot((X - ex) / 0.029, (Z - ez) / hh))
                o = np.maximum(o, eye)

            my = -0.056
            if wide:
                mo = 1.0 - sstep(0.88, 1.05, np.hypot(X / 0.020, (Z - my) / 0.022))
            else:
                rr = np.hypot(X, Z - (my + 0.014))
                mo = (1.0 - sstep(0.0055, 0.009, np.abs(rr - 0.024))) * sstep(0.004, -0.004, Z - (my + 0.006))
            led = np.clip(np.maximum(np.maximum(o, mo), 0.032), 0.0, 1.0)

            big = np.kron(led, np.ones((px_per_cell, px_per_cell))) * np.tile(dot, (gh, gw))
            glow = big
            for ax in (0, 1):
                glow = np.apply_along_axis(lambda m: np.convolve(m, k1, mode="same"), ax, glow)
            val = np.clip(np.maximum(big + 0.34 * glow, blush * 0.68), 0.0, 1.0)
            rgba = np.ones((gh * px_per_cell, gw * px_per_cell, 4), dtype=np.float32)
            rgba[..., :3] = val[..., None]
            img.pixels.foreach_set(rgba.ravel())
            img.filepath_raw = str(fd / f"face_{fr:04d}.png")
            img.file_format = "PNG"
            img.save()
    finally:
        bpy.data.images.remove(img)
    return fd / "face_0001.png"
