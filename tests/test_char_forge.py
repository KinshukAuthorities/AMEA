"""Unit tests for AMEA Character Forge (DNA schema, custom .vrm 1.0 header & round-trip metadata)."""
from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path

from engine.assets.character_loader import read_vrm_metadata
from engine.char_forge.dna_schema import DEFAULT_DNA, load_character_dna
from engine.char_forge.vrm_exporter import _patch_glb_to_vrm1

ROOT = Path(__file__).resolve().parents[1]


def _make_minimal_glb(dst: Path) -> None:
    gltf = {
        "asset": {"version": "2.0"},
        "nodes": [{"name": "J_Bip_C_Hips"}, {"name": "J_Bip_C_Head"}, {"name": "J_Bip_R_Hand"}],
    }
    jb = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    jb += b" " * ((4 - len(jb) % 4) % 4)
    bin_chunk = b"\x00" * 16
    total = 12 + 8 + len(jb) + 8 + len(bin_chunk)
    buf = struct.pack("<4sII", b"glTF", 2, total)
    buf += struct.pack("<II", len(jb), 0x4E4F534A) + jb
    buf += struct.pack("<II", len(bin_chunk), 0x004E4942) + bin_chunk
    dst.write_bytes(buf)


class TestCharForge(unittest.TestCase):
    def test_dna_deep_merge(self) -> None:
        dna = load_character_dna({"id": "rival", "palette": {"hair_hex": "#c02028"}})
        self.assertEqual(dna["id"], "rival")
        self.assertEqual(dna["palette"]["hair_hex"], "#c02028")
        # Non-overridden nested keys stay intact
        self.assertEqual(dna["palette"]["eye_primary_hex"], DEFAULT_DNA["palette"]["eye_primary_hex"])
        self.assertTrue(dna["outfit"]["full_length_pants"])

    def test_vrm1_patch_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            glb = Path(td) / "a.glb"
            vrm = Path(td) / "a.vrm"
            _make_minimal_glb(glb)
            _patch_glb_to_vrm1(
                glb, vrm,
                name="Test Hunter",
                author="AMEA",
                bone_map={"hips": "J_Bip_C_Hips", "head": "J_Bip_C_Head", "hand_R": "J_Bip_R_Hand"},
            )
            meta = read_vrm_metadata(vrm)
            self.assertEqual(meta["spec"], "1.0")
            self.assertEqual(meta["meta"]["name"], "Test Hunter")
            self.assertEqual(meta["humanBones"]["hips"]["node"], 0)
            self.assertEqual(meta["humanBones"]["head"]["node"], 1)
            self.assertEqual(meta["humanBones"]["rightHand"]["node"], 2)

    def test_custom_spec_validation(self) -> None:
        dna = load_character_dna({"id": "custom_fighter", "weapon": {"type": "katana"}})
        self.assertEqual(dna["id"], "custom_fighter")
        self.assertEqual(dna["weapon"]["type"], "katana")
        self.assertEqual(dna["outfit"]["style"], "shinobi_tracksuit")
        self.assertFalse(dna["cloth_physics"])


if __name__ == "__main__":
    unittest.main()
