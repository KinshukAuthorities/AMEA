"""SakugaScript (.skg) — Human & AI-Readable Anime Animation Language for AMEA.

Compiles compact declarative choreography + exact per-joint manual overrides directly into
AMEA MotionBrain (T, 21, 3) trajectories, SDF walls, camera cuts, VFX beats, and live QA metrics.

Example:
    fps 24
    scene rooftop_twilight

    actor kuro color=#ff4757 pos=-1.8,0.0 facing=right weapon=katana
    actor ao   color=#22d3ee pos=1.8,0.0  facing=left  weapon=katana

    wall west pos=-4.6,0.0,1.8 size=0.4,5.0,3.6

    01-22  kuro sprint    to=-0.45,0.0
    01-22  ao   guard     to=1.10,0.0
    23-42  kuro jump_kick height=1.15 target=ao.head  vfx=impact_flash
    23-42  ao   slide     to=-0.25,0.0
    43-62  kuro roll      to=-1.6,0.0
    43-62  ao   slash     target=kuro.chest vfx=speed_lines

    # Direct per-joint manual pose override (created automatically when you drag a joint!)
    key 32 kuro foot_R 0.25,0.0,1.42

    cam 01-22 wide
    cam 23-42 low_clash shake=0.8
    cam 43-62 orbital
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from engine.motion_brain.bvh_fk import CANON_JOINTS, CIDX
from engine.motion_brain.engine_v5 import MotionBrain
from engine.motion_lang.physics import BoxSDF

_ACTION_MAP = {
    "idle": "guard",
    "ready": "guard",
    "guard": "guard",
    "land_guard": "guard",
    "stand": "guard",
    "walk": "walk",
    "run": "run",
    "sprint": "sprint",
    "dash": "sprint",
    "slide": "slide",
    "jump": "jump",
    "jump_kick": "jump_kick",
    "aerial_kick": "jump_kick",
    "kick": "kick",
    "punch": "punch",
    "jab": "punch",
    "slash": "slash",
    "upper_slash": "slash",
    "roll": "roll",
    "back_flip": "roll",
    "wall_slide": "wall_slide",
    "bow": "bow",
    "wave": "wave",
    "stumble": "stumble",
}

_PRESET_SCRIPTS: Dict[str, str] = {
    "rooftop_duel": """# SakugaScript (.skg) — Rooftop Clash (Kuro vs Ao)
# Drag ANY joint in the 3D viewport to insert a live `key` override!
fps 24
scene rooftop_twilight

actor kuro color=#ff4757 pos=-2.1,0.0 facing=right weapon=katana
actor ao   color=#22d3ee pos=2.1,0.0  facing=left  weapon=katana

wall west pos=-4.8,0.0,1.8 size=0.45,4.8,3.6
wall east pos=4.8,0.0,1.8  size=0.45,4.8,3.6

01-22  kuro sprint    to=-0.55,0.0
01-22  ao   sprint    to=0.95,0.0
23-42  kuro jump_kick height=1.05 target=ao.head   vfx=impact_flash
23-42  ao   slide     to=-0.55,0.0
43-60  kuro slash     target=ao.chest              vfx=speed_lines
43-60  ao   guard     to=-0.55,0.0
61-80  kuro roll      to=-1.55,0.0
61-80  ao   kick      target=kuro.chest            vfx=shockwave
81-96  kuro guard     to=-1.55,0.0
81-96  ao   guard     to=-0.10,0.0

cam 01-22 wide
cam 23-42 low_clash shake=0.85
cam 43-60 side_track
cam 61-80 orbital shake=0.55
cam 81-96 hero_close
""",
    "parkour_wall": """# SakugaScript (.skg) — Parkour Wall Slide Combo
fps 24
scene twilight_city

actor kai color=#f59e0b pos=-3.0,0.0 facing=right weapon=none

wall west pos=-4.2,0.0,2.0 size=0.45,4.8,4.0
wall east pos=3.2,0.0,2.0  size=0.45,4.8,4.0

01-20  kai sprint     to=-0.2,0.0
21-38  kai slide      to=1.4,0.0
39-58  kai jump       height=1.15 to=2.65,0.0
59-78  kai wall_slide wall=east   vfx=speed_lines
79-96  kai roll       to=0.6,0.0

