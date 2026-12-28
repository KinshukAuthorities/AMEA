"""AMEA Character Forge — Parametric JSON -> custom rigged .vrm anime character generator."""
from .dna_schema import DEFAULT_DNA, load_character_dna

def __getattr__(name: str):
    if name == "build_custom_character":
        from .build_character import build_custom_character
        return build_custom_character
    if name in ("append_character_from_blend", "holster_weapon_to_back"):
        from . import reuse as _reuse
        return getattr(_reuse, name)
    raise AttributeError(name)

__all__ = [
    "DEFAULT_DNA",
    "load_character_dna",
    "build_custom_character",
    "append_character_from_blend",
    "holster_weapon_to_back",
]
