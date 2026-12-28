"""Fast pure-NumPy tests verifying analytical 2-bone IK, zero-slide gait, and Sakuga combat curves."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.animation import anime_snap_curve, kinetic_chain_strike, plan_grounded_gait, solve_two_bone_ik
from engine.qa import audit_foot_slip


class CoreAnimationTests(unittest.TestCase):
    def test_two_bone_ik_preserves_exact_limb_lengths(self) -> None:
        root = np.array([0.0, 0.0, 1.0])
        pole = np.array([0.0, -1.0, 0.0])
        for tgt in (
            np.array([0.0, -0.35, 0.25]),
            np.array([0.2, 0.1, 0.05]),
            np.array([0.0, -0.9, 1.8]),  # beyond max reach -> must clamp without stretching!
        ):
            mid, end = solve_two_bone_ik(root, tgt, 0.46, 0.44, pole)
            self.assertAlmostEqual(float(np.linalg.norm(mid - root)), 0.46, places=5)
            self.assertAlmostEqual(float(np.linalg.norm(end - mid)), 0.44, places=5)

    def test_walk_and_sprint_have_zero_stance_foot_slip(self) -> None:
        for mode in ("walk", "sprint"):
            g = plan_grounded_gait(mode=mode, steps=4, frames_per_step=10 if mode == "sprint" else 14)
            sl = audit_foot_slip(g["foot_L"][:, :2], g["planted_L"], max_slip_m_per_frame=1e-5)
            sr = audit_foot_slip(g["foot_R"][:, :2], g["planted_R"], max_slip_m_per_frame=1e-5)
            self.assertTrue(sl["passed"], f"{mode} L slip: {sl}")
            self.assertTrue(sr["passed"], f"{mode} R slip: {sr}")
            self.assertGreater(sl["stance_samples"], 5)
            # Feet never sink below floor Z=0!
            self.assertGreaterEqual(float(g["foot_L"][:, 2].min()), -1e-6)
            self.assertGreaterEqual(float(g["foot_R"][:, 2].min()), -1e-6)

    def test_anime_snap_curve_coils_snaps_and_holds_hitstop(self) -> None:
        frames = np.arange(1, 40, dtype=np.float64)
        c = anime_snap_curve(frames, f_start=5, f_coil=14, f_hit=16, f_hold_end=20, f_recover=34)
        self.assertLess(float(c[10]), -0.05)  # anticipation coils negative!
        self.assertGreater(float(c[15]), 0.95)  # explodes straight into hit!
        self.assertTrue(np.allclose(c[16:20], 1.0, atol=0.03))  # frozen hitstop vibration!

    def test_kinetic_chain_strike_hits_exact_target_point(self) -> None:
        frames = np.arange(1, 40, dtype=np.float64)
        impact = np.array([0.85, 0.0, 1.48])
        k = kinetic_chain_strike(
            frames, f_start=5, f_hit=15, hitstop_frames=4, recover_frames=10,
            stance_hip=np.array([0.0, 0.0, 1.38]), impact_world=impact, coil_offset=np.array([-0.35, 0.1, -0.1]),
        )
        # At impact frame 15 (index 14), limb target MUST be within millimeters of exact impact point!
        self.assertLess(float(np.linalg.norm(k["limb_target"][14] - impact)), 0.05)
        self.assertEqual(int(k["hitstop_mask"].sum()), 5)


if __name__ == "__main__":
    unittest.main()
