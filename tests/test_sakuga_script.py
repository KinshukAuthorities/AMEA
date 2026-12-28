"""Unit tests for SakugaScript (.skg) language compiler & AMEA Motion Studio backend."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.motion_brain.bvh_fk import CIDX
from engine.motion_lang.sakuga_script import (
    compile_sakuga,
    generate_blender_script,
    get_presets,
    parse_sakuga,
)


class SakugaScriptTests(unittest.TestCase):
    def test_all_presets_compile_cleanly(self) -> None:
        presets = get_presets()
        self.assertGreaterEqual(len(presets), 3)
        for name, src in presets.items():
            out = compile_sakuga(src)
            self.assertTrue(out["ok"], name)
            self.assertGreaterEqual(out["total_frames"], 24)
            self.assertTrue(out["actors"])
            for an, ad in out["actors"].items():
                arr = np.asarray(ad["frames"], dtype=np.float64)
                self.assertEqual(arr.shape, (out["total_frames"], 21, 3), f"{name}:{an}")
                self.assertTrue(np.all(np.isfinite(arr)))
                self.assertIn(out["qa"][an]["verdict"], ("STUDIO", "GOOD", "REJECT"), f"{name}:{an}")
                if name == "rooftop_duel":
                    hips_x = arr[:, CIDX["hips"], 0]
                    self.assertGreater(float(hips_x.min()), -4.6, f"{name}:{an} escaped west wall")
                    self.assertLess(float(hips_x.max()), 4.6, f"{name}:{an} escaped east wall")
                    r2l = arr[:, CIDX["upper_leg_L"], :2] - arr[:, CIDX["upper_leg_R"], :2]
                    fwd_x = float(np.mean(r2l[:, 1]))
                    if ad["facing"] == "right":
                        self.assertGreater(fwd_x, 0.0, f"{name}:{an} should face right")
                    else:
                        self.assertLess(fwd_x, 0.0, f"{name}:{an} should face left")
            if name == "rooftop_duel":
                ka = np.asarray(out["actors"]["kuro"]["frames"], dtype=np.float64)[:, CIDX["hips"]]
                ao = np.asarray(out["actors"]["ao"]["frames"], dtype=np.float64)[:, CIDX["hips"]]
                for f in range(out["total_frames"]):
                    if abs(float(ka[f, 2] - ao[f, 2])) < 0.70:
                        dxy = float(np.linalg.norm(ka[f, :2] - ao[f, :2]))
                        self.assertGreaterEqual(dxy, 0.72, f"overlap at frame {f+1}: {dxy:.3f}m")

    def test_key_override_blends_smoothly_to_exact_target(self) -> None:
        src = """
        fps 24
        actor kuro pos=0,0 facing=right
        01-30 kuro guard
        key 15 kuro foot_R 0.42,0.0,1.38 radius=5
        """
        out = compile_sakuga(src)
        arr = np.asarray(out["actors"]["kuro"]["frames"], dtype=np.float64)
        ji = CIDX["foot_R"]
        self.assertTrue(np.allclose(arr[14, ji], [0.42, 0.0, 1.38], atol=1e-3))
        # Distant frames remain untouched by radius=5 override
        src_base = "\n".join(l for l in src.splitlines() if not l.strip().startswith("key "))
        base = np.asarray(compile_sakuga(src_base)["actors"]["kuro"]["frames"], dtype=np.float64)
        self.assertTrue(np.allclose(arr[0, ji], base[0, ji], atol=1e-3))
        self.assertGreater(float(np.linalg.norm(arr[13, ji] - base[13, ji])), 0.1)

    def test_parser_reports_line_numbered_errors(self) -> None:
        with self.assertRaisesRegex(ValueError, "Line 3"):
            parse_sakuga("fps 24\nactor kuro pos=0,0\n01-20 kuro fake_move\n")
        with self.assertRaisesRegex(ValueError, "Line 3"):
            parse_sakuga("fps 24\nactor kuro pos=0,0\nkey 5 kuro fake_bone 0,0,1\n")
        with self.assertRaisesRegex(ValueError, "Unknown actor"):
            parse_sakuga("fps 24\nactor kuro pos=0,0\n01-20 ghost sprint\n")

    def test_generate_blender_script_is_valid_cycles_python(self) -> None:
        src = get_presets()["rooftop_duel"]
        code = generate_blender_script(src, ROOT / "assets" / "samples" / "_out_studio" / "test.blend")
        self.assertIn("bootstrap_studio_scene", code)
        self.assertIn('engine="CYCLES"', code)
        self.assertIn("wet_concrete_mat", code)
        self.assertIn("coat_hex", code)
        compile(code, "build_from_skg.py", "exec")


if __name__ == "__main__":
    unittest.main()
