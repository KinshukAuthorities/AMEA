"""Reusable feathered Cycles-safe action VFX (translucent weapon tip trails, impact bursts, embers).

Replaces opaque polygon ribbon slabs and unkeyed props with Blender 5.2 Slotted-Action-safe
`CONSTANT` visibility keys and transparent-emissive fades so silhouettes & faces stay crisp.
"""
from __future__ import annotations

import math
import random
from typing import List, Sequence, Tuple


def key_visibility(ob, on_f: int, off_f: int) -> None:
    """Hide object strictly outside [on_f, off_f] in both Viewport and Render (Slotted-Action safe)."""
    for f, hidden in ((1, True), (max(1, on_f - 1), True), (on_f, False), (off_f + 1, True)):
        ob.hide_viewport = hidden
        ob.hide_render = hidden
        ob.keyframe_insert("hide_viewport", frame=f)
        ob.keyframe_insert("hide_render", frame=f)
    ob.hide_viewport = True
    ob.hide_render = True
    ad = ob.animation_data
    if ad and ad.action and hasattr(ad.action, "layers") and ad.action.layers:
        cb = ad.action.layers[0].strips[0].channelbag(ad.action_slot)
        for fc in cb.fcurves:
            if "hide_" in fc.data_path:
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"
                fc.update()


def spawn_clash_burst(
    scene,
    center,
    start_f: int,
    *,
    duration: int = 3,
    seed: int = 11,
    ring_end_r: float = 0.95,
    spark_count: int = 42,
    flash_energy: float = 950.0,
    colors: Tuple[str, str, str] = ("#fff2cc", "#3ae6ff", "#ff3855"),
) -> None:
    """Spawn a translucent shockwave ring, ballistic 3D spark needles, and camera-hidden light flash."""
    import bpy
    from mathutils import Vector

    from engine.core.blender_utils import bevel_box, get_or_create_collection
    from engine.materials.pbr_library import studio_emissive_mat

    col = get_or_create_collection("AMEA_ClashVFX", scene.collection)
    rng = random.Random(seed)
    c_pos = Vector(center)
    m_hot = studio_emissive_mat(f"Mat_ClashHot_{start_f}", colors[0], 24.0)
    m_c1 = studio_emissive_mat(f"Mat_ClashC1_{start_f}", colors[1], 18.0)
    m_c2 = studio_emissive_mat(f"Mat_ClashC2_{start_f}", colors[2], 18.0)

    ld = bpy.data.lights.new(f"ClashFlash_{start_f}", type="POINT")
    ld.color = (1.0, 0.90, 0.78)
    ld.shadow_soft_size = 0.14
    lo = bpy.data.objects.new(f"ClashFlash_{start_f}", ld)
    lo.location = c_pos
    if hasattr(lo, "visible_camera"):
        lo.visible_camera = False
    col.objects.link(lo)
    for f, e in ((1, 0.0), (max(1, start_f - 1), 0.0), (start_f, flash_energy), (start_f + 2, flash_energy * 0.44), (start_f + duration, 0.0)):
        ld.energy = e
        ld.keyframe_insert("energy", frame=f)

    bpy.ops.mesh.primitive_torus_add(
        major_segments=48, minor_segments=8, major_radius=1.0, minor_radius=0.012,
        location=c_pos, rotation=(math.radians(90.0), 0.0, 0.0),
    )
    ring = bpy.context.object
    ring.name = f"ClashRing_{start_f}"
    m_ring = bpy.data.materials.new(f"Mat_ClashRing_{start_f}")
    rnt = m_ring.node_tree
    rnt.nodes.clear()
    r_tr = rnt.nodes.new("ShaderNodeBsdfTransparent")
    r_em = rnt.nodes.new("ShaderNodeEmission")
    r_em.inputs["Color"].default_value = (1.0, 0.96, 0.88, 1.0)
    r_em.inputs["Strength"].default_value = 9.0
    r_mx = rnt.nodes.new("ShaderNodeMixShader")
    r_mx.inputs["Fac"].default_value = 0.55
    rnt.links.new(r_tr.outputs[0], r_mx.inputs[1])
    rnt.links.new(r_em.outputs[0], r_mx.inputs[2])
    rnt.links.new(r_mx.outputs[0], rnt.nodes.new("ShaderNodeOutputMaterial").inputs[0])
    ring.data.materials.append(m_ring)
    for oc in list(ring.users_collection):
        oc.objects.unlink(ring)
    col.objects.link(ring)
    for f, s in ((start_f, 0.08), (start_f + 2, ring_end_r * 0.58), (start_f + duration, ring_end_r)):
        ring.scale = (s, s, s)
        ring.keyframe_insert("scale", frame=f)
    key_visibility(ring, start_f, start_f + duration)

    for i in range(int(spark_count)):
        ang = rng.uniform(0.0, 2.0 * math.pi)
        elev = rng.uniform(-0.45, 0.75)
        spd = rng.uniform(0.18, 0.56)
        vel = Vector((math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev) * 0.45, math.sin(elev))) * spd
        m_sp = m_hot if i % 3 == 0 else (m_c1 if i % 3 == 1 else m_c2)
        sp = bevel_box(f"Spark_{start_f}_{i}", (0.010, 0.010, rng.uniform(0.08, 0.22)), c_pos, mat=m_sp, coll=col, bevel=0.0, segments=1)
        sp.rotation_euler = vel.to_track_quat("Z", "Y").to_euler()
        for dt in range(duration + 5):
            sp.location = c_pos + vel * dt + Vector((0.0, 0.0, -0.008 * dt * dt))
            sp.keyframe_insert("location", frame=start_f + dt)
        key_visibility(sp, start_f, start_f + duration + 4)


