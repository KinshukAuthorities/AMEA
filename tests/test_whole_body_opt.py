"""Verify zero-preset differentiable whole-body physics optimizer on 3 Earth-gravity non-preset scenarios."""
from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.motion_lang.physics import BoxSDF
from engine.physics_opt import ComGoal, ContactConstraint, ReachGoal, solve_whole_body_physics


class WholeBodyOptTests(unittest.TestCase):
    def _assert_physics_clean(self, name: str, seq: np.ndarray, diag: dict, *, check_flight_grav: bool = True) -> None:
        self.assertTrue(np.all(np.isfinite(seq)), name)
        self.assertLess(diag["max_bone_stretch_pct"], 0.01, f"{name}: bone stretch {diag}")
        self.assertGreaterEqual(diag["min_z_m"], 0.015, f"{name}: floor clip {diag}")
        self.assertLess(diag["max_contact_slip_m"], 0.05, f"{name}: contact slip {diag}")
        self.assertLess(diag["max_reach_err_m"], 0.08, f"{name}: reach err {diag}")
        self.assertLessEqual(diag["max_box_pen_m"], 0.01, f"{name}: box pen {diag}")
        self.assertEqual(diag["backward_knee_frames"], 0, f"{name}: backward knee {diag}")
        if check_flight_grav and "mean_flight_grav_err_mps2" in diag:
            self.assertLess(diag["mean_flight_grav_err_mps2"], 3.0, f"{name}: flight gravity {diag}")

    def test_arbitrary_aerial_kick_over_box(self) -> None:
        """NO move preset! Earth-gravity flight window (f=15..32, 0.75s -> Δz~0.69m) clearing a BoxSDF + mid-air kick."""
        box = BoxSDF("Block", (0.55, 0.0, 0.35), (0.58, 1.1, 0.70), "vault_box")
        t0 = time.monotonic()
        seq, diag = solve_whole_body_physics(
            46,
            fps=24.0,
            start_xy=(-0.25, 0.0),
            facing_x=1.0,
            contacts=[
                ContactConstraint("foot_L", 1, 13, (-0.25, 0.12, 0.06)),
                ContactConstraint("foot_R", 1, 13, (-0.15, -0.12, 0.06)),
                ContactConstraint("foot_L", 32, 46, (1.28, 0.12, 0.06)),
                ContactConstraint("foot_R", 32, 46, (1.42, -0.12, 0.06)),
            ],
            reaches=[
                ReachGoal("foot_R", 23, (1.02, -0.06, 1.50), vel=(2.8, 0.0, 0.2), weight=160.0),
            ],
            com_goals=[
                ComGoal(1, (-0.20, 0.0, 0.88)),
                ComGoal(13, (0.00, 0.0, 0.82)),
                ComGoal(23, (0.55, 0.0, 1.52)),
                ComGoal(32, (1.30, 0.0, 0.84)),
                ComGoal(44, (1.35, 0.0, 0.88)),
            ],
            obstacles=[box],
            steps=700,
        )
        dt = time.monotonic() - t0
        print(f"\n[SCENARIO 1: Aerial Kick Over Box] {dt:.2f}s  diag={json.dumps(diag)}")
        self.assertEqual(seq.shape, (46, 21, 3))
        self._assert_physics_clean("aerial_kick_over_box", seq, diag, check_flight_grav=True)

    def test_one_hand_brace_low_sweep(self) -> None:
        """NO move preset! Left hand + left foot pinned low on ground, right foot whips forward."""
        t0 = time.monotonic()
        seq, diag = solve_whole_body_physics(
            36,
            fps=24.0,
            start_xy=(0.0, 0.0),
            facing_x=1.0,
            contacts=[
                ContactConstraint("foot_L", 1, 36, (-0.18, 0.16, 0.06)),
                ContactConstraint("hand_L", 10, 28, (-0.32, 0.24, 0.07)),
                ContactConstraint("foot_R", 1, 6, (0.12, -0.14, 0.06)),
                ContactConstraint("foot_R", 30, 36, (0.15, -0.16, 0.06)),
            ],
            reaches=[
                ReachGoal("foot_R", 18, (0.78, -0.05, 0.18), vel=(2.0, 1.2, 0.0), weight=150.0),
            ],
            com_goals=[
                ComGoal(18, (-0.08, 0.08, 0.56)),
            ],
            steps=480,
        )
        dt = time.monotonic() - t0
        print(f"\n[SCENARIO 2: One-Hand Low Sweep] {dt:.2f}s  diag={json.dumps(diag)}")
        self.assertEqual(seq.shape, (36, 21, 3))
        self._assert_physics_clean("one_hand_low_sweep", seq, diag, check_flight_grav=False)

    def test_backward_recoil_stagger_catch(self) -> None:
        """NO move preset! Grounded knockback step (always >=1 support foot near earth contact)."""
        t0 = time.monotonic()
        seq, diag = solve_whole_body_physics(
            42,
            fps=24.0,
            start_xy=(0.0, 0.0),
            facing_x=1.0,
            contacts=[
                ContactConstraint("foot_L", 1, 14, (-0.05, 0.12, 0.06)),
                ContactConstraint("foot_R", 1, 21, (0.08, -0.12, 0.06)),  # pivot/push foot stays grounded during step!
                ContactConstraint("foot_L", 22, 42, (-0.68, 0.14, 0.06)),  # rear catch foot plants
                ContactConstraint("foot_R", 29, 42, (-0.18, -0.14, 0.06)),
            ],
            reaches=[
                ReachGoal("chest", 18, (-0.28, 0.0, 1.24), vel=(-3.2, 0.0, -0.2), weight=140.0),
            ],
            com_goals=[
                ComGoal(1, (0.0, 0.0, 0.90)),
                ComGoal(24, (-0.42, 0.0, 0.80)),
                ComGoal(40, (-0.44, 0.0, 0.88)),
            ],
            steps=480,
        )
        dt = time.monotonic() - t0
        print(f"\n[SCENARIO 3: Recoil Stagger Catch] {dt:.2f}s  diag={json.dumps(diag)}")
        self.assertEqual(seq.shape, (42, 21, 3))
        self._assert_physics_clean("recoil_stagger_catch", seq, diag, check_flight_grav=False)


if __name__ == "__main__":
    unittest.main()
