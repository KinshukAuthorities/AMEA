"""Searchable Real Studio Mocap Bank (Ubisoft LAFAN1 + Bandai Namco Dataset-1 + CMU).

Automatically indexes clips AND extracts high-energy athletic sliding windows (best sprint stride,
highest real jump/vault, sharpest martial arts strike burst, cleanest crouch/obstacle clear!) so
`MotionBrain` never picks an idle warm-up frame when you ask for a sprint, jump, kick, or slash!
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from .bvh_fk import CIDX, extract_canonical_motion, parse_bvh

DEFAULT_BANK_ROOT = Path.home() / ".cache" / "amea_motion" / "mocap_bank"
DEFAULT_INDEX_PATH = DEFAULT_BANK_ROOT / "index.json"


def _tags_from_name(name: str, source: str) -> List[str]:
    low = name.lower()
    tags = [source]
    for kw in (
        "sprint", "run", "dash", "walk", "jump", "obstacle", "obstacles",
        "fight", "sports", "punch", "kick", "slash", "dance", "fall", "getup",
        "ground", "aiming", "push", "stumble", "bow", "bye", "call", "guide",
        "respond", "active", "angry", "happy", "proud", "sad", "tired",
        "old", "childish", "feminine", "masculinity", "chimpira", "normal",
        "giant", "musical", "not-confident", "multipleactions",
    ):
        if kw in low:
            tags.append(kw)
    if "getup" in low or "fallandgetup" in low:
        tags.extend(["fall", "roll", "getup"])
    if "obstacles" in low:
        tags.extend(["parkour", "vault", "jump", "dodge"])
    if "sprint" in low or "dash" in low:
        tags.append("fast")
    return sorted(set(tags))


def _window_features(seq: np.ndarray, fps: float) -> Dict[str, float]:
    hips = seq[:, CIDX["hips"], :]
    fl = seq[:, CIDX["foot_L"], :]
    fr = seq[:, CIDX["foot_R"], :]
    hl = seq[:, CIDX["hand_L"], :]
    hr = seq[:, CIDX["hand_R"], :]

    dt = 1.0 / fps
    vel = np.linalg.norm(np.diff(hips[:, :2], axis=0), axis=-1) / dt if seq.shape[0] > 1 else np.zeros(1)
    hv_l = np.linalg.norm(np.diff(hl, axis=0), axis=-1) / dt if seq.shape[0] > 1 else np.zeros(1)
    hv_r = np.linalg.norm(np.diff(hr, axis=0), axis=-1) / dt if seq.shape[0] > 1 else np.zeros(1)
    fv_l = np.linalg.norm(np.diff(fl, axis=0), axis=-1) / dt if seq.shape[0] > 1 else np.zeros(1)
    fv_r = np.linalg.norm(np.diff(fr, axis=0), axis=-1) / dt if seq.shape[0] > 1 else np.zeros(1)

    leg_l = float(np.median(np.linalg.norm(seq[:, CIDX["lower_leg_L"]] - seq[:, CIDX["upper_leg_L"]], axis=-1)
                            + np.linalg.norm(seq[:, CIDX["foot_L"]] - seq[:, CIDX["lower_leg_L"]], axis=-1)))
    foot_spread = np.linalg.norm(fl[:, :2] - fr[:, :2], axis=-1) / max(0.3, leg_l)

    return {
        "duration_s": round(float(seq.shape[0] - 1) / fps, 3),
        "mean_speed_mps": round(float(np.mean(vel)), 3),
        "peak_speed_mps": round(float(np.percentile(vel, 95)), 3),
        "disp_m": round(float(np.linalg.norm(hips[-1, :2] - hips[0, :2])), 3),
        "min_hip_z": round(float(np.min(hips[:, 2])), 3),
        "max_hip_z": round(float(np.max(hips[:, 2])), 3),
        "hip_z_range": round(float(np.max(hips[:, 2]) - np.min(hips[:, 2])), 3),
        "max_stride_ratio": round(float(np.percentile(foot_spread, 97)), 3),
        "max_heel_lift_m": round(float(max(np.percentile(fl[:, 2], 97), np.percentile(fr[:, 2], 97))), 3),
        "max_both_feet_air_m": round(float(np.percentile(np.minimum(fl[:, 2], fr[:, 2]), 99)), 3),
        "peak_hand_speed_mps": round(float(max(np.percentile(hv_l, 97), np.percentile(hv_r, 97))), 3),
        "peak_foot_speed_mps": round(float(max(np.percentile(fv_l, 97), np.percentile(fv_r, 97))), 3),
    }


def _find_best_windows(seq: np.ndarray, fps: float, tags: List[str], *, win_s: float = 2.0) -> List[Dict[str, Any]]:
    """Slide across long mocap takes to extract the highest-energy athletic/action windows!"""
    w = max(24, int(round(win_s * fps)))
    n = seq.shape[0]
    if n <= w + 10:
        return [{"f0": 0, "f1": n, **_window_features(seq, fps)}]

    step = max(8, w // 3)
    scored: List[Tuple[float, int, Dict[str, float]]] = []
    for start in range(0, n - w + 1, step):
        sub = seq[start:start + w]
        ft = _window_features(sub, fps)
        sc = ft["mean_speed_mps"] * 0.5
        if "sprint" in tags or "run" in tags or "dash" in tags:
            sc = ft["mean_speed_mps"] * 2.5 + ft["max_stride_ratio"] * 2.0 + ft["max_heel_lift_m"] * 3.0
        elif "jump" in tags and "obstacles" not in tags:
            sc = ft["max_both_feet_air_m"] * 24.0 + ft["hip_z_range"] * 6.0 + ft["max_hip_z"] * 2.0
        elif "obstacle" in tags or "obstacles" in tags:
            sc = ft["hip_z_range"] * 8.0 + ft["max_hip_z"] * 3.0 + ft["max_heel_lift_m"] * 2.0
        elif "fight" in tags or "punch" in tags or "kick" in tags or "slash" in tags:
            sc = ft["peak_hand_speed_mps"] * 1.2 + ft["peak_foot_speed_mps"] * 1.0
        elif "ground" in tags or "fall" in tags:
            sc = max(0.0, 0.85 - ft["min_hip_z"]) * 6.0 + ft["hip_z_range"] * 2.0
        scored.append((sc, start, ft))

    scored.sort(key=lambda t: -t[0])
    # Keep top 4 non-overlapping windows!
    picked: List[Dict[str, Any]] = []
    for _sc, st, ft in scored:
        if any(abs(st - int(p["f0"])) < w // 2 for p in picked):
            continue
        picked.append({"f0": int(st), "f1": int(st + w), **ft})
        if len(picked) >= 4:
            break
    return picked


def build_mocap_index(
    bank_root: str | Path = DEFAULT_BANK_ROOT,
    out_index: str | Path = DEFAULT_INDEX_PATH,
    *,
    cmu_dir: Optional[str | Path] = None,
    include_default_sources: bool = True,
    max_raw_frames: int = 3600,
) -> Dict[str, Any]:
    """Scan optional user/research BVH folders into a fast JSON motion index.

    Pass `include_default_sources=False` (used by `license_mode="byo_mocap"`) to index ONLY
    user-supplied `.bvh` files inside `cmu_dir` with zero non-commercial sources!
    """
    root = Path(bank_root)
    entries: List[Dict[str, Any]] = []

    sources: List[Tuple[str, Path]] = []
    if include_default_sources:
        lf = root / "lafan1"
        if lf.is_dir():
            sources.append(("lafan1", lf))
        bn = root / "bandai_repo" / "dataset" / "Bandai-Namco-Research-Motiondataset-1" / "data"
        if bn.is_dir():
            sources.append(("bandai", bn))
    if cmu_dir and Path(cmu_dir).is_dir():
        sources.append(("byo" if not include_default_sources else "cmu", Path(cmu_dir)))

    for src_name, folder in sources:
        for bvh_path in sorted(folder.rglob("*.bvh")):
            tags = _tags_from_name(bvh_path.stem, src_name)
            try:
                # Quick skip of tiny/corrupt files; parse up to max_raw_frames for snappy indexing!
                data = extract_canonical_motion(bvh_path, target_fps=24.0, align_heading_x=False, zero_origin_xy=False, max_raw_frames=max_raw_frames)
                seq = data["joints"]
                fps = float(data["fps"])
                # Bandai Namco clips are short focused 1-action clips -> keep whole clip; LAFAN1 -> mine best windows!
                if src_name == "lafan1":
                    wins = _find_best_windows(seq, fps, tags, win_s=2.2)
                else:
                    wins = [{"f0": 0, "f1": int(seq.shape[0]), **_window_features(seq, fps)}]
                entries.append({
                    "path": str(bvh_path),
                    "name": bvh_path.stem,
                    "source": src_name,
                    "tags": tags,
                    "src_fps": data["src_fps"],
                    "scale": data["scale"],
                    "total_frames_24fps": int(seq.shape[0]),
                    "windows": wins,
                })
            except Exception as exc:
                entries.append({"path": str(bvh_path), "name": bvh_path.stem, "source": src_name, "error": str(exc)})

    good = [e for e in entries if "windows" in e]
    index = {
        "bank_root": str(root),
        "total_clips": len(good),
        "failed_clips": len(entries) - len(good),
        "total_windows": sum(len(e["windows"]) for e in good),
        "clips": good,
    }
    out_p = Path(out_index)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(index, indent=2), encoding="utf-8")
    return index


def load_mocap_index(index_path: str | Path = DEFAULT_INDEX_PATH) -> Dict[str, Any]:
    return json.loads(Path(index_path).read_text(encoding="utf-8"))


def query_mocap(
    action: str,
    *,
    style: Optional[str] = None,
    prefer_source: Optional[str] = None,
    index: Optional[Dict[str, Any]] = None,
    top_k: int = 5,
    exclude_tags: Sequence[str] = ("old", "sad", "tired", "not-confident"),
) -> List[Dict[str, Any]]:
    """Rank best studio mocap windows matching `action` + `style` using real biomechanical metrics!"""
    idx = index or load_mocap_index()
    act_l = action.lower().strip()
    sty_l = style.lower().strip() if style else ""
    results: List[Tuple[float, Dict[str, Any]]] = []

    for clip in idx.get("clips", []):
        tags = set(clip["tags"])
        if not sty_l and any(ex in tags for ex in exclude_tags):
            continue
        match_act = (act_l in tags) or (act_l in clip["name"].lower())
        # Keep pure `jump`/`leap` queries on true airborne flat-ground jumps rather than box-climb platforms
        if act_l in ("jump", "leap") and "obstacles" in tags:
            continue
        # Semantic synonym boosts
        if not match_act:
            if act_l in ("sprint", "fast_run") and ("sprint" in tags or "dash" in tags or "run" in tags):
                match_act = True
            elif act_l in ("dash", "burst") and ("dash" in tags or "sprint" in tags):
                match_act = True
            elif act_l in ("jump", "vault", "leap") and ("jumps" in clip["name"].lower() or "jump" in tags or "obstacles" in tags):
                match_act = True
            elif act_l in ("strike", "attack", "combat") and ("fight" in tags or "punch" in tags or "kick" in tags or "slash" in tags):
                match_act = True
            elif act_l in ("duck", "crouch", "low", "slide") and ("ground" in tags or "obstacles" in tags or "fall" in tags):
                match_act = True
        if not match_act:
            continue

        tag_bonus = 6.0 if (act_l in tags) else 2.5
        if act_l == "jump":
            if "jumps" in clip["name"].lower():
                tag_bonus += 22.0  # Strongly pick true airborne flat-ground jumps over box climbs!
            elif "obstacles" in clip["name"].lower():
                tag_bonus -= 10.0
        if act_l in ("vault", "obstacle", "obstacles", "parkour") and "obstacles" in clip["name"].lower():
            tag_bonus += 8.0
        if sty_l and sty_l in tags:
            tag_bonus += 5.0
        if prefer_source and clip["source"] == prefer_source:
            tag_bonus += 3.0
        # Prefer athletic Japanese actor dash/slash/punch/kick from Bandai Namco & sprints/jumps from LAFAN1
        if act_l in ("punch", "kick", "slash", "dash", "bow", "bye") and clip["source"] == "bandai":
            tag_bonus += 2.5
        if act_l in ("sprint", "run", "jump", "obstacle", "obstacles", "vault", "fight") and clip["source"] == "lafan1":
            tag_bonus += 2.5

        for win in clip["windows"]:
            phys = 0.0
            if act_l in ("sprint", "run", "dash"):
                phys = float(win["mean_speed_mps"]) * 2.2 + float(win["max_stride_ratio"]) * 2.8 + float(win["max_heel_lift_m"]) * 3.5
            elif act_l in ("jump", "leap"):
                phys = float(win.get("max_both_feet_air_m", 0.0)) * 22.0 + float(win["hip_z_range"]) * 6.0 + float(win["max_hip_z"]) * 2.0
            elif act_l in ("vault", "obstacle", "obstacles"):
                phys = float(win["hip_z_range"]) * 10.0 + float(win["max_hip_z"]) * 3.0 + float(win["max_heel_lift_m"]) * 1.5
            elif act_l in ("fight", "punch", "kick", "slash", "attack"):
                phys = float(win["peak_hand_speed_mps"]) * 0.9 + float(win["peak_foot_speed_mps"]) * 0.9
            elif act_l in ("duck", "crouch", "low", "slide"):
                phys = max(0.0, 0.85 - float(win["min_hip_z"])) * 6.0 + float(win["mean_speed_mps"]) * 1.2
            else:
                phys = float(win["mean_speed_mps"]) * 0.6 + float(win["peak_hand_speed_mps"]) * 0.3

            results.append((tag_bonus + phys, {
                "score": round(tag_bonus + phys, 3),
                "path": clip["path"],
                "name": clip["name"],
                "source": clip["source"],
                "tags": clip["tags"],
                "src_fps": clip["src_fps"],
                "window": win,
            }))

    results.sort(key=lambda t: -t[0])
    return [r[1] for r in results[:top_k]]
