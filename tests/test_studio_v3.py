"""Unit tests for AMEA Studio v3 core modules (pure Python + NumPy — runs fast without Blender)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.audio.music_bed import render_showcase_soundtrack
from engine.core.motion_clip import Clip, smooth_1d
from engine.core.sdf_geo import quadsphere, sd_sphere, sdf_mesh, smin, twisted_rope_mesh
from engine.finishing.photo_grade import grade_frame_array


class StudioV3Tests(unittest.TestCase):
    def test_quadsphere_and_sdf_mesh_are_watertight_and_valid(self) -> None:
        V, F, UV = quadsphere(8)
        self.assertEqual(F.shape[1], 4)
        self.assertEqual(UV.shape, (len(F), 4, 2))
        radii = np.linalg.norm(V, axis=1)
        self.assertTrue(np.allclose(radii, 1.0, atol=1e-4))

        # Smooth-min union of two overlapping spheres!
        f = lambda p: smin(sd_sphere(p, (-0.25, 0, 0), 0.5), sd_sphere(p, (0.25, 0, 0), 0.5), 0.15)
        sv, sf, suv = sdf_mesh(f, (0.0, 0.0, 0.0), n=8, rmax=1.2, relax=6)
        self.assertGreater(len(sv), 100)
        self.assertEqual(sf.shape[1], 4)
        self.assertTrue(np.all(np.isfinite(sv)))
        # Surface residual should be tiny!
        res = np.max(np.abs(f(sv)))
        self.assertLess(res, 0.03)

    def test_twisted_rope_mesh_generates_clean_strands(self) -> None:
        u = np.linspace(0.0, 2.0 * np.pi, 32, endpoint=False)
        pts = np.stack([np.cos(u), np.sin(u), np.zeros_like(u)], axis=-1)
        V, F, UV = twisted_rope_mesh(pts, rope_radius=0.05, strands=3, twist_turns=6.0, cross_segs=6, closed=True)
        self.assertEqual(F.shape[1], 4)
        self.assertEqual(len(V), 3 * 32 * 6)
        self.assertTrue(np.all(np.isfinite(V)))
        self.assertLess(int(F.max()), len(V))

    def test_motion_clip_monotone_and_spring_settle(self) -> None:
        clip = Clip(60, pad=2, fps=24.0)
        curve = clip.c((1, 0.0), (20, 1.0), (40, 1.0), (60, 0.0))
        # Never overshoots [0, 1]
        self.assertGreaterEqual(float(curve.min()), -1e-6)
        self.assertLessEqual(float(curve.max()), 1.0 + 1e-6)
        spr = clip.spring(np.where(clip.f >= 15, 1.0, 0.0), hz=3.5, zeta=0.55)
        self.assertGreater(float(spr.max()), 1.0)  # natural subtle overshoot!
        self.assertAlmostEqual(float(spr[-1]), 1.0, places=2)
        self.assertEqual(smooth_1d(curve, 2).shape, curve.shape)

    def test_photo_grade_preserves_shape_and_range(self) -> None:
        img = np.zeros((120, 160, 3), dtype=np.float32)
        img[40:80, 50:110] = (0.15, 0.85, 0.98)  # glowing cyan block
        img[:, :20] = 0.82
        out = grade_frame_array(img, frame_index=5, bloom_mode="cyan_warm", grain=0.004)
        self.assertEqual(out.shape, img.shape)
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)
        # Cyan bloom should bleed softly outside the block!
        self.assertGreater(float(out[40:80, 112, 2].mean()), 0.05)

    def test_stereo_soundtrack_synthesizes_audible_wav(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wp = render_showcase_soundtrack(Path(td) / "mix.wav", duration_s=4.0)
            self.assertTrue(wp.is_file())
            with wave.open(str(wp), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 2)
                self.assertEqual(wf.getframerate(), 48000)
                raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
            rms = float(np.sqrt(np.mean((raw.astype(np.float32) / 32768.0) ** 2)))
            self.assertGreater(rms, 0.04)  # clearly audible!


if __name__ == "__main__":
    unittest.main()
