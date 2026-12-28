"""Procedural Sakuga anime VFX (lazy-loaded so pure-Python imports work outside Blender)."""

_EXPORTS = {
    "build_elemental_material": ("elemental_nodes", "build_elemental_material"),
    "build_elemental_effect": ("elemental_nodes", "build_elemental_effect"),
    "apply_velocity_smear": ("motion_smear", "apply_velocity_smear"),
    "create_impact_flash": ("impact_vfx", "create_impact_flash"),
    "create_radial_speed_lines": ("impact_vfx", "create_radial_speed_lines"),
    "add_camera_shake": ("impact_vfx", "add_camera_shake"),
    "key_visibility": ("keypose_fx", "key_visibility"),
    "spawn_ambient_embers": ("keypose_fx", "spawn_ambient_embers"),
    "spawn_clash_burst": ("keypose_fx", "spawn_clash_burst"),
    "spawn_weapon_trail": ("keypose_fx", "spawn_weapon_trail"),
}


def __getattr__(name: str):
    if name in _EXPORTS:
        import importlib

        mod_name, attr = _EXPORTS[name]
        mod = importlib.import_module(f".{mod_name}", __name__)
        return getattr(mod, attr)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = sorted(_EXPORTS)
