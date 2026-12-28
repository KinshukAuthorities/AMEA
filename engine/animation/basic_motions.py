"""Optional connector for the bundled free-to-use `assets/basic_motions/` CMU BVH starter pack.

Never forced: agents call `list_basic_motions()` / `load_basic_motion(name)` only when a clip
genuinely fits a scene beat (neutral idle, walk, turn, run, basic jump, duck, ledge jump).
Whenever a scene needs stylized timing, a different jump arc, clashes, climbs, or custom motion,
animate manually with `engine.core.motion_clip.Clip` + `engine.animation.keypose_rig`.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

BASIC_MOTIONS_DIR = Path(__file__).resolve().parents[2] / "assets" / "basic_motions"
MANIFEST_PATH = BASIC_MOTIONS_DIR / "manifest.json"


def list_basic_motions(motions_dir: str | Path | None = None) -> List[Dict[str, Any]]:
    """Return metadata entries for all available clips in `assets/basic_motions/manifest.json`."""
    d = Path(motions_dir) if motions_dir is not None else BASIC_MOTIONS_DIR
    mp = d / "manifest.json"
    if not mp.is_file():
        return []
    entries = json.loads(mp.read_text(encoding="utf-8-sig"))
    return [e for e in entries if (d / str(e.get("file", ""))).is_file()]


def load_basic_motion(
    name: str,
    *,
    target_fps: float = 24.0,
    motions_dir: str | Path | None = None,
    max_raw_frames: Optional[int] = None,
    align_heading_x: bool = True,
    zero_origin_xy: bool = True,
) -> Dict[str, Any]:
    """Load, auto-scale, Z-up convert & resample a bundled basic BVH clip into `(T, 21, 3)` meters."""
    from engine.motion_brain.bvh_fk import CANON_JOINTS, extract_canonical_motion

    d = Path(motions_dir) if motions_dir is not None else BASIC_MOTIONS_DIR
    entries = list_basic_motions(d)
    key = name[:-4] if name.lower().endswith(".bvh") else name
    meta = next((e for e in entries if e.get("name") == key or e.get("file") == f"{key}.bvh"), None)
    bvh_path = (d / meta["file"]) if meta is not None else (d / f"{key}.bvh")
    if not bvh_path.is_file():
        raise FileNotFoundError(f"Basic motion clip not found: {key!r} in {d}")

    data = extract_canonical_motion(
        bvh_path,
        target_fps=target_fps,
        align_heading_x=align_heading_x,
        zero_origin_xy=zero_origin_xy,
        max_raw_frames=max_raw_frames,
    )
    return {
        "name": key,
        "path": str(bvh_path),
        "meta": meta or {"name": key, "file": bvh_path.name},
        "src_fps": data["src_fps"],
        "fps": data["fps"],
        "scale": data["scale"],
        "joints": data["joints"],
        "joint_names": CANON_JOINTS,
        "matched_joints": data["matched_joints"],
    }
