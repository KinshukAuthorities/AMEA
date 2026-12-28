"""AMEA Text-to-Motion Universal Animation Engine (powered by local MoMask 3D skeleton generation)."""
__all__ = [
    "DEFAULT_MOMASK_ROOT",
    "generate_motion_bvh",
    "is_momask_ready",
    "stitch_joint_sequences",
]


def __getattr__(name: str):
    if name in __all__:
        from . import text2motion as _m
        return getattr(_m, name)
    raise AttributeError(name)
