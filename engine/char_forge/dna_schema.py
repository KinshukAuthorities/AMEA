"""Declarative character DNA schema for AMEA Character Forge (JSON -> custom rigged .vrm)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

DEFAULT_DNA: Dict[str, Any] = {
    "id": "custom_hero",
    "name": "Custom Anime Hero",
    "author": "AMEA Character Forge",
    "base_vrm": "assets/samples/vrm_sample.vrm",
    "proportions": {
        "height_scale": 1.08,
        "shoulder_width": 1.12,
        "hip_width": 0.90,
        "chest_depth": 1.06,
        "slim_limbs": 0.95,
    },
    "face_morph": {
        "jaw_taper": 0.88,
        "chin_drop": 0.010,
        "eye_narrow": 0.78,
        "reduce_blush": True,
        "default_expression": {
            "Face_Blendshape.Fcl_BRW_Angry": 0.35,
            "Face_Blendshape.Fcl_EYE_Angry": 0.22,
            "Face_Blendshape.Fcl_MTH_Neutral": 0.50,
        },
    },
    "palette": {
        "skin_hex": "#f0d6c2",
        "skin_shadow_hex": "#cf9c8e",
        "eye_primary_hex": "#4a8ef0",
        "eye_deep_hex": "#16244f",
        "eye_glow_hex": "#9ad8ff",
        "hair_hex": "#171a26",
        "hair_shadow_hex": "#0c0d16",
        "hair_highlight_hex": "#465c8e",
        "top_hex": "#f0f2f8",
        "top_shadow_hex": "#9aa6c8",
        "pants_hex": "#221c2c",
        "pants_shadow_hex": "#100c18",
        "shoe_upper_hex": "#242e48",
        "shoe_accent_hex": "#eceef4",
        "coat_hex": "#202744",
        "coat_shadow_hex": "#0f1224",
        "rim_hex": "#6cb8ff",
        "ink_hex": "#100d18",
    },
    "hair": {
        "style": "spiky_messy",
        "lock_count": 84,
        "spike_scale": 1.0,
        "remove_base_hair": True,
    },
    "cloth_physics": False,
    "outfit": {
        "style": "shinobi_tracksuit",
        "full_length_pants": True,
        "pants_top_z": 0.88,
        "pants_bottom_z": 0.085,
        "hooded_trench_coat": False,
        "coat_billow_side": 1.0,
    },
    "accessories": {
        "headband": False,
        "cheek_marks": False,
    },
    "weapon": {
        "type": "serrated_dagger",
        "hand": "R",
        "blade_core_hex": "#3d0c1c",
        "blade_edge_hex": "#ff4018",
        "guard_hex": "#e2b62c",
        "grip_hex": "#483a34",
        "length_m": 0.48,
    },
    "lookdev": {
        "outline_thickness": 0.0020,
        "light_dir": [-0.74, -0.46, 0.50],
    },
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = json.loads(json.dumps(base))
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_character_dna(spec: str | Path | Dict[str, Any]) -> Dict[str, Any]:
    """Load, merge defaults, and validate a character DNA JSON file or dictionary."""
    if isinstance(spec, dict):
        raw = spec
    else:
        p = Path(spec)
        if not p.is_file():
            raise FileNotFoundError(p)
        raw = json.loads(p.read_text(encoding="utf-8"))
    dna = _deep_merge(DEFAULT_DNA, raw)
    if not dna.get("id"):
        raise ValueError("Character DNA requires a non-empty 'id'")
    return dna
