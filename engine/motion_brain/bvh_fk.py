"""Universal Pure-NumPy BVH Parser & Vectorized Forward Kinematics (LAFAN1, Bandai Namco, CMU, SFU, ANY BVH).

Parses arbitrary channel orders (`ZXY`, `ZYX`, `XYZ`, etc.), 3- or 6-channel joints, root wrappers
(e.g. Bandai `joint_Root`), and `End Site` leaves — producing exact global 3D joint positions
in AMEA canonical meter space (`+X` forward, `+Y` left, `+Z` up) with zero Blender dependency!
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np

# Canonical 21-joint AMEA motion skeleton
CANON_JOINTS: Tuple[str, ...] = (
    "hips", "spine", "chest", "neck", "head",
    "shoulder_L", "upper_arm_L", "lower_arm_L", "hand_L",
    "shoulder_R", "upper_arm_R", "lower_arm_R", "hand_R",
    "upper_leg_L", "lower_leg_L", "foot_L", "toe_L",
    "upper_leg_R", "lower_leg_R", "foot_R", "toe_R",
)
CIDX = {n: i for i, n in enumerate(CANON_JOINTS)}

# Exact aliases covering LAFAN1, Bandai Namco, CMU, SFU, Mixamo & HumanML3D BVH exports
JOINT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "hips": ("Hips", "hips", "Pelvis", "pelvis", "hip", "HIP"),
    "spine": ("Spine", "spine", "LowerBack", "abdomen"),
    "chest": ("Chest", "Spine2", "Spine1", "UpperBack", "chest", "chest1"),
    "neck": ("Neck", "Neck1", "neck"),
    "head": ("Head", "head"),
    "shoulder_L": ("Shoulder_L", "LeftShoulder", "lCollar", "L_Shoulder", "clavicle_l"),
    "upper_arm_L": ("UpperArm_L", "LeftArm", "LeftUpperArm", "lShldr", "L_UpperArm"),
    "lower_arm_L": ("LowerArm_L", "LeftForeArm", "LeftLowerArm", "lForeArm", "L_LowerArm"),
    "hand_L": ("Hand_L", "LeftHand", "lHand", "L_Hand"),
    "shoulder_R": ("Shoulder_R", "RightShoulder", "rCollar", "R_Shoulder", "clavicle_r"),
    "upper_arm_R": ("UpperArm_R", "RightArm", "RightUpperArm", "rShldr", "R_UpperArm"),
    "lower_arm_R": ("LowerArm_R", "RightForeArm", "RightLowerArm", "rForeArm", "R_LowerArm"),
    "hand_R": ("Hand_R", "RightHand", "rHand", "R_Hand"),
    "upper_leg_L": ("UpperLeg_L", "LeftUpLeg", "LeftUpperLeg", "lThigh", "L_UpLeg"),
    "lower_leg_L": ("LowerLeg_L", "LeftLeg", "LeftLowerLeg", "lShin", "L_Leg"),
    "foot_L": ("Foot_L", "LeftFoot", "lFoot", "L_Foot"),
    "toe_L": ("Toes_L", "Toe_L", "LeftToeBase", "LeftToe", "lToe", "L_Toe"),
    "upper_leg_R": ("UpperLeg_R", "RightUpLeg", "RightUpperLeg", "rThigh", "R_UpLeg"),
    "lower_leg_R": ("LowerLeg_R", "RightLeg", "RightLowerLeg", "rShin", "R_Leg"),
    "foot_R": ("Foot_R", "RightFoot", "rFoot", "R_Foot"),
    "toe_R": ("Toes_R", "Toe_R", "RightToeBase", "RightToe", "rToe", "R_Toe"),
}


@dataclass
class BVHData:
    names: List[str]
    parents: List[int]
    offsets: np.ndarray              # (J, 3)
    channels: List[List[str]]
    chan_offsets: List[int]
    frames: np.ndarray               # (T, C)
    frametime: float


def parse_bvh(path: str | Path, *, max_frames: Optional[int] = None) -> BVHData:
    """Fast pure-NumPy BVH parser supporting arbitrary hierarchy, channel orders & root wrappers."""
    p = Path(path)
    names: List[str] = []
    parents: List[int] = []
    offsets: List[List[float]] = []
    channels: List[List[str]] = []
    chan_offsets: List[int] = []
    stack: List[int] = []
    in_end = False
    cur_c = 0
    frametime = 1.0 / 30.0
    motion_lines: List[str] = []
    in_motion = False

    with p.open("r", encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            if in_motion:
                if line.startswith("Frames:"):
                    continue
                if line.startswith("Frame Time:"):
                    try:
                        frametime = float(line.split(":", 1)[1].strip())
                    except Exception:
                        pass
                    continue
                motion_lines.append(line)
                if max_frames is not None and len(motion_lines) >= max_frames:
                    break
                continue
            if line == "MOTION":
                in_motion = True
                continue
            if line.startswith("ROOT ") or line.startswith("JOINT "):
                nm = line.split(None, 1)[1].strip()
                par = stack[-1] if stack else -1
                idx = len(names)
                names.append(nm)
                parents.append(par)
                offsets.append([0.0, 0.0, 0.0])
                channels.append([])
                chan_offsets.append(cur_c)
                stack.append(idx)
                in_end = False
            elif line.startswith("End Site"):
                in_end = True
                stack.append(-2)
            elif line.startswith("OFFSET ") and stack and not in_end:
                parts = line.split()[1:4]
                offsets[stack[-1]] = [float(parts[0]), float(parts[1]), float(parts[2])]
            elif line.startswith("CHANNELS ") and stack and not in_end:
                parts = line.split()
                n_ch = int(parts[1])
                ch_list = parts[2:2 + n_ch]
                channels[stack[-1]] = ch_list
                chan_offsets[stack[-1]] = cur_c
                cur_c += n_ch
            elif line == "}":
                if stack:
                    popped = stack.pop()
                    if popped == -2:
                        in_end = False

    if motion_lines:
        # Vectorized text -> float64 matrix
        frames = np.fromstring(" ".join(motion_lines), sep=" ", dtype=np.float64)
        n_f = len(motion_lines)
        frames = frames[:n_f * cur_c].reshape((n_f, cur_c))
    else:
        frames = np.zeros((0, cur_c), dtype=np.float64)

    return BVHData(
        names=names,
        parents=parents,
        offsets=np.asarray(offsets, dtype=np.float64),
        channels=channels,
        chan_offsets=chan_offsets,
        frames=frames,
        frametime=max(1e-4, frametime),
    )


def _rot_batch(axis: str, deg: np.ndarray) -> np.ndarray:
    rad = np.deg2rad(deg)
    c = np.cos(rad)
    s = np.sin(rad)
    t = rad.shape[0]
    m = np.zeros((t, 3, 3), dtype=np.float64)
    if axis == "X":
        m[:, 0, 0] = 1.0
        m[:, 1, 1] = c; m[:, 1, 2] = -s
        m[:, 2, 1] = s; m[:, 2, 2] = c
    elif axis == "Y":
        m[:, 0, 0] = c; m[:, 0, 2] = s
        m[:, 1, 1] = 1.0
        m[:, 2, 0] = -s; m[:, 2, 2] = c
    else:
        m[:, 0, 0] = c; m[:, 0, 1] = -s
        m[:, 1, 0] = s; m[:, 1, 1] = c
        m[:, 2, 2] = 1.0
    return m


def compute_bvh_fk(bvh: BVHData) -> Tuple[np.ndarray, np.ndarray]:
    """Compute exact global joint positions `(T, J, 3)` and rotation matrices `(T, J, 3, 3)`."""
    n_f = bvh.frames.shape[0]
    n_j = len(bvh.names)
    g_pos = np.zeros((n_f, n_j, 3), dtype=np.float64)
    g_rot = np.zeros((n_f, n_j, 3, 3), dtype=np.float64)
    eye = np.broadcast_to(np.eye(3, dtype=np.float64), (n_f, 3, 3)).copy()

    for j in range(n_j):
        par = bvh.parents[j]
        chs = bvh.channels[j]
        co = bvh.chan_offsets[j]
        l_pos = np.broadcast_to(bvh.offsets[j], (n_f, 3)).copy()
        l_rot = eye.copy()

        for k, ch in enumerate(chs):
            vals = bvh.frames[:, co + k]
            if ch == "Xposition":
                l_pos[:, 0] = vals
            elif ch == "Yposition":
                l_pos[:, 1] = vals
            elif ch == "Zposition":
                l_pos[:, 2] = vals
            elif ch == "Xrotation":
                l_rot = l_rot @ _rot_batch("X", vals)
            elif ch == "Yrotation":
                l_rot = l_rot @ _rot_batch("Y", vals)
            elif ch == "Zrotation":
                l_rot = l_rot @ _rot_batch("Z", vals)

        if par < 0:
            g_pos[:, j] = l_pos
            g_rot[:, j] = l_rot
        else:
            g_pos[:, j] = g_pos[:, par] + np.einsum("tij,tj->ti", g_rot[:, par], l_pos)
            g_rot[:, j] = g_rot[:, par] @ l_rot

    return g_pos, g_rot


def extract_canonical_motion(
    path: str | Path,
    *,
    frame_slice: Optional[Tuple[int, int]] = None,
    target_fps: float = 24.0,
    target_leg_len_m: float = 0.78,
    align_heading_x: bool = True,
    zero_origin_xy: bool = True,
    max_raw_frames: Optional[int] = None,
) -> Dict[str, object]:
    """Load ANY BVH clip -> canonical `(T, 21, 3)` meters (`+X fwd, +Y left, +Z up`) resampled to `target_fps`."""
    bvh = parse_bvh(path, max_frames=max_raw_frames)
    if bvh.frames.shape[0] < 2:
        raise ValueError(f"BVH has too few frames: {path}")

    g_pos, _g_rot = compute_bvh_fk(bvh)
    name_to_idx = {nm: i for i, nm in enumerate(bvh.names)}
    mapping: Dict[str, int] = {}
    for cj in CANON_JOINTS:
        for cand in JOINT_ALIASES.get(cj, (cj,)):
            if cand in name_to_idx:
                mapping[cj] = name_to_idx[cand]
                break
    # Fallback toes onto feet if missing
    if "toe_L" not in mapping and "foot_L" in mapping:
        mapping["toe_L"] = mapping["foot_L"]
    if "toe_R" not in mapping and "foot_R" in mapping:
        mapping["toe_R"] = mapping["foot_R"]

    missing = [cj for cj in ("hips", "upper_leg_L", "lower_leg_L", "foot_L", "upper_leg_R", "lower_leg_R", "foot_R") if cj not in mapping]
    if missing:
        raise ValueError(f"BVH {Path(path).name} missing core joints {missing}; got {bvh.names[:12]}")

    if frame_slice is not None:
        a = max(0, int(frame_slice[0]))
        b = min(g_pos.shape[0], int(frame_slice[1]))
        g_pos = g_pos[a:b]

    # Map to (T, 21, 3) in BVH Y-up -> convert to Blender Z-up!
    # Standard BVH (X, Y-up, Z) -> (X, -Z, Y) gives right-handed Z-up!
    raw21 = np.zeros((g_pos.shape[0], len(CANON_JOINTS), 3), dtype=np.float64)
    for cj, ci in CIDX.items():
        if cj in mapping:
            raw21[:, ci] = g_pos[:, mapping[cj]]
    # Fallback missing spine/neck/shoulder onto nearest parent
    if "spine" not in mapping:
        raw21[:, CIDX["spine"]] = 0.65 * raw21[:, CIDX["hips"]] + 0.35 * raw21[:, CIDX["chest"]]
    if "chest" not in mapping:
        raw21[:, CIDX["chest"]] = 0.5 * (raw21[:, CIDX["hips"]] + raw21[:, CIDX["neck"]])

    # BVH Y-up -> right-handed Z-up
    pts = np.empty_like(raw21)
    pts[..., 0] = raw21[..., 0]
    pts[..., 1] = -raw21[..., 2]
    pts[..., 2] = raw21[..., 1]

    # Auto-scale centimeters/inches -> canonical human meter leg length!
    leg_l = float(np.median(np.linalg.norm(pts[:, CIDX["lower_leg_L"]] - pts[:, CIDX["upper_leg_L"]], axis=-1)
                            + np.linalg.norm(pts[:, CIDX["foot_L"]] - pts[:, CIDX["lower_leg_L"]], axis=-1)))
    scale = (target_leg_len_m / leg_l) if leg_l > 1e-4 else 1.0
    pts *= scale

    # Resample cleanly to target_fps (24 fps)
    src_fps = 1.0 / bvh.frametime
    t_src = np.arange(pts.shape[0], dtype=np.float64) / src_fps
    dur = float(t_src[-1])
    n_dst = max(2, int(round(dur * target_fps)) + 1)
    t_dst = np.linspace(0.0, dur, n_dst)
    seq = np.empty((n_dst, len(CANON_JOINTS), 3), dtype=np.float64)
    for j in range(len(CANON_JOINTS)):
        for c in range(3):
            seq[:, j, c] = np.interp(t_dst, t_src, pts[:, j, c])

    # Align clip heading onto +X cleanly (prefer actual net travel if moving > 0.35 m; else facing from hips!)
    disp_xy = seq[-1, CIDX["hips"], :2] - seq[0, CIDX["hips"], :2]
    if align_heading_x:
        if float(np.linalg.norm(disp_xy)) > 0.35:
            fwd_xy = disp_xy / float(np.linalg.norm(disp_xy))
        else:
            r2l = seq[0, CIDX["upper_leg_L"], :2] - seq[0, CIDX["upper_leg_R"], :2]
            # rotate r2l -90° around Z to get forward (+X from +Y!)
            fwd_xy = np.array([r2l[1], -r2l[0]], dtype=np.float64)
            n = float(np.linalg.norm(fwd_xy))
            fwd_xy = fwd_xy / n if n > 1e-6 else np.array([1.0, 0.0], dtype=np.float64)
        yaw = -math.atan2(float(fwd_xy[1]), float(fwd_xy[0]))
        c, s = math.cos(yaw), math.sin(yaw)
        piv = seq[0, CIDX["hips"], :2].copy()
        dx = seq[..., 0] - piv[0]
        dy = seq[..., 1] - piv[1]
        seq[..., 0] = piv[0] + c * dx - s * dy
        seq[..., 1] = piv[1] + s * dx + c * dy

    if zero_origin_xy:
        off_xy = seq[0, CIDX["hips"], :2].copy()
        seq[..., 0] -= off_xy[0]
        seq[..., 1] -= off_xy[1]

    # Ground lowest ankle/toe contact to realistic sole height (~0.06 m above Z=0 floor for toe/ankle!)
    low_z = float(np.percentile(np.minimum(seq[:, CIDX["toe_L"], 2], seq[:, CIDX["toe_R"], 2]), 2.0))
    seq[..., 2] -= (low_z - 0.035)

    return {
        "joints": seq,
        "fps": float(target_fps),
        "src_fps": round(src_fps, 2),
        "scale": round(scale, 5),
        "matched_joints": list(mapping.keys()),
    }
