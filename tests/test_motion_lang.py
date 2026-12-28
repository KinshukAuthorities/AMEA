"""Pure-Python unit tests for AMEA Motion Language (AML) physics, IK, self-collision & SDF guarantees."""
from __future__ import annotations

import math
import unittest
import numpy as np

from engine.motion_lang import (
    BodyDims,
    BoxSDF,
    JIDX,
    Phase,
    ballistic_height,
    compile_aml,
    pendulum_arm_target,
    separate_leg_pair,
    solve_two_bone_ik,
    zmp_lean_pitch,
)


class TestMotionLang(unittest.TestCase):
    def test_two_bone_ik_exact_lengths(self) -> None:
        root = np.array([0.0, 0.0, 1.0])
        tgt = np.array([0.25, 0.05, 0.55])
        mid, end = solve_two_bone_ik(root, tgt, 0.37, 0.39, np.array([0.6, 0.05, 0.8]))
        self.assertAlmostEqual(float(np.linalg.norm(mid - root)), 0.37, places=5)
        self.assertAlmostEqual(float(np.linalg.norm(end - mid)), 0.39, places=5)

    def test_separate_leg_pair_prevents_crossing(self) -> None:
        dims = BodyDims()
        hip_l = np.array([0.0, 0.08, 0.90])
        hip_r = np.array([0.0, -0.08, 0.90])
        # Deliberately cross right knee & foot straight through left thigh!
        kl, fl, kr, fr, fixed = separate_leg_pair(
            hip_l, np.array([0.3, 0.04, 0.55]), np.array([0.2, 0.03, 0.12]),
            hip_r, np.array([0.3, 0.05, 0.55]), np.array([0.2, 0.04, 0.12]),
            dims, lateral_axis=np.array([0.0, 1.0, 0.0]),
        )
        self.assertTrue(fixed)
        self.assertGreater(kl[1], kr[1])
        self.assertGreater(fl[1], fr[1])

    def test_pendulum_arm_never_air_punches(self) -> None:
        sh = np.zeros(3)
        el_fwd, ha_fwd = pendulum_arm_target(sh, 0.22, 0.215, 0.0, +1.0)
        el_back, ha_back = pendulum_arm_target(sh, 0.22, 0.215, math.pi, +1.0)
        # Forward peak elbow stays BELOW shoulder & hand stays compact near chest (not fully stretched jab!)
        self.assertLess(el_fwd[2], 0.0)
        self.assertLess(float(np.linalg.norm(ha_fwd - sh)), 0.35)
        self.assertGreater(ha_fwd[0], ha_back[0])

    def test_zmp_and_ballistic_physics(self) -> None:
        self.assertGreater(zmp_lean_pitch(5.0), 15.0)
        self.assertLess(zmp_lean_pitch(-6.0), -20.0)
        self.assertAlmostEqual(ballistic_height(0.0, 0.9, 0.9, 1.8), 0.9, places=5)
        self.assertAlmostEqual(ballistic_height(0.5, 0.9, 0.9, 1.8), 1.8, places=5)
        self.assertAlmostEqual(ballistic_height(1.0, 0.9, 0.9, 1.8), 0.9, places=5)

    def test_box_sdf_push_out(self) -> None:
        box = BoxSDF("beam", (1.0, 0.0, 1.1), (0.3, 1.5, 0.2), "overhead_beam")
        inside = np.array([1.0, 0.0, 1.05])
        pushed, hit = box.push_out(inside, 0.1)
        self.assertTrue(hit)
        self.assertGreaterEqual(box.signed_distance(pushed), 0.099)

    def test_full_parkour_combo_zero_penetrations(self) -> None:
        obstacles = [
            BoxSDF("SlideBeam", (3.6, 0.0, 1.18), (0.32, 1.70, 0.22), "overhead_beam"),
            BoxSDF("JumpBarrier", (6.1, 0.0, 0.26), (0.48, 1.60, 0.52), "vault_box"),
        ]
        phases = [
            Phase("sprint", 1.1, dist_m=2.8, hand_L="fist", hand_R="fist"),
            Phase("slide", 0.85, dist_m=2.0, side="L", hand_L="relax", hand_R="open"),
            Phase("jump", 1.05, dist_m=2.6, apex_m=0.98, hand_L="fist", hand_R="fist"),
            Phase("sprint", 0.85, dist_m=2.2, hand_L="fist", hand_R="fist"),
        ]
        motion = compile_aml(phases, obstacles=obstacles, fps=24.0)
        self.assertTrue(motion.qa["clean"], f"QA failed: {motion.qa}")
        self.assertEqual(motion.qa["leg_to_leg_penetration_frames"], 0)
        self.assertEqual(motion.qa["obstacle_penetration_frames"], 0)
        self.assertEqual(motion.qa["foot_below_floor_frames"], 0)
        self.assertEqual(motion.qa["head_below_hips_frames"], 0)
        self.assertLess(motion.qa["max_limb_length_err_m"], 0.015)


if __name__ == "__main__":
    unittest.main()
