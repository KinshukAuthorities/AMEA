"""Cloth simulation for any garment mesh, colliding with the posed body and the floor."""
import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def _collider(ob):
    if not any(m.type == "COLLISION" for m in ob.modifiers):
        ob.modifiers.new("AMEA_Collider", "COLLISION")
        ob.collision.thickness_outer = 0.006


def _auto_pin(garment, body):
    """For meshes without a pin group: hold what hugs the body, free what hangs away from it."""
    tree = BVHTree.FromPolygons([body.matrix_world @ v.co for v in body.data.vertices],
                                [list(p.vertices) for p in body.data.polygons])
    group = garment.vertex_groups.new(name="amea_pin")
    for v in garment.data.vertices:
        distance = tree.find_nearest(garment.matrix_world @ v.co)[3]
        group.add([v.index], max(0.02, min(1.0, (0.05 - distance) / 0.03)), "REPLACE")


def add_floor(col, height=0.0, size=4.0):
    mesh = bpy.data.meshes.new("AMEA_Floor")
    mesh.from_pydata([(x, y, height) for x, y in ((-size, -size), (size, -size), (size, size), (-size, size))],
                     [], [(0, 1, 2, 3)])
    floor = bpy.data.objects.new("AMEA_Floor", mesh)
    col.objects.link(floor)
    floor.hide_render = True
    _collider(floor)
    return floor


def body_proxy(arm, body, bone_map, col):
    """Smooth, closed capsules that follow the bones: a far steadier collider than the layered body."""
    proxy = body.copy()
    proxy.data = bpy.data.meshes.new("AMEA_Proxy")
    proxy.name = "AMEA_Proxy"
    col.objects.link(proxy)
    for m in [m for m in proxy.modifiers if m.type != "ARMATURE"]:
        proxy.modifiers.remove(m)
    bones = arm.data.bones
    head = lambda k: bones[bone_map[k]].head_local.copy()
    names = {g.index: g.name for g in body.vertex_groups}
    owned = {}
    for v in body.data.vertices:
        if v.groups:
            owned.setdefault(names[max(v.groups, key=lambda g: g.weight).group], []).append(v.co)
    parts = [("spine", head("spine"), head("chest")), ("chest", head("chest"), head("neck")),
             ("hips", head("upper_leg_L"), head("upper_leg_R"))]
    for s in "LR":
        parts += [(f"upper_leg_{s}", head(f"upper_leg_{s}"), head(f"lower_leg_{s}")),
                  (f"lower_leg_{s}", head(f"lower_leg_{s}"), head(f"foot_{s}"))]
    verts, faces = [], []
    for key, a, b in parts:
        axis = b - a
        near = sorted((p - (a + axis * max(0.0, min(1.0, (p - a).dot(axis) / axis.length_squared)))).length
                      for p in owned.get(bone_map[key], []))
        radius = near[int(len(near) * 0.6)] if near else 0.06
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=radius)
        turn = Vector((0, 0, 1)).rotation_difference(axis.normalized())
        for v in bm.verts:
            v.co = a + turn @ (v.co + Vector((0, 0, axis.length if v.co.z > 0.001 else 0)))
        bm.verts.index_update()
        start = len(verts)
        verts += [v.co.copy() for v in bm.verts]
        faces += [[start + v.index for v in f.verts] for f in bm.faces]
        bm.free()
        group = proxy.vertex_groups.get(bone_map[key]) or proxy.vertex_groups.new(name=bone_map[key])
        group.add(list(range(start, len(verts))), 1.0, "REPLACE")
    proxy.data.from_pydata(verts, [], faces)
    proxy.hide_render = True
    return proxy


def add_cloth_physics(garment, body):
    if "amea_pin" not in garment.vertex_groups:
        _auto_pin(garment, body)
    _collider(body)
    mod = garment.modifiers.new("AMEA_Cloth", "CLOTH")
    s = mod.settings
    s.quality, s.mass, s.air_damping = 7, 0.15, 3.0
    s.tension_stiffness = s.compression_stiffness = 25
    s.shear_stiffness, s.bending_stiffness = 8, 6.0
    s.vertex_group_mass = "amea_pin"
    mod.collision_settings.distance_min = 0.007
    mod.collision_settings.collision_quality = 6
    arm_at = next((i for i, m in enumerate(garment.modifiers) if m.type == "ARMATURE"), -1)
    garment.modifiers.move(len(garment.modifiers) - 1, arm_at + 1)


def bake_cloth(garments, start, end):
    """Simulate frame by frame. Call after the animation is keyed, before rendering."""
    for g in garments:
        for m in g.modifiers:
            if m.type == "CLOTH":
                m.point_cache.frame_start, m.point_cache.frame_end = start, end
    for frame in range(start, end + 1):
        bpy.context.scene.frame_set(frame)
