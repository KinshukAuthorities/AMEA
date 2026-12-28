"""AMEA Motion Language (AML) — Physics-Constrained, Collision-Free Universal Animation Engine."""
from .physics import BoxSDF, ballistic_height, pendulum_arm_target, zmp_lean_pitch
from .skeleton import BodyDims, separate_leg_pair, solve_two_bone_ik
from .solver import CompiledMotion, JOINT_NAMES, JIDX, Phase, audit_compiled_motion, compile_aml

__all__ = [
    "BodyDims",
    "BoxSDF",
    "CompiledMotion",
    "JOINT_NAMES",
    "JIDX",
    "Phase",
    "audit_compiled_motion",
    "ballistic_height",
    "compile_aml",
    "pendulum_arm_target",
    "separate_leg_pair",
    "solve_two_bone_ik",
    "zmp_lean_pitch",
]