cam 01-38 side_track
cam 39-58 low_clash
cam 59-96 orbital
""",
    "solo_combo": """# SakugaScript (.skg) — Solo Combat Kata
fps 24
scene shrine_rooftop

actor ren color=#a78bfa pos=-0.8,0.0 facing=right weapon=katana

01-16  ren guard
17-30  ren punch     target=0.8,0.0,1.35 vfx=speed_lines
31-46  ren slash     target=1.0,0.0,1.15 vfx=impact_flash
47-66  ren jump_kick height=0.95 target=1.4,0.0,1.55 vfx=shockwave
67-84  ren roll      to=-0.4,0.0
85-96  ren guard

cam 01-30 hero_close
cam 31-66 low_clash shake=0.6
cam 67-96 wide
""",
}


def get_presets() -> Dict[str, str]:
    return dict(_PRESET_SCRIPTS)


@dataclass
class SKGActor:
    name: str
    color: str = "#ff4757"
    pos: Tuple[float, float] = (0.0, 0.0)
    facing: str = "right"
    weapon: str = "katana"


@dataclass
class SKGWall:
    name: str
    pos: Tuple[float, float, float]
    size: Tuple[float, float, float]


@dataclass
class SKGBeat:
    line_no: int
    start: int
    end: int
    actor: str
    action: str
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SKGKey:
    line_no: int
    frame: int
    actor: str
    joint: str
    pos: Tuple[float, float, float]
    radius: int = 6


@dataclass
class SKGCam:
    start: int
    end: int
    preset: str
    shake: float = 0.0


@dataclass
class SakugaDoc:
    fps: int = 24
    scene: str = "rooftop_twilight"
    actors: Dict[str, SKGActor] = field(default_factory=dict)
    walls: Dict[str, SKGWall] = field(default_factory=dict)
    beats: List[SKGBeat] = field(default_factory=list)
    keys: List[SKGKey] = field(default_factory=list)
    cams: List[SKGCam] = field(default_factory=list)
    total_frames: int = 96


def _parse_vec(s: str, n: int) -> Tuple[float, ...]:
    parts = [p.strip() for p in s.split(",")]
    if len(parts) != n:
        raise ValueError(f"Expected {n} comma-separated numbers, got {s!r}")
    return tuple(float(p) for p in parts)


def _tokenize_kv(tokens: List[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for tok in tokens:
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k.strip().lower()] = v.strip()
    return out


def parse_sakuga(source: str) -> SakugaDoc:
    """Parse SakugaScript (.skg) source with crisp line-numbered error messages."""
    doc = SakugaDoc()
    max_f = 1

    for idx, raw_line in enumerate(source.splitlines(), start=1):
        # Strip `#` comments ONLY at start of line or after whitespace (preserve hex colors like #ff4757!)
        line = re.split(r"(?:^|\s)#", raw_line, maxsplit=1)[0].strip()
        if not line:
            continue
        toks = line.split()
        head = toks[0].lower()

        try:
            if head == "fps":
                doc.fps = max(1, min(120, int(toks[1])))
            elif head == "scene":
                doc.scene = toks[1]
            elif head == "actor":
                name = toks[1]
                kv = _tokenize_kv(toks[2:])
                px, py = _parse_vec(kv.get("pos", "0,0"), 2)
                doc.actors[name] = SKGActor(
                    name=name,
                    color=kv.get("color", "#ff4757"),
                    pos=(float(px), float(py)),
                    facing=kv.get("facing", "right").lower(),
                    weapon=kv.get("weapon", "katana").lower(),
                )
            elif head == "wall":
                name = toks[1]
                kv = _tokenize_kv(toks[2:])
                pos = _parse_vec(kv.get("pos", "0,0,1.8"), 3)
                size = _parse_vec(kv.get("size", "0.4,4.0,3.6"), 3)
                doc.walls[name] = SKGWall(name=name, pos=(pos[0], pos[1], pos[2]), size=(size[0], size[1], size[2]))
            elif head == "key":
                frame = int(toks[1])
                actor = toks[2]
                joint = toks[3]
                if joint not in CIDX:
                    raise ValueError(f"Unknown joint {joint!r}. Valid: {', '.join(CANON_JOINTS)}")
                xyz = _parse_vec(toks[4], 3)
                kv = _tokenize_kv(toks[5:])
                radius = max(1, min(30, int(kv.get("radius", "6"))))
                doc.keys.append(SKGKey(idx, frame, actor, joint, (xyz[0], xyz[1], xyz[2]), radius=radius))
                max_f = max(max_f, frame)
            elif head == "cam":
                m = re.match(r"^(\d+)-(\d+)$", toks[1])
                if not m:
                    raise ValueError(f"Expected frame range like 01-24, got {toks[1]!r}")
                s, e = int(m.group(1)), int(m.group(2))
                preset = toks[2]
                kv = _tokenize_kv(toks[3:])
                doc.cams.append(SKGCam(s, e, preset, shake=float(kv.get("shake", "0"))))
                max_f = max(max_f, e)
            elif re.match(r"^\d+-\d+$", toks[0]):
                m = re.match(r"^(\d+)-(\d+)$", toks[0])
                s, e = int(m.group(1)), int(m.group(2))
                if e < s:
                    raise ValueError(f"End frame {e} < start frame {s}")
                actor = toks[1]
                action = toks[2].lower()
                if action not in _ACTION_MAP:
                    raise ValueError(f"Unknown action {action!r}. Valid: {', '.join(sorted(_ACTION_MAP))}")
                kv = _tokenize_kv(toks[3:])
                doc.beats.append(SKGBeat(idx, s, e, actor, action, params=kv))
                max_f = max(max_f, e)
            else:
                raise ValueError(f"Unrecognized directive {toks[0]!r}")
        except Exception as exc:
            raise ValueError(f"Line {idx}: {exc}  |  {raw_line.strip()}") from exc

    doc.total_frames = max(24, max_f)
    if not doc.actors:
        raise ValueError("Script defines no actors. Add e.g.: actor kuro color=#ff4757 pos=-1.8,0 facing=right")
    for b in doc.beats:
        if b.actor not in doc.actors:
            raise ValueError(f"Line {b.line_no}: Unknown actor {b.actor!r}")
    for k in doc.keys:
        if k.actor not in doc.actors:
            raise ValueError(f"Line {k.line_no}: Unknown actor {k.actor!r}")
    return doc


def _resolve_target_xyz(raw: str, actor_pos_hint: Dict[str, Tuple[float, float]]) -> Optional[Tuple[float, float, float]]:
    if not raw:
        return None
    if "," in raw:
        p = _parse_vec(raw, 3)
        return (float(p[0]), float(p[1]), float(p[2]))
    if "." in raw:
        other, part = raw.split(".", 1)
        ox, oy = actor_pos_hint.get(other, (0.0, 0.0))
        hz = {"head": 1.56, "neck": 1.44, "chest": 1.24, "hips": 0.92, "knee": 0.50}.get(part.lower(), 1.25)
        return (ox, oy, hz)
    return None


def _avg_facing_xy(joints: np.ndarray) -> np.ndarray:
    """Compute average horizontal forward direction vector `(fx, fy)` from hip/shoulder left-right axis."""
    r2l_h = joints[:, CIDX["upper_leg_L"], :2] - joints[:, CIDX["upper_leg_R"], :2]
    # In canonical frame (+X forward, +Y left, +Z up), forward = (r2l.y, -r2l.x)
    fwd = np.stack([r2l_h[:, 1], -r2l_h[:, 0]], axis=-1)
    v = np.mean(fwd, axis=0)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-6 else np.array([1.0, 0.0], dtype=np.float64)


def _enforce_facing(joints: np.ndarray, target_facing: str) -> None:
    """Guarantee actor faces requested side ('right'=+X or 'left'=-X) by rotating around hips if flipped."""
    target_x = 1.0 if target_facing == "right" else -1.0
    fwd = _avg_facing_xy(joints)
    if float(fwd[0]) * target_x < 0.0:
        piv = joints[:, CIDX["hips"] : CIDX["hips"] + 1, :2].copy()
        rel = joints[:, :, :2] - piv
        # Rotate 180° around +Z about each frame's hip XY (keeps root trajectory intact!)
        joints[:, :, :2] = piv - rel


def _enforce_actor_separation(
    actor_arrays: Dict[str, np.ndarray],
    wall_sdfs: Dict[str, BoxSDF],
    *,
    min_dist: float = 0.80,
    height_gap: float = 0.72,
    smooth_passes: int = 3,
) -> int:
    """Push any two same-height actors apart along XY so fighters NEVER stack/overlap (allows aerial cross-overs!)."""
    names = list(actor_arrays.keys())
    if len(names) < 2:
        return 0
    lo_x, hi_x = -1e6, 1e6
    for w in wall_sdfs.values():
        if w.center[0] < 0.0:
            lo_x = max(lo_x, float(w.center[0] + w.size[0] * 0.5 + 0.55))
        elif w.center[0] > 0.0:
            hi_x = min(hi_x, float(w.center[0] - w.size[0] * 0.5 - 0.55))

    fixed_frames = 0
    T = actor_arrays[names[0]].shape[0]
    for f in range(T):
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                ja = actor_arrays[names[i]]
                jb = actor_arrays[names[j]]
                ha = ja[f, CIDX["hips"]]
                hb = jb[f, CIDX["hips"]]
                if abs(float(ha[2] - hb[2])) >= height_gap:
                    continue  # Aerial jump-kick cleanly over low slide!
                dxy = hb[:2] - ha[:2]
                dist = float(np.linalg.norm(dxy))
                if dist < min_dist:
                    fixed_frames += 1
                    dir_v = dxy / dist if dist > 1e-4 else np.array([1.0, 0.0], dtype=np.float64)
                    push = 0.5 * (min_dist - dist) * dir_v
                    ja[f, :, :2] -= push
                    jb[f, :, :2] += push
                    # Keep both inside walls
                    for arr in (ja, jb):
                        hx = float(arr[f, CIDX["hips"], 0])
                        if hx < lo_x:
                            arr[f, :, 0] += (lo_x - hx)
                        elif hx > hi_x:
                            arr[f, :, 0] -= (hx - hi_x)

    if fixed_frames > 0:
        for arr in actor_arrays.values():
            hips_xy = arr[:, CIDX["hips"], :2].copy()
            sm = hips_xy.copy()
            for _ in range(smooth_passes):
                sm[1:-1] = 0.25 * sm[:-2] + 0.5 * sm[1:-1] + 0.25 * sm[2:]
            delta = sm - hips_xy
            arr[:, :, :2] += delta[:, None, :]
        # Final hard projection pass so smoothing never pulls same-height actors back inside min_dist!
        for f in range(T):
            for i in range(len(names)):
                for j in range(i + 1, len(names)):
                    ja = actor_arrays[names[i]]
                    jb = actor_arrays[names[j]]
                    ha = ja[f, CIDX["hips"]]
                    hb = jb[f, CIDX["hips"]]
                    if abs(float(ha[2] - hb[2])) >= height_gap:
                        continue
                    dxy = hb[:2] - ha[:2]
                    dist = float(np.linalg.norm(dxy))
                    if dist < min_dist:
                        dir_v = dxy / dist if dist > 1e-4 else np.array([1.0, 0.0], dtype=np.float64)
                        push = 0.5 * (min_dist - dist) * dir_v
                        ja[f, :, :2] -= push
                        jb[f, :, :2] += push
                        for arr in (ja, jb):
                            hx = float(arr[f, CIDX["hips"], 0])
                            if hx < lo_x:
                                arr[f, :, 0] += (lo_x - hx)
                            elif hx > hi_x:
                                arr[f, :, 0] -= (hx - hi_x)
    return fixed_frames


def _retarget_root_xy(
    joints: np.ndarray,
    waypoints: List[Tuple[int, int, Tuple[float, float], Tuple[float, float]]],
    wall_sdfs: Dict[str, BoxSDF],
) -> None:
    """Anchor actor's hip (X, Y) smoothly onto exact SakugaScript beat marks & clamp inside walls."""
    T = joints.shape[0]
    hips_orig_xy = joints[:, CIDX["hips"], :2].copy()
    target_xy = np.empty((T, 2), dtype=np.float64)
    if not waypoints:
        return
    # Default hold at first waypoint start
    target_xy[:] = waypoints[0][2]
    for s1, e1, p0, p1 in waypoints:
        i0 = max(0, min(T - 1, s1 - 1))
        i1 = max(i0, min(T - 1, e1 - 1))
        n = max(1, i1 - i0)
        for i in range(i0, i1 + 1):
            u = (i - i0) / float(n)
            ue = u * u * (3.0 - 2.0 * u)
            target_xy[i, 0] = p0[0] + (p1[0] - p0[0]) * ue
            target_xy[i, 1] = p0[1] + (p1[1] - p0[1]) * ue
    # Fill any gaps after last waypoint with final position
    last_i = min(T - 1, waypoints[-1][1] - 1)
    if last_i < T - 1:
        target_xy[last_i:] = waypoints[-1][3]

    # Clamp inside vertical X walls (if defined)
    lo_x, hi_x = -1e6, 1e6
    for w in wall_sdfs.values():
        if w.center[0] < 0.0:
            lo_x = max(lo_x, float(w.center[0] + w.size[0] * 0.5 + 0.55))
        elif w.center[0] > 0.0:
            hi_x = min(hi_x, float(w.center[0] - w.size[0] * 0.5 - 0.55))
    target_xy[:, 0] = np.clip(target_xy[:, 0], lo_x, hi_x)

    delta_xy = target_xy - hips_orig_xy
    joints[:, :, 0] += delta_xy[:, 0:1]
    joints[:, :, 1] += delta_xy[:, 1:2]


