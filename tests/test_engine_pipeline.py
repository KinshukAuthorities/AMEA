"""Verification tests for the AMEA v2 modular procedural anime engine (steps 1-10)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import runner
from engine.audio.sfx_synth import synth_event_wav


class EnginePipelineTests(unittest.TestCase):
    def test_schema_validates_demo_and_rejects_bad_input(self) -> None:
        demo = json.loads((ROOT / "examples" / "anime_demo_scene.json").read_text(encoding="utf-8"))
        self.assertEqual(runner.validate_scene_json(demo), [])

        bad = dict(demo)
        bad["schema_version"] = 99
        self.assertTrue(runner.validate_scene_json(bad))

        bad2 = json.loads(json.dumps(demo))
        bad2["camera"]["preset"] = "not_a_real_preset"
        self.assertTrue(runner.validate_scene_json(bad2))

    def test_poses_library_has_quaternions_and_phonemes(self) -> None:
        poses = json.loads((ROOT / "engine" / "characters" / "poses.json").read_text(encoding="utf-8"))
        for req in ("idle_ready", "combat_guard", "run_contact", "strike_slash", "lunge_thrust"):
            self.assertIn(req, poses["poses"])
            for q in poses["poses"][req].values():
                self.assertEqual(len(q), 4)
        for ph in ("A", "I", "U", "E", "O"):
            self.assertIn(ph, poses["expressions"])

    def test_offline_audio_synth_pure_stdlib(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for ev in ("whoosh", "impact", "footstep", "clang", "wind"):
                wp = synth_event_wav(ev, Path(td) / f"{ev}.wav", duration=0.25, seed=3)
                self.assertTrue(wp.is_file())
                with wave.open(str(wp), "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 1)
                    self.assertEqual(wf.getframerate(), 44100)
                    self.assertGreater(wf.getnframes(), 10000)

    def test_existing_amea_modules_still_present(self) -> None:
        self.assertTrue((ROOT / "tools" / "blender_2d.py").is_file())
        self.assertTrue((ROOT / "skills" / "amea" / "SKILL.md").is_file())

    def test_studio_realism_defaults_enforced(self) -> None:
        """Guard against silent regressions back to flat EEVEE / ShaderToRGB defaults."""
        runner_src = (ROOT / "runner.py").read_text(encoding="utf-8")
        self.assertIn("bootstrap_studio_scene", runner_src)
        self.assertNotIn('scene.render.engine = "BLENDER_EEVEE"', runner_src)
        self.assertIn('out_spec.get("engine", "CYCLES")', runner_src)
        self.assertIn('env_spec.get("render_style", "studio_pbr")', runner_src)

        critic_src = (ROOT / "engine" / "critic" / "render_check.py").read_text(encoding="utf-8")
        self.assertIn("prev_engine = scene.render.engine", critic_src)
        self.assertIn("scene.render.engine = prev_engine", critic_src)

        rigs_src = (ROOT / "engine" / "lighting" / "studio_rigs.py").read_text(encoding="utf-8")
        self.assertIn("ob.visible_camera = False", rigs_src)

        defaults_src = (ROOT / "engine" / "core" / "studio_defaults.py").read_text(encoding="utf-8")
        self.assertIn('engine: str = "CYCLES"', defaults_src)

        env_src = (ROOT / "engine" / "world_builder" / "env_architect.py").read_text(encoding="utf-8")
        self.assertIn('render_style: str = "studio_pbr"', env_src)
        self.assertIn("wet_concrete_mat", env_src)
        self.assertIn("botanical_leaf_mat", env_src)

        demo = json.loads((ROOT / "examples" / "anime_demo_scene.json").read_text(encoding="utf-8"))
        # Backwards compatible with existing JSONs + accepts explicit overrides
        self.assertEqual(runner.validate_scene_json(demo), [])
        custom = json.loads(json.dumps(demo))
        custom["environment"]["render_style"] = "studio_pbr"
        custom["environment"]["lighting_preset"] = "shinkai_twilight"
        custom["output"]["engine"] = "CYCLES"
        custom["output"]["finish_grade"] = True
        self.assertEqual(runner.validate_scene_json(custom), [])

        bad_eng = json.loads(json.dumps(demo))
        bad_eng["output"]["engine"] = "FLAT_SLOP"
        self.assertTrue(runner.validate_scene_json(bad_eng))

    def test_keypose_and_char_defaults(self) -> None:
        """Guard default fitted outfit, calibrated twilight studio defaults & pure-Python keypose helpers."""
        import numpy as np

        from engine.animation import keypose_rig
        from engine.char_forge.dna_schema import DEFAULT_DNA
        from engine.vfx import keypose_fx

        self.assertEqual(DEFAULT_DNA["outfit"]["style"], "shinobi_tracksuit")
        self.assertFalse(DEFAULT_DNA["outfit"]["hooded_trench_coat"])
        self.assertFalse(DEFAULT_DNA["cloth_physics"])

        defaults_src = (ROOT / "engine" / "core" / "studio_defaults.py").read_text(encoding="utf-8")
        self.assertIn("exposure: float = -0.32", defaults_src)
        self.assertIn("shutter: float = 0.38", defaults_src)

        for fn in (
            "measure_char_rig",
            "bake_keypose_character",
            "solve_hand_for_weapon",
            "segment_closest_dist",
            "bake_shape_key_curve",
            "hemisphere_quat_array",
            "unwrap_euler_deg",
        ):
            self.assertTrue(hasattr(keypose_rig, fn), fn)

        for fn in ("key_visibility", "spawn_clash_burst", "spawn_weapon_trail", "spawn_ambient_embers"):
            self.assertTrue(hasattr(keypose_fx, fn), fn)

        unwrapped = keypose_rig.unwrap_euler_deg(np.array([[0.0, 0.0, 175.0], [0.0, 0.0, -175.0]]))
        self.assertAlmostEqual(float(unwrapped[1, 2] - unwrapped[0, 2]), 10.0, places=4)

        class _FakeQuat:
            def __init__(self, w, x, y, z):
                self.w, self.x, self.y, self.z = w, x, y, z

            def copy(self):
                return _FakeQuat(self.w, self.x, self.y, self.z)

            def dot(self, o):
                return self.w * o.w + self.x * o.x + self.y * o.y + self.z * o.z

            def negate(self):
                self.w, self.x, self.y, self.z = -self.w, -self.x, -self.y, -self.z

        hq = keypose_rig.hemisphere_quat_array([_FakeQuat(1.0, 0.0, 0.0, 0.0), _FakeQuat(-0.99, 0.14, 0.0, 0.0)])
        self.assertGreater(float(hq[1, 0]), 0.0)

        class _FakeVec:
            def __init__(self, x, y, z):
                self.x, self.y, self.z = float(x), float(y), float(z)

            def __sub__(self, o):
                return _FakeVec(self.x - o.x, self.y - o.y, self.z - o.z)

            def __add__(self, o):
                return _FakeVec(self.x + o.x, self.y + o.y, self.z + o.z)

            def __mul__(self, s):
                return _FakeVec(self.x * s, self.y * s, self.z * s)

            def dot(self, o):
                return self.x * o.x + self.y * o.y + self.z * o.z

            @property
            def length(self):
                return (self.x * self.x + self.y * self.y + self.z * self.z) ** 0.5

        d, _, _ = keypose_rig.segment_closest_dist(
            _FakeVec(-1, 0, 0), _FakeVec(1, 0, 0),
            _FakeVec(0, -1, 0), _FakeVec(0, 1, 0),
        )
        self.assertAlmostEqual(d, 0.0, places=6)

    def test_open_world_chase_defaults(self) -> None:
        """Verify open-world city, dynamic rope, zero-slip sprint, chase cam & reuse modules are default exports."""
        import numpy as np

        from engine.animation import blend_sprint_into_track, sample_pendulum_swing, sample_sprint_segment
        from engine.camera import chase_cam
        from engine.char_forge import reuse
        from engine.world_builder import open_world

        f = np.arange(1, 41, dtype=np.float64)
        sp = sample_sprint_segment(f, 1, 37, 0.0, 0.0, 0.0, 12.0, z_roof=3.2, fz_off=0.08, half_stride_f=6.0)
        # During first half-stride (frames 1..6), L foot stays pinned cleanly at constant Y on roof Z!
        self.assertAlmostEqual(float(sp["fly"][0]), float(sp["fly"][4]), places=6)
        self.assertAlmostEqual(float(sp["flz"][0]), 3.28, places=6)
        self.assertGreater(float(np.max(sp["frz"])), 3.60)  # swing foot clears ground visibly!

        tr = {
            "rx": np.zeros_like(f), "rz": np.full_like(f, 0.8),
            "fl_x": np.zeros_like(f), "fl_y": np.zeros_like(f), "fl_z": np.zeros_like(f),
            "fr_x": np.zeros_like(f), "fr_y": np.zeros_like(f), "fr_z": np.zeros_like(f),
            "twist": np.zeros_like(f), "pitch": np.zeros_like(f),
            "lh_fwd": np.zeros_like(f), "rh_fwd": np.zeros_like(f),
            "lh_up": np.zeros_like(f), "rh_up": np.zeros_like(f),
        }
        blend_sprint_into_track(f, tr, sp, 1, 37)
        self.assertGreater(float(np.max(np.abs(tr["pitch"]))), 20.0)

        grip, hip, rlen = sample_pendulum_swing((0.0, 66.2, 14.9), 236.0, 214.0, 264.0, start_len=6.35, max_y=67.15)
        self.assertLessEqual(grip[1], 67.1501)
        self.assertLess(hip[2], grip[2])
        self.assertGreater(rlen, 2.0)

        for mod, names in (
            (open_world, ("build_rooftop_building", "build_city_canyon", "build_dynamic_rope", "bake_dynamic_rope")),
            (chase_cam, ("build_third_person_chase_cam",)),
            (reuse, ("append_character_from_blend", "holster_weapon_to_back")),
        ):
            for nm in names:
                self.assertTrue(hasattr(mod, nm), f"{mod.__name__}.{nm}")

        sky_src = (ROOT / "engine" / "world_builder" / "sky_dome.py").read_text(encoding="utf-8")
        self.assertIn("default_value = 0.85", sky_src)
        self.assertIn("depth = 140.0", sky_src)
        pbr_src = (ROOT / "engine" / "materials" / "pbr_library.py").read_text(encoding="utf-8")
        self.assertIn("def skyscraper_window_mat(", pbr_src)

    def test_anime_multi_angle_director(self) -> None:
        """Verify free-form custom camera cutter export and optional shorthand shot validation."""
        from engine.camera import ANIME_SHOT_TYPES, build_anime_shot_sequence, build_custom_camera_cuts, compute_shot_offset, validate_shot_plan

        self.assertTrue(callable(build_custom_camera_cuts))
        self.assertTrue(callable(build_anime_shot_sequence))
        for required in ("face_closeup", "front_hero", "back_chase", "side_track"):
            self.assertIn(required, ANIME_SHOT_TYPES)

        plan = [
            {"type": "establishing_wide", "f0": 1, "f1": 24},
            {"type": "face_closeup", "f0": 25, "f1": 40},
            {"type": "front_hero", "f0": 41, "f1": 60},
            {"type": "side_track", "f0": 61, "f1": 84},
            {"type": "back_chase", "f0": 85, "f1": 120},
        ]
        self.assertEqual(validate_shot_plan(plan, frame_end=120), [])
        self.assertTrue(validate_shot_plan([{"type": "locked_slop", "f0": 1, "f1": 10}]))

        # At yaw=0 (facing -Y), front_hero sits in front (-Y), back_chase sits behind (+Y), face_closeup is tight!
        c_front, _, lens_front, _ = compute_shot_offset({"type": "front_hero"}, 0.0, 0.0)
        c_back, _, _, _ = compute_shot_offset({"type": "back_chase"}, 0.0, 0.0)
        c_face, _, lens_face, _ = compute_shot_offset({"type": "face_closeup"}, 0.0, 0.0)
        c_side, _, _, _ = compute_shot_offset({"type": "side_track", "side": 1.0}, 0.5, 0.0)
        self.assertLess(c_front[1], -2.0)
        self.assertGreater(c_back[1], 3.0)
        self.assertLess(abs(c_face[1]), 1.2)
        self.assertGreater(lens_face, lens_front)
        self.assertLess(c_side[0], -3.0)

    def test_basic_motions_library_connected(self) -> None:
        """Verify bundled CMU basic motions are discoverable and load/resample cleanly to (T, 21, 3)."""
        from engine.animation import list_basic_motions, load_basic_motion

        clips = list_basic_motions()
        names = {c["name"] for c in clips}
        self.assertGreaterEqual(len(clips), 14)
        for req in ("idle_stand", "walk", "run", "jump", "duck_dodge", "jump_ledge"):
            self.assertIn(req, names)

        loaded = load_basic_motion("walk", target_fps=24.0, max_raw_frames=120)
        self.assertEqual(loaded["joints"].ndim, 3)
        self.assertEqual(loaded["joints"].shape[1], 21)
        self.assertEqual(loaded["joints"].shape[2], 3)
        self.assertAlmostEqual(loaded["fps"], 24.0)


if __name__ == "__main__":
    unittest.main()
