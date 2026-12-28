"""Parametric anime character builder: quad-topology body, Rigify-compatible rig & facial shape keys."""
from .physics_rig import attach_spring_bone_rig
from .rig_builder import apply_expression, apply_pose_preset, build_anime_character, load_pose_library

__all__ = [
    "build_anime_character",
    "attach_spring_bone_rig",
    "load_pose_library",
    "apply_pose_preset",
    "apply_expression",
]