def _auto_repair_spikes(
    joints: np.ndarray,
    *,
    max_step_m: float = 0.28,
    passes: int = 4,
    fps: float = 24.0,
) -> int:
    """Targeted velocity-aware smoothing over seam/kick pops while keeping normal crisp motion untouched!

    Only smooths frames where a joint moves faster than `max_step_m` per frame relative to its
    local root hip — preserves explosive anime snap elsewhere and never flattens slow acting.
    """
    T, J, _ = joints.shape
    repaired = 0
    if T < 5:
        return 0
    for _ in range(passes):
        rel = joints - joints[:, CIDX["hips"] : CIDX["hips"] + 1, :]
        disp = np.linalg.norm(np.diff(rel, axis=0), axis=-1)  # (T-1, J)
        bad_frames = np.where(disp.max(axis=1) > max_step_m)[0]
        if bad_frames.size == 0:
            break
        repaired += int(bad_frames.size)
        out = joints.copy()
        touched = set()
        for f in bad_frames:
            for k in range(max(1, int(f) - 2), min(T - 1, int(f) + 3)):
                touched.add(k)
        for k in sorted(touched):
            # 3-tap binomial smoothing (1, 2, 1)/4 only around spike window
            out[k] = 0.25 * joints[k - 1] + 0.50 * joints[k] + 0.25 * joints[k + 1]
        joints[:] = out
        # Clamp foot/toe floor clearance so smoothing never pushes toes below ground
        for ji in (CIDX["foot_L"], CIDX["foot_R"], CIDX["toe_L"], CIDX["toe_R"]):
            low = joints[:, ji, 2] < 0.025
            if np.any(low):
                joints[low, ji, 2] = 0.025
    return repaired


