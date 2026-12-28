"""Three garment styles from one builder, simulated through a squat and a knee raise. Needs bpy."""
import math, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import bpy
from mathutils import Vector
from PIL import Image
from engine.char_forge.build_character import build_custom_character
from engine.char_forge.ik_rig import place

COLORS = {"coat": "#6f8f62", "dress": "#8a5a9a", "cape": "#a8483c"}
for kind, color in ((k, COLORS[k]) for k in (sys.argv[1:] or COLORS)):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    res = build_custom_character({
        "id": kind, "name": kind, "garments": [{"type": kind, "color_hex": color}],
        "hair": {"style": "none", "remove_base_hair": False}, "weapon": {"type": "none"},
        "outfit": {"hooded_trench_coat": False, "style": "plain"},
        "palette": {"hair_hex": "#8a4a2c", "top_hex": "#f6ead2", "pants_hex": "#5a3d33"},
        "face_morph": {"jaw_taper": 1.0, "chin_drop": 0.0, "eye_narrow": 1.0, "default_expression": {}}})
    arm, bm = res["armature"], res["bone_map"]
    B = arm.data.bones
    head = lambda k: B[bm[k]].head_local.copy()
    hips = arm.pose.bones[bm["hips"]]

    def key(frame, squat=0.0, knee=0.0):
        for s in "LR":
            side = 1 if head("upper_arm_" + s).x > 0 else -1
            place(arm, "IK_hand_" + s, head("upper_arm_" + s) + Vector((side * 0.12, -0.2 * bool(frame > 1), -0.33 * bool(frame > 1))) if frame > 1 else head("hand_" + s))
            lift = Vector((0, -0.28, 0.36)) * knee if s == "L" else Vector()
            place(arm, "IK_foot_" + s, head("foot_" + s) + lift)
            for n in ("IK_hand_" + s, "IK_foot_" + s):
                arm.pose.bones[n].keyframe_insert("location", frame=frame)
        hips.location = hips.bone.matrix_local.to_3x3().inverted() @ Vector((0, 0, -squat))
        hips.keyframe_insert("location", frame=frame)

    key(1); key(8); key(30, squat=0.28); key(36, squat=0.28); key(48); key(64, knee=1.0); key(68, knee=1.0)
    sc.render.engine = "CYCLES"; sc.cycles.samples = 8
    sc.view_settings.view_transform = "Standard"
    sc.world = bpy.data.worlds.new("w"); sc.world.use_nodes = True
    sc.world.node_tree.nodes["Background"].inputs[0].default_value = (0.55, 0.62, 0.72, 1)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.type, cam.data.ortho_scale = "ORTHO", 1.85
    a = math.radians(40)
    cam.location = (4 * math.sin(a), -4 * math.cos(a), 0.82); cam.rotation_euler = (math.radians(90), 0, a)
    sc.render.resolution_x, sc.render.resolution_y = 480, 800
    for g in res["garments"]:
        for m in g.modifiers:
            if m.type == "CLOTH":
                m.point_cache.frame_start, m.point_cache.frame_end = 1, 68
    for frame in range(1, 69):
        sc.frame_set(frame)
        if frame in (8, 36, 68):
            sc.render.filepath = f"/tmp/{kind}_{frame}.png"
            bpy.ops.render.render(write_still=True)
            print("rendered", kind, frame, flush=True)
    # forearm twist check
    hand = arm.pose.bones["IK_hand_L"]
    arm.animation_data.action = None if kind == "cape" else arm.animation_data.action
    if kind == "cape":
        hand.rotation_mode = "XYZ"; hand.rotation_euler = (0, 1.2, 0); bpy.context.view_layer.update()
        ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
        print("twist: hand 1.2 rad, forearm roll bone", round(ev.pose.bones["J_Roll_L_LowerArm"].rotation_euler.y, 3))

files = [Path(f"/tmp/{k}_{f}.png") for f in (8, 36, 68) for k in COLORS]
if all(f.exists() for f in files):
    sheet = Image.new("RGB", (480 * 3, 800 * 3))
    for i, f in enumerate(files):
        sheet.paste(Image.open(f).convert("RGB"), ((i % 3) * 480, (i // 3) * 800))
    sheet.save("/mnt/user-data/outputs/garment_physics_check.png")
