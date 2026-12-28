"""Viewport-AND-render keyed anime sakuga VFX (speed lines, impact bursts, shock rings, flash quads).

Keying BOTH `hide_viewport` AND `hide_render` with CONSTANT interpolation guarantees that pressing
Spacebar inside Blender plays crisp 2–3 frame flashes that vanish cleanly — ZERO frozen VFX clutter!
"""
from __future__ import annotations

import math
import random
from typing import List, Optional, Sequence, Tuple
import bpy
from mathutils import Matrix, Vector

from engine.animation.lipsync import _fcurves


def _emission_mat(name: str, color: Tuple[float, float, float], strength: float = 2.0) -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*color, 1.0)
    em.inputs["Strength"].default_value = float(strength)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return m


def _key_visibility(ob: bpy.types.Object, on_frame: int, off_frame: int) -> None:
    """Strictly hide in BOTH Viewport & Render outside [on_frame, off_frame] using CONSTANT keys."""
    for f, hidden in ((max(1, on_frame - 1), True), (on_frame, False), (off_frame + 1, True)):
        ob.hide_viewport = hidden
        ob.hide_render = hidden
        ob.keyframe_insert("hide_viewport", frame=f)
        ob.keyframe_insert("hide_render", frame=f)
    ob.hide_viewport = True
    ob.hide_render = True
    act = ob.animation_data.action if ob.animation_data else None
    if act:
        for fc in _fcurves(act):
            if "hide_" in fc.data_path:
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"
                fc.update()


def _get_vfx_col() -> bpy.types.Collection:
    c = bpy.data.collections.get("AMEA_VFX")
    if c is None:
        c = bpy.data.collections.new("AMEA_VFX")
        bpy.context.scene.collection.children.link(c)
    return c


def spawn_impact_star(
    point: Vector,
    on_frame: int,
    *,
    duration: int = 3,
    radius: float = 0.22,
    spikes: int = 10,
    color: Tuple[float, float, float] = (1.0, 0.85, 0.25),
    y_offset: float = -0.18,
    name: str = "FX_ImpactStar",
) -> bpy.types.Object:
    """Spawn a sharp anime impact starburst visible strictly during [on_frame, on_frame + duration - 1]."""
    verts = []
    cnt = spikes * 2
    for i in range(cnt):
        ang = i * (2.0 * math.pi / cnt)
        rr = radius if i % 2 == 0 else radius * 0.24
        # Slight organic asymmetry feels hand-drawn!
        if i % 2 == 0:
            rr *= 0.84 + 0.30 * abs(math.sin(i * 1.7 + on_frame))
        verts.append((rr * math.cos(ang), 0.0, rr * math.sin(ang)))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], [list(range(cnt))])
    me.materials.append(_emission_mat(f"Mat_{name}_{int(color[0]*255)}_{int(color[1]*255)}", color, strength=1.8))
    ob = bpy.data.objects.new(name, me)
    ob.location = Vector((point.x, point.y + y_offset, point.z))
    _get_vfx_col().objects.link(ob)
    _key_visibility(ob, on_frame, on_frame + duration - 1)
    return ob


def spawn_shock_ring(
    point: Vector,
    on_frame: int,
    *,
    duration: int = 4,
    start_r: float = 0.08,
    end_r: float = 0.42,
    thickness: float = 0.018,
    color: Tuple[float, float, float] = (0.90, 0.96, 1.0),
    y_offset: float = -0.16,
    name: str = "FX_ShockRing",
) -> bpy.types.Object:
    """Expanding anime air-burst ring facing camera (-Y), keyed strictly to [on_frame, on_frame + duration - 1]."""
    segs = 28
    verts = []
    faces = []
    for i in range(segs):
        a = 2.0 * math.pi * i / segs
        ca, sa = math.cos(a), math.sin(a)
        verts.append((ca * 1.0, 0.0, sa * 1.0))
        verts.append((ca * (1.0 - thickness / max(0.05, end_r * 0.5)), 0.0, sa * (1.0 - thickness / max(0.05, end_r * 0.5))))
    for i in range(segs):
        inext = (i + 1) % segs
        a0, a1 = i * 2, i * 2 + 1
        b0, b1 = inext * 2, inext * 2 + 1
        faces.append((a0, b0, b1, a1))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.materials.append(_emission_mat(f"Mat_{name}", color, strength=2.2))
    ob = bpy.data.objects.new(name, me)
    ob.location = Vector((point.x, point.y + y_offset, point.z))
    _get_vfx_col().objects.link(ob)

    ob.scale = (start_r, 1.0, start_r)
    ob.keyframe_insert("scale", frame=on_frame)
    ob.scale = (end_r, 1.0, end_r)
    ob.keyframe_insert("scale", frame=on_frame + duration - 1)
    _key_visibility(ob, on_frame, on_frame + duration - 1)
    return ob


