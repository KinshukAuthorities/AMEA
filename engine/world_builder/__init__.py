"""Procedural world & prop factory (lazy-loaded so pure-Python helpers work outside Blender)."""

_EXPORTS = {
    "build_anime_cityscape": ("env_architect", "build_anime_cityscape"),
    "build_ghibli_tree": ("env_architect", "build_ghibli_tree"),
    "build_shinkai_sky": ("sky_dome", "build_shinkai_sky"),
    "build_hair_lock": ("kitbash_factory", "build_hair_lock"),
    "build_parametric_blade": ("kitbash_factory", "build_parametric_blade"),
    "svg_paths_to_grease_pencil": ("kitbash_factory", "svg_paths_to_grease_pencil"),
    "build_rooftop_building": ("open_world", "build_rooftop_building"),
    "build_city_canyon": ("open_world", "build_city_canyon"),
    "build_dynamic_rope": ("open_world", "build_dynamic_rope"),
    "bake_dynamic_rope": ("open_world", "bake_dynamic_rope"),
}


def __getattr__(name: str):
    if name in _EXPORTS:
        import importlib

        mod_name, attr = _EXPORTS[name]
        return getattr(importlib.import_module(f".{mod_name}", __name__), attr)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = sorted(_EXPORTS)
