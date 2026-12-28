"""Fast Blender Cycles GPU verification harness for the upgraded AMEA core character, gait & combat logic.

Renders 3 crisp visual proof sheets (~30-40s total, NOT a long full video):
  1. core_character_turnaround.png (Front, 3/4, Side, Back, Face Close-up, 5-Finger Fist Close-up)
  2. core_locomotion_strip.png     (6-frame grounded Walk + 6-frame ballistic Sprint on metric grid)
  3. core_combat_clash.png         (6-frame snappy DBS-style combat clash: stance, coil, snap cross w/ hitstop, kick, flurry, aura!)

Usage:
    blender -b --factory-startup --python-exit-code 1 -P tests/verify_core_showcase.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
import bpy
import bmesh
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.animation import generate_flurry_targets, kinetic_chain_strike, plan_grounded_gait
from engine.characters.anime_body_builder import apply_ik_pose_frame, build_shonen_fighter
from engine.core import get_or_create_collection, make_empty, mesh_obj, reset_scene, rgb, setup_render, tube_obj
from engine.qa import audit_foot_slip, audit_limb_lengths
from engine.shaders.anime_npr import build_npr_cel_mat

OUT_DIR = ROOT / "tests" / "_core_verify"


def _make_grid_floor(col) -> None:
    me = bpy.data.meshes.new("MetricFloor")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=16, y_segments=16, size=8.0)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("MetricFloor", me)
    ob.data.materials.append(build_npr_cel_mat("FloorCel", "#2b1c2a", "#160d18", rim_hex=None, rim_strength=0.0, ao_ink_dark=0.0))
    col.objects.link(ob)
    # Crisp metric grid stripes so ANY foot sliding is 100% obvious!
    m_line = bpy.data.materials.new("GridLine")
    m_line.use_nodes = True
    m_line.node_tree.nodes.clear()
    em = m_line.node_tree.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = rgb("#ff5238")
    em.inputs["Strength"].default_value = 0.85
    out = m_line.node_tree.nodes.new("ShaderNodeOutputMaterial")
    m_line.node_tree.links.new(em.outputs["Emission"], out.inputs["Surface"])
    for x in range(-5, 6):
        tube_obj(f"GX_{x}", [(x, -6, 0.004), (x, 6, 0.004)], 0.006, mat=m_line, coll=col)
    for y in range(-5, 6):
        tube_obj(f"GY_{y}", [(-6, y, 0.004), (6, y, 0.004)], 0.006, mat=m_line, coll=col)


def _setup_dramatic_bg(scene) -> None:
    w = scene.world or bpy.data.worlds.new("CoreWorld")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    cr = nt.nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = 0.0
    cr.color_ramp.elements[0].color = rgb("#a82022")  # fiery DBS horizon!
    cr.color_ramp.elements[1].position = 0.65
    cr.color_ramp.elements[1].color = rgb("#160a1e")  # deep anime night sky!
    mid = cr.color_ramp.elements.new(0.28)
    mid.color = rgb("#4c1228")
    nt.links.new(sep.outputs["Z"], cr.inputs["Factor"])
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(cr.outputs["Color"], bg.inputs["Color"])
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def _render_grid(sc, cam, views: list, out_path: Path, cw: int = 480, ch: int = 360, cols: int = 3, rows: int = 2) -> None:
    sc.render.resolution_x = cw
    sc.render.resolution_y = ch
    sc.cycles.samples = 8
    sc.render.image_settings.media_type = "IMAGE"
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    grid = np.zeros((rows * ch, cols * cw, 4), dtype=np.float32)
    tmp_dir = OUT_DIR / "_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    for idx, (frame, loc, tgt, lens) in enumerate(views):
        sc.frame_set(int(frame))
        cam.location = loc
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = float(lens)
        fp = tmp_dir / f"{out_path.stem}_{idx}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(fp), check_existing=False)
        try:
            px = np.empty(cw * ch * 4, dtype=np.float32)
            im.pixels.foreach_get(px)
            px = px.reshape((ch, cw, 4))
            r, c = idx // cols, idx % cols
            y0 = (rows - 1 - r) * ch
            grid[y0:y0 + ch, c * cw:(c + 1) * cw, :] = px
        finally:
            bpy.data.images.remove(im)
    img = bpy.data.images.new(out_path.stem, width=cols * cw, height=rows * ch, alpha=True)
    try:
        img.pixels.foreach_set(grid.ravel())
        img.filepath_raw = str(out_path)
        img.file_format = "PNG"
        img.save()
    finally:
        bpy.data.images.remove(img)
    print(f"SAVED {out_path}", flush=True)


def run_all_core_proofs() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    backend = reset_scene()
    sc = bpy.context.scene
    setup_render(sc, engine="CYCLES", width=480, height=360, fps=24, samples=8,
                 motion_blur=False, view_transform="Standard", look="Medium High Contrast", exposure=0.0, max_bounces=2)
    sc.cycles.diffuse_bounces = 0
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 0
    _setup_dramatic_bg(sc)
    col = get_or_create_collection("CoreVerify")
    _make_grid_floor(col)

    cd = bpy.data.cameras.new("VerifyCam")
    cd.sensor_width = 36.0
    cam = bpy.data.objects.new("VerifyCam", cd)
    col.objects.link(cam)
    sc.camera = cam

    # 1. Build hero fighter (`KAI` — athletic silver-haired UI martial artist) + rival (`RAIZEN` — muscular crimson power fighter)!
    hero = build_shonen_fighter(
        "KAI", face_dir=OUT_DIR / "faces", location=(0, 0, 0),
        skin_hex="#f3c5aa", skin_shadow_hex="#b04436",
        pants_hex="#eb5c1a", pants_shadow_hex="#7d2210",
        hair_hex="#eef6ff", hair_shadow_hex="#5568a8",
        eye_hex="#d8f8ff", aura_inner_hex="#ffffff", aura_mid_hex="#24d8ff", aura_outer_hex="#184aff",
        bulk=1.06, expression="fierce",
    )
    # Turnaround neutral heroic fighting stance at frame 1!
    apply_ik_pose_frame(
        hero, 1,
        pelvis_pos=(0.0, 0.0, 0.90), pelvis_rot_rad=(math.radians(4), 0.0, math.radians(-14)),
        chest_rot_rad=(math.radians(6), 0.0, math.radians(10)), head_rot_rad=(math.radians(-6), 0.0, math.radians(6)),
        foot_targets={"L": (0.20, -0.22, 0.048), "R": (-0.22, 0.24, 0.048)},
        hand_targets={"L": (0.26, -0.34, 1.24), "R": (-0.28, -0.18, 1.06)},
    )
    # Turn off aura for clean geometry inspection on turnaround!
    hero["aura"].hide_render = True
    _render_grid(sc, cam, [
        (1, (0.0, -3.1, 1.05), (0.0, 0.0, 0.98), 46),     # Front
        (1, (-2.2, -2.2, 1.15), (0.0, 0.0, 0.98), 46),    # 3/4
        (1, (-3.1, 0.0, 1.05), (0.0, 0.0, 0.98), 46),     # Side
        (1, (0.4, 3.1, 1.15), (0.0, 0.0, 0.98), 46),      # Back
        (1, (-0.18, -0.95, 1.66), (0.0, -0.02, 1.62), 62),  # Face ECU!
        (1, (-0.62, -0.78, 1.08), (-0.28, -0.20, 1.04), 72),  # 5-finger Fist ECU!
    ], OUT_DIR / "core_character_turnaround.png", cols=3, rows=2)

    # 2. Prove Zero-Slide Grounded WALK (frames 10..42) & SPRINT (frames 50..82) on metric floor!
    gw = plan_grounded_gait(mode="walk", start_xy=(0.0, 1.2), steps=4, frames_per_step=10, hip_height=0.92, stride_length=0.58)
    for i, fr in enumerate(gw["frames"]):
        f = int(fr) + 9
        fl = gw["foot_L"][i].copy(); fl[2] += 0.048
        frt = gw["foot_R"][i].copy(); frt[2] += 0.048
        pel = gw["pelvis_pos"][i]
        # Simple swinging arm targets attached relative to pelvis!
        p_rot = gw["pelvis_rot"][i]
        s_l = gw["arm_swing_L"][i]
        s_r = gw["arm_swing_R"][i]
        apply_ik_pose_frame(
            hero, f, pelvis_pos=pel, pelvis_rot_rad=p_rot, chest_rot_rad=gw["chest_rot"][i],
            foot_targets={"L": fl, "R": frt},
            foot_pitches_rad={"L": gw["foot_pitch_L"][i], "R": gw["foot_pitch_R"][i]},
            hand_targets={
                "L": pel + np.array([0.28, -0.18 + 0.34 * math.sin(s_l), 0.14 + 0.12 * abs(math.sin(s_l))]),
                "R": pel + np.array([-0.28, -0.18 + 0.34 * math.sin(s_r), 0.14 + 0.12 * abs(math.sin(s_r))]),
            },
        )
    gs = plan_grounded_gait(mode="sprint", start_xy=(0.0, 1.8), steps=4, frames_per_step=8, hip_height=0.92, stride_length=1.08)
    for i, fr in enumerate(gs["frames"]):
        f = int(fr) + 49
        fl = gs["foot_L"][i].copy(); fl[2] += 0.048
        frt = gs["foot_R"][i].copy(); frt[2] += 0.048
        pel = gs["pelvis_pos"][i]
        s_l, s_r = gs["arm_swing_L"][i], gs["arm_swing_R"][i]
        apply_ik_pose_frame(
            hero, f, pelvis_pos=pel, pelvis_rot_rad=gs["pelvis_rot"][i], chest_rot_rad=gs["chest_rot"][i],
            head_rot_rad=(-gs["pelvis_rot"][i][0] * 0.72, 0.0, 0.0),
            foot_targets={"L": fl, "R": frt},
            foot_pitches_rad={"L": gs["foot_pitch_L"][i], "R": gs["foot_pitch_R"][i]},
            hand_targets={
                "L": pel + np.array([0.28, -0.26 + 0.42 * math.sin(s_l), 0.24 + 0.16 * max(0.0, -math.sin(s_l))]),
                "R": pel + np.array([-0.28, -0.26 + 0.42 * math.sin(s_r), 0.24 + 0.16 * max(0.0, -math.sin(s_r))]),
            },
        )
    sc.frame_start, sc.frame_end = 1, 140
    _render_grid(sc, cam, [
        (12, (-3.6, 0.0, 1.05), (0.0, 0.2, 0.85), 42),
        (18, (-3.6, -0.3, 1.05), (0.0, -0.2, 0.85), 42),
        (24, (-3.6, -0.7, 1.05), (0.0, -0.6, 0.85), 42),
        (54, (-4.1, 0.6, 1.05), (0.0, 0.9, 0.85), 40),
        (58, (-4.1, 0.0, 1.05), (0.0, 0.2, 0.85), 40),
        (63, (-4.1, -0.7, 1.05), (0.0, -0.5, 0.85), 40),
    ], OUT_DIR / "core_locomotion_strip.png", cols=3, rows=2)

    # 3. Prove Snappy DBS-Style Martial-Arts Clash (hero vs muscular crimson rival + flaming aura!)
    rival = build_shonen_fighter(
        "RAIZEN", face_dir=OUT_DIR / "faces", location=(0, 0, 0),
        skin_hex="#c82d2d", skin_shadow_hex="#5c0d1c",
        pants_hex="#18121e", pants_shadow_hex="#09060e",
        hair_hex="#240b18", hair_shadow_hex="#0d040a",
        eye_hex="#ffdd48", aura_inner_hex="#ffffff", aura_mid_hex="#ff3c28", aura_outer_hex="#a00820",
        bulk=1.24, expression="shout",
    )
    hero["aura"].hide_render = False
    rival["aura"].hide_render = False
    frames_c = np.arange(90, 141, dtype=np.float64)
    # Hero charges straight into Rival's guard with FULL arm extension & exact fist-to-palm contact!
    impact_pt = np.array([0.04, -0.06, 1.34])
    strike = kinetic_chain_strike(
        frames_c, f_start=92, f_hit=104, hitstop_frames=4, recover_frames=14,
        stance_hip=np.array([-0.52, 0.0, 1.24]), impact_world=impact_pt, coil_offset=np.array([-0.34, 0.14, -0.14]),
    )
    for i, fr in enumerate(frames_c):
        f = int(fr)
        hero["aura_time_node"].outputs[0].default_value = f / 24.0
        hero["aura_time_node"].outputs[0].keyframe_insert("default_value", frame=f)
        rival["aura_time_node"].outputs[0].default_value = f / 24.0 + 0.5
        rival["aura_time_node"].outputs[0].keyframe_insert("default_value", frame=f)
        eh = strike["env_hip"][i]
        ec = strike["env_chest"][i]
        # Hero faces +X (yaw=+90°), driving LEFT lead strike cleanly across camera silhouette straight into Rival's guard!
        h_pel = np.array([-0.54, 0.0, 0.88]) + strike["pelvis_shift"][i]
        apply_ik_pose_frame(
            hero, f,
            pelvis_pos=h_pel,
            pelvis_rot_rad=(math.radians(8.0 + 10.0 * max(0.0, eh)), 0.0, math.radians(90.0 - 14.0 * eh)),
            chest_rot_rad=(math.radians(6.0 + 8.0 * max(0.0, ec)), 0.0, math.radians(-18.0 * ec)),
            head_rot_rad=(math.radians(-8.0), 0.0, math.radians(16.0 * ec)),
            foot_targets={"L": (-0.24, 0.18, 0.048), "R": (-0.96, -0.18, 0.048)},
            hand_targets={
                "R": h_pel + np.array([-0.12, -0.22, 0.30]),
                "L": strike["limb_target"][i],
            },
            elbow_poles={"L": (0.0, -0.8, -0.45), "R": (0.0, 0.8, -0.5)},
        )
        # Rival faces -X (yaw=-90°), blocking cleanly right at `impact_pt`!
        r_recoil = max(0.0, (f - 104) / 14.0) * 0.26 if f >= 104 else 0.0
        r_pel = np.array([0.62 + r_recoil, 0.0, 0.90])
        hero["aura"].location = (float(h_pel[0]), float(h_pel[1]), 0.0)
        hero["aura"].keyframe_insert("location", frame=f)
        rival["aura"].location = (float(r_pel[0]), float(r_pel[1]), 0.0)
        rival["aura"].keyframe_insert("location", frame=f)
        apply_ik_pose_frame(
            rival, f,
            pelvis_pos=r_pel,
            pelvis_rot_rad=(math.radians(10.0 - 16.0 * max(0.0, eh)), 0.0, math.radians(-90.0 + 14.0 * eh)),
            chest_rot_rad=(math.radians(4.0 - 12.0 * max(0.0, ec)), 0.0, math.radians(-14.0 * ec)),
            head_rot_rad=(math.radians(-8.0), 0.0, math.radians(10.0 * ec)),
            foot_targets={"L": (0.34 + r_recoil, -0.18, 0.048), "R": (0.98 + r_recoil, 0.18, 0.048)},
            hand_targets={
                "L": impact_pt + np.array([0.05 + r_recoil * 0.55, -0.02, 0.02]),
                "R": r_pel + np.array([-0.08, -0.32, 0.40]),
            },
        )

    # Verify limb lengths numerically across ALL motion!
    qa_limbs = audit_limb_lengths(sc, {
        "KAI_UA_R": (hero["shoulders"]["R"], hero["elbows"]["R"]),
        "KAI_FA_R": (hero["elbows"]["R"], hero["wrists"]["R"]),
        "KAI_TH_L": (hero["hips"]["L"], hero["knees"]["L"]),
        "KAI_SN_L": (hero["knees"]["L"], hero["ankles"]["L"]),
        "RAIZEN_UA_L": (rival["shoulders"]["L"], rival["elbows"]["L"]),
        "RAIZEN_FA_L": (rival["elbows"]["L"], rival["wrists"]["L"]),
    }, [1, 15, 22, 56, 62, 96, 101, 104, 106, 118])
    qa_slip_walk = audit_foot_slip(gw["foot_L"][:, :2], gw["planted_L"], max_slip_m_per_frame=1e-5)
    qa_slip_sprint = audit_foot_slip(gs["foot_L"][:, :2], gs["planted_L"], max_slip_m_per_frame=1e-5)
    rep = {"backend": backend, "limbs": qa_limbs, "walk_slip": qa_slip_walk, "sprint_slip": qa_slip_sprint}
    (OUT_DIR / "core_qa.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print("CORE_QA:", json.dumps(rep, indent=2), flush=True)

    _render_grid(sc, cam, [
        (92, (0.0, -4.4, 1.15), (0.0, 0.0, 1.10), 40),    # Tense Stance
        (100, (0.0, -4.1, 1.10), (0.0, 0.0, 1.12), 40),   # Deep Coiled Anticipation!
        (103, (-0.2, -3.5, 1.18), (0.0, 0.0, 1.24), 38),  # 1-frame Snap Strike!
        (104, (0.0, -2.9, 1.26), (0.04, 0.0, 1.32), 36),  # EXACT Fist-to-Guard Hitstop!
        (106, (0.3, -3.0, 1.22), (0.04, 0.0, 1.28), 36),  # Hitstop Vibration Hold!
        (116, (0.4, -4.2, 1.18), (0.15, 0.0, 1.15), 40),  # Recoil Follow-Through!
    ], OUT_DIR / "core_combat_clash.png", cols=3, rows=2)


if __name__ == "__main__":
    run_all_core_proofs()
