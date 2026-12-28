"""AMEA Studio v3 core package: lazy-imports bpy utilities so pure-NumPy sdf_geo & motion_clip run anywhere."""
from .motion_clip import Clip, bake, bake_euler_deg, bake_quat_list, limit_quat_rate, smooth_1d
from .sdf_geo import (
    fbm,
    perlin,
    quadsphere,
    ray_hit_sdf,
    ridged,
    sd_cone_capsule,
    sd_ellipsoid,
    sd_grad,
    sd_rbox,
    sd_rcyl,
    sd_sphere,
    sd_torus,
    sdf_mesh,
    smax,
    smin,
    sstep,
    twisted_rope_mesh,
    unit,
)

_BPY_EXPORTS = {
    "NT",
    "bevel_box",
    "configure_gpu",
    "get_or_create_collection",
    "lathe_obj",
    "linear_rgba",
    "make_empty",
    "mesh_obj",
    "new_mat",
    "point_attr",
    "reset_scene",
    "rgb",
    "setup_render",
    "tube_obj",
}


def __getattr__(name: str):
    if name == "bootstrap_studio_scene":
        from .studio_defaults import bootstrap_studio_scene
        return bootstrap_studio_scene
    if name in _BPY_EXPORTS:
        from . import blender_utils as _bu
        return getattr(_bu, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = sorted(_BPY_EXPORTS | {
    "bootstrap_studio_scene",
    "Clip",
    "bake",
    "bake_euler_deg",
    "bake_quat_list",
    "fbm",
    "limit_quat_rate",
    "perlin",
    "quadsphere",
    "ray_hit_sdf",
    "ridged",
    "sd_cone_capsule",
    "sd_ellipsoid",
    "sd_grad",
    "sd_rbox",
    "sd_rcyl",
    "sd_sphere",
    "sd_torus",
    "sdf_mesh",
    "smax",
    "smin",
    "smooth_1d",
    "sstep",
    "twisted_rope_mesh",
    "unit",
})
