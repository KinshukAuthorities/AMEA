"""AMEA Studio v3 asset pipeline: real sculpted VRM/GLB/FBX characters + BVH mocap retargeting."""
from .character_loader import BONE_ALIASES, load_anime_character, read_vrm_metadata


def __getattr__(name: str):
    if name == "retarget_bvh_to_character":
        from .mocap_retarget import retarget_bvh_to_character
        return retarget_bvh_to_character
    raise AttributeError(name)


__all__ = ["BONE_ALIASES", "load_anime_character", "read_vrm_metadata", "retarget_bvh_to_character"]
