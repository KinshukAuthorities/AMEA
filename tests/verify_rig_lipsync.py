"""Headless end-to-end check: python tests/verify_rig_lipsync.py (needs bpy)."""
import math, sys, tempfile, wave
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import bpy
from engine.animation.lipsync import apply_lipsync, lipsync_track
from engine.char_forge.build_character import build_custom_character
from engine.char_forge.rig_expressions import read_glb

bpy.ops.wm.read_factory_settings(use_empty=True)
tmp = Path(tempfile.mkdtemp())
res = build_custom_character({"id": "rig_check", "name": "Rig Check"}, export_vrm_path=tmp / "c.vrm")
v = read_glb(tmp / "c.vrm")[0]["extensions"]["VRMC_vrm"]
ex = v["expressions"]["preset"]
print("bones", len(v["humanoid"]["humanBones"]))
print("bound expressions", sum(bool(e["morphTargetBinds"]) for e in ex.values()), "of", len(ex))
assert all(ex[k]["morphTargetBinds"] for k in ("aa", "ih", "ou", "ee", "oh", "blink"))

t = np.arange(16000 * 2) / 16000
pcm = (np.sin(2 * np.pi * 220 * t) * 12000 * (np.sin(2 * np.pi * 2 * t) > 0)).astype(np.int16)
with wave.open(str(tmp / "a.wav"), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm.tobytes())
track = lipsync_track(tmp / "a.wav", "konnichiwa")
face = next(o for o in res["meshes"] if "face" in o.name.lower())
apply_lipsync(face, track)
print("lipsync keys", len(track), "open", sum(bool(p) for _, p in track))
