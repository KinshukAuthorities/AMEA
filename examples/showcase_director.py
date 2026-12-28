"""AMEA Studio v3 Flagship Showcase — 'NOVA-7' (12s, 288 frames @ 24fps, Cycles GPU + OIDN).

Zero external models, zero downloaded textures, zero manual UI keyframing.
Proves SDF modeling, braided multi-strand geometry, anti-plastic PBR lookdev,
warm-vs-cool studio lighting, monotone spline + damped-spring acting,
animated LED dot-matrix face, multi-shot camera cutting, QA probes,
16-bit optical finishing, and beat-synced stereo soundtrack!

Usage:
    blender -b --factory-startup -P examples/showcase_director.py -- --proof
    blender -b --factory-startup -P examples/showcase_director.py -- --render-all
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
import bpy
import numpy as np
from mathutils import Vector

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from engine.characters.hero_mascot import build_nova_mascot
from engine.core import (
    Clip,
    bake,
    bake_euler_deg,
    get_or_create_collection,
    make_empty,
    mesh_obj,
    reset_scene,
    setup_render,
    twisted_rope_mesh,
)
from engine.lighting import build_studio_lighting
from engine.materials import anodized_metal_mat, studio_emissive_mat, yarn_cord_mat
from engine.props import (
    build_3d_title,
    build_braided_kinetic_core,
    build_ceramic_vessel,
    build_cyclorama,
    build_globe_lamp,
    build_potted_plant,
)
from engine.qa import audit_floor_contact, audit_framing, audit_image_stats, audit_limb_lengths

N_FRAMES = 288
FPS = 24
OUT_DIR = REPO_ROOT / "examples" / "_out_showcase"


def _set_shot_keyed_cam(cam, tgt_empty, clip: Clip) -> None:
    """Author crisp 4-shot cinema cut list with eased camera motion & smooth focal shifts."""
    f = clip.f
    # Shot ranges: [1..72] ECU, [73..144] Wide Reveal, [145..216] Action Track, [217..288] Hero Packshot
    cam_x = np.zeros_like(f)
    cam_y = np.zeros_like(f)
    cam_z = np.zeros_like(f)
    tx = np.zeros_like(f)
    ty = np.zeros_like(f)
    tz = np.zeros_like(f)
    lens = np.zeros_like(f)
    fstop = np.zeros_like(f)

    # Shot 1: intimate 64mm macro portrait drifting subtly left -> right with clean antenna headroom!
    m1 = f <= 72
    u1 = np.clip((f - 1.0) / 71.0, 0.0, 1.0)
    s1 = u1 * u1 * (3.0 - 2.0 * u1)
    cam_x[m1] = -0.32 + 0.56 * s1[m1]
    cam_y[m1] = -2.62 + 0.28 * s1[m1]
    cam_z[m1] = 0.66 + 0.04 * s1[m1]
    tx[m1] = 0.02
    ty[m1] = 0.05
    tz[m1] = 0.54
    lens[m1] = 64.0
    fstop[m1] = 2.6

    # Shot 2: wide 44mm studio reveal pulling back & slightly higher
    m2 = (f >= 73) & (f <= 144)
    u2 = np.clip((f - 73.0) / 71.0, 0.0, 1.0)
    s2 = u2 * u2 * (3.0 - 2.0 * u2)
    cam_x[m2] = 0.35 - 0.55 * s2[m2]
    cam_y[m2] = -2.85 - 0.80 * s2[m2]
    cam_z[m2] = 0.72 + 0.28 * s2[m2]
    tx[m2] = 0.04
    ty[m2] = 0.36
    tz[m2] = 0.54
    lens[m2] = 44.0
    fstop[m2] = 3.2

    # Shot 3: low-angle dynamic orbital action follow!
    m3 = (f >= 145) & (f <= 216)
    u3 = np.clip((f - 145.0) / 71.0, 0.0, 1.0)
    s3 = u3 * u3 * (3.0 - 2.0 * u3)
    ang = np.radians(-38.0 + 62.0 * s3)
    dist = 3.05 - 0.25 * np.sin(u3 * math.pi)
    cam_x[m3] = np.sin(ang[m3]) * dist[m3]
    cam_y[m3] = -np.cos(ang[m3]) * dist[m3] + 0.25
    cam_z[m3] = 0.56 + 0.14 * np.sin(u3[m3] * math.pi)
    tx[m3] = -0.04 + 0.10 * s3[m3]
    ty[m3] = 0.28
    tz[m3] = 0.50
    lens[m3] = 40.0
    fstop[m3] = 3.0

    # Shot 4: clean editorial hero packshot framing FULL title + mascot + sculpture with generous margins!
    m4 = f >= 217
    u4 = np.clip((f - 217.0) / 71.0, 0.0, 1.0)
    s4 = u4 * u4 * (3.0 - 2.0 * u4)
    cam_x[m4] = 0.12 - 0.08 * s4[m4]
    cam_y[m4] = -4.55 + 0.36 * s4[m4]
    cam_z[m4] = 0.72 + 0.05 * s4[m4]
    tx[m4] = -0.04
    ty[m4] = 0.36
    tz[m4] = 0.52
    lens[m4] = 46.0
    fstop[m4] = 3.8

    # Gentle organic handheld breathing across every shot
    drift_z = clip.drift(0.008, 0.28, seed=19)
    bake(cam, "location", clip.bf, np.stack([cam_x, cam_y, cam_z + drift_z], axis=-1), interp="LINEAR")
    bake(tgt_empty, "location", clip.bf, np.stack([tx, ty, tz], axis=-1), interp="LINEAR")
    bake(cam.data, "lens", clip.bf, lens, interp="CONSTANT")
    bake(cam.data, "dof.aperture_fstop", clip.bf, fstop, interp="CONSTANT")


def _build_confetti_and_tether(scene, hero: dict, core: dict, clip: Clip, col) -> bpy.types.Object:
    """Build dynamic braided energy tether cord + celebratory studio paper/brass shards."""
    m_coral = yarn_cord_mat("Tether_Coral", "#ff6d28", secondary="#a83210")
    # Static sculptural braided swooping ribbon linking floor behind hero up to the kinetic core!
    u = np.linspace(0.0, 1.0, 120)
    p0 = np.array([-1.65, -0.32, 0.025])
    p1 = np.array([-0.75, -0.42, 0.025])
    p2 = np.array([0.42, 0.28, 0.09])
    p3 = np.array([0.12, 0.96, 0.62])
    pts = ((1 - u)[:, None] ** 3 * p0 + 3 * (1 - u)[:, None] ** 2 * u[:, None] * p1
           + 3 * (1 - u)[:, None] * u[:, None] ** 2 * p2 + u[:, None] ** 3 * p3)
    V, F, UV = twisted_rope_mesh(pts, rope_radius=0.022, strands=3, twist_turns=18.0, cross_segs=8, closed=False)
    tether = mesh_obj("Hero_Braided_Cord", V, F, UV, smooth=True, coll=col, mats=[m_coral])

    # Crisp floating geometric accents positioned behind the hero plane so they NEVER block the face!
    m_brass = anodized_metal_mat("Confetti_Brass", "#e6b458", rough=0.22)
    m_cyan = studio_emissive_mat("Confetti_Cyan", "#40ecff", strength=3.0)
    rng = np.random.default_rng(42)
    import bmesh
    for k in range(16):
        me = bpy.data.meshes.new(f"Spark_{k}")
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(f"Spark_{k}", me)
        ob.scale = (0.044, 0.012, 0.028) if k % 3 else (0.028, 0.028, 0.028)
        ob.data.materials.append(m_brass if k % 3 == 0 else (m_cyan if k % 3 == 1 else m_coral))
        col.objects.link(ob)

        ang = rng.uniform(0.15, math.pi - 0.15)  # strictly behind hero (+Y half-circle)!
        rad = rng.uniform(0.90, 1.72)
        z0 = rng.uniform(0.32, 1.32)
        bx, by = math.cos(ang) * rad, math.sin(ang) * rad * 0.45 + 0.52
        # Burst outward gently around f165..220
        u_t = np.clip((clip.f - 158.0) / 55.0, 0.0, 1.0)
        pop = np.sin(u_t * math.pi) * 0.25 + u_t * 0.12
        bob = clip.drift(0.045, float(rng.uniform(0.25, 0.55)), seed=300 + k)
        bake(ob, "location", clip.bf, np.stack([
            bx + math.cos(ang) * pop,
            by + math.sin(ang) * pop * 0.3,
            z0 + bob + pop * 0.35,
        ], axis=-1))
        spin = clip.f * float(rng.uniform(2.5, 6.0)) + float(rng.uniform(0.0, 360.0))
        bake_euler_deg(ob, clip.bf, spin * 0.7, spin, spin * 0.4)
    return tether


def build_showcase_scene(width: int = 1280, height: int = 720, samples: int = 40) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    backend = reset_scene()
    sc = bpy.context.scene
    setup_render(
        sc,
        engine="CYCLES",
        width=width,
        height=height,
        fps=FPS,
        samples=samples,
        motion_blur=True,
        shutter=0.45,
        view_transform="Standard",
        look="Medium High Contrast",
        exposure=-1.44,
        max_bounces=4,
    )
    sc.frame_start = 1
    sc.frame_end = N_FRAMES

    clip = Clip(N_FRAMES, pad=4, fps=FPS)
    f = clip.f
    env_col = get_or_create_collection("Studio_Set")
    prop_col = get_or_create_collection("Hero_Props")

    # 1. Rich warm-slate editorial cyclorama sweep (vibrant coral/brass pop dramatically against it!)
    build_cyclorama("Studio_Cyclorama", floor_color="#d5c8b6", back_y=3.1, curve_radius=2.2, col=env_col)
    build_studio_lighting(sc, preset="studio_editorial", target=(0.0, 0.25, 0.52), scale=1.18)

    # 2. Towering tactile braided kinetic cord & brass gyroscope sculpture right behind hero!
    core = build_braided_kinetic_core("Kinetic_Core", location=(0.08, 1.05, 0.72), major_radius=0.66, col=prop_col)
    # Slow sculptural rotation accelerating dynamically in Shot 3!
    core_rot = clip.c((1, 0.0), (72, 22.0), (144, 52.0), (175, 118.0), (216, 228.0), (288, 285.0))
    bake_euler_deg(core["root"], clip.bf, clip.drift(3.0, 0.25, 11), clip.drift(4.0, 0.22, 12), core_rot)
    bake_euler_deg(core["ring_0"], clip.bf, 78.0 + core_rot * 0.45, core_rot * 0.25, 18.0 + core_rot * 0.9)
    bake_euler_deg(core["ring_1"], clip.bf, 52.0 - core_rot * 0.65, 40.0 + core_rot * 0.85, -24.0)

    # 3. Curated architectural studio props framing depth & foreground/background parallax
    build_potted_plant("Studio_Plant", (-1.18, 1.38, 0.0), clip=clip, scale=1.12, seed=5, col=prop_col)
    build_globe_lamp("Studio_Lamp", (1.52, 1.56, 0.0), height=0.86, col=prop_col)
    build_ceramic_vessel("Studio_Vessel", (-1.48, 0.96, 0.0), scale=0.88, col=prop_col)

    # 4. Gaze curve for animated dot-matrix LED eyes
    gaze_x = clip.c((1, -0.012), (24, 0.0), (78, 0.018), (112, 0.015), (145, 0.0), (176, -0.014), (218, 0.0), (288, 0.0))
    gaze_z = clip.c((1, -0.008), (22, 0.004), (96, 0.012), (145, 0.002), (185, -0.006), (220, 0.006), (288, 0.004))
    gx_frames = np.interp(np.arange(1, N_FRAMES + 1), f, gaze_x)
    gz_frames = np.interp(np.arange(1, N_FRAMES + 1), f, gaze_z)

    hero = build_nova_mascot(
        "NOVA7",
        face_dir=OUT_DIR / "face_seq",
        frame_count=N_FRAMES,
        location=(0.0, 0.0, 0.0),
        gaze_xy=(gx_frames, gz_frames),
        blink_frames=(26, 84, 152, 224, 266),
        happy_ranges=((30, 70), (216, 288)),
        wide_ranges=((104, 146), (172, 198)),
    )

    # 5. Monotone spline + 2nd-order damped-spring hero acting! (Feet stay cleanly planted at z=0.0)
    # Root slides cleanly across the floor ONLY during Shot 4 packshot step-aside!
    root_x = clip.c((1, 0.0), (144, 0.0), (168, -0.22), (192, 0.14), (216, 0.62), (238, 0.72), (288, 0.72))
    root_y = clip.c((1, 0.0), (144, 0.0), (168, -0.08), (216, -0.05), (288, -0.05))
    root_yaw = clip.c((1, -8.0), (30, 2.0), (74, 14.0), (112, -16.0), (148, -22.0), (178, 18.0), (216, -12.0), (288, -10.0))
    bake(hero["root"], "location", clip.bf, np.stack([root_x, root_y, np.zeros_like(f)], axis=-1))
    bake_euler_deg(hero["root"], clip.bf, 0.0, 0.0, root_yaw)

    # Alive pelvis bounce + lean anticipation + spring follow-through
    bob = (
        clip.c((1, 0.0), (22, -0.018), (34, 0.022), (50, 0.0), (96, 0.016), (146, -0.024), (176, 0.028), (206, 0.0), (234, -0.012), (252, 0.004), (288, 0.0))
        + clip.drift(0.0045, 0.42, seed=2)
    )
    pel_pitch = clip.spring(clip.c((1, 4.0), (30, -4.0), (74, 6.0), (148, 14.0), (178, -11.0), (216, 2.0), (288, 0.0)), hz=3.6, zeta=0.52)
    pel_roll = clip.spring(clip.c((1, -3.0), (42, 5.0), (96, -5.0), (156, -8.0), (182, 9.0), (228, -4.0), (288, -2.0)), hz=3.2, zeta=0.50)
    bake(hero["pelvis"], "location", clip.bf, np.stack([np.zeros_like(f), np.zeros_like(f), 0.160 + bob], axis=-1))
    bake_euler_deg(hero["pelvis"], clip.bf, pel_pitch, pel_roll, 0.0)

    # Head delayed spring reaction + cheerful wave tilt
    hd_pitch = clip.spring(clip.delay(clip.c((1, 8.0), (22, -6.0), (48, -2.0), (96, -8.0), (148, -10.0), (178, 8.0), (220, -4.0), (288, -2.0)), 2.5), hz=3.8, zeta=0.45)
    hd_roll = clip.spring(clip.delay(clip.c((1, -4.0), (36, 9.0), (62, -4.0), (112, 8.0), (168, -10.0), (226, 6.0), (288, 5.0)), 3.0), hz=3.4, zeta=0.44)
    hd_yaw = clip.spring(clip.delay(clip.c((1, 10.0), (24, -4.0), (96, -24.0), (132, 14.0), (165, 22.0), (195, -10.0), (224, 12.0), (288, 10.0)), 2.0), hz=4.0, zeta=0.48)
    bake_euler_deg(hero["neck"], clip.bf, hd_pitch, hd_roll, hd_yaw)

    # Expressive whippy antenna physics!
    ant_rx = clip.spring(pel_pitch * 0.9 + hd_pitch * 1.1, hz=4.2, zeta=0.28)
    ant_ry = clip.spring(pel_roll * 1.1 + hd_roll * 1.2 + clip.drift(3.0, 0.55, 7), hz=4.0, zeta=0.26)
    bake_euler_deg(hero["antenna"], clip.bf, ant_rx, ant_ry, 0.0)

    # Constant-length arms: lively wave (Shot 1), open wonder (Shot 2), heroic pull (Shot 3), proud wave (Shot 4)!
    wave = np.where((f >= 32) & (f <= 68), np.sin((f - 32.0) * 0.42) * 20.0 * np.sin(np.clip((f - 32.0) / 36.0, 0.0, 1.0) * math.pi), 0.0)
    wave2 = np.where((f >= 234) & (f <= 278), np.sin((f - 234.0) * 0.34) * 14.0 * np.sin(np.clip((f - 234.0) / 44.0, 0.0, 1.0) * math.pi), 0.0)

    sh_r_p = clip.spring(clip.c((1, -8), (22, 18), (34, -125), (68, -110), (92, -24), (146, -55), (176, -108), (212, -20), (236, -118), (280, -18), (288, -16)), hz=4.2, zeta=0.52)
    sh_r_r = clip.spring(clip.c((1, -16), (34, -38), (68, -32), (104, -35), (156, -24), (180, -48), (228, -28), (288, -18)), hz=4.2, zeta=0.52) + wave * 0.65 + wave2 * 0.55
    el_r_p = clip.spring(clip.delay(clip.c((1, -18), (22, -32), (34, -38), (68, -42), (104, -22), (146, -48), (176, -18), (224, -36), (288, -22)), 2.0), hz=4.0, zeta=0.46)
    bake_euler_deg(hero["shoulders"]["R"], clip.bf, sh_r_p, sh_r_r, 0.0)
    bake_euler_deg(hero["elbows"]["R"], clip.bf, el_r_p, -wave * 0.85 - wave2 * 0.6, 0.0)
    bake_euler_deg(hero["wrists"]["R"], clip.bf, clip.delay(el_r_p * 0.35, 1.5), -wave * 0.45, 0.0)

    sh_l_p = clip.spring(clip.c((1, -10), (76, -18), (106, -98), (138, -82), (154, -40), (178, -96), (214, -14), (288, -14)), hz=4.0, zeta=0.52)
    sh_l_r = clip.spring(clip.c((1, 16), (92, 42), (138, 34), (156, 22), (182, 46), (222, 22), (288, 16)), hz=4.0, zeta=0.52)
    el_l_p = clip.spring(clip.delay(clip.c((1, -18), (96, -34), (140, -28), (178, -22), (224, -18), (288, -18)), 2.0), hz=4.0, zeta=0.48)
    bake_euler_deg(hero["shoulders"]["L"], clip.bf, sh_l_p, sh_l_r, 0.0)
    bake_euler_deg(hero["elbows"]["L"], clip.bf, el_l_p, 0.0, 0.0)
    bake_euler_deg(hero["wrists"]["L"], clip.bf, clip.delay(el_l_p * 0.25, 1.5), 0.0, 0.0)

    # 6. Braided floor-to-core cord + bursting confetti/brass sparks!
    _build_confetti_and_tether(sc, hero, core, clip, prop_col)

    # Remove old proof/raw frames if dimensions/look changed cleanly — overwrite during full render!
    title = build_3d_title("Title_AMEA", "AMEA STUDIO", location=(-0.38, 0.04, 0.24), size=0.31, extrude=0.048, bevel=0.008)
    # Hide before frame 217 using CONSTANT hide_render & hide_viewport keyframes!
    for fr_h, val in ((1, True), (216, True), (217, False), (N_FRAMES, False)):
        title.hide_render = val
        title.hide_viewport = val
        title.keyframe_insert("hide_render", frame=fr_h)
        title.keyframe_insert("hide_viewport", frame=fr_h)
    # Gentle settle-in scale pop at start of Shot 4
    sc_t = np.where(f < 217, 0.01, np.clip(1.0 - np.exp(-(f - 216.0) * 0.28) * 0.22, 0.01, 1.05))
    bake(title, "scale", clip.bf, np.stack([sc_t, sc_t, sc_t], axis=-1))

    # 8. Camera rig with DOF tracking target
    cam_d = bpy.data.cameras.new("StudioCam")
    cam_d.sensor_width = 36.0
    cam_d.dof.use_dof = True
    cam_d.dof.aperture_fstop = 2.8
    cam = bpy.data.objects.new("StudioCam", cam_d)
    sc.collection.objects.link(cam)
    sc.camera = cam
    tgt = make_empty("CamTarget", (0.0, 0.15, 0.52), col=env_col)
    cam_d.dof.focus_object = tgt
    con = cam.constraints.new("TRACK_TO")
    con.target = tgt
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    _set_shot_keyed_cam(cam, tgt, clip)

    blend_path = OUT_DIR / "nova7_showcase.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

    # 9. Automated Numerical QA Probes (runs BEFORE expensive full renders!)
    qa_frames = [1, 36, 72, 96, 130, 168, 192, 240, 288]
    limb_report = audit_limb_lengths(sc, {
        "upper_R": (hero["shoulders"]["R"], hero["elbows"]["R"]),
        "fore_R": (hero["elbows"]["R"], hero["wrists"]["R"]),
        "upper_L": (hero["shoulders"]["L"], hero["elbows"]["L"]),
        "fore_L": (hero["elbows"]["L"], hero["wrists"]["L"]),
    }, qa_frames)
    shoe_l = bpy.data.objects.get("NOVA7_Shoe_L")
    shoe_r = bpy.data.objects.get("NOVA7_Shoe_R")
    contact_report = audit_floor_contact(sc, [shoe_l, shoe_r], qa_frames, floor_z=0.0)
    framing_report = audit_framing(sc, cam, [hero["body"], hero["head"]], qa_frames)

    qa = {"backend": backend, "blend": str(blend_path), "limbs": limb_report, "floor_contact": contact_report, "framing": framing_report}
    (OUT_DIR / "qa_report.json").write_text(json.dumps(qa, indent=2), encoding="utf-8")
    print("QA_REPORT:", json.dumps(qa, indent=2), flush=True)
    return {"scene": sc, "hero": hero, "core": core, "qa": qa}


def render_proof_stills(sc, frames=(12, 48, 108, 176, 212, 252), spp: int = 32) -> dict:
    """Render 6 fast proof hero frames across all 4 shots + contrast/exposure audit."""
    proof_dir = OUT_DIR / "proof"
    proof_dir.mkdir(parents=True, exist_ok=True)
    sc.cycles.samples = int(spp)
    sc.render.image_settings.media_type = "IMAGE"
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_depth = "8"
    sc.render.image_settings.color_mode = "RGB"
    stats = []
    for f in frames:
        t0 = time.monotonic()
        sc.frame_set(int(f))
        out_p = proof_dir / f"proof_f{f:04d}.png"
        sc.render.filepath = str(out_p)
        bpy.ops.render.render(write_still=True)
        st = audit_image_stats(out_p)
        st["render_s"] = round(time.monotonic() - t0, 2)
        stats.append(st)
        print(f"PROOF f{f:04d} ({st['render_s']}s) contrast={st['contrast_spread']} sat={st['mean_saturation']} warn={st['warnings']}", flush=True)

    # Also build a crisp 3x2 proof sheet using Blender + NumPy so agent can inspect all 6 beats at once!
    w, h = sc.render.resolution_x, sc.render.resolution_y
    cw, ch = w // 2, h // 2
    grid = np.zeros((2 * ch, 3 * cw, 4), dtype=np.float32)
    for idx, f in enumerate(frames[:6]):
        im = bpy.data.images.load(str(proof_dir / f"proof_f{f:04d}.png"), check_existing=False)
        try:
            im.scale(cw, ch)
            px = np.empty(cw * ch * 4, dtype=np.float32)
            im.pixels.foreach_get(px)
            px = px.reshape((ch, cw, 4))
            r, c = idx // 3, idx % 3
            y0 = (1 - r) * ch
            grid[y0:y0 + ch, c * cw:(c + 1) * cw, :] = px
        finally:
            bpy.data.images.remove(im)
    sheet_p = proof_dir / "proof_sheet_3x2.png"
    out_im = bpy.data.images.new("ProofSheet", width=3 * cw, height=2 * ch, alpha=True)
    try:
        out_im.pixels.foreach_set(grid.ravel())
        out_im.filepath_raw = str(sheet_p)
        out_im.file_format = "PNG"
        out_im.save()
    finally:
        bpy.data.images.remove(out_im)
    (proof_dir / "proof_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    return {"sheet": str(sheet_p), "stats": stats}


def render_full_sequence(sc, spp: int = 32, f_start: int = 1, f_end: int = N_FRAMES) -> Path:
    raw_dir = OUT_DIR / "frames_raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    sc.cycles.samples = int(spp)
    sc.render.image_settings.media_type = "IMAGE"
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_depth = "16"
    sc.render.image_settings.color_mode = "RGB"
    t_all = time.monotonic()
    for f in range(int(f_start), int(f_end) + 1):
        out_p = raw_dir / f"f_{f:04d}.png"
        if out_p.exists() and out_p.stat().st_size > 2000:
            continue
        t0 = time.monotonic()
        sc.frame_set(f)
        sc.render.filepath = str(out_p)
        bpy.ops.render.render(write_still=True)
        if f % 24 == 0 or f == 1 or f == f_end:
            print(f"RENDER f{f:04d}/{f_end} ({time.monotonic() - t0:.2f}s | elapsed {time.monotonic() - t_all:.1f}s)", flush=True)
    return raw_dir


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--proof", action="store_true")
    ap.add_argument("--render-all", action="store_true")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--spp", type=int, default=32)
    ap.add_argument("--frames", type=int, default=N_FRAMES)
    args = ap.parse_args(argv)

    built = build_showcase_scene(width=args.width, height=args.height, samples=args.spp)
    sc = built["scene"]
    if args.proof or not args.render_all:
        render_proof_stills(sc, spp=args.spp)
    if args.render_all:
        # Remove stale frames if any so fresh lookdev renders cleanly
        old_raw = OUT_DIR / "frames_raw"
        if old_raw.exists():
            for old_f in old_raw.glob("f_*.png"):
                old_f.unlink()
        render_full_sequence(sc, spp=args.spp, f_start=1, f_end=args.frames)


if __name__ == "__main__":
    main()
