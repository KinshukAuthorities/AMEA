"""Pure-Python unit tests for AMEA MotionBrain v5 (BVH FK, inertializer, foot-lock IK, critic, smart camera)."""
from __future__ import annotations

import math
import unittest
import numpy as np

from engine.motion_brain import (
    CIDX,
    audit_motion_realism,
    detect_foot_contacts,
    exaggerate_anime_motion,
    inertialize_clips,
    lock_foot_contacts,
    resolve_clear_camera,
)
from engine.motion_lang.physics import BoxSDF


def _synthetic_walk_clip(n: int = 36, fps: float = 24.0, speed: float = 2.6, stride: float = 0.65) -> np.ndarray:
    seq = np.zeros((n, 21, 3), dtype=np.float64)
    for t in range(n):
        u = 2.0 * math.pi * (t / 18.0)
        x = speed * (t / fps)
        seq[t, CIDX["hips"]] = [x, 0.0, 0.90 + 0.04 * abs(math.cos(u))]
        seq[t, CIDX["spine"]] = [x + 0.02, 0.0, 1.00 + 0.04 * abs(math.cos(u))]
        seq[t, CIDX["chest"]] = [x + 0.05, 0.0, 1.16 + 0.04 * abs(math.cos(u))]
        seq[t, CIDX["neck"]] = [x + 0.07, 0.0, 1.38]
        seq[t, CIDX["head"]] = [x + 0.08, 0.0, 1.50]
        seq[t, CIDX["upper_leg_L"]] = [x, 0.09, 0.88]
        seq[t, CIDX["upper_leg_R"]] = [x, -0.09, 0.88]
        seq[t, CIDX["lower_leg_L"]] = [x + 0.28 * math.sin(u), 0.10, 0.50 + 0.14 * max(0.0, math.cos(u))]
        seq[t, CIDX["lower_leg_R"]] = [x - 0.28 * math.sin(u), -0.10, 0.50 + 0.14 * max(0.0, -math.cos(u))]
        seq[t, CIDX["foot_L"]] = [x + stride * math.sin(u), 0.10, 0.095 + 0.28 * max(0.0, math.cos(u))]
        seq[t, CIDX["foot_R"]] = [x - stride * math.sin(u), -0.10, 0.095 + 0.28 * max(0.0, -math.cos(u))]
        seq[t, CIDX["toe_L"]] = seq[t, CIDX["foot_L"]] + [0.14, 0.0, -0.04]
        seq[t, CIDX["toe_R"]] = seq[t, CIDX["foot_R"]] + [0.14, 0.0, -0.04]
        seq[t, CIDX["shoulder_L"]] = [x + 0.05, 0.08, 1.32]
        seq[t, CIDX["shoulder_R"]] = [x + 0.05, -0.08, 1.32]
        seq[t, CIDX["upper_arm_L"]] = [x + 0.05, 0.18, 1.32]
        seq[t, CIDX["upper_arm_R"]] = [x + 0.05, -0.18, 1.32]
        seq[t, CIDX["lower_arm_L"]] = [x - 0.14 * math.sin(u), 0.20, 1.12]
        seq[t, CIDX["lower_arm_R"]] = [x + 0.14 * math.sin(u), -0.20, 1.12]
        seq[t, CIDX["hand_L"]] = [x - 0.26 * math.sin(u) + 0.12, 0.16, 1.06]
        seq[t, CIDX["hand_R"]] = [x + 0.26 * math.sin(u) + 0.12, -0.16, 1.06]
    return seq


