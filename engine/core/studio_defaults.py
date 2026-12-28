"""One-call AMEA Studio v3 default realism bootstrapper (Cycles GPU + OIDN + AgX + PBR + Post-FX).

Use this in BOTH `runner.py` AND custom production scripts so every scene automatically gets
real path-traced lighting, shadows, motion blur, depth haze, bloom, and optical grade defaults —
never flat EEVEE emission boxes unless explicitly requested.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

from .blender_utils import setup_render


def _hide_lights_from_camera(scene) -> None:
    for ob in scene.objects:
        if ob.type == "LIGHT" and hasattr(ob, "visible_camera"):
            ob.visible_camera = False


def bootstrap_studio_scene(
    scene,
    *,
    engine: str = "CYCLES",
    width: int = 1280,
    height: int = 720,
    fps: int = 24,
    samples: int = 24,
    motion_blur: bool = True,
    shutter: float = 0.38,
    view_transform: str = "AgX",
    look: str = "AgX - Medium High Contrast",
    exposure: float = -0.32,
    lighting_preset: str = "shinkai_twilight",
    target: Sequence[float] = (0.0, 0.0, 1.15),
    light_scale: float = 1.08,
    sun_elevation_deg: float = 14.0,
    sun_azimuth_deg: float = -30.0,
    zenith_color: Sequence[float] = (0.025, 0.04, 0.16),
    horizon_color: Sequence[float] = (0.86, 0.28, 0.24),
    enable_compositor: bool = True,
    bloom_strength: float = 0.24,
    chromatic_aberration: float = 0.0025,
    mist_strength: float = 0.16,
    enable_defocus: bool = False,
) -> Dict[str, Any]:
    """Configure a Blender scene with AMEA Studio v3 realism defaults in one deterministic call."""
    from engine.compositor.post_fx import build_compositor_pipeline
    from engine.lighting.studio_rigs import build_studio_lighting
    from engine.world_builder.sky_dome import build_shinkai_sky

    norm_engine = "CYCLES" if str(engine).upper() in ("CYCLES", "STUDIO", "DEFAULT") else "EEVEE"
    backend = setup_render(
        scene,
        engine=norm_engine,
        width=width,
        height=height,
        fps=fps,
        samples=samples,
        motion_blur=motion_blur,
        shutter=shutter,
        view_transform=view_transform,
        look=look,
        exposure=exposure,
    )

    sun_obj = None
    lights: Dict[str, Any] = {}
    if lighting_preset == "shinkai_twilight":
        sun_obj = build_shinkai_sky(
            scene,
            sun_elevation_deg=sun_elevation_deg,
            sun_azimuth_deg=sun_azimuth_deg,
            zenith_color=zenith_color,
            horizon_color=horizon_color,
        )
        # Add subtle warm/cool rim & fill Area lights on top of the sky dome (hidden from camera!)
        from engine.lighting.studio_rigs import _add_area
        from engine.core.blender_utils import get_or_create_collection
        from mathutils import Vector

        col = get_or_create_collection("Studio_Lighting", scene.collection)
        t = Vector(tuple(float(v) for v in target))
        s = float(light_scale)
        e = s * s
        lights["rim_cool"] = _add_area("KeyRim_Cool", t + Vector((2.6 * s, 2.4 * s, 3.8 * s)), t, 2.4 * s, 165 * e, "#7cc8ff", col, spread_deg=78)
        lights["fill_warm"] = _add_area("Fill_Warm", t + Vector((-2.8 * s, -2.4 * s, 1.9 * s)), t, 3.2 * s, 68 * e, "#ffd3a8", col, spread_deg=92)
        lights["sun"] = sun_obj
    else:
        lights = build_studio_lighting(scene, preset=lighting_preset, target=target, scale=light_scale)

    _hide_lights_from_camera(scene)

    if enable_compositor:
        build_compositor_pipeline(
            scene,
            view_transform=view_transform,
            look=look,
            exposure=exposure,
            bloom_strength=bloom_strength,
            chromatic_aberration=chromatic_aberration,
            mist_strength=mist_strength if lighting_preset == "shinkai_twilight" else 0.0,
            enable_defocus=enable_defocus,
        )

    return {
        "engine": scene.render.engine,
        "backend": backend,
        "view_transform": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
        "lighting_preset": lighting_preset,
        "compositor_enabled": bool(enable_compositor),
        "sun_obj": sun_obj,
        "lights": lights,
    }
