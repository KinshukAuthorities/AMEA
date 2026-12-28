"""Macro close-up rigging proof + universal multi-scene anime animation proof (live .blend + strict QA)."""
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

from engine.animation.action_director import (
    AnimeActor,
    action_crossed_arms,
    action_point_at,
    action_power_charge,
    action_strike,
    action_walk_to,
)
from engine.animation.secondary_motion import bake_springs
from engine.char_forge.build_character import build_custom_character
from engine.char_forge.hand_pose import verify_fist_geometry
from engine.core import setup_render

OUT_DIR = ROOT / "assets" / "samples" / "_out_engine_v3"
OUT_BLEND = OUT_DIR / "amea_anime_engine_v3.blend"


def _em(name: str, color: tuple[float, float, float]) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    e = m.node_tree.nodes.new("ShaderNodeEmission")
    e.inputs[0].default_value = (*color, 1.0)
    m.node_tree.links.new(e.outputs[0], m.node_tree.nodes["Material Output"].inputs[0])
    return m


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


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 24
    END = 228
    sc.frame_start, sc.frame_end = 1, END

    def make_actor(cid: str, color: str, x: float, facing: int) -> AnimeActor:
        return AnimeActor(
            build_custom_character({
                "id": cid, "name": cid,
                "garments": [{"type": "jacket", "color_hex": color}],
                "cloth_physics": False,
                "hair": {"style": "none", "remove_base_hair": False},
                "weapon": {"type": "none"},
                "outfit": {"hooded_trench_coat": False, "style": "plain"},
                "palette": {"top_hex": "#f2e9d8", "pants_hex": "#242532"},
                "face_morph": {
                    "jaw_taper": 0.96, "chin_drop": 0.002, "eye_narrow": 0.92,
                    "default_expression": {"Face_Blendshape.Fcl_BRW_Angry": 0.65, "Face_Blendshape.Fcl_EYE_Angry": 0.30},
                },
            }, root_dir=ROOT),
            x=x, facing=facing,
        )

    moss = make_actor("moss", "#2f7858", -1.45, 1)
    brick = make_actor("brick", "#a8382c", 0.95, -1)

    # World + floor
    bpy.ops.mesh.primitive_plane_add(size=26.0)
    bpy.context.object.data.materials.append(_em("ground", (0.09, 0.10, 0.17)))
    w = bpy.data.worlds.new("V3World")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sp = nt.nodes.new("ShaderNodeSeparateXYZ")
    rm = nt.nodes.new("ShaderNodeValToRGB")
    rm.color_ramp.elements[0].position, rm.color_ramp.elements[0].color = 0.0, (0.30, 0.27, 0.48, 1.0)
    rm.color_ramp.elements[1].position, rm.color_ramp.elements[1].color = 0.55, (0.05, 0.06, 0.14, 1.0)
    nt.links.new(tc.outputs["Generated"], sp.inputs[0])
    nt.links.new(sp.outputs["Z"], rm.inputs[0])
    nt.links.new(rm.outputs[0], nt.nodes["Background"].inputs[0])

    moss.watch(brick)
    brick.watch(moss)
    moss.auto_blink(1, END)
    brick.auto_blink(1, END, period=74)

    # --- ACT 1: LOCOMOTION + ACTING + HAND PRESETS (f=1..102) ---
    action_walk_to(moss, 1, 34, -0.82, stride_m=0.32)
    brick.pose(dict(hand_preset_L="relax", hand_preset_R="relax"), 1)
    action_crossed_arms(brick, 6, 44, emotion="smirk")

    # Expressive pointing dialogue + open-palm ready
    action_point_at(moss, 38, 60, brick.world("head"), hand="R")
    moss.pose(dict(hand_preset_L="open", hand_preset_R="open", drop=0.06, lean=4.0, twist=-6.0, lead=(0.24, 0.08, 0.0), rear=(0.22, 0.10, -0.02)), 68)
    # Real 2-bone IK crossed arms on Moss too!
    action_crossed_arms(moss, 74, 88, emotion="determined")
    # Shonen power-up crouch shout
    action_power_charge(moss, 92, 108)
    brick.pose(dict(hand_preset_L="fist", hand_preset_R="fist", drop=0.10, lean=10.0, twist=-14.0), 106)

    # --- ACT 2: SAKUGA 5-EXCHANGE FIGHT WITH VIEWPORT-KEYED VFX (f=112..228) ---
    bout = [
        (124, moss, brick, "punch", "L", "block"),
        (148, brick, moss, "hook", "R", "duck"),
        (174, moss, brick, "kick", "R", "block"),
        (198, brick, moss, "kick", "R", "hit"),
        (220, moss, brick, "cross", "R", "hit"),
    ]
    log = []
    for contact, att, dfd, kind, hand, outcome in bout:
        info = action_strike(att, dfd, contact, kind, hand, outcome, spawn_vfx=True)
        log.append((contact, att, info["bone"], info["end"], info["point"], kind, outcome))

    for act in (moss, brick):
        act.apply_timing(step_twos=2)
    sp_a = bake_springs(moss.arm, 1, END)
    sp_b = bake_springs(brick.arm, 1, END)

    # --- STRICT AUTOMATED RIGGING, FIST, WRIST, VFX & CONTACT QA ---
    sc.frame_set(124)
    bpy.context.view_layer.update()
    fist_qa = {
        "moss_L": verify_fist_geometry(moss.arm, "L"),
        "moss_R": verify_fist_geometry(moss.arm, "R"),
        "brick_L": verify_fist_geometry(brick.arm, "L"),
        "brick_R": verify_fist_geometry(brick.arm, "R"),
    }

    contacts = []
    slips = []
    for contact, att, bone, end, _pt, kind, outcome in log:
        sc.frame_set(contact)
        bpy.context.view_layer.update()
        err = (att.world(bone) - end).length
        contacts.append({"frame": contact, "kind": kind, "outcome": outcome, "err_m": round(err, 4)})
        fl0, fr0 = att.world("foot_L"), att.world("foot_R")
        sc.frame_set(contact + 4)
        bpy.context.view_layer.update()
        slips.append(round(min((att.world("foot_L") - fl0).length, (att.world("foot_R") - fr0).length), 5))

    # Verify ZERO VFX visible in Blender viewport on idle/acting frames!
    vfx_col = bpy.data.collections.get("AMEA_VFX")
    vfx_visible_idle = 0
    if vfx_col:
        for f_idle in (1, 20, 50, 80, 100, 115, 138, 160):
            sc.frame_set(f_idle)
            vfx_visible_idle += sum(1 for ob in vfx_col.objects if not ob.hide_viewport or not ob.hide_render)

    qa = {
        "spring_bones": {"moss": sp_a, "brick": sp_b},
        "fist_qa": fist_qa,
        "contacts": contacts,
        "max_contact_err_m": round(max(c["err_m"] for c in contacts), 4),
        "max_hitstop_slip_m": max(slips),
        "vfx_visible_on_idle_frames": vfx_visible_idle,
    }
    print("V3_QA:", json.dumps(qa, indent=2), flush=True)

    cd = bpy.data.cameras.new("MainCam")
    cd.sensor_width = 36.0
    cd.lens = 50.0
    cam = bpy.data.objects.new("MainCam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam

    # --- PROOF 1: 2x3 ULTRA-CLOSE-UP RIGGING & GARMENT INSPECTION (UNOBSTRUCTED!) ---
    sc.frame_set(104)
    bpy.context.view_layer.update()
    mh_fist = moss.world("hand_R")
    sc.frame_set(68)
    bpy.context.view_layer.update()
    mh_open = moss.world("hand_R")
    sc.frame_set(50)
    bpy.context.view_layer.update()
    mh_pt = moss.world("hand_R")
    sc.frame_set(80)
    bpy.context.view_layer.update()
    mc_ch = moss.world("chest")
    sc.frame_set(205)
    bpy.context.view_layer.update()
    mb_ch = moss.world("chest")
    sc.frame_set(68)
    bpy.context.view_layer.update()
    m_waist = moss.world("hips")

    macro_shots = [
        (104, mh_fist + Vector((0.18, -0.42, 0.06)), mh_fist + Vector((0.02, 0.0, 0.0)), 62),  # 1: Clean unobstructed closed fist!
        (68,  mh_open + Vector((0.06, -0.48, 0.04)), mh_open, 58),                            # 2: Open hand preset
        (50,  mh_pt + Vector((0.08, -0.52, 0.04)), mh_pt, 58),                                # 3: Point hand preset (thumb check!)
        (80,  mc_ch + Vector((0.46, -0.82, 0.14)), mc_ch + Vector((0.05, 0.0, 0.08)), 50),    # 4: Real IK crossed arms (high chest!)
        (68,  m_waist + Vector((0.48, -0.92, 0.16)), m_waist + Vector((0.04, 0.0, 0.10)), 48), # 5: Jacket collar/hem/cuff close-up!
        (205, mb_ch + Vector((0.08, -1.45, 0.06)), mb_ch + Vector((0.0, 0.0, -0.02)), 44),    # 6: Knockback rear elbows & wrists!
    ]
    _render_grid(sc, cam, macro_shots, OUT_DIR / "rig_closeup_proof.png", cols=3, rows=2, cw=480, ch=360)

    # --- PROOF 2: 4x4 ALL-SCENARIO ANIME SHEET (walk, point, crossed, power-up, combat!) ---
    scene_frames = [10, 24, 50, 68, 80, 102, 118, 124, 146, 148, 166, 174, 190, 198, 220, 226]
    scene_shots = []
    for f in scene_frames:
        sc.frame_set(f)
        bpy.context.view_layer.update()
        ax, bx = moss.world("hips").x, brick.world("hips").x
        cx = 0.5 * (ax + bx)
        dist = max(4.1, abs(bx - ax) * 2.25 + 1.9)
        scene_shots.append((f, (cx, -dist, 1.08), (cx, 0.0, 0.98), 50))
    _render_grid(sc, cam, scene_shots, OUT_DIR / "multi_scene_contact_4x4.png", cols=4, rows=4, cw=480, ch=270)

    # Key camera across full 228-frame scene for instant Spacebar playback in Blender!
    for f in range(1, END + 1, 2):
        sc.frame_set(f)
        ax, bx = moss.world("hips").x, brick.world("hips").x
        cx = 0.5 * (ax + bx)
        dist = max(4.1, abs(bx - ax) * 2.25 + 1.9)
        yaw = math.radians(8.0 * math.sin(f / 38.0))
        cam.location = (cx + math.sin(yaw) * dist, -math.cos(yaw) * dist, 1.08)
        cam.rotation_euler = (Vector((cx, 0.0, 0.98)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 50.0
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)

    sc.render.engine = "BLENDER_EEVEE"
    sc.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                for sp in area.spaces:
                    if sp.type == "VIEW_3D":
                        sp.shading.type = "MATERIAL"
                        sp.region_3d.view_perspective = "CAMERA"
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))
    (OUT_DIR / "v3_qa.json").write_text(json.dumps(qa, indent=2), encoding="utf-8")
    print(f"SAVED {OUT_BLEND}", flush=True)


if __name__ == "__main__":
    main()
