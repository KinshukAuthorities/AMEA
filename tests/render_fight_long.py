"""Six-second bout between two original fighters. Run with: build | render FIRST LAST | encode."""
import json, math, random, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import bpy
from mathutils import Vector
from engine.animation.fight import Fighter, strike
from engine.animation.secondary_motion import bake_springs
from engine.char_forge.build_character import build_custom_character

BLEND, SEQ, END = "/tmp/bout.blend", Path("/tmp/bout"), 145
BOUT = [(23, "a", "punch", "L", "block"), (47, "b", "punch", "R", "duck"), (71, "a", "kick", "R", "block"),
        (95, "b", "kick", "R", "hit"), (123, "a", "punch", "R", "hit")]
SKY = (0.42, 0.4, 0.62, 1)

def emission(name, color):
    m = bpy.data.materials.new(name); m.use_nodes = True
    e = m.node_tree.nodes.new("ShaderNodeEmission"); e.inputs[0].default_value = (*color, 1)
    m.node_tree.links.new(e.outputs[0], m.node_tree.nodes["Material Output"].inputs[0])
    return m

def effect(verts, faces, material, location, on, off):
    mesh = bpy.data.meshes.new("fx"); mesh.from_pydata(verts, [], faces); mesh.materials.append(material)
    ob = bpy.data.objects.new("fx", mesh); bpy.context.scene.collection.objects.link(ob)
    ob.location, ob["on"], ob["off"] = location, on, off

if sys.argv[1] == "build":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    def fighter(cid, color, x, facing):
        return Fighter(build_custom_character({
            "id": cid, "name": cid, "garments": [{"type": "jacket", "color_hex": color}], "cloth_physics": False,
            "hair": {"style": "none", "remove_base_hair": False}, "weapon": {"type": "none"},
            "outfit": {"hooded_trench_coat": False, "style": "plain"},
            "palette": {"top_hex": "#f6ead2", "pants_hex": "#2b2b36"},
            "face_morph": {"jaw_taper": 1.0, "chin_drop": 0.0, "eye_narrow": 0.95, "default_expression": {
                "Face_Blendshape.Fcl_BRW_Angry": 0.8, "Face_Blendshape.Fcl_EYE_Angry": 0.4}}}), x, facing)
    who = {"a": fighter("moss", "#3f8f5a", -0.8, 1), "b": fighter("brick", "#b8432f", 0.8, -1)}
    white, gold, streak = emission("white", (1, 1, 1)), emission("gold", (1, 0.82, 0.25)), emission("line", (0.85, 0.92, 1))
    random.seed(4)
    who["a"].watch(who["b"]); who["b"].watch(who["a"])
    log, hits = [], []
    for contact, key, kind, hand, outcome in BOUT:
        attacker = who[key]
        info = strike(attacker, who["b" if key == "a" else "a"], contact, kind, hand, outcome)
        point, f = info["point"], attacker.facing
        log.append((contact, key, info["bone"], list(info["end"]), list(point), outcome))
        for _ in range(7):  # speed lines trailing the strike
            length, dz, dy = random.uniform(0.35, 0.8), random.uniform(-0.22, 0.22), random.uniform(-0.3, -0.15)
            effect([(0, 0, 0), (-f * length, 0, 0.007), (-f * length, 0, -0.007)], [(0, 1, 2)], streak,
                   point + Vector((-f * random.uniform(0.1, 0.25), dy, dz)), contact - 2, contact)
        if outcome != "duck":
            big = 0.24 if outcome == "hit" else 0.13
            star = [((big if i % 2 == 0 else big * 0.22) * math.cos(i * math.pi / 10), 0,
                     (big if i % 2 == 0 else big * 0.22) * math.sin(i * math.pi / 10)) for i in range(20)]
            effect(star, [list(range(20))], gold if outcome == "hit" else white,
                   point + Vector((0, -0.25, 0)), contact, contact + 3)
    for w in who.values():
        w.apply_easing()
        print("spring bones", bake_springs(w.arm, 1, END))
    for contact, key, bone, end, _, outcome in log:
        sc.frame_set(contact); bpy.context.view_layer.update()
        print("contact", contact, outcome, "limb error", round((who[key].world(bone) - Vector(end)).length, 3), "m")

    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.lens = 60
    for i in range(2):  # soft contact shadows
        bpy.ops.mesh.primitive_circle_add(vertices=24, radius=0.26, fill_type="NGON", location=(0, 0, 0.004 + i * 0.001))
        bpy.context.object.name = f"shadow{i}"; bpy.context.object.data.materials.append(emission("shade", (0.015, 0.017, 0.035)))
    bpy.ops.mesh.primitive_plane_add(size=30)
    bpy.context.object.data.materials.append(emission("ground", (0.06, 0.07, 0.12)))
    sc.world = bpy.data.worlds.new("w"); sc.world.use_nodes = True
    nt = sc.world.node_tree
    coord, split, ramp = (nt.nodes.new(t) for t in ("ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeValToRGB"))
    nt.links.new(coord.outputs["Generated"], split.inputs[0]); nt.links.new(split.outputs["Z"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], nt.nodes["Background"].inputs[0]); ramp.name = "sky"
    stops = ramp.color_ramp.elements
    stops[0].position, stops[1].position = 0.0, 0.45
    sc.render.engine = "CYCLES"; sc.cycles.samples = 4; sc.view_settings.view_transform = "Standard"
    sc.render.resolution_x, sc.render.resolution_y, sc.render.use_persistent_data = 640, 360, True
    sc["log"] = json.dumps(log)
    sc["rigs"] = json.dumps([who["a"].arm.name, who["b"].arm.name, who["a"].bm["hips"]])
    bpy.ops.wm.save_as_mainfile(filepath=BLEND)