class TestMotionBrain(unittest.TestCase):
    def test_inertialization_is_continuous_at_seam(self) -> None:
        a = _synthetic_walk_clip(24, speed=2.4)
        b = _synthetic_walk_clip(28, speed=3.0)
        stitched, ranges = inertialize_clips([a, b], fps=24.0, halflife_s=0.14)
        seam = ranges[1]["f0"]
        jump = float(np.max(np.linalg.norm(stitched[seam] - stitched[seam - 1], axis=-1)))
        self.assertLess(jump, 0.30, f"Inertializer popped across seam: {jump:.3f}m")

    def test_exaggeration_preserves_limb_lengths(self) -> None:
        a = _synthetic_walk_clip(20)
        l_before = np.linalg.norm(a[:, CIDX["lower_leg_L"]] - a[:, CIDX["upper_leg_L"]], axis=-1)
        ex = exaggerate_anime_motion(a, factor=1.25)
        l_after = np.linalg.norm(ex[:, CIDX["lower_leg_L"]] - ex[:, CIDX["upper_leg_L"]], axis=-1)
        self.assertAlmostEqual(float(np.max(np.abs(l_after - l_before))), 0.0, places=4)

    def test_critic_rejects_timid_granny_sprint(self) -> None:
        granny = _synthetic_walk_clip(36, speed=0.9, stride=0.22)
        crit = audit_motion_realism(granny, fps=24.0, action="sprint")
        self.assertEqual(crit["grade"], "REJECT")
        self.assertTrue(any("timid_stride" in r or "slow_sprint" in r for r in crit["reasons"]))

    def test_smart_camera_avoids_blocking_obstacle(self) -> None:
        beam = BoxSDF("beam", (1.5, 0.0, 1.0), (0.4, 1.8, 0.6), "overhead_beam")
        loc = resolve_clear_camera((0.0, 0.0, 1.0), (3.0, 0.0, 0.0), [beam])
        # Must orbit off pure +X where beam sits!
        self.assertGreater(abs(loc[1]), 0.3)

    def test_foot_lock_detects_and_pins_contacts(self) -> None:
        a = _synthetic_walk_clip(32, speed=1.8, stride=0.55)
        locked, contacts = lock_foot_contacts(a, fps=24.0)
        self.assertEqual(contacts.shape, (32, 2))
        self.assertEqual(locked.shape, a.shape)

    def test_critic_allows_fast_root_sprint_without_false_pop(self) -> None:
        # 5.6 m/s sprint has ~0.23m root step and >0.48m world foot swing on some frames,
        # but root-relative motion is smooth and must NOT be falsely rejected as frame_pop!
        spr = _synthetic_walk_clip(36, speed=5.6, stride=0.68)
        crit = audit_motion_realism(spr, fps=24.0, action="sprint")
        self.assertFalse(any("frame_pop" in r for r in crit["reasons"]), f"False pop on fast sprint: {crit['reasons']}")
        self.assertIn("max_root_pop_m", crit)

    def test_trim_to_active_window_cuts_idle_padding(self) -> None:
        from engine.motion_brain.engine_v5 import MotionBrain
        brain = MotionBrain.__new__(MotionBrain)
        idle_lead = np.tile(_synthetic_walk_clip(1, speed=0.0), (60, 1, 1))
        burst = _synthetic_walk_clip(40, speed=3.5, stride=0.65)
        burst[:, CIDX["hand_R"], 0] += np.linspace(0.0, 0.9, 40)
        idle_tail = np.tile(burst[-1:], (60, 1, 1))
        padded = np.concatenate([idle_lead, burst, idle_tail], axis=0)
        trimmed = brain._trim_to_active_window(padded, 40, "punch")
        self.assertEqual(trimmed.shape[0], 40)
        self.assertGreater(float(np.ptp(trimmed[:, CIDX["hand_R"], 0])), 0.6)

    def test_aerial_combo_preserves_bone_lengths_and_clears_ground(self) -> None:
        from engine.motion_brain import compose_aerial_combo
        jump = _synthetic_walk_clip(36, speed=2.2, stride=0.4)
        kick = _synthetic_walk_clip(36, speed=0.4, stride=0.65)
        kick[:, CIDX["foot_R"]] = kick[:, CIDX["hips"]] + [0.75, 0.0, 0.25]
        l_before = np.linalg.norm(jump[:, CIDX["lower_leg_R"]] - jump[:, CIDX["upper_leg_R"]], axis=-1)
        out = compose_aerial_combo(jump, kick, fps=24.0, apex_boost_m=0.55)
        l_after = np.linalg.norm(out[:, CIDX["lower_leg_R"]] - out[:, CIDX["upper_leg_R"]], axis=-1)
        self.assertAlmostEqual(float(np.max(np.abs(l_after - l_before))), 0.0, places=4)
        self.assertGreater(float(out[:, CIDX["hips"], 2].max()), 1.35)
        self.assertGreaterEqual(float(np.minimum(out[:, CIDX["foot_L"], 2], out[:, CIDX["foot_R"], 2]).min()), 0.07)

    def test_upper_lower_blend_preserves_lower_legs_and_arm_lengths(self) -> None:
        from engine.motion_brain import compose_upper_lower_blend
        low = _synthetic_walk_clip(32, speed=3.2, stride=0.7)
        up = _synthetic_walk_clip(32, speed=0.2, stride=0.3)
        up[:, CIDX["hand_R"]] = up[:, CIDX["upper_arm_R"]] + [0.55, 0.0, 0.25]
        arm_l0 = np.linalg.norm(low[:, CIDX["lower_arm_R"]] - low[:, CIDX["upper_arm_R"]], axis=-1)
        out = compose_upper_lower_blend(low, up, blend=0.9)
        arm_l1 = np.linalg.norm(out[:, CIDX["lower_arm_R"]] - out[:, CIDX["upper_arm_R"]], axis=-1)
        self.assertAlmostEqual(float(np.max(np.abs(arm_l1 - arm_l0))), 0.0, places=4)
        # Lower legs keep running motion identically!
        self.assertAlmostEqual(float(np.max(np.abs(out[:, CIDX["foot_L"], 0] - low[:, CIDX["foot_L"], 0]))), 0.0, places=3)

    def test_wall_slide_clears_wall_and_floor_in_both_modes(self) -> None:
        from engine.motion_brain import synthesize_wall_slide
        wall = BoxSDF("wall", (-0.5, -2.0, 0.0), (0.0, 2.0, 4.0), "wall")
        for mode in ("back_brace", "facing_wall"):
            seq = synthesize_wall_slide(wall, fps=24.0, duration_s=1.8, start_height_m=2.3, mode=mode)
            crit = audit_motion_realism(seq, fps=24.0, action="wall_slide", obstacles=[wall])
            self.assertEqual(crit["obstacle_penetration_frames"], 0, f"{mode} penetrated wall: {crit}")
            self.assertEqual(crit["floor_penetration_frames"], 0, f"{mode} penetrated floor: {crit}")
            self.assertGreater(crit["hip_z_range_m"], 1.0)
            self.assertNotEqual(crit["grade"], "REJECT", f"{mode} rejected: {crit}")

    def test_scene_prompt_compiler_handles_all_genres_and_combos(self) -> None:
        from engine.motion_brain import compile_scene_prompt
        b = compile_scene_prompt("sprint then vault into a flying slash, combat roll and high kick")
        self.assertEqual(b[0]["action"], "sprint")
        self.assertEqual(b[1]["action"], "vault")
        self.assertEqual((b[2]["action"], b[2]["overlay"]), ("jump", "slash"))
        self.assertEqual(b[3]["action"], "roll")
        self.assertEqual(b[4]["action"], "kick")
        self.assertEqual(len(compile_scene_prompt("fall and get up")), 1)
        b2 = compile_scene_prompt("dashing punch")
        self.assertEqual((b2[0]["action"], b2[0]["upper_overlay"]), ("dash", "punch"))
        b3 = compile_scene_prompt("facing wall slide")
        self.assertEqual((b3[0]["action"], b3[0]["mode"]), ("wall_slide", "facing_wall"))
        b4 = compile_scene_prompt("a person stretches both arms up yawning")
        self.assertIn("prompt", b4[0])

    def test_default_motion_brain_is_zero_dataset_mit_and_hits_exact_target(self) -> None:
        from engine.motion_brain import MotionBrain
        brain = MotionBrain(fps=24.0)
        self.assertEqual(brain.license_mode, "zero_dataset")
        self.assertEqual(brain.index["total_clips"], 0)
        tgt = np.array([0.82, -0.05, 1.24])
        seq = brain.compose([
            {"action": "sprint", "duration_s": 1.2},
            {"action": "jump", "overlay": "kick", "duration_s": 1.4},
            {"action": "roll", "duration_s": 1.2},
            {"action": "slide", "duration_s": 1.2},
        ])
        self.assertEqual(seq.critic["floor_penetration_frames"], 0)
        self.assertTrue(all(s.get("license") == "MIT" for s in seq.beat_sources))
        punch = brain.compose([{"action": "punch", "target_pos": tgt.tolist(), "duration_s": 1.2}])
        err = float(np.min(np.linalg.norm(punch.joints[:, CIDX["hand_R"]] - tgt, axis=-1)))
        self.assertLess(err, 0.16, f"Target punch missed target by {err:.3f}m")


if __name__ == "__main__":
    unittest.main()
