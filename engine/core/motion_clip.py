"""Animation motion toolkit: monotone cubic splines, 2nd-order damped springs, alive drift & Slotted Action baking."""
from __future__ import annotations

import math
from typing import Iterable, List, Optional, Sequence, Tuple
import numpy as np


class Clip:
    """Eased procedural animation curve bank (monotone Hermite: never overshoots!)."""

    def __init__(self, frame_count: int, pad: int = 4, fps: float = 24.0):
        self.N = int(frame_count)
        self.fps = float(fps)
        self.bf = np.arange(1 - pad, self.N + pad + 1, dtype=np.float64)
        self.f = self.bf.copy()
        self.n = len(self.f)
        self.t = (self.f - 1.0) / self.fps

    def c(self, *keys: Tuple[float, float]) -> np.ndarray:
        """Monotone cubic Hermite spline through (frame, value) keys."""
        sk = sorted(keys, key=lambda kv: kv[0])
        x = np.array([k[0] for k in sk], dtype=np.float64)
        y = np.array([k[1] for k in sk], dtype=np.float64)
        f = np.clip(self.f, x[0], x[-1])
        if len(x) == 1:
            return np.full(self.n, y[0], dtype=np.float64)
        h = np.maximum(np.diff(x), 1e-6)
        d = np.diff(y) / h
        m = np.zeros(len(x), dtype=np.float64)
        for i in range(1, len(x) - 1):
            if d[i - 1] * d[i] > 0.0:
                w1 = 2.0 * h[i] + h[i - 1]
                w2 = h[i] + 2.0 * h[i - 1]
                m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
        i = np.clip(np.searchsorted(x, f, side="right") - 1, 0, len(x) - 2)
        s = (f - x[i]) / h[i]
        h00 = 2.0 * s ** 3 - 3.0 * s ** 2 + 1.0
        h10 = s ** 3 - 2.0 * s ** 2 + s
        h01 = -2.0 * s ** 3 + 3.0 * s ** 2
        h11 = s ** 3 - s ** 2
        return h00 * y[i] + h10 * h[i] * m[i] + h01 * y[i + 1] + h11 * h[i] * m[i + 1]

    def v(self, *keys: Tuple[float, Sequence[float]]) -> np.ndarray:
        dim = len(keys[0][1])
        return np.stack([self.c(*[(k[0], float(k[1][j])) for k in keys]) for j in range(dim)], axis=-1)

    def const(self, val: float) -> np.ndarray:
        return np.full(self.n, float(val), dtype=np.float64)

    def drift(self, amp: float, hz: float, seed: int = 0) -> np.ndarray:
        """Alive organic moving-hold motion (sum of incommensurate sine harmonics)."""
        r = np.random.default_rng(seed)
        o = np.zeros(self.n, dtype=np.float64)
        for k, a in ((1.0, 1.0), (1.73, 0.50), (2.91, 0.22)):
            o += a * np.sin(2.0 * math.pi * hz * k * self.t + float(r.random()) * 6.2831853)
        return float(amp) * o / 1.4

    def delay(self, arr: np.ndarray, frames: float) -> np.ndarray:
        arr = np.asarray(arr, dtype=np.float64)
        if arr.ndim == 1:
            return np.interp(self.f - frames, self.f, arr)
        return np.stack([np.interp(self.f - frames, self.f, arr[:, j]) for j in range(arr.shape[1])], axis=-1)

    def spring(self, x: np.ndarray, hz: float = 3.2, zeta: float = 0.42, sub: int = 16) -> np.ndarray:
        """Sub-stepped 2nd-order damped spring follow-through for overlap & overshoot."""
        x = np.asarray(x, dtype=np.float64)
        w = 2.0 * math.pi * float(hz)
        dt = (1.0 / self.fps) / int(sub)
        out = np.zeros_like(x)
        p = x[0].copy() if x.ndim > 1 else float(x[0])
        vel = p * 0.0
        for i in range(self.n):
            a = x[max(i - 1, 0)]
            b = x[i]
            for k in range(sub):
                tgt = a + (b - a) * ((k + 1) / sub)
                acc = w * w * (tgt - p) - 2.0 * zeta * w * vel
                vel = vel + acc * dt
                p = p + vel * dt
            out[i] = p
        return out

    def pulse(self, beats: Sequence[Tuple[float, float]], width: float = 1.6, decay: float = 5.0) -> np.ndarray:
        o = np.zeros(self.n, dtype=np.float64)
        for f0, a in beats:
            dx = self.f - float(f0)
            e = np.where(dx < 0.0, np.exp(-(dx / width) ** 2), np.exp(-np.maximum(dx, 0.0) / decay))
            o = np.maximum(o, float(a) * e)
        return o