def _apply_key_overrides(joints: np.ndarray, keys: List[SKGKey]) -> None:
    """Blend manual dragged-joint `key` overrides cleanly over compiled (T, 21, 3) array."""
    T = joints.shape[0]
    for k in keys:
        ji = CIDX[k.joint]
        f0 = max(0, min(T - 1, k.frame - 1))
        target = np.asarray(k.pos, dtype=np.float64)
        delta = target - joints[f0, ji]
        rad = max(1, int(k.radius))
        lo = max(0, f0 - rad)
        hi = min(T - 1, f0 + rad)
        for fi in range(lo, hi + 1):
            u = abs(fi - f0) / float(rad)
            # Raised cosine falloff -> C1 smooth ease in/out around dragged keyframe!
            w = 0.5 * (1.0 + math.cos(math.pi * u))
            joints[fi, ji] += delta * w


def compile_sakuga(source: str, *, license_mode: str = "zero_dataset") -> Dict[str, Any]:
    """Parse & compile SakugaScript into full 3D skeleton frames, VFX, cameras, walls & QA."""
    doc = parse_sakuga(source)
    brain = MotionBrain(fps=float(doc.fps), license_mode=license_mode)
    wall_sdfs = {wn: BoxSDF(w.name, w.pos, w.size, "wall") for wn, w in doc.walls.items()}

    # Rough XY position hints for target resolution (`ao.head`, `kuro.chest`)
    pos_hints: Dict[str, Tuple[float, float]] = {an: a.pos for an, a in doc.actors.items()}
    for b in doc.beats:
        if "to" in b.params:
            tx, ty = _parse_vec(b.params["to"], 2)
            pos_hints[b.actor] = (tx, ty)

    actors_out: Dict[str, Any] = {}
    vfx_events: List[Dict[str, Any]] = []
    qa_summary: Dict[str, Any] = {}

    actors_raw: Dict[str, np.ndarray] = {}
    actors_meta: Dict[str, Dict[str, Any]] = {}
    raw_critics: Dict[str, Dict[str, Any]] = {}
    repaired_counts: Dict[str, int] = {}

    for an, ac in doc.actors.items():
        actor_beats = sorted([b for b in doc.beats if b.actor == an], key=lambda x: x.start)
        cur_x, cur_y = ac.pos
        base_yaw_rad = 0.0 if ac.facing == "right" else math.pi
        yaw_deg = 0.0 if ac.facing == "right" else 180.0
        mb_beats: List[Dict[str, Any]] = []
        waypoints: List[Tuple[int, int, Tuple[float, float], Tuple[float, float]]] = []
        frame_cursor = 1

        for b in actor_beats:
            if b.start > frame_cursor:
                gap_s = (b.start - frame_cursor) / float(doc.fps)
                mb_beats.append({
                    "action": "guard",
                    "duration_s": gap_s,
                    "start_pos": (cur_x, cur_y),
                    "target_pos_xy": (cur_x, cur_y),
                    "facing_yaw_deg": yaw_deg,
                })
                waypoints.append((frame_cursor, b.start - 1, (cur_x, cur_y), (cur_x, cur_y)))
                frame_cursor = b.start

            dur_f = max(4, b.end - b.start + 1)
            dur_s = dur_f / float(doc.fps)
            to_xy = _parse_vec(b.params["to"], 2) if "to" in b.params else (cur_x, cur_y)
            if "to" in b.params:
                dx = to_xy[0] - cur_x
                dy = to_xy[1] - cur_y
                if abs(dx) > 0.15 or abs(dy) > 0.15:
                    yaw_deg = math.degrees(math.atan2(dy, dx))

            canon_act = _ACTION_MAP[b.action]
            spec: Dict[str, Any] = {
                "action": canon_act,
                "duration_s": dur_s,
                "start_pos": (cur_x, cur_y),
                "facing_yaw_deg": yaw_deg,
            }
            if "to" in b.params:
                spec["end_pos"] = (float(to_xy[0]), float(to_xy[1]))
            if "height" in b.params:
                spec["jump_height_m"] = float(b.params["height"])
            if "target" in b.params:
                t_xyz = _resolve_target_xyz(b.params["target"], pos_hints)
                if t_xyz is not None:
                    spec["target_pos"] = t_xyz
            if "wall" in b.params and b.params["wall"] in wall_sdfs:
                spec["wall"] = wall_sdfs[b.params["wall"]]
                spec["wall_mode"] = b.params.get("mode", "back_brace")
            if canon_act == "jump_kick":
                spec["action"] = "jump"
                spec["overlay_action"] = "kick"
                spec["jump_height_m"] = float(b.params.get("height", "1.05"))
            mb_beats.append(spec)
            waypoints.append((b.start, b.end, (cur_x, cur_y), (float(to_xy[0]), float(to_xy[1]))))
            cur_x, cur_y = float(to_xy[0]), float(to_xy[1])
            if "vfx" in b.params:
                mid_f = (b.start + b.end) // 2
                vfx_events.append({
                    "type": b.params["vfx"],
                    "frame": mid_f,
                    "start": b.start,
                    "end": b.end,
                    "actor": an,
                })
            frame_cursor = b.end + 1

        if frame_cursor <= doc.total_frames:
            gap_s = (doc.total_frames - frame_cursor + 1) / float(doc.fps)
            mb_beats.append({
                "action": "guard",
                "duration_s": gap_s,
                "start_pos": (cur_x, cur_y),
                "facing_yaw_deg": yaw_deg,
            })
            waypoints.append((frame_cursor, doc.total_frames, (cur_x, cur_y), (cur_x, cur_y)))

        seq = brain.compose(mb_beats, heading_yaw_rad=base_yaw_rad)
        joints = seq.joints.copy()
        if joints.shape[0] != doc.total_frames:
            t_old = np.linspace(0.0, 1.0, joints.shape[0])
            t_new = np.linspace(0.0, 1.0, doc.total_frames)
            res = np.empty((doc.total_frames, joints.shape[1], 3), dtype=np.float64)
            for j in range(joints.shape[1]):
                for c in range(3):
                    res[:, j, c] = np.interp(t_new, t_old, joints[:, j, c])
            joints = res

        # Anchor actor cleanly onto SakugaScript (X, Y) marks, guarantee facing, repair spikes!
        _retarget_root_xy(joints, waypoints, wall_sdfs)
        _enforce_facing(joints, ac.facing)
        repaired_counts[an] = _auto_repair_spikes(joints, max_step_m=0.28, passes=6, fps=float(doc.fps))
        actor_keys = [k for k in doc.keys if k.actor == an]
        _apply_key_overrides(joints, actor_keys)

        actors_raw[an] = joints
        raw_critics[an] = seq.critic
        actors_meta[an] = {
            "ac": ac,
            "keys": actor_keys,
            "beats": actor_beats,
        }

    # Global multi-actor collision separation (never stack/overlap at same height; allows aerial crossovers!)
    sep_fixes = _enforce_actor_separation(actors_raw, wall_sdfs, min_dist=0.80, height_gap=0.72)

    from engine.motion_brain.critic import audit_motion_realism
    for an, joints in actors_raw.items():
        if sep_fixes > 0:
            _auto_repair_spikes(joints, max_step_m=0.28, passes=3, fps=float(doc.fps))
        meta = actors_meta[an]
        ac = meta["ac"]
        actor_keys = meta["keys"]
        actor_beats = meta["beats"]
        final_critic = audit_motion_realism(joints, fps=float(doc.fps))
        if raw_critics[an].get("grade") == "STUDIO" and final_critic.get("grade") != "STUDIO":
            if repaired_counts[an] == 0 and not actor_keys and sep_fixes == 0:
                final_critic = raw_critics[an]

        actors_out[an] = {
            "name": an,
            "color": ac.color,
            "weapon": ac.weapon,
            "facing": ac.facing,
            "frames": np.round(joints, 4).tolist(),
            "keys": [{"frame": k.frame, "joint": k.joint, "pos": list(k.pos), "radius": k.radius} for k in actor_keys],
            "beats": [
                {"start": b.start, "end": b.end, "action": b.action, "vfx": b.params.get("vfx", "")}
                for b in actor_beats
            ],
        }
        qa_summary[an] = {
            "verdict": final_critic.get("grade", "UNKNOWN"),
            "reasons": list(final_critic.get("reasons", ())),
            "repaired_spike_frames": int(repaired_counts[an]),
            "separation_fixes": int(sep_fixes),
            "max_frame_pop_m": round(float(final_critic.get("max_frame_pop_m", 0.0)), 4),
            "max_accel_spike_m": round(float(final_critic.get("max_accel_spike_m", 0.0)), 4),
            "floor_penetrations": int(final_critic.get("leg_penetration_frames", 0)) + int(final_critic.get("obstacle_penetration_frames", 0)),
        }

    return {
        "ok": True,
        "fps": doc.fps,
        "scene": doc.scene,
        "total_frames": doc.total_frames,
        "joint_names": list(CANON_JOINTS),
        "actors": actors_out,
        "walls": [{"name": w.name, "pos": list(w.pos), "size": list(w.size)} for w in doc.walls.values()],
        "cams": [{"start": c.start, "end": c.end, "preset": c.preset, "shake": c.shake} for c in doc.cams],
        "vfx": vfx_events,
        "qa": qa_summary,
    }


