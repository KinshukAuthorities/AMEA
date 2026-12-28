"""Cinematography presets, third-person lagging chase camera & stepped anime timing (lazy-loaded)."""

_EXPORTS = {
    "create_cine_camera": ("cine_cam", "create_cine_camera"),
    "apply_camera_preset": ("cine_cam", "apply_camera_preset"),
    "build_third_person_chase_cam": ("chase_cam", "build_third_person_chase_cam"),
    "ANIME_SHOT_TYPES": ("anime_director", "ANIME_SHOT_TYPES"),
    "validate_shot_plan": ("anime_director", "validate_shot_plan"),
    "compute_shot_offset": ("anime_director", "compute_shot_offset"),
    "build_custom_camera_cuts": ("anime_director", "build_custom_camera_cuts"),
    "build_anime_shot_sequence": ("anime_director", "build_anime_shot_sequence"),
    "get_action_fcurves": ("timing_curves", "get_action_fcurves"),
    "set_character_stepped_timing": ("timing_curves", "set_character_stepped_timing"),
    "set_smooth_camera_timing": ("timing_curves", "set_smooth_camera_timing"),
}


def __getattr__(name: str):
    if name in _EXPORTS:
        import importlib

        mod_name, attr = _EXPORTS[name]
        return getattr(importlib.import_module(f".{mod_name}", __name__), attr)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = sorted(_EXPORTS)