elif sys.argv[1] == "render":
    bpy.ops.wm.open_mainfile(filepath=BLEND); SEQ.mkdir(exist_ok=True)
    sc, cam = bpy.context.scene, bpy.context.scene.camera
    log = json.loads(sc["log"]); a, b, hips = json.loads(sc["rigs"])
    for f in range(int(sys.argv[2]), int(sys.argv[3]) + 1, 2):  # characters drawn on twos
        sc.frame_set(f)
        xs = [(bpy.data.objects[n].matrix_world @ bpy.data.objects[n].pose.bones[hips].head).x for n in (a, b)]
        for i in range(2):
            sc.objects[f"shadow{i}"].location.x = xs[i]
        x, z, width, yaw, roll, lift = sum(xs) / 2, 0.92, max(abs(xs[0] - xs[1]) + 1.5, 2.7), 14 * math.sin(f / 40), 0.0, -0.25
        for n, (contact, key, _, _, point, outcome) in enumerate(log):
            me = 0 if key == "a" else 1
            side = 1 if key == "a" else -1
            if contact - 11 <= f < contact - 4:
                if n in (0, 4):  # face close-up while winding up
                    x, z, width, yaw, lift, roll = xs[me], 1.34, 0.85, side * 55, -0.06, side * 6
                else:
                    x, width, yaw, lift = (x + xs[me]) / 2, width * 0.85, side * 32, -0.4
            if contact - 4 <= f < contact + 7:
                yaw, roll, lift = -side * 16, -side * 7, -0.3
                if outcome == "hit" and f >= contact:
                    shake = 0.025 * max(0, contact + 6 - f) * (-1) ** (f // 2)
                    x, z, width, roll = point[0] + shake, point[2] + 0.06 + shake, 2.0, -side * 11
        angle, dist = math.radians(yaw), width * cam.data.lens / 36
        cam.location = (x + dist * math.sin(angle), -dist * math.cos(angle), max(0.15, z + lift))
        cam.rotation_euler = (Vector((x, 0, z)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.rotation_euler.rotate_axis("Z", math.radians(roll))
        low, high = SKY, (0.03, 0.04, 0.1, 1)
        for contact, *_, outcome in log:
            if outcome == "hit" and contact <= f < contact + 2: low = high = (0.95, 0.95, 1, 1)
            if outcome == "hit" and contact + 2 <= f < contact + 5: low, high = (0.75, 0.12, 0.05, 1), (0.15, 0.01, 0.02, 1)
        stops = sc.world.node_tree.nodes["sky"].color_ramp.elements
        stops[0].color, stops[1].color = low, high
        for ob in sc.objects:
            if "on" in ob: ob.hide_render = not ob["on"] <= f <= ob["off"]
        sc.render.filepath = str(SEQ / f"{f // 2:04d}.png")
        bpy.ops.render.render(write_still=True); print("done", f, flush=True)
else:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "12", "-i", str(SEQ / "%04d.png"),
                    "-r", "24", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "/mnt/user-data/outputs/fight_sequence.mp4"], check=True)
