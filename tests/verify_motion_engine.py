"""Verify upgraded AMEA IK rig + sakuga fight motion engine v2 (live .blend + strict audit + 4x4 sheet)."""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.animation.fight import Fighter, strike
from engine.animation.secondary_motion import bake_springs
from engine.char_forge.build_character import build_custom_character
from engine.core import setup_render

OUT_DIR = ROOT / "assets" / "samples" / "_out_motion_v2"
OUT_BLEND = OUT_DIR / "amea_fight_v2.blend"
END = 148
BOUT = [
    (24, "a", "punch", "L", "block"),
    (48, "b", "hook", "R", "duck"),
    (74, "a", "kick", "R", "block"),
    (98, "b", "kick", "R", "hit"),
    (128, "a", "cross", "R", "hit"),
]


def _emission(name: str, color: tuple[float, float, float]) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    e = m.node_tree.nodes.new("ShaderNodeEmission")
    e.inputs[0].default_value = (*color, 1.0)
    m.node_tree.links.new(e.outputs[0], m.node_tree.nodes["Material Output"].inputs[0])
    return m


def _effect(verts, faces, mat, loc, on_f: int, off_f: int) -> None:
    me = bpy.data.meshes.new("fx")
    me.from_pydata(verts, [], faces)
    me.materials.append(mat)
    ob = bpy.data.objects.new("fx", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location, ob["on"], ob["off"] = loc, on_f, off_f


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 24
    sc.frame_start, sc.frame_end = 1, END

    def make_fighter(cid: str, color: str, hair_hex: str, x: float, facing: int) -> Fighter:
        return Fighter(
            build_custom_character({
                "id": cid,
                "name": cid,
                "garments": [{"type": "jacket", "color_hex": color}],
                "cloth_physics": False,
                "hair": {"style": "none", "remove_base_hair": False},
                "weapon": {"type": "none"},
                "outfit": {"hooded_trench_coat": False, "style": "plain"},
                "palette": {
                    "top_hex": "#f4ead8",
                    "pants_hex": "#282834",
                    "hair_hex": hair_hex,
                },
                "face_morph": {
                    "jaw_taper": 0.96,
                    "chin_drop": 0.002,
                    "eye_narrow": 0.92,
                    "default_expression": {
                        "Face_Blendshape.Fcl_BRW_Angry": 0.78,
                        "Face_Blendshape.Fcl_EYE_Angry": 0.42,
                    },
                },
            }, root_dir=ROOT),
            x,
            facing,
        )

    who = {
        "a": make_fighter("moss", "#347858", "#1d2236", -0.82, 1),
        "b": make_fighter("brick", "#a8382c", "#2d1d24", 0.82, -1),
    }

    white = _emission("fx_white", (1.0, 1.0, 1.0))
    gold = _emission("fx_gold", (1.0, 0.80, 0.22))
    streak = _emission("fx_line", (0.86, 0.94, 1.0))
    random.seed(4)
    who["a"].watch(who["b"])
    who["b"].watch(who["a"])

    log = []
    for contact, key, kind, hand, outcome in BOUT:
        att = who[key]
        dfd = who["b" if key == "a" else "a"]
        info = strike(att, dfd, contact, kind, hand, outcome)
        pt, f = info["point"], att.facing
        log.append((contact, key, info["bone"], list(info["end"]), list(pt), outcome, kind))
        for _ in range(7):
            ln = random.uniform(0.32, 0.76)
            dz = random.uniform(-0.20, 0.20)
            dy = random.uniform(-0.26, -0.14)
            _effect(
                [(0, 0, 0), (-f * ln, 0, 0.008), (-f * ln, 0, -0.008)],
                [(0, 1, 2)], streak,
                pt + Vector((-f * random.uniform(0.08, 0.24), dy, dz)),
                contact - 2, contact + 1,
            )
        if outcome != "duck":
            big = 0.25 if outcome == "hit" else 0.14
            star = [
                ((big if i % 2 == 0 else big * 0.22) * math.cos(i * math.pi / 10), 0.0,
                 (big if i % 2 == 0 else big * 0.22) * math.sin(i * math.pi / 10))
                for i in range(20)
            ]
            _effect(star, [list(range(20))], gold if outcome == "hit" else white, pt + Vector((0, -0.25, 0)), contact, contact + 4)

    spring_counts = {}
    for k, w in who.items():
        w.apply_easing(step_twos=2)  # authentic 12 fps stepped anime twos inside Blender!
        spring_counts[k] = bake_springs(w.arm, 1, END)

    # --- STRICT AUTOMATED MOTION & IK AUDIT ---
    contact_errors = []
    min_foot_z = 999.0
    knee_flips = 0
    foot_hold_slips = []
    nan_count = 0

    for contact, key, bone, end, _pt, outcome, kind in log:
        sc.frame_set(contact)
        bpy.context.view_layer.update()
        err = (who[key].world(bone) - Vector(end)).length
        contact_errors.append({"frame": contact, "kind": kind, "outcome": outcome, "err_m": round(err, 4)})
        # Check planted-foot slip across hitstop hold (contact -> contact+4)
        fl0 = who[key].world("foot_L")
        fr0 = who[key].world("foot_R")
        sc.frame_set(contact + 4)
        bpy.context.view_layer.update()
        fl1 = who[key].world("foot_L")
        fr1 = who[key].world("foot_R")
        slip = min((fl1 - fl0).length, (fr1 - fr0).length)
        foot_hold_slips.append(round(slip, 5))

    knee_flip_frames = []
    for f in range(1, END + 1, 2):
        sc.frame_set(f)
        bpy.context.view_layer.update()
        for wk, w in who.items():
            for s in ("L", "R"):
                hip = w.world("upper_leg_" + s)
                knee = w.world("lower_leg_" + s)
                ft = w.world("foot_" + s)
                if any(math.isnan(c) or math.isinf(c) for v in (hip, knee, ft) for c in v):
                    nan_count += 1
                    continue
                min_foot_z = min(min_foot_z, ft.z)
                mid = hip.lerp(ft, 0.5)
                if (knee.x - mid.x) * w.facing < -0.045:
                    knee_flips += 1
                    knee_flip_frames.append((f, wk, s, round((knee.x - mid.x) * w.facing, 3)))

    qa = {
        "spring_bones": spring_counts,
        "contacts": contact_errors,
        "max_contact_err_m": round(max(c["err_m"] for c in contact_errors), 4),
        "max_hitstop_planted_slip_m": max(foot_hold_slips),
        "min_foot_z_m": round(min_foot_z, 4),
        "knee_flip_samples": knee_flips,
        "knee_flip_details": knee_flip_frames[:8],
        "nan_count": nan_count,
    }
    print("MOTION_QA:", json.dumps(qa, indent=2), flush=True)

    # Set up clean dramatic arena + dynamic anime camera for Blender playback AND 4x4 proof sheet!
    cd = bpy.data.cameras.new("FightCam")
    cd.sensor_width = 36.0
    cd.lens = 50.0
    cam = bpy.data.objects.new("FightCam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam

    bpy.ops.mesh.primitive_plane_add(size=24.0)
    bpy.context.object.data.materials.append(_emission("ground", (0.08, 0.09, 0.16)))
    w = bpy.data.worlds.new("FightWorld")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sp = nt.nodes.new("ShaderNodeSeparateXYZ")
    rm = nt.nodes.new("ShaderNodeValToRGB")
    rm.color_ramp.elements[0].position, rm.color_ramp.elements[0].color = 0.0, (0.28, 0.24, 0.44, 1.0)
    rm.color_ramp.elements[1].position, rm.color_ramp.elements[1].color = 0.55, (0.04, 0.05, 0.12, 1.0)
    nt.links.new(tc.outputs["Generated"], sp.inputs[0])
    nt.links.new(sp.outputs["Z"], rm.inputs[0])
    nt.links.new(rm.outputs[0], nt.nodes["Background"].inputs[0])

    # Key camera poses across the bout so Blender Spacebar playback looks cinematic immediately
    for f in range(1, END + 1, 2):
        sc.frame_set(f)
        ax = who["a"].world("hips").x
        bx = who["b"].world("hips").x
        cx = 0.5 * (ax + bx)
        dist = max(4.35, abs(bx - ax) * 2.45 + 2.2)
        yaw = math.radians(10.0 * math.sin(f / 32.0))
        roll = 0.0
        z_tgt = 0.98
        for contact, key, _bone, _end, pt, outcome, _kind in log:
            if contact <= f < contact + 4 and outcome == "hit":
                sgn = 1.0 if key == "a" else -1.0
                roll = math.radians(-sgn * 6.0)
                dist *= 0.88
                cx = 0.65 * cx + 0.35 * pt[0]
        cam.location = (cx + math.sin(yaw) * dist, -math.cos(yaw) * dist, 1.06)
        cam.rotation_euler = (Vector((cx, 0.0, z_tgt)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.rotation_euler.rotate_axis("Z", roll)
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)

    # Render fast 4x4 contact sheet (16 key frames covering every move!) on Cycles GPU!
    setup_render(sc, engine="CYCLES", width=480, height=270, fps=24, samples=6, motion_blur=False, view_transform="Standard", look="Medium High Contrast", exposure=0.0, max_bounces=2)
    sc.cycles.diffuse_bounces = 0
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 0
    cw, ch = 480, 270
    sample_frames = [10, 18, 22, 24, 30, 42, 46, 48, 66, 72, 74, 90, 98, 105, 128, 136]
    sheet_arr = np.zeros((ch * 4, cw * 4, 4), dtype=np.float32)

    for idx, f in enumerate(sample_frames):
        sc.frame_set(f)
        for ob in sc.objects:
            if "on" in ob:
                ob.hide_render = not (ob["on"] <= f <= ob["off"])
        fp = OUT_DIR / f"_t{f:03d}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(fp), check_existing=False)
        try:
            px = np.empty(cw * ch * 4, dtype=np.float32)
            im.pixels.foreach_get(px)
            r, c = 3 - (idx // 4), idx % 4
            sheet_arr[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw, :] = px.reshape((ch, cw, 4))
        finally:
            bpy.data.images.remove(im)
        fp.unlink(missing_ok=True)

    sheet_path = OUT_DIR / "fight_v2_contact_4x4.png"
    out_im = bpy.data.images.new("FightV2Sheet", width=cw * 4, height=ch * 4, alpha=True)
    try:
        out_im.pixels.foreach_set(sheet_arr.ravel())
        out_im.filepath_raw = str(sheet_path)
        out_im.file_format = "PNG"
        out_im.save()
    finally:
        bpy.data.images.remove(out_im)

    # Set EEVEE + Material Preview camera view for instant smooth Spacebar playback in Blender!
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
    (OUT_DIR / "motion_qa.json").write_text(json.dumps(qa, indent=2), encoding="utf-8")
    print(f"SAVED {sheet_path} and {OUT_BLEND}", flush=True)


if __name__ == "__main__":
    main()
