"""Universal Multi-Combo Stress Benchmark for AMEA MotionBrain v5!

Tests 6 completely diverse, unseen anime / parkour / combat combos end-to-end on our custom `.vrm`:
  1. JUMPING KICK (`aerial_combo`: LAFAN1 jump arc + Bandai high kick fused mid-air!)
  2. COMBAT ROLL -> HIGH KICK (`roll_kick`: LAFAN1 fallAndGetUp active low roll -> Bandai kick!)
  3. BACK-BRACE WALL SLIDE -> CROUCH LANDING (`wall_slide`, real BoxSDF vertical wall!)
  4. FACING-WALL PALM-BRAKE SLIDE (`wall_slide` `mode="facing_wall"`, palms braking on wall!)
  5. DASH + TWO-HAND SWORD SLASH (`layered_dash_slash`: Bandai dash legs + slash upper body!)
  6. PARKOUR VAULT -> FLYING SLASH (`vault_fly_slash`: LAFAN1 obstacles vault -> aerial slash!)

Outputs:
- assets/samples/_out_combos/combos_partA_3x3.png  (Combos 1-3: ENTRY / APEX / LANDING!)
- assets/samples/_out_combos/combos_partB_3x3.png  (Combos 4-6: ENTRY / APEX / LANDING!)
- assets/samples/_out_combos/combos_qa.json
- assets/samples/_out_combos/amea_universal_combos.blend (Combo 6 + Roll -> Kick showcase!)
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
from engine.motion_brain import MotionBrain, resolve_clear_camera
from engine.motion_lang.physics import BoxSDF

OUT_DIR = ROOT / "assets" / "samples" / "_out_combos"
OUT_BLEND = OUT_DIR / "amea_universal_combos.blend"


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


def _render_combo_grid(
    sc: bpy.types.Scene,
    cam: bpy.types.Object,
    arm: bpy.types.Object,
    bm: dict,
    brain: MotionBrain,
    hero: dict,
    combos: list,
    out_path: Path,
    cw: int = 540,
    ch: int = 405,
    wall_obj: bpy.types.Object | None = None,
) -> list[dict]:
    cols, rows = 3, len(combos)
    setup_render(sc, engine="CYCLES", width=cw, height=ch, fps=24, samples=8, motion_blur=False, view_transform="Standard", look="Medium High Contrast", exposure=0.0, max_bounces=2)
    sc.cycles.diffuse_bounces = 0
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 0
    arr = np.zeros((ch * rows, cw * cols, 4), dtype=np.float32)
    reports = []

    for ri, spec in enumerate(combos):
        seq = brain.compose(spec["beats"], obstacles=spec.get("obstacles", ()), exaggeration=spec.get("exaggeration", 1.10))
        app = brain.apply_to_blender(hero, seq, frame_start=1, hand_preset="fist", bake_hair=True)
        f0, f1 = app["frame_range"]

        if wall_obj is not None:
            show_wall = bool(spec.get("show_wall", False))
            wall_obj.hide_render = not show_wall
            wall_obj.hide_viewport = not show_wall
            if show_wall:
                w = spec["wall_sdf"]
                wall_obj.location = tuple(0.5 * (w.bmin + w.bmax))
                wall_obj.scale = tuple(w.bmax - w.bmin)

        # Pick 3 informative frames: ENTRY (20%), APEX/MID (custom or 50%), EXIT/FOLLOW (84%)
        f_entry = max(f0, f0 + int(0.18 * (f1 - f0)))
        f_mid = int(spec["mid_fn"](seq.joints)) if "mid_fn" in spec else (f0 + f1) // 2
        f_mid = max(f0, min(f1, f_mid))
        f_exit = min(f1, f0 + int(0.84 * (f1 - f0)))

        for ci, fk in enumerate((f_entry, f_mid, f_exit)):
            sc.frame_set(fk)
            bpy.context.view_layer.update()
            hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
            tgt = (hp.x, hp.y, max(0.60, hp.z + 0.08))
            off = spec.get("cam_off", (1.25, -3.25, 0.25))
            loc = resolve_clear_camera(tgt, off, seq.obstacles)
            cam.location = loc
            cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
            cam.data.lens = float(spec.get("lens", 40.0))
            fp = OUT_DIR / f"_tmp_{out_path.stem}_{ri}_{ci}.png"
            sc.render.filepath = str(fp)
            bpy.ops.render.render(write_still=True)
            im = bpy.data.images.load(str(fp), check_existing=False)
            try:
                px = np.empty(cw * ch * 4, dtype=np.float32)
                im.pixels.foreach_get(px)
                rr = (rows - 1) - ri
                arr[rr * ch:(rr + 1) * ch, ci * cw:(ci + 1) * cw, :] = px.reshape((ch, cw, 4))
            finally:
                bpy.data.images.remove(im)
            fp.unlink(missing_ok=True)

        tmp_act = arm.animation_data.action if arm.animation_data else None
        if tmp_act:
            arm.animation_data.action = None
            bpy.data.actions.remove(tmp_act)

        reports.append({
            "combo": spec["name"],
            "sources": [s["name"] for s in seq.beat_sources],
            "sample_frames": [f_entry, f_mid, f_exit],
            "critic": seq.critic,
            "blender_apply": app,
        })
        print(f"COMBO {spec['name']}: grade={seq.critic['grade']} frames={seq.critic['frames']} reasons={seq.critic['reasons']} obs={seq.critic['obstacle_penetration_frames']} flr={seq.critic['floor_penetration_frames']} leg={seq.critic['leg_penetration_frames']} max_hip={seq.joints[:,0,2].max():.2f} min_hip={seq.joints[:,0,2].min():.2f}", flush=True)

    out_im = bpy.data.images.new(out_path.stem, width=cw * cols, height=ch * rows, alpha=True)
    try:
        out_im.pixels.foreach_set(arr.ravel())
        out_im.filepath_raw = str(out_path)
        out_im.file_format = "PNG"
        out_im.save()
    finally:
        bpy.data.images.remove(out_im)
    return reports


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    brain = MotionBrain(fps=24.0, license_mode="research")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 24

    hero = build_custom_character({
        "id": "combo_hero", "name": "combo_hero",
        "garments": [{"type": "jacket", "color_hex": "#286c96"}],
        "cloth_physics": False,
        "hair": {"style": "none", "remove_base_hair": False},
        "weapon": {"type": "none"},
        "outfit": {"hooded_trench_coat": False, "style": "plain"},
        "palette": {"top_hex": "#f2ece2", "pants_hex": "#222430"},
        "rig": {"ik": False},
        "face_morph": {
            "jaw_taper": 0.96, "chin_drop": 0.002, "eye_narrow": 0.90,
            "default_expression": {"Face_Blendshape.Fcl_BRW_Angry": 0.65, "Face_Blendshape.Fcl_EYE_Angry": 0.25},
        },
    }, root_dir=ROOT)

    w = bpy.data.worlds.new("ComboSky")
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
    wall_sdf = BoxSDF("wall", (-0.50, -1.8, 0.0), (0.0, 1.8, 4.8), "wall")
    wall_obj = _box("SlideWall", tuple(0.5 * (wall_sdf.bmin + wall_sdf.bmax)), tuple(wall_sdf.bmax - wall_sdf.bmin), _em("M_Wall", (0.28, 0.31, 0.40), 0.85))
    wall_obj.hide_render = True
    wall_obj.hide_viewport = True

    cd = bpy.data.cameras.new("ComboCam")
    cd.sensor_width = 36.0
    cam = bpy.data.objects.new("ComboCam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    arm = hero["armature"]
    bm = hero["bone_map"]

    part_a = [
        {
            "name": "1_jumping_kick",
            "beats": [{"action": "jump", "overlay": "kick", "duration_s": 1.8, "apex_boost_m": 0.65, "strike_blend": 0.86}],
            "mid_fn": lambda j: 1 + int(np.argmax(j[:, 0, 2])),
            "cam_off": (1.15, -3.55, 0.22),
        },
        {
            "name": "2_roll_to_kick",
            "beats": [{"action": "roll", "duration_s": 1.5}, {"action": "kick", "duration_s": 1.6}],
            "mid_fn": lambda j: 2 + int(len(j) * 0.50) + int(np.argmax(np.maximum(
                np.linalg.norm(np.diff(j[int(len(j)*0.50):, 15], axis=0), axis=-1),
                np.linalg.norm(np.diff(j[int(len(j)*0.50):, 19], axis=0), axis=-1),
            ))),
            "cam_off": (1.45, -3.55, 0.30),
        },
        {
            "name": "3_wall_slide_back_brace",
            "beats": [{"action": "wall_slide", "mode": "back_brace", "wall": wall_sdf, "start_height_m": 2.35, "duration_s": 1.8}],
            "show_wall": True,
            "wall_sdf": wall_sdf,
            "obstacles": [wall_sdf],
            "cam_off": (2.25, -3.50, 0.20),
            "lens": 36.0,
        },
    ]

    part_b = [
        {
            "name": "4_wall_slide_facing_wall",
            "beats": [{"action": "wall_slide", "mode": "facing_wall", "wall": wall_sdf, "start_height_m": 2.35, "duration_s": 1.8}],
            "show_wall": True,
            "wall_sdf": wall_sdf,
            "obstacles": [wall_sdf],
            "cam_off": (2.25, -3.50, 0.20),
            "lens": 36.0,
        },
        {
            "name": "5_dash_plus_sword_slash",
            "beats": [{"action": "dash", "style": "active", "upper_overlay": "slash", "duration_s": 1.8}],
            "mid_fn": lambda j: 2 + int(len(j) * 0.25) + int(np.argmax(np.linalg.norm(np.diff(j[int(len(j)*0.25):int(len(j)*0.78), 12], axis=0), axis=-1))),
            "cam_off": (1.65, -3.15, 0.28),
        },
        {
            "name": "6_vault_to_flying_slash",
            "beats": [{"action": "vault", "duration_s": 1.5}, {"action": "jump", "overlay": "slash", "duration_s": 1.8}],
            "mid_fn": lambda j: 1 + len(j)//2 + int(np.argmax(j[len(j)//2:, 0, 2])),
            "cam_off": (1.45, -3.85, 0.25),
            "lens": 38.0,
        },
    ]

    rep_a = _render_combo_grid(sc, cam, arm, bm, brain, hero, part_a, OUT_DIR / "combos_partA_3x3.png", wall_obj=wall_obj)
    rep_b = _render_combo_grid(sc, cam, arm, bm, brain, hero, part_b, OUT_DIR / "combos_partB_3x3.png", wall_obj=wall_obj)

    # Save seamless 4-beat anime combo showcase reel (.blend) with zero stray temp actions
    wall_obj.hide_render = True
    wall_obj.hide_viewport = True
    reel_seq = brain.compose([
        {"action": "dash", "style": "active", "upper_overlay": "slash", "duration_s": 1.6},
        {"action": "jump", "overlay": "kick", "duration_s": 1.6, "apex_boost_m": 0.65},
        {"action": "roll", "duration_s": 1.5},
        {"action": "kick", "duration_s": 1.5},
    ], exaggeration=1.10)
    reel_app = brain.apply_to_blender(hero, reel_seq, frame_start=1, hand_preset="fist", bake_hair=True)
    f0, f1 = reel_app["frame_range"]
    for f in range(f0, f1 + 1, 2):
        sc.frame_set(f)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        cam.location = (hp.x + 0.4, hp.y - 4.2, max(1.0, hp.z + 0.22))
        cam.rotation_euler = (Vector((hp.x + 0.4, hp.y, max(0.65, hp.z + 0.08))) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 40.0
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
    sc.render.engine = "BLENDER_EEVEE"
    sc.frame_set(f0)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))

    qa = {"combos": rep_a + rep_b, "reel_critic": reel_seq.critic, "reel_sources": [s["name"] for s in reel_seq.beat_sources], "reel_apply": reel_app}
    (OUT_DIR / "combos_qa.json").write_text(json.dumps(qa, indent=2), encoding="utf-8")
    print("REEL_CRITIC:", json.dumps(reel_seq.critic, indent=2), flush=True)
    print(f"SAVED {OUT_BLEND}", flush=True)


if __name__ == "__main__":
    main()
