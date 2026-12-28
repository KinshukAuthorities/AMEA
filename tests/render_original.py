import math, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import bpy
from mathutils import Quaternion, Vector
from PIL import Image
from engine.char_forge.build_character import build_custom_character

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
res = build_custom_character({
    "id": "meadow_courier", "name": "Meadow Courier",
    "proportions": {"height_scale": 1.0, "shoulder_width": 1.0, "hip_width": 1.0, "slim_limbs": 1.0},
    "face_morph": {"jaw_taper": 1.0, "chin_drop": 0.0, "eye_narrow": 1.0, "default_expression": {
        "Face_Blendshape.Fcl_BRW_Angry": 0.0, "Face_Blendshape.Fcl_EYE_Angry": 0.0,
        "Face_Blendshape.Fcl_MTH_Neutral": 0.0, "Face_Blendshape.Fcl_BRW_Fun": 0.5}},
    "palette": {"eye_primary_hex": "#35b88a", "eye_deep_hex": "#0f4a3a", "eye_glow_hex": "#b8ffe0",
        "hair_hex": "#8a4a2c", "top_hex": "#f6ead2", "pants_hex": "#5a3d33", "pants_shadow_hex": "#33211c",
        "coat_hex": "#6f8f62", "coat_shadow_hex": "#3f5a40", "rim_hex": "#ffe2a8",
        "shoe_upper_hex": "#7a4a30", "shoe_accent_hex": "#f1e4c8"},
    "outfit": {"style": "long_coat", "hooded_trench_coat": False},
    "hair": {"style": "none", "remove_base_hair": False},
    "weapon": {"type": "none"},
    "rig": {"ik": False},
    "cloth_physics": False,
}, export_vrm_path=ROOT / "assets/characters/meadow_courier.vrm")

arm, bm = res["armature"], res["bone_map"]
face = next(o for o in res["meshes"] if "face" in o.name.lower())
keys = face.data.shape_keys.key_blocks

def turn(name, axis, deg):
    pb = arm.pose.bones[bm[name]]
    rest = pb.bone.matrix_local.to_quaternion()
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = rest.inverted() @ Quaternion(Vector(axis), math.radians(deg)) @ rest

def arms(down):
    for n in ("upper_arm_L", "upper_arm_R"):
        sign = 1 if arm.data.bones[bm[n]].head_local.x > 0 else -1
        turn(n, (0, 1, 0), sign * down)

sc.render.engine = "CYCLES"; sc.cycles.samples = 24
sc.view_settings.view_transform = "Standard"
sc.world = bpy.data.worlds.new("w"); sc.world.use_nodes = True
bg = sc.world.node_tree.nodes["Background"]
bg.inputs[0].default_value = (0.55, 0.62, 0.72, 1)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = "ORTHO"
bpy.context.view_layer.update()
top = max((face.matrix_world @ v.co).z for v in face.data.vertices) + 0.12

def shot(name, yaw, height, scale, w=520, h=900):
    a = math.radians(yaw)
    cam.location = (4 * math.sin(a), -4 * math.cos(a), height)
    cam.rotation_euler = (math.radians(90), 0, a)
    cam.data.ortho_scale = scale
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.filepath = f"/tmp/{name}.png"
    bpy.ops.render.render(write_still=True)
    return Image.open(sc.render.filepath).convert("RGB")

arms(68)
body = [shot("front", 0, top / 2, top * 1.05), shot("three", 35, top / 2, top * 1.05)]
turn("upper_leg_L", (1, 0, 0), -30); turn("upper_leg_R", (1, 0, 0), 22); turn("lower_leg_R", (1, 0, 0), 25)
body.append(shot("walk", 70, top / 2, top * 1.05))
keys["Face_Blendshape.Fcl_MTH_A"].value = 0.6
body.append(shot("face", 12, top - 0.27, 0.62))
arms(0); turn("upper_leg_L", (1,0,0), 0); turn("upper_leg_R", (1,0,0), 0); turn("lower_leg_R", (1,0,0), 0)
body.insert(3, shot("tpose", 0, top / 2, top * 1.05))
arms(-60); body.insert(4, shot("raised", 0, top / 2, top * 1.25))
sheet = Image.new("RGB", (3120, 900))
for i, im in enumerate(body):
    sheet.paste(im, (i * 520, 0))
sheet.save("/mnt/user-data/outputs/meadow_courier_sheet.png")

# Lip sync clip
import ctypes, shutil, subprocess, wave
import espeakng_loader
from engine.animation.lipsync import apply_lipsync, lipsync_track

lib = ctypes.CDLL(str(espeakng_loader.get_library_path()))
rate = lib.espeak_Initialize(2, 0, str(espeakng_loader.get_data_path()).encode(), 0)
chunks = []
CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p)
def collect(data, n, events):
    if n > 0:
        chunks.append(ctypes.string_at(data, n * 2))
    return 0
callback = CB(collect)
lib.espeak_SetSynthCallback(callback)
lib.espeak_SetVoiceByName(b"en+f3")
line = b"Hello! I am the meadow courier. It is nice to meet you."
lib.espeak_Synth(line, len(line) + 1, 0, 1, 0, 1, None, None)
with wave.open("/tmp/line.wav", "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(b"".join(chunks))

arms(68)
keys["Face_Blendshape.Fcl_MTH_A"].value = 0.0
track = lipsync_track("/tmp/line.wav", "helo ai am da medo kuria it is nais tu mit yu")
apply_lipsync(face, track)
seq = Path("/tmp/seq"); shutil.rmtree(seq, ignore_errors=True); seq.mkdir()
cache = {}
for f in range(track[-1][0] + 1):
    sc.frame_set(f + 1)
    blink = 1.0 if f % 60 in (40, 41, 42) else 0.0
    keys["Face_Blendshape.Fcl_EYE_Close"].value = blink
    state = (blink,) + tuple(round(keys["Face_Blendshape.Fcl_MTH_" + v].value, 3) for v in "AIUEO")
    if state not in cache:
        cache[state] = shot(f"m{len(cache)}", 8, top - 0.24, 0.5, 540, 540)
    cache[state].save(seq / f"{f:04d}.png")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "24", "-i", str(seq / "%04d.png"),
    "-i", "/tmp/line.wav", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    "/mnt/user-data/outputs/meadow_courier_lipsync.mp4"], check=True)
print("frames", track[-1][0] + 1, "unique poses", len(cache))