def smooth_1d(arr: np.ndarray, passes: int = 1) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float64).copy()
    k = np.array([0.25, 0.5, 0.25])
    for _ in range(passes):
        if a.ndim == 1:
            a = np.convolve(np.pad(a, 1, mode="edge"), k, mode="valid")
        else:
            a = np.stack([np.convolve(np.pad(a[:, j], 1, mode="edge"), k, mode="valid") for j in range(a.shape[1])], axis=-1)
    return a


def _channelbag(idb):
    import bpy
    ad = idb.animation_data_create()
    if ad.action is None:
        act = bpy.data.actions.new(f"{idb.name}_act")
        slot = act.slots.new(id_type=idb.id_type, name=idb.name)
        ad.action = act
        ad.action_slot = slot
        layer = act.layers.new("Main")
        layer.strips.new(type="KEYFRAME")
    act = ad.action
    if not hasattr(act, "layers") or len(act.layers) == 0:
        layer = act.layers.new("Main")
        layer.strips.new(type="KEYFRAME")
    return act.layers[0].strips[0].channelbag(ad.action_slot, ensure=True)


def bake(idb, path: str, frames: Sequence[float] | np.ndarray, arr: np.ndarray, index: int = -1, interp: str = "LINEAR") -> None:
    """Fast NumPy batch F-curve baker compatible with Blender 5.2 Slotted Actions."""
    cb = _channelbag(idb)
    data = np.asarray(arr, dtype=np.float64)
    if data.ndim == 1:
        data = data[:, None]
        idxs = [max(index, 0)]
    else:
        idxs = list(range(data.shape[1]))
    fr = np.asarray(frames, dtype=np.float32)
    n = len(fr)
    interp_code = {"CONSTANT": 0, "LINEAR": 1, "BEZIER": 2}.get(interp.upper(), 1)
    for j, i in enumerate(idxs):
        for old in [c for c in cb.fcurves if c.data_path == path and c.array_index == i]:
            cb.fcurves.remove(old)
        fc = cb.fcurves.new(path, index=i)
        fc.keyframe_points.add(n)
        co = np.empty(n * 2, dtype=np.float32)
        co[0::2] = fr
        co[1::2] = data[:, j].astype(np.float32)
        fc.keyframe_points.foreach_set("co", co)
        fc.keyframe_points.foreach_set("interpolation", np.full(n, interp_code, dtype=np.int32))
        fc.update()


def bake_euler_deg(obj, frames: np.ndarray, rx_deg, ry_deg, rz_deg) -> None:
    n = len(frames)
    rx = np.broadcast_to(np.asarray(rx_deg, float), (n,))
    ry = np.broadcast_to(np.asarray(ry_deg, float), (n,))
    rz = np.broadcast_to(np.asarray(rz_deg, float), (n,))
    obj.rotation_mode = "XYZ"
    bake(obj, "rotation_euler", frames, np.stack([np.radians(rx), np.radians(ry), np.radians(rz)], axis=-1))


def bake_quat_list(obj, frames: np.ndarray, quats) -> None:
    """Hemisphere-continuous quaternion baker (kills 360-degree flip artifacts)."""
    arr = np.zeros((len(quats), 4), dtype=np.float64)
    prev = None
    for i, q in enumerate(quats):
        qc = q.copy()
        if prev is not None and prev.dot(qc) < 0.0:
            qc.negate()
        arr[i] = (qc.w, qc.x, qc.y, qc.z)
        prev = qc
    obj.rotation_mode = "QUATERNION"
    bake(obj, "rotation_quaternion", frames, arr)


def limit_quat_rate(quats, max_deg_per_frame: float = 32.0):
    """Clamp per-frame angular velocity to prevent unnatural wrist/head snaps."""
    out = []
    prev = None
    mx = math.radians(max_deg_per_frame)
    for q in quats:
        qc = q.copy()
        if prev is not None:
            if prev.dot(qc) < 0.0:
                qc.negate()
            ang = prev.rotation_difference(qc).angle
            if ang > mx:
                qc = prev.slerp(qc, mx / ang)
        out.append(qc)
        prev = qc
    return out
