"""AMEA MotionBrain v5 — Universal Intelligent Hybrid Animation Engine.

Unifies THREE world-class sources behind ONE simple API (`brain.compose(beats)`):
1. **Real Studio Mocap Bank (Motion Matching)**: Ubisoft LAFAN1 (77 AAA sequences, 4.6h pro athletes)
   + Bandai Namco Research Motiondataset-1 (175 Japanese actor clips: dash, run, punch, kick, slash, dance, bow!)
2. **Local MoMask Neural T2M** (RTX 4050 `cuda:0`) for arbitrary open-ended text prompts NOT in the mocap bank!
3. **Physics-Constrained AML Layer** (`engine/motion_lang/`) for exact contact warps, self-collision, SDF clearance!

Then automatically applies:
- Critically-damped quintic spring inertialization across EVERY beat cut (zero teleport / muddy blends!)
- Exact stance foot-lock 2-bone analytical IK (eliminates foot-skating!)
- Anime exaggeration dial (Disney Principle #10, preserving exact bone lengths!)
- Quantitative human-realism critic (`STUDIO` / `GOOD` / `REJECT` — rejects timid "granny runs", pops, skating!)
- Auto-retry selecting next-best studio take if any beat fails critic!
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from .anime_polish import apply_canonical_to_blender, exaggerate_anime_motion, lock_foot_contacts
from .bvh_fk import CIDX, extract_canonical_motion
from .composer import (
    compose_aerial_combo,
    compose_upper_lower_blend,
    extract_dynamic_roll_window,
    synthesize_wall_slide,
)
from .critic import audit_motion_realism
from .inertializer import inertialize_clips, warp_for_obstacles
from .mocap_bank import (
    DEFAULT_BANK_ROOT,
    DEFAULT_INDEX_PATH,
    build_mocap_index,
    load_mocap_index,
    query_mocap,
)
from engine.motion_lang.physics import BoxSDF


@dataclass
class ComposedSequence:
    fps: float
    joints: np.ndarray              # (T, 21, 3) canonical (+X fwd, +Y left, +Z up)
    contacts: np.ndarray            # (T, 2) boolean foot contacts
    beat_ranges: List[Dict[str, Any]]
    beat_sources: List[Dict[str, Any]]
    critic: Dict[str, Any]
    obstacles: List[BoxSDF] = field(default_factory=list)


class MotionBrain:
    """Intelligent hybrid studio-mocap + neural-T2M + physics motion engine."""

    def __init__(
        self,
        *,
        bank_root: str | Path = DEFAULT_BANK_ROOT,
        index_path: str | Path = DEFAULT_INDEX_PATH,
        fps: float = 24.0,
        license_mode: str = "zero_dataset",
        mocap_dir: Optional[str | Path] = None,
    ):
        """Initialize MotionBrain.

        `license_mode`:
        - `"zero_dataset"` (DEFAULT, GitHub/commercial-safe MIT!): pure biomechanical physics &
          context-aware contact/target IK (`physics_motion.py`). Zero external datasets or NC weights!
        - `"byo_mocap"` (commercial-safe): uses ONLY user-supplied `.bvh` files from `mocap_dir`
          with pure MIT procedural fallback.
        - `"research"` (explicit non-commercial opt-in ONLY): enables locally cached research packs
          (LAFAN1 CC BY-NC-ND 4.0, Bandai Namco CC BY-NC 4.0, MoMask HumanML3D weights).
        """
        self.bank_root = Path(bank_root)
        self.index_path = Path(index_path)
        self.fps = float(fps)
        self.license_mode = str(license_mode).lower().strip()
        self.mocap_dir = Path(mocap_dir) if mocap_dir else None
        if self.license_mode == "zero_dataset":
            self.index: Dict[str, Any] = {"total_clips": 0, "total_windows": 0, "clips": []}
        elif self.license_mode == "byo_mocap":
            if self.mocap_dir and self.mocap_dir.is_dir():
                idx_out = self.mocap_dir / "_amea_index.json"
                self.index = build_mocap_index(self.bank_root, idx_out, cmu_dir=self.mocap_dir, include_default_sources=False)
            else:
                self.index = {"total_clips": 0, "total_windows": 0, "clips": []}
        elif self.license_mode == "research":
            if self.index_path.is_file():
                self.index = load_mocap_index(self.index_path)
            else:
                self.index = build_mocap_index(self.bank_root, self.index_path)
        else:
            raise ValueError(f"Unknown license_mode={license_mode!r}; expected 'zero_dataset', 'byo_mocap', or 'research'")

    def _time_resample(self, seq: np.ndarray, target_frames: int) -> np.ndarray:
        if target_frames <= 2 or seq.shape[0] == target_frames:
            return seq
        t_old = np.linspace(0.0, 1.0, seq.shape[0])
        t_new = np.linspace(0.0, 1.0, target_frames)
        out = np.empty((target_frames, seq.shape[1], 3), dtype=np.float64)
        for j in range(seq.shape[1]):
            for c in range(3):
                out[:, j, c] = np.interp(t_new, t_old, seq[:, j, c])
        return out

    def _trim_to_active_window(self, seq: np.ndarray, target_frames: int, action: str) -> np.ndarray:
        """Trim long studio clips straight to their peak kinetic-energy window (eliminates dead idle padding!)."""
        n = seq.shape[0]
        if n <= target_frames + 8:
            return seq
        act = action.lower()
        # Measure per-frame energy (limbs for combat, hips Z range for jumps, speed for dashes/sprints)
        d = np.linalg.norm(np.diff(seq, axis=0, prepend=seq[:1]), axis=-1)
        if act in ("kick",):
            energy = d[:, CIDX["foot_L"]] + d[:, CIDX["foot_R"]] + 0.3 * d[:, CIDX["hips"]]
        elif act in ("punch", "slash", "strike", "attack"):
            energy = d[:, CIDX["hand_L"]] + d[:, CIDX["hand_R"]] + 0.25 * d[:, CIDX["chest"]]
        elif act in ("jump", "vault", "obstacles"):
            energy = np.abs(seq[:, CIDX["hips"], 2] - np.median(seq[:, CIDX["hips"], 2])) + 0.5 * d[:, CIDX["hips"]]
        else:
            energy = np.mean(d, axis=-1)
        # For discrete strikes/jumps, center window on peak burst (40% wind-up, 60% impact/follow-through)!
        if act in ("kick", "punch", "slash", "strike", "attack", "jump", "vault", "obstacles"):
            ker = np.array([0.1, 0.2, 0.4, 0.2, 0.1], dtype=np.float64)
            sm = np.convolve(energy, ker, mode="same")
            peak_i = int(np.argmax(sm))
            best_start = max(0, min(n - target_frames, peak_i - int(0.42 * target_frames)))
            return seq[best_start:best_start + target_frames].copy()
        # For continuous locomotion (sprint/dash/run/walk), pick highest moving-sum window
        csum = np.concatenate([[0.0], np.cumsum(energy)])
        win_sums = csum[target_frames:] - csum[:-target_frames]
        best_start = int(np.argmax(win_sums))
        return seq[best_start:best_start + target_frames].copy()

    def _extract_momask_beat(self, prompt: str, duration_s: float, seed: int) -> np.ndarray:
        """Fallback to local MoMask RTX 4050 generator when prompt asks for novel arbitrary actions."""
        import tempfile
        from engine.motion.text2motion import generate_motion_bvh
        with tempfile.TemporaryDirectory() as td:
            out_bvh = Path(td) / "beat.bvh"
            frames_20 = max(24, min(192, int(round(duration_s * 20.0))))
            generate_motion_bvh(out_bvh, prompt=prompt, frames=frames_20, candidates=6, seed=seed)
            npy = out_bvh.with_suffix(".npy")
            raw = np.load(str(npy)).astype(np.float64)
        # Convert HumanML3D (22 joints) -> canonical AMEA (21 joints)
        seq = np.zeros((raw.shape[0], 21, 3), dtype=np.float64)
        # Map HumanML3D (X left, Y up, Z fwd) -> canonical (X fwd, Y left, Z up)!
        conv = np.empty_like(raw)
        conv[..., 0] = raw[..., 2]
        conv[..., 1] = raw[..., 0]
        conv[..., 2] = raw[..., 1]
        hm_to_c = {
            "hips": 0, "spine": 3, "chest": 9, "neck": 12, "head": 15,
            "shoulder_L": 13, "upper_arm_L": 16, "lower_arm_L": 18, "hand_L": 20,
            "shoulder_R": 14, "upper_arm_R": 17, "lower_arm_R": 19, "hand_R": 21,
            "upper_leg_L": 1, "lower_leg_L": 4, "foot_L": 7, "toe_L": 10,
            "upper_leg_R": 2, "lower_leg_R": 5, "foot_R": 8, "toe_R": 11,
        }
        for k, hi in hm_to_c.items():
            seq[:, CIDX[k]] = conv[:, hi]
        t_dst = max(8, int(round(duration_s * self.fps)))
        return self._time_resample(seq, t_dst)

    def resolve_beat(
        self,
        beat: Dict[str, Any],
        *,
        obstacles: Sequence[BoxSDF] = (),
        exaggeration: float = 1.0,
    ) -> Tuple[np.ndarray, Dict[str, Any], Dict[str, Any]]:
        """Select & synthesize ANY single or layered combo beat, auto-retrying if critic rejects!"""
        action = str(beat.get("action", "")).lower().strip()
        overlay = str(beat.get("overlay", "")).lower().strip()
        upper_overlay = str(beat.get("upper_overlay", "")).lower().strip()
        style = beat.get("style")
        prefer_src = beat.get("source")
        dur_s = float(beat.get("duration_s", 2.0))
        target_f = max(12, int(round(dur_s * self.fps)))

        # 0) Analytical vertical wall-slide solver (supports `back_brace` & `facing_wall` against any BoxSDF!)
        if action in ("wall_slide", "wallslide", "wall-slide"):
            wall = beat.get("wall") or BoxSDF("wall", (-0.45, -1.8, 0.0), (0.0, 1.8, 4.0), "wall")
            mode = str(beat.get("mode", "back_brace"))
            face_side = str(beat.get("face_side", "+x"))
            start_h = float(beat.get("start_height_m", 2.35))
            seq = synthesize_wall_slide(
                wall, fps=self.fps, duration_s=dur_s, start_height_m=start_h, mode=mode, face_side=face_side
            )
            seq, contacts = lock_foot_contacts(seq, fps=self.fps)
            crit = audit_motion_realism(seq, fps=self.fps, action="wall_slide", contacts=contacts, obstacles=[wall])
            return seq, {
                "source": "wall_physics",
                "name": f"wall_slide_{mode}",
                "mode": mode,
                "wall": wall,
            }, crit

        # 0b) Pure zero-dataset MIT mode OR explicit world `target_pos` -> biomechanical contact/target solver!
        if self.license_mode == "zero_dataset" or beat.get("target_pos") is not None:
            from .physics_motion import synthesize_procedural_beat
            seq = synthesize_procedural_beat(beat, fps=self.fps)
            if upper_overlay:
                over_seq = synthesize_procedural_beat({"action": upper_overlay, "duration_s": dur_s}, fps=self.fps)
                seq = compose_upper_lower_blend(seq, over_seq, blend=float(beat.get("upper_blend", 0.88)))
            seq, contacts = lock_foot_contacts(seq, fps=self.fps)
            c_act = "aerial_combo" if overlay else ("layered" if upper_overlay else (action or "generic"))
            crit = audit_motion_realism(seq, fps=self.fps, action=c_act, contacts=contacts, obstacles=obstacles)
            return seq, {
                "source": "procedural_mit",
                "name": f"mit_{action}" + (f"+{overlay or upper_overlay}" if (overlay or upper_overlay) else ""),
                "license": "MIT",
            }, crit

        # 1) Universal Combinatorial Layering: `overlay` (aerial combo!) or `upper_overlay` (upper/lower blend!)
        if overlay:
            base_beat = {k: v for k, v in beat.items() if k not in ("overlay", "upper_overlay")}
            base_seq, base_src, _ = self.resolve_beat(base_beat, obstacles=(), exaggeration=1.0)
            over_seq, over_src, _ = self.resolve_beat(
                {"action": overlay, "duration_s": max(1.4, dur_s)}, obstacles=(), exaggeration=1.08
            )
            seq = compose_aerial_combo(
                base_seq,
                over_seq,
                fps=self.fps,
                apex_boost_m=float(beat.get("apex_boost_m", 0.55)),
                forward_speed_mps=float(beat.get("forward_speed_mps", 3.2)),
                strike_blend=float(beat.get("strike_blend", 0.94)),
            )
            seq = exaggerate_anime_motion(seq, factor=min(1.12, exaggeration))
            seq, contacts = lock_foot_contacts(seq, fps=self.fps)
            crit = audit_motion_realism(seq, fps=self.fps, action="aerial_combo", contacts=contacts, obstacles=obstacles)
            return seq, {
                "source": f"aerial:{base_src['source']}+{over_src['source']}",
                "name": f"{base_src['name']}+{over_src['name']}",
            }, crit

        if upper_overlay:
            base_beat = {k: v for k, v in beat.items() if k not in ("overlay", "upper_overlay")}
            base_seq, base_src, _ = self.resolve_beat(base_beat, obstacles=(), exaggeration=1.0)
            over_seq, over_src, _ = self.resolve_beat(
                {"action": upper_overlay, "duration_s": max(1.4, dur_s)}, obstacles=(), exaggeration=1.08
            )
            seq = compose_upper_lower_blend(
                base_seq,
                over_seq,
                blend=float(beat.get("upper_blend", 0.90)),
            )
            seq = exaggerate_anime_motion(seq, factor=min(1.10, exaggeration))
            seq, contacts = lock_foot_contacts(seq, fps=self.fps)
            crit = audit_motion_realism(seq, fps=self.fps, action="layered", contacts=contacts, obstacles=obstacles)
            return seq, {
                "source": f"layered:{base_src['source']}+{over_src['source']}",
                "name": f"{base_src['name']}+{over_src['name']}",
            }, crit

        # 2) Explicit prompt-only novel beat -> MoMask (research opt-in) or pure MIT fallback!
        if (not action) and beat.get("prompt"):
            if self.license_mode != "research":
                from .physics_motion import synthesize_procedural_beat
                seq = synthesize_procedural_beat({"action": "guard", "duration_s": dur_s}, fps=self.fps)
                seq, contacts = lock_foot_contacts(seq, fps=self.fps)
                crit = audit_motion_realism(seq, fps=self.fps, action="generic", contacts=contacts, obstacles=obstacles)
                return seq, {"source": "procedural_mit_fallback", "prompt": beat["prompt"], "name": "mit_fallback", "license": "MIT"}, crit
            seq = self._extract_momask_beat(str(beat["prompt"]), dur_s, int(beat.get("seed", 42)))
            seq = exaggerate_anime_motion(seq, factor=exaggeration)
            seq, contacts = lock_foot_contacts(seq, fps=self.fps)
            crit = audit_motion_realism(seq, fps=self.fps, action="generic", contacts=contacts, obstacles=obstacles)
            return seq, {"source": "momask", "prompt": beat["prompt"], "name": "momask_gen"}, crit

        # 3) Dynamic Roll / Dive-Roll from studio fallAndGetUp / ground clips!
        if action in ("roll", "dive_roll", "tuck_roll", "combat_roll"):
            cands = query_mocap("roll", style=style, prefer_source=prefer_src, index=self.index, top_k=6)
            if not cands:
                cands = query_mocap("ground", index=self.index, top_k=6)
            best_roll = None
            best_rkey = (-1, -1e9)
            rank = {"STUDIO": 3, "GOOD": 2, "REJECT": 1}
            for cand in cands:
                data = extract_canonical_motion(cand["path"], target_fps=self.fps, align_heading_x=False, zero_origin_xy=False, max_raw_frames=3600)
                sub = extract_dynamic_roll_window(data["joints"], target_frames=target_f, fps=self.fps)
                sub, contacts = lock_foot_contacts(sub, fps=self.fps)
                crit = audit_motion_realism(sub, fps=self.fps, action="roll", contacts=contacts, obstacles=obstacles)
                key = (rank.get(crit["grade"], 0), -float(sub[:, CIDX["hips"], 2].min()))
                if key > best_rkey:
                    best_rkey = key
                    best_roll = (sub, {"source": cand["source"], "name": cand["name"], "path": cand["path"]}, crit)
                if crit["grade"] == "STUDIO":
                    break
            if best_roll is not None:
                return best_roll

        # 4) Query Real Studio Mocap Bank (LAFAN1 + Bandai Namco + CMU)!
        cands = query_mocap(action, style=style, prefer_source=prefer_src, index=self.index, top_k=6)
        if not cands and beat.get("prompt"):
            seq = self._extract_momask_beat(str(beat["prompt"]), dur_s, int(beat.get("seed", 42)))
            seq = exaggerate_anime_motion(seq, factor=exaggeration)
            seq, contacts = lock_foot_contacts(seq, fps=self.fps)
            crit = audit_motion_realism(seq, fps=self.fps, action=action, contacts=contacts, obstacles=obstacles)
            return seq, {"source": "momask_fallback", "prompt": beat["prompt"], "name": "momask_gen"}, crit
        if not cands:
            raise ValueError(f"No mocap match found for action={action!r} style={style!r}")

        rank = {"STUDIO": 3, "GOOD": 2, "REJECT": 1}
        best_tuple = None
        best_key = (-1, -1e9)
        for cand in cands:
            w = cand["window"]
            data = extract_canonical_motion(
                cand["path"],
                target_fps=self.fps,
                align_heading_x=False,
                zero_origin_xy=False,
                max_raw_frames=max(3600, int(w["f1"] * cand["src_fps"] / self.fps) + 60),
            )
            full = data["joints"]
            a = max(0, int(w["f0"]))
            b = min(full.shape[0], int(w["f1"]))
            sub = full[a:b]
            if sub.shape[0] < 8:
                continue
            # Trim long studio clips straight to their peak active window, then smooth time-warp if close!
            if beat.get("duration_s"):
                if sub.shape[0] > target_f + 8:
                    sub = self._trim_to_active_window(sub, target_f, action)
                else:
                    ratio = dur_s / max(0.25, (sub.shape[0] - 1) / self.fps)
                    if 0.65 <= ratio <= 1.65:
                        sub = self._time_resample(sub, target_f)
            # Re-align heading & origin per slice (travel direction, or pelvis facing for in-place strikes)!
            disp = sub[-1, CIDX["hips"], :2] - sub[0, CIDX["hips"], :2]
            if float(np.linalg.norm(disp)) > 0.30:
                fwd_xy = disp
            else:
                r2l = sub[0, CIDX["upper_leg_L"], :2] - sub[0, CIDX["upper_leg_R"], :2]
                fwd_xy = np.array([r2l[1], -r2l[0]], dtype=np.float64)
            if float(np.linalg.norm(fwd_xy)) > 1e-6:
                yaw = -float(np.arctan2(fwd_xy[1], fwd_xy[0]))
                c_y, s_y = np.cos(yaw), np.sin(yaw)
                piv = sub[0, CIDX["hips"], :2].copy()
                dx, dy = sub[..., 0] - piv[0], sub[..., 1] - piv[1]
                sub = sub.copy()
                sub[..., 0] = piv[0] + c_y * dx - s_y * dy
                sub[..., 1] = piv[1] + s_y * dx + c_y * dy
            sub[..., 0] -= sub[0, CIDX["hips"], 0]
            sub[..., 1] -= sub[0, CIDX["hips"], 1]

            sub = exaggerate_anime_motion(sub, factor=exaggeration)
            sub, contacts = lock_foot_contacts(sub, fps=self.fps)
            crit = audit_motion_realism(sub, fps=self.fps, action=action, contacts=contacts, obstacles=obstacles)
            key = (rank.get(crit["grade"], 0), float(cand["score"]))
            if key > best_key:
                best_key = key
                best_tuple = (sub, {
                    "source": cand["source"],
                    "name": cand["name"],
                    "path": cand["path"],
                    "window": [a, b],
                    "query_score": cand["score"],
                }, crit)
            if crit["grade"] == "STUDIO" and len(cands) >= 2:
                break

        if best_tuple is None:
            raise RuntimeError(f"Failed to extract valid clip for action={action!r}")
        return best_tuple

    def compose(
        self,
        beats: Sequence[Dict[str, Any]],
        *,
        obstacles: Sequence[BoxSDF] = (),
        exaggeration: float = 1.12,
        halflife_s: float = 0.14,
        heading_yaw_rad: float = 0.0,
        lock_feet_after_stitch: bool = True,
    ) -> ComposedSequence:
        """Compile ANY multi-beat sequence into one seamless, foot-locked, critic-verified animation!"""
        clips: List[np.ndarray] = []
        sources: List[Dict[str, Any]] = []
        for b in beats:
            sub, src, crit = self.resolve_beat(b, obstacles=(), exaggeration=float(b.get("exaggeration", exaggeration)))
            src["beat_critic"] = crit
            clips.append(sub)
            sources.append(src)

        # Preserve wall BoxSDF coordinate alignment when the beat is a wall slide
        out_obstacles = list(obstacles)
        shift_back = None
        if len(clips) == 1 and sources[0].get("source") == "wall_physics":
            shift_back = clips[0][0, CIDX["hips"], :2].copy()
            stitched = clips[0].copy()
            ranges = [{"index": 0, "f0": 0, "f1": int(stitched.shape[0])}]
            if sources[0].get("wall") is not None and sources[0]["wall"] not in out_obstacles:
                out_obstacles.append(sources[0]["wall"])
        else:
            stitched, ranges = inertialize_clips(
                clips,
                fps=self.fps,
                halflife_s=halflife_s,
                heading_yaw_rad=heading_yaw_rad,
                # Do NOT chop 18 frames off discrete strikes/jumps/rolls during phase matching!
                match_phase=all(str(b.get("action", "")).lower() in ("walk", "run", "sprint", "dash") and not b.get("overlay") for b in beats),
            )
            if obstacles:
                stitched = warp_for_obstacles(stitched, obstacles)
        if lock_feet_after_stitch:
            stitched, contacts = lock_foot_contacts(stitched, fps=self.fps)
        else:
            from .anime_polish import detect_foot_contacts
            contacts = detect_foot_contacts(stitched, fps=self.fps)

        act_label = "wall_slide" if (len(sources) == 1 and sources[0].get("source") == "wall_physics") else "combo"
        overall_crit = audit_motion_realism(
            stitched, fps=self.fps, action=act_label, contacts=contacts, obstacles=out_obstacles
        )
        return ComposedSequence(
            fps=self.fps,
            joints=stitched,
            contacts=contacts,
            beat_ranges=ranges,
            beat_sources=sources,
            critic=overall_crit,
            obstacles=out_obstacles,
        )

    def apply_to_blender(
        self,
        character: dict,
        seq: ComposedSequence,
        *,
        frame_start: int = 1,
        hand_preset: str = "fist",
        hand_timeline: Optional[Sequence[Tuple[int, str, str]]] = None,
        step_twos: int = 0,
        bake_hair: bool = True,
    ) -> Dict[str, object]:
        return apply_canonical_to_blender(
            character, seq.joints,
            fps=seq.fps, frame_start=frame_start,
            hand_preset=hand_preset, hand_timeline=hand_timeline,
            step_twos=step_twos, bake_hair=bake_hair,
        )
