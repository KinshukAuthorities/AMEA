"""AMEA MotionBrain v5 — Studio Mocap + Inertialization + Foot-Lock IK + Anime Polish + Realism Critic."""
from .anime_polish import apply_canonical_to_blender, detect_foot_contacts, exaggerate_anime_motion, lock_foot_contacts
from .bvh_fk import CANON_JOINTS, CIDX, compute_bvh_fk, extract_canonical_motion, parse_bvh
from .composer import (
    compose_aerial_combo,
    compose_upper_lower_blend,
    extract_dynamic_roll_window,
    synthesize_wall_slide,
)
from .critic import audit_motion_realism
from .director import compile_scene_prompt
from .engine_v5 import ComposedSequence, MotionBrain
from .inertializer import inertialize_clips, warp_for_obstacles
from .mocap_bank import DEFAULT_BANK_ROOT, DEFAULT_INDEX_PATH, build_mocap_index, load_mocap_index, query_mocap
from .physics_motion import (
    procedural_acting,
    procedural_gait,
    procedural_jump,
    procedural_roll,
    procedural_slide,
    procedural_strike,
    synthesize_procedural_beat,
)
from .smart_camera import resolve_clear_camera

__all__ = [
    "CANON_JOINTS",
    "CIDX",
    "ComposedSequence",
    "DEFAULT_BANK_ROOT",
    "DEFAULT_INDEX_PATH",
    "MotionBrain",
    "apply_canonical_to_blender",
    "audit_motion_realism",
    "build_mocap_index",
    "compile_scene_prompt",
    "compose_aerial_combo",
    "compose_upper_lower_blend",
    "compute_bvh_fk",
    "detect_foot_contacts",
    "exaggerate_anime_motion",
    "extract_canonical_motion",
    "extract_dynamic_roll_window",
    "inertialize_clips",
    "load_mocap_index",
    "lock_foot_contacts",
    "parse_bvh",
    "procedural_acting",
    "procedural_gait",
    "procedural_jump",
    "procedural_roll",
    "procedural_slide",
    "procedural_strike",
    "query_mocap",
    "resolve_clear_camera",
    "synthesize_procedural_beat",
    "synthesize_wall_slide",
    "warp_for_obstacles",
]
