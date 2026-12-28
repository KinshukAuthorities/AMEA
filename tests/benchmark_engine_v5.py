"""Build & Multi-Angle Verify AMEA MotionBrain v5 (Real Studio Mocap + Inertialization + Foot-Lock + Hair Drag!).

Showcases a seamless, studio-grade, zero-granny-run multi-source sequence on our custom anime `.vrm`:
  1. Ubisoft LAFAN1 real pro-athlete SPRINT
  2. Ubisoft LAFAN1 real parkour JUMP / OBSTACLE clear
  3. Bandai Namco Japanese actor DASH (`dash_active`)
  4. Bandai Namco Japanese actor combat KICK / SLASH strike!

Produces (NO video!):
- assets/samples/_out_brain_v5/amea_brain_v5_showcase.blend
- assets/samples/_out_brain_v5/brain_v5_multiangle_3x3.png  (unobstructed SIDE, FRONT-3/4, FRONT!)
- assets/samples/_out_brain_v5/brain_v5_contact_4x4.png
- assets/samples/_out_brain_v5/brain_v5_gallery_2x3.png     (6-action universal gallery: sprint, jump, dash, kick, punch, slash)
- assets/samples/_out_brain_v5/brain_v5_qa.json
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.char_forge.build_character import build_custom_character
from engine.core import setup_render
from engine.motion_brain import MotionBrain, resolve_clear_camera

OUT_DIR = ROOT / "assets" / "samples" / "_out_brain_v5"
OUT_BLEND = OUT_DIR / "amea_brain_v5_showcase.blend"


def _em(name: str, color: tuple[float, float, float], strength: float = 1.0) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    nt.nodes.clear()
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs[0].default_value = (*color, 1.0)
    e.inputs[1].default_value = strength
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(e.outputs[0], o.inputs[0])
    return m


def _box(name: str, loc: tuple[float, float, float], size: tuple[float, float, float], mat: bpy.types.Material) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    ob = bpy.context.object
    ob.name = name
    ob.scale = size
    ob.data.materials.append(mat)
    return ob


def _render_grid(sc: bpy.types.Scene, cam: bpy.types.Object, shots, out_path: Path, cols: int, rows: int, cw: int, ch: int) -> None:
    setup_render(sc, engine="CYCLES", width=cw, height=ch, fps=24, samples=8, motion_blur=False, view_transform="Standard", look="Medium High Contrast", exposure=0.0, max_bounces=2)
    sc.cycles.diffuse_bounces = 0
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 0
    arr = np.zeros((ch * rows, cw * cols, 4), dtype=np.float32)
    for idx, (frame, loc, tgt, lens) in enumerate(shots):
        sc.frame_set(frame)
        bpy.context.view_layer.update()
        cam.location = loc
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = float(lens)
        fp = OUT_DIR / f"_tmp_{idx:02d}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(fp), check_existing=False)
        try:
            px = np.empty(cw * ch * 4, dtype=np.float32)
            im.pixels.foreach_get(px)
            r, c = (rows - 1) - (idx // cols), idx % cols
            arr[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw, :] = px.reshape((ch, cw, 4))
        finally:
            bpy.data.images.remove(im)
        fp.unlink(missing_ok=True)
    out_im = bpy.data.images.new(out_path.stem, width=cw * cols, height=ch * rows, alpha=True)
    try:
        out_im.pixels.foreach_set(arr.ravel())
        out_im.filepath_raw = str(out_path)
        out_im.file_format = "PNG"
        out_im.save()
    finally:
        bpy.data.images.remove(out_im)


def _peak_frame_for_action(joints: np.ndarray, action: str) -> int:
    """Select peak athletic/strike frame (1-based index into beat) for gallery proof tiles."""
    n = joints.shape[0]
    if n <= 3:
        return 1
    act = action.lower()
    if act == "jump":
        return 1 + int(np.argmax(joints[:, 0, 2]))
    if act == "kick":
        fv = np.maximum(
            np.linalg.norm(np.diff(joints[:, 15, :], axis=0), axis=-1),
            np.linalg.norm(np.diff(joints[:, 19, :], axis=0), axis=-1),
        )
        return 2 + int(np.argmax(fv))
    if act in ("punch", "slash"):
        hv = np.maximum(
            np.linalg.norm(np.diff(joints[:, 8, :], axis=0), axis=-1),
            np.linalg.norm(np.diff(joints[:, 12, :], axis=0), axis=-1),
        )
        return 2 + int(np.argmax(hv))
    # Sprint / dash: peak foot spread in middle 70% of clip!
    a = max(0, int(0.15 * n))
    b = max(a + 1, int(0.85 * n))
    spread = np.linalg.norm(joints[a:b, 15, :2] - joints[a:b, 19, :2], axis=-1)
    return 1 + a + int(np.argmax(spread))


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    brain = MotionBrain(fps=24.0, license_mode="research")
    print(f"BRAIN INDEX: clips={brain.index['total_clips']} windows={brain.index['total_windows']}", flush=True)

    # Compose 4-beat studio-grade universal showcase: LAFAN1 Sprint -> LAFAN1 Jump -> Bandai Dash -> Bandai Kick!
    beats = [
        {"action": "sprint", "source": "lafan1", "duration_s": 2.0, "exaggeration": 1.12},
        {"action": "jump",   "source": "lafan1", "duration_s": 2.0, "exaggeration": 1.10},
        {"action": "dash",   "style": "active",  "source": "bandai", "duration_s": 2.0, "exaggeration": 1.10},
        {"action": "kick",   "source": "bandai", "duration_s": 1.8, "exaggeration": 1.12},
    ]
    seq = brain.compose(beats, halflife_s=0.14, exaggeration=1.10)
    print("BRAIN_SOURCES:", json.dumps([
        {
            "source": s["source"],
            "name": s["name"],
            "grade": s["beat_critic"]["grade"],
            "speed": s["beat_critic"]["mean_speed_mps"],
            "stride": s["beat_critic"]["stride_split_ratio_p95"],
            "heel": s["beat_critic"]["heel_recovery_lift_m"],
            "hip_rng": s["beat_critic"]["hip_z_range_m"],
            "twist": s["beat_critic"]["pelvis_chest_twist_p90_deg"],
            "slip": s["beat_critic"]["max_stance_foot_slip_m"],
            "pop_rel": s["beat_critic"]["max_frame_pop_m"],
            "pop_root": s["beat_critic"]["max_root_pop_m"],
            "frames": s["beat_critic"]["frames"],
            "reasons": s["beat_critic"]["reasons"],
        } for s in seq.beat_sources
    ], indent=2), flush=True)
    print("BRAIN_OVERALL_CRITIC:", json.dumps(seq.critic, indent=2), flush=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 24

    hero = build_custom_character({
        "id": "brain_hero", "name": "brain_hero",
        "garments": [{"type": "jacket", "color_hex": "#286c96"}],
        "cloth_physics": False,
        "hair": {"style": "none", "remove_base_hair": False},
        "weapon": {"type": "none"},
        "outfit": {"hooded_trench_coat": False, "style": "plain"},
        "palette": {"top_hex": "#f2ece2", "pants_hex": "#222430"},
        "rig": {"ik": False},
        "face_morph": {
            "jaw_taper": 0.96, "chin_drop": 0.002, "eye_narrow": 0.90,
            "default_expression": {"Face_Blendshape.Fcl_BRW_Angry": 0.60, "Face_Blendshape.Fcl_EYE_Angry": 0.25},
        },
    }, root_dir=ROOT)

    # Shinkai dusk sky + wide runway covering full multi-beat travel!
    w = bpy.data.worlds.new("BrainSky")
    sc.world = w
    nt = w.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sp = nt.nodes.new("ShaderNodeSeparateXYZ")
    rm = nt.nodes.new("ShaderNodeValToRGB")
    rm.color_ramp.elements[0].position, rm.color_ramp.elements[0].color = 0.0, (0.48, 0.34, 0.56, 1.0)
    rm.color_ramp.elements[1].position, rm.color_ramp.elements[1].color = 0.52, (0.06, 0.09, 0.22, 1.0)
    nt.links.new(tc.outputs["Generated"], sp.inputs[0])
    nt.links.new(sp.outputs["Z"], rm.inputs[0])
    nt.links.new(rm.outputs[0], nt.nodes["Background"].inputs[0])

    # Build hand preset timeline switching fists -> open -> fist automatically across beats
    hand_tl = []
    for br in seq.beat_ranges:
        hand_tl.append((br["f0"] + 1, "fist", "fist"))

    cd = bpy.data.cameras.new("BrainCam")
    cd.sensor_width = 36.0
    cd.lens = 42.0
    cam = bpy.data.objects.new("BrainCam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam

    # Wide floor covering origin (gallery) AND full multi-beat showcase travel
    arm = hero["armature"]
    bm = hero["bone_map"]
    _box("Floor", (8.0, 0.0, -0.05), (48.0, 20.0, 0.10), _em("M_Floor", (0.11, 0.13, 0.20)))
    _box("StripeA", (8.0, -1.1, 0.002), (48.0, 0.08, 0.004), _em("M_StripeA", (0.86, 0.88, 0.95), 0.7))
    _box("StripeB", (8.0, 1.1, 0.002), (48.0, 0.08, 0.004), _em("M_StripeB", (0.86, 0.88, 0.95), 0.7))

    # --- PROOF 3: 6-ACTION UNIVERSAL GALLERY (sprint, jump, dash, kick, punch, slash) ---
    gallery_specs = [
        {"action": "sprint", "source": "lafan1", "duration_s": 2.0, "exaggeration": 1.12},
        {"action": "jump",   "source": "lafan1", "duration_s": 2.0, "exaggeration": 1.10},
        {"action": "dash",   "style": "active", "source": "bandai", "duration_s": 2.0, "exaggeration": 1.10},
        {"action": "kick",   "source": "bandai", "duration_s": 1.8, "exaggeration": 1.12},
        {"action": "punch",  "source": "bandai", "duration_s": 1.8, "exaggeration": 1.12},
        {"action": "slash",  "source": "bandai", "duration_s": 1.8, "exaggeration": 1.12},
    ]
    gallery_sources = []
    setup_render(sc, engine="CYCLES", width=540, height=405, fps=24, samples=8, motion_blur=False, view_transform="Standard", look="Medium High Contrast", exposure=0.0, max_bounces=2)
    sc.cycles.diffuse_bounces = 0
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 0
    cw, ch, cols, rows = 540, 405, 3, 2
    g_arr = np.zeros((ch * rows, cw * cols, 4), dtype=np.float32)
    for gi, gspec in enumerate(gallery_specs):
        gsub, gsrc, gcrit = brain.resolve_beat(gspec, exaggeration=float(gspec["exaggeration"]))
        gsrc["critic"] = gcrit
        g_app = brain.apply_to_blender(
            hero,
            type("TmpSeq", (), {"joints": gsub, "fps": brain.fps})(),
            frame_start=1,
            hand_preset="fist",
            bake_hair=True,
        )
        pk = _peak_frame_for_action(gsub, gspec["action"])
        sc.frame_set(pk)
        bpy.context.view_layer.update()
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        tgt = (hp.x, hp.y, max(0.75, hp.z + 0.12))
        off = (1.15, -2.95, 0.24) if gspec["action"] in ("sprint", "jump", "dash") else (2.15, -2.35, 0.28)
        loc = resolve_clear_camera(tgt, off, ())
        cam.location = loc
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 42.0
        fp = OUT_DIR / f"_tmp_gal_{gi:02d}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(fp), check_existing=False)
        try:
            px = np.empty(cw * ch * 4, dtype=np.float32)
            im.pixels.foreach_get(px)
            r, c = (rows - 1) - (gi // cols), gi % cols
            g_arr[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw, :] = px.reshape((ch, cw, 4))
        finally:
            bpy.data.images.remove(im)
        fp.unlink(missing_ok=True)
        tmp_act = arm.animation_data.action if arm.animation_data else None
        if tmp_act:
            arm.animation_data.action = None
            bpy.data.actions.remove(tmp_act)
        gallery_sources.append({
            "action": gspec["action"],
            "source": gsrc["source"],
            "name": gsrc["name"],
            "peak_frame": pk,
            "frames": gcrit["frames"],
            "grade": gcrit["grade"],
            "speed": gcrit["mean_speed_mps"],
            "stride": gcrit["stride_split_ratio_p95"],
            "heel": gcrit["heel_recovery_lift_m"],
            "hip_rng": gcrit["hip_z_range_m"],
            "twist": gcrit["pelvis_chest_twist_p90_deg"],
            "pop_rel": gcrit["max_frame_pop_m"],
            "pop_root": gcrit["max_root_pop_m"],
            "reasons": gcrit["reasons"],
            "blender_apply": g_app,
        })
    gal_path = OUT_DIR / "brain_v5_gallery_2x3.png"
    out_gal = bpy.data.images.new(gal_path.stem, width=cw * cols, height=ch * rows, alpha=True)
    try:
        out_gal.pixels.foreach_set(g_arr.ravel())
        out_gal.filepath_raw = str(gal_path)
        out_gal.file_format = "PNG"
        out_gal.save()
    finally:
        bpy.data.images.remove(out_gal)
    print("BRAIN_GALLERY:", json.dumps(gallery_sources, indent=2), flush=True)

    # Apply the 4-beat showcase sequence cleanly last (so saved .blend has only the showcase action!)
    app = brain.apply_to_blender(hero, seq, frame_start=1, hand_timeline=hand_tl, bake_hair=True)
    f0, f1 = app["frame_range"]

    sc.frame_set(f0)
    p0 = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
    sc.frame_set(f1)
    p1 = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
    mid = (p0 + p1) * 0.5
    run_len = max(24.0, (p1 - p0).length + 12.0)
    for nm, y_off, w_y, z_c, h_z in (
        ("Floor", 0.0, 16.0, -0.05, 0.10),
        ("StripeA", -1.1, 0.08, 0.002, 0.004),
        ("StripeB", 1.1, 0.08, 0.002, 0.004),
    ):
        ob = bpy.data.objects.get(nm)
        if ob:
            ob.location = (mid.x, mid.y + y_off, z_c)
            ob.scale = (run_len, w_y, h_z)

    # Pick exact peak frame inside Sprint, Jump, and Dash/Kick beats!
    r0, r1, r2, r3 = seq.beat_ranges
    f_sprint = (r0["f0"] + r0["f1"]) // 2 + 1
    # Highest hip frame inside Jump beat
    f_jump = r1["f0"] + 1 + int(np.argmax(seq.joints[r1["f0"]:r1["f1"], 0, 2]))
    # Highest foot speed inside Kick beat
    kick_slice = seq.joints[r3["f0"]:r3["f1"]]
    if kick_slice.shape[0] > 2:
        f_vel = np.maximum(
            np.linalg.norm(np.diff(kick_slice[:, 15, :], axis=0), axis=-1),
            np.linalg.norm(np.diff(kick_slice[:, 19, :], axis=0), axis=-1),
        )
        f_kick = r3["f0"] + 2 + int(np.argmax(f_vel))
    else:
        f_kick = (r3["f0"] + r3["f1"]) // 2 + 1

    # --- PROOF 1: 3x3 UNOBSTRUCTED MULTI-ANGLE AUDIT (SIDE, FRONT-3/4, FRONT!) ---
    multi_shots = []
    for fk in (f_sprint, f_jump, f_kick):
        sc.frame_set(fk)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        tgt = (hp.x, hp.y, hp.z + 0.12)
        for off in ((0.0, -3.1, 0.16), (2.1, -2.2, 0.34), (2.8, -0.35, 0.28)):
            loc = resolve_clear_camera(tgt, off, seq.obstacles)
            multi_shots.append((fk, loc, tgt, 44))
    _render_grid(sc, cam, multi_shots, OUT_DIR / "brain_v5_multiangle_3x3.png", cols=3, rows=3, cw=540, ch=405)

    # --- PROOF 2: 4x4 FULL-SEQUENCE CONTACT SHEET ---
    sheet_frames = np.linspace(f0, f1, 16).astype(int).tolist()
    sheet_shots = []
    for f in sheet_frames:
        sc.frame_set(f)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        sheet_shots.append((f, (hp.x + 0.10, hp.y - 3.95, max(0.95, hp.z + 0.18)), (hp.x + 0.10, hp.y, max(0.60, hp.z + 0.08)), 42))
    _render_grid(sc, cam, sheet_shots, OUT_DIR / "brain_v5_contact_4x4.png", cols=4, rows=4, cw=480, ch=270)

    # Key smooth tracking camera AFTER proof renders!
    for f in range(f0, f1 + 1, 2):
        sc.frame_set(f)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        cam.location = (hp.x + 0.15, hp.y - 4.1, max(0.98, hp.z + 0.18))
        cam.rotation_euler = (Vector((hp.x + 0.15, hp.y, max(0.60, hp.z + 0.08))) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 42.0
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)

    sc.render.engine = "BLENDER_EEVEE"
    sc.frame_set(f0)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                for sp in area.spaces:
                    if sp.type == "VIEW_3D":
                        sp.shading.type = "MATERIAL"
                        sp.region_3d.view_perspective = "CAMERA"
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))

    qa_out = {
        "index_stats": {"total_clips": brain.index["total_clips"], "total_windows": brain.index["total_windows"]},
        "beat_ranges": seq.beat_ranges,
        "beat_sources": seq.beat_sources,
        "gallery_sources": gallery_sources,
        "overall_critic": seq.critic,
        "blender_apply": app,
        "key_frames": {"sprint": f_sprint, "jump": f_jump, "kick": f_kick},
    }
    (OUT_DIR / "brain_v5_qa.json").write_text(json.dumps(qa_out, indent=2), encoding="utf-8")
    print(f"SAVED {OUT_BLEND}", flush=True)


if __name__ == "__main__":
    main()