def spawn_weapon_trail(
    scene,
    name: str,
    weapon_segs: List[Tuple],
    color_hex: str,
    windows: Sequence[Tuple[int, int]],
    *,
    tip_start: float = 0.78,
    trail_frames: int = 2,
    opacity: float = 0.38,
    strength: float = 6.5,
) -> None:
    """Spawn UV-feathered translucent weapon-tip trails (never opaque slabs covering characters)."""
    import bpy

    from engine.core.blender_utils import get_or_create_collection, rgb

    col = get_or_create_collection("AMEA_BladeTrails", scene.collection)
    mat = bpy.data.materials.new(f"Mat_Trail_{name}")
    nt = mat.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])
    mul_uv = nt.nodes.new("ShaderNodeMath")
    mul_uv.operation = "MULTIPLY"
    nt.links.new(sep.outputs["X"], mul_uv.inputs[0])
    nt.links.new(sep.outputs["Y"], mul_uv.inputs[1])
    fac = nt.nodes.new("ShaderNodeMath")
    fac.operation = "MULTIPLY"
    fac.inputs[1].default_value = float(opacity)
    nt.links.new(mul_uv.outputs["Value"], fac.inputs[0])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = rgb(color_hex)
    em.inputs["Strength"].default_value = float(strength)
    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(fac.outputs["Value"], mx.inputs["Fac"])
    nt.links.new(tr.outputs[0], mx.inputs[1])
    nt.links.new(em.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], nt.nodes.new("ShaderNodeOutputMaterial").inputs[0])

    for w_idx, (f0, f1) in enumerate(windows):
        for f in range(f0, f1 + 1):
            i0 = max(0, f - int(trail_frames) - 1)
            i1 = min(len(weapon_segs) - 1, f - 1)
            if i1 <= i0:
                continue
            verts, faces, uvs = [], [], []
            steps = i1 - i0 + 1
            for s_i, idx in enumerate(range(i0, i1 + 1)):
                g, t = weapon_segs[idx]
                u = s_i / max(1, steps - 1)
                verts.append(tuple(g.lerp(t, float(tip_start))))
                verts.append(tuple(t))
                uvs.append((u, 0.0))
                uvs.append((u, 1.0))
                if s_i > 0:
                    a = (s_i - 1) * 2
                    faces.append((a, a + 1, a + 3, a + 2))
            if not faces:
                continue
            me = bpy.data.meshes.new(f"Trail_{name}_{w_idx}_{f}")
            me.from_pydata(verts, [], faces)
            uv_layer = me.uv_layers.new(name="UVMap")
            for pl in me.polygons:
                for li in pl.loop_indices:
                    uv_layer.data[li].uv = uvs[me.loops[li].vertex_index]
            me.materials.append(mat)
            ob = bpy.data.objects.new(f"Trail_{name}_{w_idx}_{f}", me)
            col.objects.link(ob)
            key_visibility(ob, f, f)


def spawn_ambient_embers(
    scene,
    frame_count: int,
    *,
    fps: float = 24.0,
    count: int = 28,
    color_hex: str = "#ffb466",
    seed: int = 101,
) -> None:
    """Spawn gently drifting glowing twilight embers/sparks for parallax depth."""
    from engine.core.blender_utils import bevel_box, get_or_create_collection
    from engine.materials.pbr_library import studio_emissive_mat

    col = get_or_create_collection("AMEA_Embers", scene.collection)
    m_e = studio_emissive_mat("Mat_Ember", color_hex, 7.5)
    rng = random.Random(seed)
    for i in range(int(count)):
        x0 = rng.uniform(-4.5, 4.5)
        y0 = rng.uniform(-0.8, 4.2)
        z0 = rng.uniform(0.2, 3.8)
        vx = rng.uniform(-0.4, 0.5)
        vz = rng.uniform(0.18, 0.55)
        ob = bevel_box(f"Ember_{i}", (0.018, 0.018, 0.018), (x0, y0, z0), mat=m_e, coll=col, bevel=0.006, segments=1)
        for f in (1, int(frame_count)):
            t = (f - 1) / float(fps)
            ob.location = (x0 + vx * t, y0 + 0.15 * math.sin(t * 1.8 + i), z0 + vz * t * 0.45)
            ob.keyframe_insert("location", frame=f)