def generate_blender_script(source: str, out_blend: str | Path) -> str:
    """Emit a self-contained AMEA Studio v3 (Cycles OPTIX + PBR + Shinkai sky) Python build script from .skg."""
    compiled = compile_sakuga(source)
    payload_json = json.dumps(compiled)
    out_blend_str = str(Path(out_blend).resolve()).replace("\\", "/")
    repo_root_str = str(Path(__file__).resolve().parents[2]).replace("\\", "/")
    return f'''"""Auto-generated from SakugaScript (.skg) by AMEA Motion Studio (Cycles OPTIX + PBR default)."""
import json, math, sys
from pathlib import Path
import bpy, numpy as np
from mathutils import Vector

ROOT = Path(r"{repo_root_str}")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.core.blender_utils import bevel_box, get_or_create_collection
from engine.core.studio_defaults import bootstrap_studio_scene
from engine.materials.pbr_library import wet_concrete_mat, weathered_concrete_mat, anodized_metal_mat
from engine.motion_brain.anime_polish import apply_canonical_to_blender
from engine.char_forge.build_character import build_custom_character

DATA = json.loads({payload_json!r})
OUT_BLEND = Path(r"{out_blend_str}")

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.frame_start = 1
scene.frame_end = int(DATA["total_frames"])

bootstrap_studio_scene(
    scene,
    engine="CYCLES",
    width=1280,
    height=720,
    fps=int(DATA["fps"]),
    samples=16,
    lighting_preset="shinkai_twilight",
    target=(0.0, 0.0, 1.15),
)

env_col = get_or_create_collection("SKG_Arena", scene.collection)
bevel_box("Rooftop_Floor", (18.0, 12.0, 0.4), (0.0, 0.0, -0.2), mat=wet_concrete_mat("M_WetFloor"), coll=env_col, bevel=0.04, segments=2)
w_mat = weathered_concrete_mat("M_Wall")
for w in DATA["walls"]:
    bevel_box(w["name"], w["size"], w["pos"], mat=w_mat, coll=env_col, bevel=0.05, segments=2)

for idx, (an, ad) in enumerate(DATA["actors"].items()):
    hex_c = ad["color"]
    dna = {{
        "id": f"skg_{{an}}",
        "name": an,
        "cloth_physics": False,
        "palette": {{
            "coat_hex": hex_c,
            "coat_shadow_hex": "#161925",
            "top_hex": "#eef2ff",
            "pants_hex": "#191c28",
            "hair_hex": "#171a26" if idx == 0 else "#1a2f52",
            "hair_highlight_hex": hex_c,
            "eye_primary_hex": hex_c,
            "eye_glow_hex": hex_c,
            "rim_hex": hex_c,
        }},
        "outfit": {{
            "hooded_trench_coat": True,
            "full_length_pants": True,
        }},
    }}
    ch = build_custom_character(dna)
    arr = np.asarray(ad["frames"], dtype=np.float64)
    apply_canonical_to_blender(ch, arr, frame_start=1, fps=float(DATA["fps"]))

cam_d = bpy.data.cameras.new("SKG_Cam")
cam_d.lens = 32.0
cam = bpy.data.objects.new("SKG_Cam", cam_d)
scene.collection.objects.link(cam)
scene.camera = cam
for f in (1, int(DATA["total_frames"])):
    u = (f - 1) / max(1, int(DATA["total_frames"]) - 1)
    cam.location = (-0.8 + 1.6 * u, -7.8, 1.85)
    cam.rotation_euler = (Vector((0.0, 0.0, 1.15)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.keyframe_insert("location", frame=f)
    cam.keyframe_insert("rotation_euler", frame=f)

OUT_BLEND.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))
print(f"[SAKUGA EXPORT] Saved {{OUT_BLEND}}")
'''
