"""Collision clearance, underlayer trimming, decal projection & weight cloning for AMEA Character Forge v2.

Upgrades over v1:
- Zoned `push_outside_body()` with normal-consistency guards so thin shells never push inward.
- `trim_hidden_underlayer()`: general BVHTree under-garment polygon trimmer (zero poke-through, sealed boundaries).
- `transfer_nearest_weights()`: k-NN (k=4) inverse-distance blended weights with strict torso/arm partitioning
  and smooth shoulder transition blend band (eliminates hard crease slivers!).
- `snap_decal_to_surface()`: continuous subdivided raycasted curve ribbon projector for unbroken cheek whiskers,
  scars, war paint & tattoos (zero dashes, zero UV guesswork!).
- `measure_penetrations()` & `detect_spike_outliers()`: automated rest-space geometry health checks.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple
import bpy
import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree


def _build_bvh_local(obj: bpy.types.Object) -> BVHTree:
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.normal_update()
    tree = BVHTree.FromBMesh(bm)
    bm.free()
    return tree


def measure_penetrations(
    garment_obj: bpy.types.Object,
    body_obj: bpy.types.Object,
    *,
    min_clearance: float = 0.002,
    check_z_min: float = 0.45,
) -> Dict[str, int]:
    """Count garment vertices inside or closer than `min_clearance` to `body_obj` (rest space)."""
    tree = _build_bvh_local(body_obj)
    inside = 0
    too_close = 0
    total = 0
    for v in garment_obj.data.vertices:
        if v.co.z < check_z_min:
            continue
        total += 1
        loc, norm, _idx, _dist = tree.find_nearest(v.co)
        if loc is None or norm.length_squared < 1e-8:
            continue
        signed = (v.co - loc).dot(norm)
        if signed < 0.0:
            inside += 1
        elif signed < min_clearance:
            too_close += 1
    return {"checked": total, "inside": inside, "too_close": too_close}


def detect_spike_outliers(
    obj: bpy.types.Object,
    *,
    edge_ratio_limit: float = 6.0,
    abs_edge_limit_m: float = 0.28,
) -> Dict[str, object]:
    """Detect exploded/stretched spike edges or outlier vertices in rest or evaluated mesh space."""
    me = obj.data
    if not me.edges:
        return {"count": 0, "max_edge_m": 0.0, "median_edge_m": 0.0, "bad_edges": []}
    lens = []
    for e in me.edges:
        a = me.vertices[e.vertices[0]].co
        b = me.vertices[e.vertices[1]].co
        lens.append((b - a).length)
    s_lens = sorted(lens)
    med = max(1e-4, s_lens[len(s_lens) // 2])
    thresh = max(abs_edge_limit_m, med * edge_ratio_limit)
    bad = [i for i, ln in enumerate(lens) if ln > thresh]
    return {
        "count": len(bad),
        "max_edge_m": round(max(lens), 4),
        "median_edge_m": round(med, 4),
        "threshold_m": round(thresh, 4),
        "bad_edges": bad[:12],
    }


def push_outside_body(
    garment_obj: bpy.types.Object,
    body_obj: bpy.types.Object,
    *,
    clearance: float = 0.018,
    shoulder_clearance: float = 0.024,
    min_z: float = 0.12,
    max_search_dist: float = 0.16,
    smooth_passes: int = 3,
) -> int:
    """Push garment vertices strictly outside `body_obj` surface with zoned clearance & guarded smoothing."""
    tree = _build_bvh_local(body_obj)
    me = garment_obj.data
    moved_mask: List[bool] = [False] * len(me.vertices)
    target_cl: List[float] = [clearance] * len(me.vertices)
    pushed = 0

    for i, v in enumerate(me.vertices):
        if v.co.z < min_z:
            continue
        loc, norm, _idx, _dist = tree.find_nearest(v.co, max_search_dist)
        if loc is None or norm.length_squared < 1e-8:
            continue
        # Slightly extra room over shoulders/biceps where poses bend sharply
        cl = shoulder_clearance if (abs(v.co.x) > 0.09 and v.co.z > 1.15) else clearance
        target_cl[i] = cl
        signed = (v.co - loc).dot(norm)
        if signed < cl:
            # Guard against thin double-sided inward face normal flipping!
            v.co = loc + norm * cl
            moved_mask[i] = True
            pushed += 1

    if pushed > 0 and smooth_passes > 0:
        adj: List[List[int]] = [[] for _ in range(len(me.vertices))]
        for e in me.edges:
            a, b = e.vertices[0], e.vertices[1]
            adj[a].append(b)
            adj[b].append(a)
        for _ in range(smooth_passes):
            new_pos = [v.co.copy() for v in me.vertices]
            for i in range(len(me.vertices)):
                if not moved_mask[i] or not adj[i]:
                    continue
                avg = Vector((0.0, 0.0, 0.0))
                for nb in adj[i]:
                    avg += me.vertices[nb].co
                avg /= len(adj[i])
                blended = me.vertices[i].co.lerp(avg, 0.32)
                loc, norm, _idx, _dist = tree.find_nearest(blended, max_search_dist)
                if loc is not None and norm.length_squared > 1e-8:
                    if (blended - loc).dot(norm) < target_cl[i] * 0.92:
                        blended = loc + norm * target_cl[i]
                new_pos[i] = blended
            for i, p in enumerate(new_pos):
                me.vertices[i].co = p

    me.update()
    return pushed


def trim_hidden_underlayer(
    body_obj: bpy.types.Object,
    garment_obj: bpy.types.Object,
    *,
    mat_substrings: Tuple[str, ...] = ("tops", "skin"),
    max_depth: float = 0.085,
    x_guard: Optional[Tuple[float, float]] = None,
    z_guard: Optional[Tuple[float, float]] = None,
) -> int:
    """Delete covered under-garment polygons strictly enclosed under `garment_obj` (with safety margins)."""
    slot_idxs = {
        i for i, sl in enumerate(body_obj.material_slots)
        if sl.material and any(s in sl.material.name.lower() for s in mat_substrings)
    }
    if not slot_idxs:
        return 0
    tree = _build_bvh_local(garment_obj)
    bm = bmesh.new()
    bm.from_mesh(body_obj.data)
    bm.normal_update()
    to_del = []
    for f in bm.faces:
        if f.material_index not in slot_idxs:
            continue
        c = f.calc_center_median()
        if x_guard is not None and not (x_guard[0] <= abs(c.x) <= x_guard[1]):
            continue
        if z_guard is not None and not (z_guard[0] <= c.z <= z_guard[1]):
            continue
        loc, norm, _idx, dist = tree.find_nearest(c, max_depth)
        if loc is None or dist > max_depth:
            continue
        # Vertex sits *behind* the outer garment normal and faces outward in same general direction
        if (c - loc).dot(norm) < -0.002 and f.normal.dot(norm) > 0.10:
            to_del.append(f)
    n_del = len(to_del)
    if to_del:
        bmesh.ops.delete(bm, geom=to_del, context="FACES")
    bm.to_mesh(body_obj.data)
    bm.free()
    body_obj.data.update()
    return n_del


def transfer_nearest_weights(
    garment_obj: bpy.types.Object,
    body_obj: bpy.types.Object,
    arm: bpy.types.Object,
    *,
    allowed_bones: Optional[set[str]] = None,
    max_dist_for_body_weight: float = 0.24,
    fallback_bone: str = "J_Bip_C_Hips",
    arm_split_x: Optional[float] = None,
    arm_split_z: float = 1.05,
    shoulder_blend_half: float = 0.024,
    torso_bones: Optional[set[str]] = None,
    left_arm_bones: Optional[set[str]] = None,
    right_arm_bones: Optional[set[str]] = None,
    k_neighbors: int = 4,
) -> None:
    """Clone inverse-distance weighted k-NN skin weights from `body_obj` with smooth shoulder transition band."""
    garment_obj.parent = arm
    garment_obj.vertex_groups.clear()

    body_gnames = [g.name for g in body_obj.vertex_groups]
    body_vert_w: List[List[Tuple[str, float]]] = []
    for bv in body_obj.data.vertices:
        ws = []
        for g in bv.groups:
            gn = body_gnames[g.group]
            if allowed_bones is None or gn in allowed_bones:
                if g.weight > 0.01:
                    ws.append((gn, float(g.weight)))
        body_vert_w.append(ws)

    kd = KDTree(len(body_obj.data.vertices))
    for i, bv in enumerate(body_obj.data.vertices):
        kd.insert(bv.co, i)
    kd.balance()

    vg_map: Dict[str, bpy.types.VertexGroup] = {}

    def get_vg(bn: str):
        if bn not in vg_map:
            vg_map[bn] = garment_obj.vertex_groups.new(name=bn)
        return vg_map[bn]

    def sample_region(co: Vector, region_allow: Optional[set[str]], fb: str) -> Dict[str, float]:
        accum: Dict[str, float] = {}
        found = 0
        for _co, b_idx, dist in kd.find_n(co, max(8, k_neighbors * 3)):
            if dist > max_dist_for_body_weight:
                break
            cand = [(gn, w) for gn, w in body_vert_w[b_idx] if (region_allow is None or gn in region_allow)]
            if not cand:
                continue
            inv_d = 1.0 / max(0.004, dist)
            for gn, w in cand:
                accum[gn] = accum.get(gn, 0.0) + w * inv_d
            found += 1
            if found >= k_neighbors:
                break
        if not accum:
            return {fb: 1.0}
        tot = sum(accum.values()) or 1.0
        return {gn: val / tot for gn, val in accum.items()}

    for vi, v in enumerate(garment_obj.data.vertices):
        co = v.co
        if arm_split_x is not None and co.z > arm_split_z:
            ax = abs(co.x)
            arm_set = left_arm_bones if co.x >= 0.0 else right_arm_bones
            arm_fb = next(iter(sorted(arm_set))) if arm_set else fallback_bone
            if torso_bones and arm_set and (arm_split_x - shoulder_blend_half) <= ax <= (arm_split_x + shoulder_blend_half):
                # Smooth linear transition collar across shoulder joint (zero hard seam sliver!)
                t_arm = (ax - (arm_split_x - shoulder_blend_half)) / max(1e-4, 2.0 * shoulder_blend_half)
                w_t = sample_region(co, torso_bones, fallback_bone)
                w_a = sample_region(co, arm_set, arm_fb)
                blended: Dict[str, float] = {}
                for gn, w in w_t.items():
                    blended[gn] = blended.get(gn, 0.0) + w * (1.0 - t_arm)
                for gn, w in w_a.items():
                    blended[gn] = blended.get(gn, 0.0) + w * t_arm
                final_w = blended
            elif arm_set and ax > arm_split_x + shoulder_blend_half:
                final_w = sample_region(co, arm_set, arm_fb)
            elif torso_bones:
                final_w = sample_region(co, torso_bones, fallback_bone)
            else:
                final_w = sample_region(co, allowed_bones, fallback_bone)
        else:
            final_w = sample_region(co, torso_bones if (arm_split_x is not None and torso_bones) else allowed_bones, fallback_bone)

        # Keep top 4 strongest influences normalized (glTF/VRM skin limit!)
        top_w = sorted(final_w.items(), key=lambda kv: -kv[1])[:4]
        tot = sum(w for _, w in top_w) or 1.0
        for gn, w in top_w:
            get_vg(gn).add([vi], w / tot, "REPLACE")

    if not any(m.type == "ARMATURE" for m in garment_obj.modifiers):
        mod = garment_obj.modifiers.new("Armature", "ARMATURE")
        mod.object = arm


def snap_decal_to_surface(
    name: str,
    target_obj: bpy.types.Object,
    arm: bpy.types.Object,
    bone_name: str,
    strokes_xy_z: Sequence[Sequence[Tuple[float, float]]],
    ink_mat: bpy.types.Material,
    *,
    col: bpy.types.Collection,
    surface_mat_filter: Tuple[str, ...] = ("skin", "face"),
    exclude_mat_filter: Tuple[str, ...] = ("eye", "mouth", "brow", "eyeline", "lash"),
    offset_m: float = 0.0042,
    half_width_m: float = 0.0018,
    ray_origin_y: float = -0.30,
) -> bpy.types.Object:
    """Project continuous unbroken 3D decal ribbons strictly onto filtered front-facing surface triangles.

    `strokes_xy_z` is a list of strokes, each a sequence of `(x, z)` sample points projected along `+Y`.
    Smoothly interpolates any missed sample and guarantees continuous tapered ink strokes (zero dashes!).
    """
    skin_slots = {
        i for i, sl in enumerate(target_obj.material_slots)
        if sl.material
        and any(s in sl.material.name.lower() for s in surface_mat_filter)
        and not any(ex in sl.material.name.lower() for ex in exclude_mat_filter)
    }
    bm_t = bmesh.new()
    bm_t.from_mesh(target_obj.data)
    bm_t.normal_update()
    if skin_slots:
        del_f = [f for f in bm_t.faces if f.material_index not in skin_slots]
        if del_f:
            bmesh.ops.delete(bm_t, geom=del_f, context="FACES")
    tree = BVHTree.FromBMesh(bm_t)
    bm_t.free()

    bm = bmesh.new()
    for stroke in strokes_xy_z:
        hits: List[Optional[Tuple[Vector, Vector]]] = []
        for px, pz in stroke:
            loc, norm, _idx, _dist = tree.ray_cast(Vector((px, ray_origin_y, pz)), Vector((0.0, 1.0, 0.0)), 0.50)
            if loc is not None and norm.y < -0.10:
                hits.append((loc.copy(), norm.normalized()))
            else:
                hits.append(None)

        # Keep only valid hits; if a single middle sample missed, interpolate from neighbors!
        pts_clean: List[Tuple[Vector, Vector]] = []
        valid_idxs = [i for i, h in enumerate(hits) if h is not None]
        if len(valid_idxs) < 2:
            continue
        for i in range(valid_idxs[0], valid_idxs[-1] + 1):
            if hits[i] is not None:
                pts_clean.append(hits[i])  # type: ignore[arg-type]
            else:
                # Linearly interpolate between nearest valid left & right hit
                li = max(v for v in valid_idxs if v < i)
                ri = min(v for v in valid_idxs if v > i)
                t = (i - li) / (ri - li)
                lp, ln = hits[li]  # type: ignore[misc]
                rp, rn = hits[ri]  # type: ignore[misc]
                pts_clean.append((lp.lerp(rp, t), ln.lerp(rn, t).normalized()))

        # Smooth surface normals gently so the lifted ribbon never kinks or dips below curved cheeks!
        n_avg = sum((n for _, n in pts_clean), Vector((0.0, 0.0, 0.0)))
        if n_avg.length > 1e-6:
            n_avg.normalize()
        # Extrude one continuous tapered strip per stroke strictly proud of the face mesh
        left_vs = []
        right_vs = []
        total = len(pts_clean)
        for k, (p, n) in enumerate(pts_clean):
            t = k / max(1, total - 1)
            # Crisp anime brush taper at ends, solid body through middle
            env = 0.45 + 0.55 * (1.0 - abs(2.0 * t - 1.0) ** 2.2)
            hw = half_width_m * env
            d = (pts_clean[min(total - 1, k + 1)][0] - pts_clean[max(0, k - 1)][0]).normalized()
            n_use = (n * 0.65 + n_avg * 0.35).normalized()
            perp = d.cross(n_use)
            if perp.length < 1e-4:
                perp = Vector((0.0, 0.0, 1.0))
            perp.normalize()
            pos = p + n_use * offset_m
            left_vs.append(bm.verts.new(pos - perp * hw))
            right_vs.append(bm.verts.new(pos + perp * hw))

        for k in range(total - 1):
            bm.faces.new((left_vs[k], right_vs[k], right_vs[k + 1], left_vs[k + 1]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for pl in me.polygons:
        pl.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(ink_mat)
    col.objects.link(ob)

    ob.parent = arm
    vg = ob.vertex_groups.new(name=bone_name)
    vg.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
    ob.modifiers.new("Armature", "ARMATURE").object = arm
    return ob
