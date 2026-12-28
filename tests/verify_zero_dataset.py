"""Verify AMEA's DEFAULT 100% MIT Zero-Dataset Engine (`MotionBrain()` — zero BVH, zero NC weights!).

Stress-tests 12 diverse context-aware scenes PURELY from math/physics/IK (no public datasets!):
  1. sprint             5. jumping kick (overlay!)   9. wall slide (back_brace)
  2. dash               6. flying slash (overlay!)   10. wall slide (facing_wall)
  3. 360° roll          7. target-exact punch!       11. parkour low slide
  4. ballistic jump     8. target-exact kick!        12. diagonal sword slash

Also renders a 4x3 visual proof sheet (`zero_dataset_mit_4x3.png`) + saves `zero_dataset_qa.json`
+ `amea_zero_dataset_mit.blend` (`sprint -> jump/kick -> 360° roll -> target punch`!).
"""
from __future__ import annotations

import json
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
from engine.motion_brain import CIDX, MotionBrain, resolve_clear_camera
from engine.motion_lang.physics import BoxSDF

OUT_DIR = ROOT / "assets" / "samples" / "_out_zero_dataset"
OUT_BLEND = OUT_DIR / "amea_zero_dataset_mit.blend"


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


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # DEFAULT constructor -> ZERO datasets, ZERO cache reads, 100% MIT!
    brain = MotionBrain(fps=24.0)
    assert brain.license_mode == "zero_dataset" and brain.index["total_clips"] == 0

    wall_sdf = BoxSDF("wall", (-0.50, -1.8, 0.0), (0.0, 1.8, 4.8), "wall")
    punch_target = (0.82, -0.05, 1.24)
    kick_target = (0.88, -0.08, 1.18)

    cases = [
        ("sprint",          {"action": "sprint", "duration_s": 1.6},                                       lambda j: int(len(j) * 0.42)),
        ("dash",            {"action": "dash", "duration_s": 1.6},                                         lambda j: int(len(j) * 0.45)),
        ("roll_360",        {"action": "roll", "duration_s": 1.4},                                         lambda j: int(len(j) * 0.48)),
        ("jump",            {"action": "jump", "duration_s": 1.6},                                         lambda j: 1 + int(np.argmax(j[:, 0, 2]))),
        ("jump_kick",       {"action": "jump", "overlay": "kick", "duration_s": 1.6},                      lambda j: 1 + int(np.argmax(j[:, 0, 2]))),
        ("fly_slash",       {"action": "jump", "overlay": "slash", "duration_s": 1.6},                     lambda j: 1 + int(np.argmax(j[:, 0, 2]))),
        ("target_punch",    {"action": "punch", "target_pos": punch_target, "duration_s": 1.4},            lambda j: int(len(j) * 0.50)),
        ("target_kick",     {"action": "kick", "target_pos": kick_target, "duration_s": 1.4},              lambda j: int(len(j) * 0.50)),
        ("wall_back",       {"action": "wall_slide", "mode": "back_brace", "wall": wall_sdf, "duration_s": 1.8},  lambda j: int(len(j) * 0.40)),
        ("wall_front",      {"action": "wall_slide", "mode": "facing_wall", "wall": wall_sdf, "duration_s": 1.8}, lambda j: int(len(j) * 0.40)),
        ("parkour_slide",   {"action": "slide", "duration_s": 1.4},                                        lambda j: int(len(j) * 0.45)),
        ("sword_slash",     {"action": "slash", "duration_s": 1.4},                                        lambda j: int(len(j) * 0.52)),
    ]

    qa = []
    seqs = []
    grades = {"STUDIO": 0, "GOOD": 0, "REJECT": 0}
    target_errors = {}
    for nm, beat, ffn in cases:
        seq = brain.compose([beat], exaggeration=1.0)
        g = seq.critic["grade"]
        grades[g] = grades.get(g, 0) + 1
        rec = {
            "name": nm,
            "license": seq.beat_sources[0].get("license", "MIT"),
            "grade": g,
            "speed": seq.critic["mean_speed_mps"],
            "stride": seq.critic["stride_split_ratio_p95"],
            "heel": seq.critic["heel_recovery_lift_m"],
            "twist": seq.critic["pelvis_chest_twist_p90_deg"],
            "slip": seq.critic["max_stance_foot_slip_m"],
            "pop_rel": seq.critic["max_frame_pop_m"],
            "pop_acc": seq.critic.get("max_accel_spike_m", 0.0),
            "leg_pen": seq.critic["leg_penetration_frames"],
            "flr_pen": seq.critic["floor_penetration_frames"],
            "obs_pen": seq.critic["obstacle_penetration_frames"],
            "reasons": seq.critic["reasons"],
        }
        if nm == "target_punch":
            err = float(np.min(np.linalg.norm(seq.joints[:, CIDX["hand_R"]] - np.asarray(punch_target), axis=-1)))
            target_errors[nm] = round(err, 4)
            rec["target_err_m"] = round(err, 4)
        elif nm == "target_kick":
            err = float(np.min(np.linalg.norm(seq.joints[:, CIDX["foot_R"]] - np.asarray(kick_target), axis=-1)))
            target_errors[nm] = round(err, 4)
            rec["target_err_m"] = round(err, 4)
        qa.append(rec)
        seqs.append((nm, seq, ffn))
        print(f"[MIT {g:6s}] {nm:14s} spd={rec['speed']:.2f} str={rec['stride']:.2f} heel={rec['heel']:.2f} tw={rec['twist']:.1f} slip={rec['slip']:.3f} rel={rec['pop_rel']:.3f} acc={rec['pop_acc']:.3f} leg={rec['leg_pen']} flr={rec['flr_pen']} obs={rec['obs_pen']} {rec['reasons']}", flush=True)

    print("ZERO_DATASET_SUMMARY:", json.dumps(grades), "TARGET_ERRORS:", json.dumps(target_errors), flush=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 24
    hero = build_custom_character({
        "id": "mit_hero", "name": "mit_hero",
        "garments": [{"type": "jacket", "color_hex": "#286c96"}],
        "cloth_physics": False,
        "hair": {"style": "none", "remove_base_hair": False},
        "weapon": {"type": "none"},
        "outfit": {"hooded_trench_coat": False, "style": "plain"},
        "palette": {"top_hex": "#f2ece2", "pants_hex": "#222430"},
        "rig": {"ik": False},
        "face_morph": {"jaw_taper": 0.96, "chin_drop": 0.002, "eye_narrow": 0.90},
    }, root_dir=ROOT)

    w = bpy.data.worlds.new("MitSky")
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

    _box("Floor", (6.0, 0.0, -0.05), (44.0, 22.0, 0.10), _em("M_Floor", (0.11, 0.13, 0.20)))
    _box("StripeA", (6.0, -1.1, 0.002), (44.0, 0.08, 0.004), _em("M_StripeA", (0.86, 0.88, 0.95), 0.7))
    _box("StripeB", (6.0, 1.1, 0.002), (44.0, 0.08, 0.004), _em("M_StripeB", (0.86, 0.88, 0.95), 0.7))
    wall_obj = _box("SlideWall", tuple(0.5 * (wall_sdf.bmin + wall_sdf.bmax)), tuple(wall_sdf.bmax - wall_sdf.bmin), _em("M_Wall", (0.28, 0.31, 0.40), 0.85))
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.075, location=punch_target)
    tgt_orb = bpy.context.object
    tgt_orb.name = "TargetOrb"
    tgt_orb.data.materials.append(_em("M_Tgt", (1.0, 0.25, 0.20), 1.4))

    cd = bpy.data.cameras.new("MitCam")
    cd.sensor_width = 36.0
    cam = bpy.data.objects.new("MitCam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    arm = hero["armature"]
    bm = hero["bone_map"]

    cw, ch, cols, rows = 480, 360, 4, 3
    setup_render(sc, engine="CYCLES", width=cw, height=ch, fps=24, samples=6, motion_blur=False, view_transform="Standard", look="Medium High Contrast", exposure=0.0, max_bounces=2)
    sc.cycles.diffuse_bounces = 0
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 0
    arr = np.zeros((ch * rows, cw * cols, 4), dtype=np.float32)

    for idx, (nm, seq, ffn) in enumerate(seqs):
        show_wall = "wall" in nm
        wall_obj.hide_render = not show_wall
        wall_obj.hide_viewport = not show_wall
        show_tgt = nm.startswith("target_")
        tgt_orb.hide_render = not show_tgt
        tgt_orb.hide_viewport = not show_tgt
        if show_tgt:
            tgt_orb.location = punch_target if nm == "target_punch" else kick_target

        brain.apply_to_blender(hero, seq, frame_start=1, hand_preset="fist", bake_hair=True)
        pk = max(1, min(seq.joints.shape[0], int(ffn(seq.joints))))
        sc.frame_set(pk)
        bpy.context.view_layer.update()
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        tgt = (hp.x, hp.y, max(0.55, hp.z + 0.08))
        off = (2.15, -3.20, 0.25) if show_wall else (0.95, -3.10, 0.24)
        loc = resolve_clear_camera(tgt, off, seq.obstacles)
        cam.location = loc
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 38.0 if show_wall else 40.0
        fp = OUT_DIR / f"_tmp_mit_{idx:02d}.png"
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
        tmp_act = arm.animation_data.action if arm.animation_data else None
        if tmp_act:
            arm.animation_data.action = None
            bpy.data.actions.remove(tmp_act)

    out_png = OUT_DIR / "zero_dataset_mit_4x3.png"
    out_im = bpy.data.images.new(out_png.stem, width=cw * cols, height=ch * rows, alpha=True)
    try:
        out_im.pixels.foreach_set(arr.ravel())
        out_im.filepath_raw = str(out_png)
        out_im.file_format = "PNG"
        out_im.save()
    finally:
        bpy.data.images.remove(out_im)

    # Save 100% MIT zero-dataset showcase reel (.blend)
    wall_obj.hide_render = True
    wall_obj.hide_viewport = True
    tgt_orb.hide_render = True
    tgt_orb.hide_viewport = True
    reel = brain.compose([
        {"action": "sprint", "duration_s": 1.6},
        {"action": "jump", "overlay": "kick", "duration_s": 1.6},
        {"action": "roll", "duration_s": 1.4},
        {"action": "slide", "duration_s": 1.4},
        {"action": "punch", "target_pos": (0.82, -0.05, 1.24), "duration_s": 1.2},
    ])
    app = brain.apply_to_blender(hero, reel, frame_start=1, hand_preset="fist", bake_hair=True)
    f0, f1 = app["frame_range"]
    for f in range(f0, f1 + 1, 2):
        sc.frame_set(f)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        cam.location = (hp.x + 0.3, hp.y - 4.0, max(0.95, hp.z + 0.22))
        cam.rotation_euler = (Vector((hp.x + 0.3, hp.y, max(0.55, hp.z + 0.08))) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 40.0
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
    sc.render.engine = "BLENDER_EEVEE"
    sc.frame_set(f0)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))

    (OUT_DIR / "zero_dataset_qa.json").write_text(json.dumps({
        "license_mode": "zero_dataset",
        "summary": grades,
        "target_errors_m": target_errors,
        "cases": qa,
        "reel_critic": reel.critic,
    }, indent=2), encoding="utf-8")
    print("REEL_MIT_CRITIC:", json.dumps(reel.critic), flush=True)
    print(f"SAVED {out_png} AND {OUT_BLEND}", flush=True)


if __name__ == "__main__":
    main()
