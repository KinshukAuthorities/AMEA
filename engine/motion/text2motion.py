"""Local Text-to-Motion 3D Skeleton Engine for AMEA (MoMask CVPR 2024 on RTX 4050 / CPU fallback).

Generates arbitrary natural full-body human motion (.bvh + .npy + metadata JSON) from ANY text prompt
or multi-beat prompt sequence — zero AI video models, zero hardcoded pose tuples!

Can be imported directly OR invoked as a subprocess from Blender:
    python -m engine.motion.text2motion --prompt "a person sprints forward quickly" --frames 64 --out clip.bvh
    python -m engine.motion.text2motion --spec combo.json --out combo.bvh
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

DEFAULT_MOMASK_ROOT = Path.home() / ".cache" / "amea_motion" / "momask-codes"
_VQ_NAME = "rvq_nq6_dc512_nc512_noshare_qdp0.2"
_MASK_NAME = "t2m_nlayer8_nhead6_ld384_ff1024_cdp0.1_rvq6ns"
_RES_NAME = "tres_nlayer8_ld384_ff1024_rvq6ns_cdp0.2_sw"


def is_momask_ready(momask_root: str | Path = DEFAULT_MOMASK_ROOT) -> bool:
    root = Path(momask_root)
    ckpt = root / "checkpoints" / "t2m"
    return (
        (root / "gen_t2m.py").is_file()
        and (ckpt / _VQ_NAME / "model" / "net_best_fid.tar").is_file()
        and (ckpt / _MASK_NAME / "model" / "latest.tar").is_file()
        and (ckpt / _RES_NAME / "model" / "net_best_fid.tar").is_file()
        and (ckpt / "length_estimator" / "model" / "finest.tar").is_file()
    )


def _horizontal_forward_xz(frame_j: np.ndarray) -> np.ndarray:
    """Compute facing unit vector in HumanML3D (X right/left, Y up, Z forward) from hip left/right axis."""
    # HumanML3D 22-joint order: 1 = LeftHip, 2 = RightHip, 0 = Pelvis
    r_to_l = frame_j[1] - frame_j[2]
    fwd = np.array([r_to_l[2], -r_to_l[0]], dtype=np.float64)  # rotate +90° in XZ -> forward
    # Disambiguate sign against average foot-toe direction (7/8/10/11) if available
    toes = 0.5 * (frame_j[10] + frame_j[11]) - 0.5 * (frame_j[7] + frame_j[8])
    toes_xz = np.array([toes[0], toes[2]], dtype=np.float64)
    if np.linalg.norm(toes_xz) > 1e-3 and float(np.dot(fwd, toes_xz)) < 0.0:
        fwd = -fwd
    n = np.linalg.norm(fwd)
    return fwd / n if n > 1e-6 else np.array([0.0, 1.0], dtype=np.float64)


def _rotate_xz(joints: np.ndarray, yaw_rad: float, pivot_xz: np.ndarray) -> np.ndarray:
    c, s = np.cos(yaw_rad), np.sin(yaw_rad)
    out = joints.copy()
    dx = out[..., 0] - pivot_xz[0]
    dz = out[..., 2] - pivot_xz[1]
    out[..., 0] = pivot_xz[0] + c * dx - s * dz
    out[..., 2] = pivot_xz[1] + s * dx + c * dz
    return out


def _smooth_joints(joints: np.ndarray, sigma: float = 0.65) -> np.ndarray:
    if sigma <= 1e-4 or joints.shape[0] < 5:
        return joints
    from scipy.ndimage import gaussian_filter1d
    return gaussian_filter1d(joints, sigma=sigma, axis=0, mode="nearest")


def _score_candidate(joints: np.ndarray, prompt: str) -> float:
    """Physics-aware heuristic ranking across batched MoMask candidates (no bad/frozen seeds!)."""
    p = prompt.lower()
    hips = joints[:, 0, :]
    horiz_disp = np.linalg.norm(hips[-1, [0, 2]] - hips[0, [0, 2]])
    horiz_vel = np.linalg.norm(np.diff(hips[:, [0, 2]], axis=0), axis=-1)
    mean_v = float(np.mean(horiz_vel)) if horiz_vel.size else 0.0
    max_v = float(np.max(horiz_vel)) if horiz_vel.size else 0.0
    min_hy = float(np.min(hips[:, 1]))
    max_hy = float(np.max(hips[:, 1]))
    hy_range = max_hy - min_hy

    # Penalize severe frame-to-frame jitter (acceleration energy)
    acc = np.diff(joints, n=2, axis=0)
    jitter = float(np.mean(np.linalg.norm(acc, axis=-1))) if acc.size else 0.0
    # Penalize feet plunging far below ground
    min_fy = float(np.min(joints[:, [7, 8, 10, 11], 1]))
    floor_pen = max(0.0, -min_fy - 0.05) * 4.0
    # Penalize freak contortions: head dropping below hips, extreme backward spine fold, or splayed spider split
    head_below_pen = float(np.sum(joints[:, 15, 1] < joints[:, 0, 1] + 0.08)) * 0.5
    spine_vec = joints[:, 9, :] - joints[:, 0, :]
    spine_tilt = spine_vec[:, 1] / np.maximum(1e-4, np.linalg.norm(spine_vec, axis=-1))
    invert_pen = float(np.sum(spine_tilt < 0.25)) * 0.8
    knee_spread = float(np.max(np.linalg.norm(joints[:, 4, :] - joints[:, 5, :], axis=-1)))
    split_pen = max(0.0, knee_spread - 0.95) * 5.0

    score = -0.8 * jitter - floor_pen - head_below_pen - invert_pen - split_pen
    if any(k in p for k in ("sprint", "run", "jog", "dash", "chase")):
        score += 2.2 * float(horiz_disp) + 6.0 * mean_v
    if any(k in p for k in ("slide", "baseball", "duck", "crouch", "crawl", "low")):
        # Reward clean athletic drop (0.45..0.72 m) instead of broken crab-sprawl (< 0.38 m)!
        drop_bonus = max(0.0, min(0.32, 0.82 - min_hy))
        score += 5.0 * drop_bonus
        if "slide" in p:
            score += 1.4 * float(horiz_disp) + 3.0 * mean_v
    if any(k in p for k in ("jump", "leap", "vault", "hop", "flip")):
        score += 6.0 * max(0.0, max_hy - 1.05) + 3.0 * hy_range + 1.0 * float(horiz_disp)
    if any(k in p for k in ("kick", "punch", "strike", "fight", "block")):
        wrist_vel = np.linalg.norm(np.diff(joints[:, [20, 21, 7, 8], :], axis=0), axis=-1)
        score += 2.5 * float(np.percentile(wrist_vel, 95)) if wrist_vel.size else 0.0
    if any(k in p for k in ("walk", "stroll")):
        score += 1.2 * float(horiz_disp) - 2.0 * abs(mean_v - 0.06)
    return score


def stitch_joint_sequences(
    clips: Sequence[np.ndarray],
    *,
    blend_frames: int = 8,
    align_heading: bool = True,
    force_direction_xz: Optional[Tuple[float, float]] = None,
    smooth_sigma: float = 0.55,
) -> np.ndarray:
    """Seamlessly stitch multiple `(T_i, 22, 3)` HumanML3D joint clips with heading alignment & cosine cross-fade."""
    if not clips:
        raise ValueError("clips must be non-empty")
    out = clips[0].astype(np.float64).copy()
    # Optionally align initial clip travel heading cleanly onto +Z (or requested XZ direction)
    if force_direction_xz is not None:
        tgt_d = np.array(force_direction_xz, dtype=np.float64)
        tgt_d /= max(1e-6, np.linalg.norm(tgt_d))
        disp = out[-1, 0, [0, 2]] - out[0, 0, [0, 2]]
        cur_d = disp / np.linalg.norm(disp) if np.linalg.norm(disp) > 0.15 else _horizontal_forward_xz(out[0])
        ang = float(np.arctan2(tgt_d[0], tgt_d[1]) - np.arctan2(cur_d[0], cur_d[1]))
        out = _rotate_xz(out, -ang, out[0, 0, [0, 2]])

    # Track overall forward direction of the sequence (so a jump or slide keeps going straight!)
    seq_disp = out[-1, 0, [0, 2]] - out[0, 0, [0, 2]]
    global_fwd = seq_disp / np.linalg.norm(seq_disp) if np.linalg.norm(seq_disp) > 0.25 else _horizontal_forward_xz(out[-1])

    for raw_b in clips[1:]:
        b = raw_b.astype(np.float64).copy()
        if align_heading:
            # Prefer actual travel direction of clip B if it moves; otherwise its body forward vector
            b_disp = b[-1, 0, [0, 2]] - b[0, 0, [0, 2]]
            b_fwd = b_disp / np.linalg.norm(b_disp) if np.linalg.norm(b_disp) > 0.25 else _horizontal_forward_xz(b[0])
            ang_b = float(np.arctan2(global_fwd[0], global_fwd[1]) - np.arctan2(b_fwd[0], b_fwd[1]))
            b = _rotate_xz(b, -ang_b, b[0, 0, [0, 2]])

        # Match XZ start position onto end of clip A + carry tiny forward velocity
        v_end = out[-1, 0, [0, 2]] - out[max(0, out.shape[0] - 2), 0, [0, 2]]
        shift_xz = (out[-1, 0, [0, 2]] + 0.5 * v_end) - b[0, 0, [0, 2]]
        b[..., 0] += shift_xz[0]
        b[..., 2] += shift_xz[1]

        k = min(max(2, int(blend_frames)), out.shape[0] // 2, b.shape[0] // 2)
        t = np.linspace(0.0, 1.0, k, dtype=np.float64)[:, None, None]
        w = 0.5 - 0.5 * np.cos(np.pi * t)  # C1 cosine cross-fade
        blended = (1.0 - w) * out[-k:] + w * b[:k]
        out = np.concatenate([out[:-k], blended, b[k:]], axis=0)

    # Shift lowest ground contact cleanly to Y=0 (HumanML3D Y-up)
    min_y = float(np.min(out[:, [7, 8, 10, 11], 1]))
    out[..., 1] -= min_y
    return _smooth_joints(out, sigma=smooth_sigma).astype(np.float32)


def _load_momask_bundle(momask_root: Path, device_str: str):
    """Load MoMask RVQ-VAE, MaskTransformer, ResidualTransformer & LengthEstimator safely under PyTorch 2.6+."""
    import types
    import torch

    # NumPy 1.24+/2.0 removed deprecated aliases & numpy.core.umath_tests (used by MoMask's 2024 utils)
    for alias, target in (("float", np.float64), ("int", np.int64), ("bool", bool), ("object", object), ("complex", np.complex128)):
        if not hasattr(np, alias):
            setattr(np, alias, target)
    if "numpy.core.umath_tests" not in sys.modules:
        um = types.ModuleType("numpy.core.umath_tests")
        um.matrix_multiply = np.matmul  # type: ignore[attr-defined]
        um.inner1d = lambda a, b: np.sum(a * b, axis=-1)  # type: ignore[attr-defined]
        sys.modules["numpy.core.umath_tests"] = um

    cwd_prev = os.getcwd()
    os.chdir(str(momask_root))
    if str(momask_root) not in sys.path:
        sys.path.insert(0, str(momask_root))

    # PyTorch 2.6+ defaults torch.load(weights_only=True); MoMask .tar checkpoints store Namespace/optim state
    orig_load = torch.load

    def _compat_load(*args, **kwargs):
        kwargs.setdefault("weights_only", False)
        return orig_load(*args, **kwargs)

    torch.load = _compat_load  # type: ignore[assignment]
    try:
        from argparse import Namespace
        from gen_t2m import load_len_estimator, load_res_model, load_trans_model, load_vq_model
        from utils.get_opt import get_opt

        device = torch.device(device_str)
        ckpt_dir = "./checkpoints"
        model_opt = get_opt(f"{ckpt_dir}/t2m/{_MASK_NAME}/opt.txt", device=device)
        model_opt.checkpoints_dir = ckpt_dir
        vq_opt = get_opt(f"{ckpt_dir}/t2m/{model_opt.vq_name}/opt.txt", device=device)
        vq_opt.checkpoints_dir = ckpt_dir
        vq_opt.dim_pose = 263
        vq_model, vq_opt = load_vq_model(vq_opt)

        model_opt.num_tokens = vq_opt.nb_code
        model_opt.num_quantizers = vq_opt.num_quantizers
        model_opt.code_dim = vq_opt.code_dim

        res_opt = get_opt(f"{ckpt_dir}/t2m/{_RES_NAME}/opt.txt", device=device)
        res_opt.checkpoints_dir = ckpt_dir
        opt_wrap = Namespace(device=device, name=_MASK_NAME)
        res_model = load_res_model(res_opt, vq_opt, opt_wrap)
        t2m_model = load_trans_model(model_opt, opt_wrap, "latest.tar")
        len_model = load_len_estimator(model_opt)

        for m in (vq_model, res_model, t2m_model, len_model):
            m.eval()
            m.to(device)

        mean = np.load(f"{ckpt_dir}/t2m/{model_opt.vq_name}/meta/mean.npy")
        std = np.load(f"{ckpt_dir}/t2m/{model_opt.vq_name}/meta/std.npy")
        from visualization.joints2bvh import Joint2BVHConvertor
        converter = Joint2BVHConvertor()
        return dict(
            device=device,
            vq=vq_model,
            mask=t2m_model,
            res=res_model,
            len_est=len_model,
            mean=mean,
            std=std,
            converter=converter,
            cwd_prev=cwd_prev,
        )
    except Exception:
        os.chdir(cwd_prev)
        raise
    finally:
        torch.load = orig_load  # type: ignore[assignment]


def _pick_device(requested: str = "auto") -> str:
    import torch
    if requested != "auto":
        return requested
    if torch.cuda.is_available():
        try:
            free_b, _total_b = torch.cuda.mem_get_info()
            if free_b > 950 * 1024 * 1024:  # ~950 MB free VRAM comfortably runs MoMask
                return "cuda:0"
        except Exception:
            return "cuda:0"
    return "cpu"


def _sample_best_beat(
    bundle: dict,
    prompt: str,
    *,
    frames: int = 0,
    candidates: int = 4,
    time_steps: int = 12,
    cond_scale: float = 4.5,
    temperature: float = 1.0,
    seed: int = 42,
) -> Tuple[np.ndarray, float, int]:
    import torch
    import torch.nn.functional as F
    from torch.distributions.categorical import Categorical
    from utils.motion_process import recover_from_ric

    device = bundle["device"]
    torch.manual_seed(seed)
    np.random.seed(seed)

    captions = [prompt] * max(1, int(candidates))
    with torch.no_grad():
        if frames and frames > 0:
            tlen = max(4, min(49, int(round(frames / 4.0))))
            token_lens = torch.full((len(captions),), tlen, dtype=torch.long, device=device)
        else:
            emb = bundle["mask"].encode_text([prompt])
            probs = F.softmax(bundle["len_est"](emb), dim=-1)
            est = int(Categorical(probs).sample().item())
            tlen = max(8, min(49, est))
            token_lens = torch.full((len(captions),), tlen, dtype=torch.long, device=device)

        m_len = tlen * 4
        mids = bundle["mask"].generate(
            captions,
            token_lens,
            timesteps=time_steps,
            cond_scale=cond_scale,
            temperature=temperature,
            topk_filter_thres=0.9,
            gsample=False,
        )
        mids = bundle["res"].generate(mids, captions, token_lens, temperature=1.0, cond_scale=5.0)
        pred = bundle["vq"].forward_decoder(mids).detach().cpu().numpy()

    data = pred * bundle["std"] + bundle["mean"]
    best_j, best_s = None, -1e9
    for k in range(data.shape[0]):
        jd = data[k, :m_len]
        j = recover_from_ric(torch.from_numpy(jd).float(), 22).numpy()
        sc = _score_candidate(j, prompt)
        if sc > best_s:
            best_s = sc
            best_j = j
    return best_j, float(best_s), int(m_len)


def generate_motion_bvh(
    out_bvh: str | Path,
    *,
    prompt: Optional[str] = None,
    frames: int = 0,
    beats: Optional[Sequence[Dict[str, Any]]] = None,
    candidates: int = 4,
    blend_frames: int = 8,
    seed: int = 42,
    device: str = "auto",
    foot_ik: bool = True,
    smooth_sigma: float = 0.55,
    momask_root: str | Path = DEFAULT_MOMASK_ROOT,
) -> Dict[str, Any]:
    """Generate a single-prompt OR multi-beat stitched natural 3D motion `.bvh` via local MoMask."""
    t0 = time.time()
    mroot = Path(momask_root)
    if not is_momask_ready(mroot):
        raise RuntimeError(f"MoMask checkpoints missing under {mroot}")

    if not beats:
        if not prompt:
            raise ValueError("Provide either `prompt` or `beats`")
        beats = [{"prompt": prompt, "frames": frames, "candidates": candidates}]

    out_p = Path(out_bvh).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    dev_str = _pick_device(device)
    bundle = _load_momask_bundle(mroot, dev_str)
    try:
        clips: List[np.ndarray] = []
        beat_meta: List[Dict[str, Any]] = []
        for idx, b in enumerate(beats):
            bp = str(b["prompt"])
            bf = int(b.get("frames", 0))
            bc = int(b.get("candidates", candidates))
            bs = int(b.get("seed", seed + idx * 101))
            j_best, score, mlen = _sample_best_beat(
                bundle, bp, frames=bf, candidates=bc, seed=bs,
                cond_scale=float(b.get("cond_scale", 4.5)),
            )
            clips.append(j_best)
            hips = j_best[:, 0, :]
            beat_meta.append({
                "index": idx,
                "prompt": bp,
                "frames_20fps": mlen,
                "score": round(score, 4),
                "min_hip_y": round(float(np.min(hips[:, 1])), 4),
                "max_hip_y": round(float(np.max(hips[:, 1])), 4),
                "horiz_disp_m": round(float(np.linalg.norm(hips[-1, [0, 2]] - hips[0, [0, 2]])), 4),
            })

        stitched = stitch_joint_sequences(
            clips,
            blend_frames=blend_frames,
            align_heading=True,
            force_direction_xz=(0.0, 1.0),  # standardize travel along HumanML3D +Z
            smooth_sigma=smooth_sigma,
        )
        # Convert stitched 22-joint positions -> single seamless BVH with foot-slide removal!
        _anim, glb = bundle["converter"].convert(
            stitched,
            filename=str(out_p),
            iterations=24,
            foot_ik=foot_ik,
        )
        npy_path = out_p.with_suffix(".npy")
        np.save(str(npy_path), glb)
        elapsed = time.time() - t0
        meta = {
            "bvh_path": str(out_p),
            "npy_path": str(npy_path),
            "device": dev_str,
            "fps": 20,
            "total_frames_20fps": int(glb.shape[0]),
            "duration_sec": round(float(glb.shape[0]) / 20.0, 3),
            "elapsed_sec": round(elapsed, 2),
            "beats": beat_meta,
        }
        out_p.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return meta
    finally:
        os.chdir(bundle["cwd_prev"])


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate natural 3D BVH motion locally via MoMask.")
    ap.add_argument("--prompt", type=str, default="", help="Single text prompt")
    ap.add_argument("--frames", type=int, default=0, help="Target length at 20 fps (0=auto)")
    ap.add_argument("--spec", type=str, default="", help="JSON file containing {'beats': [...]}")
    ap.add_argument("--out", type=str, required=True, help="Output .bvh path")
    ap.add_argument("--candidates", type=int, default=4, help="Batch candidates per beat")
    ap.add_argument("--blend", type=int, default=8, help="Cross-fade overlap frames between beats")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--device", type=str, default="auto")
    ap.add_argument("--no-foot-ik", action="store_true")
    args = ap.parse_args()

    beats = None
    if args.spec:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        beats = spec["beats"] if isinstance(spec, dict) else spec
    meta = generate_motion_bvh(
        args.out,
        prompt=args.prompt or None,
        frames=args.frames,
        beats=beats,
        candidates=args.candidates,
        blend_frames=args.blend,
        seed=args.seed,
        device=args.device,
        foot_ik=not args.no_foot_ik,
    )
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