def spawn_speed_lines(
    point: Vector,
    direction_x: float,
    on_frame: int,
    *,
    duration: int = 2,
    count: int = 6,
    seed: int = 1,
    color: Tuple[float, float, float] = (0.88, 0.94, 1.0),
    y_behind: float = 0.34,
    name: str = "FX_SpeedLine",
) -> List[bpy.types.Object]:
    """Spawn crisp tapered speed lines BEHIND the action (+Y), never blocking character faces in Blender!"""
    rng = random.Random(seed + on_frame * 17)
    f = 1.0 if direction_x >= 0.0 else -1.0
    mat = _emission_mat("Mat_FX_SpeedLine", color, strength=1.5)
    out = []
    for i in range(max(4, count)):
        ln = rng.uniform(0.36, 0.72)
        hw = rng.uniform(0.0045, 0.0080)
        # Alternate cleanly around torso height so lines frame silhouettes without floating solo above heads!
        band = (i / max(1, count - 1) - 0.5) * 0.44
        dz = band + rng.uniform(-0.04, 0.04)
        if abs(dz) < 0.05:
            dz = 0.10 if i % 2 == 0 else -0.10
        dy = y_behind + rng.uniform(0.0, 0.12)
        me = bpy.data.meshes.new(f"{name}_{i}")
        me.from_pydata([(0.0, 0.0, 0.0), (-f * ln, 0.0, hw), (-f * ln, 0.0, -hw)], [], [(0, 1, 2)])
        me.materials.append(mat)
        ob = bpy.data.objects.new(f"{name}_{i}", me)
        ob.location = Vector((point.x - f * rng.uniform(0.10, 0.28), point.y + dy, point.z + dz))
        _get_vfx_col().objects.link(ob)
        _key_visibility(ob, on_frame, on_frame + duration - 1)
        out.append(ob)
    return out


def spawn_dust_puff(
    point: Vector,
    on_frame: int,
    *,
    duration: int = 8,
    count: int = 4,
    direction_x: float = -1.0,
    radius: float = 0.09,
    color: Tuple[float, float, float] = (0.86, 0.84, 0.82),
    seed: int = 7,
    name: str = "FX_Dust",
) -> List[bpy.types.Object]:
    """Cel-shaded billowing dust puffs keyed strictly on BOTH hide_viewport and hide_render."""
    rng = random.Random(seed + on_frame * 13)
    f = 1.0 if direction_x >= 0.0 else -1.0
    mat = _emission_mat("Mat_FX_Dust", color, strength=0.95)
    out = []
    for i in range(count):
        segs = 12
        verts = [(math.cos(2 * math.pi * k / segs), 0.0, math.sin(2 * math.pi * k / segs)) for k in range(segs)]
        me = bpy.data.meshes.new(f"{name}_{i}")
        me.from_pydata(verts, [], [list(range(segs))])
        me.materials.append(mat)
        ob = bpy.data.objects.new(f"{name}_{i}", me)
        ob.location = Vector((point.x + f * rng.uniform(0.0, 0.22), point.y - 0.14 + rng.uniform(-0.08, 0.16), max(0.04, point.z + rng.uniform(0.02, 0.10))))
        _get_vfx_col().objects.link(ob)

        r0 = radius * rng.uniform(0.55, 0.90)
        r1 = radius * rng.uniform(1.35, 1.95)
        ob.scale = (r0, 1.0, r0)
        ob.keyframe_insert("scale", frame=on_frame)
        ob.location = ob.location + Vector((f * rng.uniform(0.10, 0.30), 0.0, rng.uniform(0.08, 0.24)))
        ob.scale = (r1, 1.0, r1)
        ob.keyframe_insert("location", frame=on_frame + duration - 1)
        ob.keyframe_insert("scale", frame=on_frame + duration - 1)
        _key_visibility(ob, on_frame, on_frame + duration - 1)
        out.append(ob)
    return out
