"""AMEA Studio v3 core utilities: GPU backend, Cycles/EEVEE setup, node builder, mesh/curve helpers."""
from __future__ import annotations

import math
from typing import Dict, Iterable, Optional, Sequence, Tuple
import bpy
import numpy as np


def rgb(hex_or_seq: str | Sequence[float]) -> Tuple[float, float, float, float]:
    """Convert sRGB hex string ('#ff7a18' or 'ff7a18') or 0..1 sRGB tuple into linear RGBA."""
    if isinstance(hex_or_seq, str):
        h = hex_or_seq.strip().lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    else:
        vals = list(hex_or_seq)
        c = [float(vals[0]), float(vals[1]), float(vals[2])]
        if len(vals) >= 4:
            a = float(vals[3])
            lin = tuple((x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c)
            return (*lin, a)
    lin = tuple((x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c)
    return (*lin, 1.0)


def linear_rgba(color: Sequence[float], alpha: float = 1.0) -> Tuple[float, float, float, float]:
    """Pass through already-linear RGB/RGBA tuples cleanly."""
    vals = list(color)
    return (float(vals[0]), float(vals[1]), float(vals[2]), float(vals[3]) if len(vals) >= 4 else float(alpha))


def configure_gpu() -> str:
    """Enable best available Cycles GPU backend (OPTIX -> CUDA -> METAL -> HIP -> CPU)."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA", "METAL", "HIP"):
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
            matched = [d for d in prefs.devices if d.type == backend]
            if matched:
                for d in prefs.devices:
                    d.use = (d.type == backend)
                return backend
        except Exception:
            continue
    return "CPU"


def reset_scene() -> str:
    """Start from a clean empty Blender scene with optimal GPU configured."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return configure_gpu()


def setup_render(
    scene: bpy.types.Scene,
    *,
    engine: str = "CYCLES",
    width: int = 1280,
    height: int = 720,
    fps: int = 24,
    samples: int = 48,
    percentage: int = 100,
    motion_blur: bool = True,
    shutter: float = 0.5,
    view_transform: str = "AgX",
    look: str = "AgX - Medium High Contrast",
    exposure: float = 0.0,
    max_bounces: int = 4,
    adaptive_threshold: float = 0.025,
) -> str:
    """Configure high-craft Cycles GPU or EEVEE rendering with safe Blender 5.2 defaults."""
    backend = "EEVEE"
    if engine.upper() == "CYCLES":
        backend = configure_gpu()
        scene.render.engine = "CYCLES"
        scene.cycles.device = "GPU" if backend != "CPU" else "CPU"
        scene.cycles.samples = int(samples)
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = float(adaptive_threshold)
        scene.cycles.use_denoising = True
        try:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
            scene.cycles.denoising_use_gpu = (backend != "CPU")
            scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
            scene.cycles.denoising_prefilter = "ACCURATE"
            scene.cycles.denoising_quality = "HIGH"
        except Exception:
            pass
        scene.cycles.max_bounces = int(max_bounces)
        scene.cycles.diffuse_bounces = min(2, int(max_bounces))
        scene.cycles.glossy_bounces = min(3, int(max_bounces))
        scene.cycles.transmission_bounces = min(4, int(max_bounces))
        scene.cycles.volume_bounces = 0
        scene.cycles.transparent_max_bounces = 24
        scene.cycles.caustics_reflective = False
        scene.cycles.caustics_refractive = False
        scene.cycles.blur_glossy = 0.55
        scene.cycles.sample_clamp_indirect = 6.0
        scene.cycles.sample_clamp_direct = 0.0
        scene.cycles.use_animated_seed = True
        scene.cycles.filter_width = 1.4
        if hasattr(scene, "cycles_curves"):
            scene.cycles_curves.shape = "RIBBONS"
            scene.cycles_curves.subdivisions = 2
        scene.render.use_persistent_data = True
    else:
        scene.render.engine = "BLENDER_EEVEE"
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = int(samples)
        if hasattr(scene.eevee, "use_raytracing"):
            scene.eevee.use_raytracing = True

    scene.render.resolution_x = int(width)
    scene.render.resolution_y = int(height)
    scene.render.resolution_percentage = int(percentage)
    scene.render.fps = int(fps)
    scene.render.use_motion_blur = bool(motion_blur)
    scene.render.motion_blur_shutter = float(shutter)
    scene.render.film_transparent = False
    scene.view_settings.view_transform = view_transform
    try:
        scene.view_settings.look = look
    except Exception:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = float(exposure)
    return backend


def get_or_create_collection(name: str, parent: Optional[bpy.types.Collection] = None) -> bpy.types.Collection:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(col)
    return col


def make_empty(name: str, loc: Sequence[float] = (0.0, 0.0, 0.0), parent: Optional[bpy.types.Object] = None,
               col: Optional[bpy.types.Collection] = None, size: float = 0.05) -> bpy.types.Object:
    e = bpy.data.objects.new(name, None)
    e.empty_display_size = size
    (col or bpy.context.scene.collection).objects.link(e)
    if parent is not None:
        e.parent = parent
    e.location = tuple(float(v) for v in loc)
    return e


def mesh_obj(
    name: str,
    verts: np.ndarray | Sequence[Sequence[float]],
    faces: np.ndarray | Sequence[Sequence[int]],
    uv: Optional[np.ndarray] = None,
    *,
    smooth: bool = True,
    coll: Optional[bpy.types.Collection] = None,
    mats: Iterable[bpy.types.Material] = (),
) -> bpy.types.Object:
    """Fast NumPy foreach_set mesh constructor with clean UVs & smooth shading."""
    me = bpy.data.meshes.new(name)
    V = np.asarray(verts, np.float32)
    F = np.asarray(faces, np.int32)
    k = F.shape[1]
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.ravel())
    me.loops.add(F.size)
    me.loops.foreach_set("vertex_index", F.ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", np.arange(0, F.size, k, dtype=np.int32))
    me.update(calc_edges=True)
    if uv is not None:
        uvl = me.uv_layers.new(name="UVMap")
        uvl.uv.foreach_set("vector", np.asarray(uv, np.float32).reshape(-1, 2).ravel())
    if smooth:
        me.polygons.foreach_set("use_smooth", np.ones(len(F), bool))
    me.validate()
    ob = bpy.data.objects.new(name, me)
    (coll or bpy.context.scene.collection).objects.link(ob)
    for m in mats:
        if m is not None:
            me.materials.append(m)
    return ob


def lathe_obj(
    name: str,
    profile_rz: Sequence[Tuple[float, float]],
    *,
    segments: int = 64,
    mat: Optional[bpy.types.Material] = None,
    coll: Optional[bpy.types.Collection] = None,
    subsurf: int = 1,
) -> bpy.types.Object:
    """Revolve an (r, z) silhouette profile around the Z axis with smooth quads."""
    n_p = len(profile_rz)
    V = np.array([
        (r * math.cos(a), r * math.sin(a), z)
        for a in np.linspace(0.0, 2.0 * math.pi, segments, endpoint=False)
        for (r, z) in profile_rz
    ], dtype=np.float32)
    F = np.array([
        (i * n_p + j, ((i + 1) % segments) * n_p + j, ((i + 1) % segments) * n_p + j + 1, i * n_p + j + 1)
        for i in range(segments)
        for j in range(n_p - 1)
    ], dtype=np.int32)
    ob = mesh_obj(name, V, F, smooth=True, coll=coll, mats=[mat] if mat else ())
    if subsurf > 0:
        s = ob.modifiers.new("Subsurf", "SUBSURF")
        s.levels = 1
        s.render_levels = subsurf
    return ob


def tube_obj(
    name: str,
    points: Sequence[Sequence[float]],
    radius: float,
    *,
    mat: Optional[bpy.types.Material] = None,
    parent: Optional[bpy.types.Object] = None,
    coll: Optional[bpy.types.Collection] = None,
    closed: bool = False,
    bevel_res: int = 5,
    spline_type: str = "POLY",
    radii: Optional[Sequence[float]] = None,
) -> bpy.types.Object:
    """Create a smooth rounded 3D curve tube with optional per-point tapering."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = float(radius)
    cu.bevel_resolution = int(bevel_res)
    cu.use_fill_caps = True
    sp = cu.splines.new(spline_type)
    if spline_type == "BEZIER":
        sp.bezier_points.add(max(0, len(points) - 1))
        for i, p in enumerate(points):
            bp = sp.bezier_points[i]
            bp.co = (float(p[0]), float(p[1]), float(p[2]))
            bp.handle_left_type = "AUTO"
            bp.handle_right_type = "AUTO"
            if radii is not None and i < len(radii):
                bp.radius = float(radii[i])
    else:
        sp.points.add(max(0, len(points) - 1))
        for i, p in enumerate(points):
            sp.points[i].co = (float(p[0]), float(p[1]), float(p[2]), 1.0)
            if radii is not None and i < len(radii):
                sp.points[i].radius = float(radii[i])
    sp.use_cyclic_u = bool(closed)
    ob = bpy.data.objects.new(name, cu)
    (coll or bpy.context.scene.collection).objects.link(ob)
    if parent is not None:
        ob.parent = parent
    if mat is not None:
        cu.materials.append(mat)
    return ob


def bevel_box(
    name: str,
    size: Sequence[float],
    loc: Sequence[float],
    *,
    mat: Optional[bpy.types.Material] = None,
    parent: Optional[bpy.types.Object] = None,
    coll: Optional[bpy.types.Collection] = None,
    bevel: float = 0.015,
    segments: int = 3,
    rot: Sequence[float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    """Create a smooth beveled studio box without relying on unstable ops context."""
    import bmesh
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= float(size[0])
        v.co.y *= float(size[1])
        v.co.z *= float(size[2])
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=float(bevel), segments=int(segments), affect="EDGES", clamp_overlap=True)
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.location = tuple(float(x) for x in loc)
    ob.rotation_euler = tuple(float(x) for x in rot)
    (coll or bpy.context.scene.collection).objects.link(ob)
    if parent is not None:
        ob.parent = parent
    if mat is not None:
        me.materials.append(mat)
    return ob


def point_attr(me: bpy.types.Mesh, name: str, arr: np.ndarray, typ: str = "FLOAT") -> None:
    a = me.attributes.get(name) or me.attributes.new(name, typ, "POINT")
    arr = np.asarray(arr, np.float32)
    if typ == "FLOAT":
        a.data.foreach_set("value", arr.ravel())
    elif typ == "FLOAT_COLOR":
        a.data.foreach_set("color", arr.ravel())
    else:
        a.data.foreach_set("vector", arr.ravel())


class NT:
    """Concise fluent shader/geometry/compositor node-tree builder for Blender 5.2+."""

    def __init__(self, tree: bpy.types.NodeTree):
        self.t = tree

    def n(self, typ: str, _props: Optional[Dict[str, object]] = None, **inputs):
        nd = self.t.nodes.new(typ)
        for k, v in (_props or {}).items():
            setattr(nd, k, v)
        for k, v in inputs.items():
            self.set(nd, k.replace("_", " "), v)
        return nd

    def set(self, nd, key: int | str, v) -> None:
        sock = None
        if isinstance(key, int):
            sock = nd.inputs[key]
        else:
            for s in nd.inputs:
                if s.name == key and s.enabled:
                    sock = s
                    break
            if sock is None:
                sock = nd.inputs[key]
        if hasattr(v, "links") or isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, sock)
        elif isinstance(v, bpy.types.Node):
            self.t.links.new(v.outputs[0], sock)
        else:
            sock.default_value = v

    def link(self, a, b) -> None:
        if isinstance(a, bpy.types.Node):
            a = a.outputs[0]
        self.t.links.new(a, b)

    def math(self, op: str, a, b=None, c=None, clamp: bool = False):
        nd = self.t.nodes.new("ShaderNodeMath")
        nd.operation = op
        nd.use_clamp = clamp
        for i, v in enumerate((a, b, c)):
            if v is not None:
                self.set(nd, i, v)
        return nd.outputs[0]

    def vmath(self, op: str, a, b=None, scale=None):
        nd = self.t.nodes.new("ShaderNodeVectorMath")
        nd.operation = op
        self.set(nd, 0, a)
        if b is not None:
            self.set(nd, 1, b)
        if scale is not None:
            self.set(nd, 3, scale)
        return nd.outputs["Value"] if op in ("LENGTH", "DOT_PRODUCT", "DISTANCE") else nd.outputs[0]

    def maprange(self, v, a: float, b: float, c: float = 0.0, d: float = 1.0, smooth: bool = True):
        nd = self.t.nodes.new("ShaderNodeMapRange")
        nd.interpolation_type = "SMOOTHSTEP" if smooth else "LINEAR"
        for i, x in enumerate((v, a, b, c, d)):
            self.set(nd, i, x)
        return nd.outputs[0]

    def mix(self, f, a, b, blend: str = "MIX", clamp: bool = False):
        nd = self.t.nodes.new("ShaderNodeMix")
        nd.data_type = "RGBA"
        nd.blend_type = blend
        nd.clamp_result = clamp
        self.set(nd, 0, f)
        self.set(nd, 6, a)
        self.set(nd, 7, b)
        return nd.outputs[2]

    def noise(self, vec, scale: float = 5.0, detail: float = 4.0, rough: float = 0.5, dim: str = "3D", dist: float = 0.0):
        nd = self.t.nodes.new("ShaderNodeTexNoise")
        nd.noise_dimensions = dim
        if vec is not None:
            self.set(nd, "Vector", vec)
        nd.inputs["Scale"].default_value = scale
        nd.inputs["Detail"].default_value = detail
        nd.inputs["Roughness"].default_value = rough
        nd.inputs["Distortion"].default_value = dist
        return nd

    def voronoi(self, vec, scale: float = 20.0, feature: str = "F1"):
        nd = self.t.nodes.new("ShaderNodeTexVoronoi")
        nd.feature = feature
        if vec is not None:
            self.set(nd, "Vector", vec)
        nd.inputs["Scale"].default_value = scale
        return nd

    def bump(self, height, distance: float = 0.001, strength: float = 1.0, normal=None):
        nd = self.t.nodes.new("ShaderNodeBump")
        nd.inputs["Strength"].default_value = strength
        nd.inputs["Distance"].default_value = distance
        self.set(nd, "Height", height)
        if normal is not None:
            self.set(nd, "Normal", normal)
        return nd.outputs["Normal"]

    def ramp(self, f, stops: Sequence[Tuple[float, Sequence[float]]], interp: str = "LINEAR"):
        nd = self.t.nodes.new("ShaderNodeValToRGB")
        nd.color_ramp.interpolation = interp
        self.set(nd, 0, f)
        el = nd.color_ramp.elements
        while len(el) < len(stops):
            el.new(0.5)
        for e, (pos, col) in zip(el, stops):
            e.position = pos
            c = tuple(float(x) for x in col)
            e.color = c if len(c) == 4 else (*c, 1.0)
        return nd.outputs[0]


def new_mat(name: str, replace: bool = True) -> Tuple[bpy.types.Material, NT]:
    existing = bpy.data.materials.get(name)
    if existing is not None and replace:
        m = existing
    elif existing is not None:
        return existing, NT(existing.node_tree)
    else:
        m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes.clear()
    return m, NT(m.node_tree)
