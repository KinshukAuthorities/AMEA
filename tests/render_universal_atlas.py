"""Massive Universal Anime Scene Matrix (20 diverse English prompts -> compile_scene_prompt -> MotionBrain -> 4x4 Atlas!).

Stress-tests ALL anime genres with ZERO manual per-combo code:
- Locomotion (sprint, angry dash, proud walk, tired walk)
- Parkour & Acrobatics (jump, vault, wall slide back-brace, wall slide facing-wall)
- Combat Strikes (punch, kick, slash, LAFAN1 fight)
- Unseen Combinatorial Hybrids (jumping kick, flying slash, jumping punch, dashing slash, running wave, sprinting punch, roll -> kick, vault -> flying slash)
- Reactions & Groundwork (fall & get up, push & stumble, ground crouch)
- Character Acting / Slice-of-Life (bow, wave/bye, call, guide, dance)

Produces:
- assets/samples/_out_universal/universal_anime_atlas_4x4.png  (16 distinct anime scenes side-by-side!)
- assets/samples/_out_universal/universal_matrix_qa.json       (ALL 24 prompts graded quantitatively!)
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
from engine.motion_brain import MotionBrain, compile_scene_prompt, resolve_clear_camera
from engine.motion_lang.physics import BoxSDF

OUT_DIR = ROOT / "assets" / "samples" / "_out_universal"

# 24 free-form English anime prompts across every major anime genre!
MATRIX_PROMPTS: list[tuple[str, str, str]] = [
    ("loco_sprint",          "sprint",                                          "locomotion"),
    ("loco_dash_angry",      "angry dash",                                      "locomotion"),
    ("loco_walk_proud",      "proud walk",                                      "locomotion"),
    ("loco_walk_tired",      "tired walk",                                      "locomotion"),
    ("parkour_jump",         "jump",                                            "parkour"),
    ("parkour_vault",        "vault",                                           "parkour"),
    ("parkour_wall_back",    "wall slide",                                      "parkour"),
    ("parkour_wall_front",   "facing wall slide",                               "parkour"),
    ("combat_punch",         "punch",                                           "combat"),
    ("combat_kick",          "high kick",                                       "combat"),
    ("combat_slash",         "sword slash",                                     "combat"),
    ("combat_fight",         "fight",                                           "combat"),
    ("hybrid_jump_kick",     "jumping kick",                                    "hybrid"),
    ("hybrid_fly_slash",     "flying slash",                                    "hybrid"),
    ("hybrid_jump_punch",    "aerial punch",                                    "hybrid"),
    ("hybrid_dash_slash",    "dashing slash",                                   "hybrid"),
    ("hybrid_sprint_punch",  "sprinting punch",                                 "hybrid"),
    ("hybrid_run_wave",      "running wave",                                    "hybrid"),
    ("hybrid_roll_kick",     "combat roll then high kick",                      "hybrid"),
    ("hybrid_vault_fslash",  "vault into flying slash",                         "hybrid"),
    ("react_stumble",        "stumble",                                         "reaction"),
    ("react_fall_getup",     "fall and get up",                                 "reaction"),
    ("act_bow_proud",        "proud bow",                                       "acting"),
    ("act_dance_happy",      "happy dance",                                     "acting"),
]

# 16 diverse highlights rendered into the 4x4 visual proof atlas
ATLAS_KEYS = {
    "loco_sprint", "loco_walk_proud", "parkour_jump", "parkour_wall_front",
    "combat_punch", "combat_kick", "combat_slash", "combat_fight",
    "hybrid_jump_kick", "hybrid_fly_slash", "hybrid_jump_punch", "hybrid_dash_slash",
    "hybrid_run_wave", "hybrid_roll_kick", "react_stumble", "act_dance_happy",
}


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


def _peak_tile_frame(key: str, joints: np.ndarray) -> int:
    n = joints.shape[0]
    if n <= 4:
        return 1
    if "wall" in key:
        return max(1, int(0.42 * n))
    if "jump" in key or "fly" in key or "vault" in key:
        return 1 + int(np.argmax(joints[:, 0, 2]))
    if "kick" in key:
        seg = joints[int(0.35 * n):] if "roll" in key else joints
        off = int(0.35 * n) if "roll" in key else 0
        fv = np.maximum(
            np.linalg.norm(np.diff(seg[:, 15], axis=0), axis=-1),
            np.linalg.norm(np.diff(seg[:, 19], axis=0), axis=-1),
        )
        return 2 + off + int(np.argmax(fv))
    if any(k in key for k in ("punch", "slash", "wave")):
        hv = np.maximum(
            np.linalg.norm(np.diff(joints[:, 8], axis=0), axis=-1),
            np.linalg.norm(np.diff(joints[:, 12], axis=0), axis=-1),
        )
        return 2 + int(np.argmax(hv))
    if "sprint" in key or "dash" in key or "walk" in key:
        a, b = int(0.2 * n), max(int(0.2 * n) + 1, int(0.8 * n))
        sp = np.linalg.norm(joints[a:b, 15, :2] - joints[a:b, 19, :2], axis=-1)
        return 1 + a + int(np.argmax(sp))
    return n // 2


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    brain = MotionBrain(fps=24.0, license_mode="research")
    wall_sdf = BoxSDF("wall", (-0.50, -1.8, 0.0), (0.0, 1.8, 4.8), "wall")

    # Stage 1: Quantitative audit across ALL 24 diverse prompts (pure Python, super fast!)
    matrix_results = []
    atlas_seqs = []
    grades = {"STUDIO": 0, "GOOD": 0, "REJECT": 0, "ERROR": 0}
    for key, prompt, genre in MATRIX_PROMPTS:
        try:
            beats = compile_scene_prompt(prompt, default_duration_s=1.65, wall=wall_sdf)
            seq = brain.compose(beats, exaggeration=1.08)
            g = seq.critic["grade"]
            grades[g] = grades.get(g, 0) + 1
            rec = {
                "key": key,
                "genre": genre,
                "prompt": prompt,
                "compiled_beats": [{k: v for k, v in b.items() if k != "wall"} for b in beats],
                "sources": [s["name"] for s in seq.beat_sources],
                "grade": g,
                "frames": seq.critic["frames"],
                "speed": seq.critic["mean_speed_mps"],
                "twist": seq.critic["pelvis_chest_twist_p90_deg"],
                "slip": seq.critic["max_stance_foot_slip_m"],
                "pop_rel": seq.critic["max_frame_pop_m"],
                "pop_acc": seq.critic.get("max_accel_spike_m", 0.0),
                "pop_root": seq.critic["max_root_pop_m"],
                "leg_pen": seq.critic["leg_penetration_frames"],
                "obs_pen": seq.critic["obstacle_penetration_frames"],
                "flr_pen": seq.critic["floor_penetration_frames"],
                "reasons": seq.critic["reasons"],
            }
            matrix_results.append(rec)
            print(f"[{g:6s}] {key:20s} ({genre:10s}) src={rec['sources']} rel={rec['pop_rel']:.3f} acc={rec['pop_acc']:.3f} root={rec['pop_root']:.3f} leg={rec['leg_pen']} flr={rec['flr_pen']} obs={rec['obs_pen']} {rec['reasons']}", flush=True)
            if key in ATLAS_KEYS:
                atlas_seqs.append((key, seq))
        except Exception as exc:
            grades["ERROR"] += 1
            matrix_results.append({"key": key, "genre": genre, "prompt": prompt, "grade": "ERROR", "error": str(exc)})
            print(f"[ERROR ] {key:20s} {exc}", flush=True)

    print("MATRIX_SUMMARY:", json.dumps(grades), flush=True)

    # Stage 2: Render 4x4 visual proof atlas (16 distinct anime scenes!)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 24
    hero = build_custom_character({
        "id": "atlas_hero", "name": "atlas_hero",
        "garments": [{"type": "jacket", "color_hex": "#286c96"}],
        "cloth_physics": False,
        "hair": {"style": "none", "remove_base_hair": False},
        "weapon": {"type": "none"},
        "outfit": {"hooded_trench_coat": False, "style": "plain"},
        "palette": {"top_hex": "#f2ece2", "pants_hex": "#222430"},
        "rig": {"ik": False},
        "face_morph": {"jaw_taper": 0.96, "chin_drop": 0.002, "eye_narrow": 0.90},
    }, root_dir=ROOT)

    w = bpy.data.worlds.new("AtlasSky")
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

    cd = bpy.data.cameras.new("AtlasCam")
    cd.sensor_width = 36.0
    cd.lens = 40.0
    cam = bpy.data.objects.new("AtlasCam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    arm = hero["armature"]
    bm = hero["bone_map"]

    cw, ch, cols, rows = 480, 360, 4, 4
    setup_render(sc, engine="CYCLES", width=cw, height=ch, fps=24, samples=6, motion_blur=False, view_transform="Standard", look="Medium High Contrast", exposure=0.0, max_bounces=2)
    sc.cycles.diffuse_bounces = 0
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 0
    arr = np.zeros((ch * rows, cw * cols, 4), dtype=np.float32)

    for idx, (key, seq) in enumerate(atlas_seqs[:16]):
        show_wall = "wall" in key
        wall_obj.hide_render = not show_wall
        wall_obj.hide_viewport = not show_wall
        brain.apply_to_blender(hero, seq, frame_start=1, hand_preset="fist", bake_hair=True)
        pk = max(1, min(seq.joints.shape[0], _peak_tile_frame(key, seq.joints)))
        sc.frame_set(pk)
        bpy.context.view_layer.update()
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        tgt = (hp.x, hp.y, max(0.60, hp.z + 0.10))
        off = (2.15, -3.20, 0.25) if show_wall else (1.75, -2.95, 0.26)
        loc = resolve_clear_camera(tgt, off, seq.obstacles)
        cam.location = loc
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 38.0 if show_wall else 40.0
        fp = OUT_DIR / f"_tmp_atlas_{idx:02d}.png"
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

    out_path = OUT_DIR / "universal_anime_atlas_4x4.png"
    out_im = bpy.data.images.new(out_path.stem, width=cw * cols, height=ch * rows, alpha=True)
    try:
        out_im.pixels.foreach_set(arr.ravel())
        out_im.filepath_raw = str(out_path)
        out_im.file_format = "PNG"
        out_im.save()
    finally:
        bpy.data.images.remove(out_im)

    qa_path = OUT_DIR / "universal_matrix_qa.json"
    qa_path.write_text(json.dumps({"summary": grades, "results": matrix_results}, indent=2), encoding="utf-8")
    print(f"SAVED {out_path} AND {qa_path}", flush=True)


if __name__ == "__main__":
    main()
