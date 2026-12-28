"""Pure-NumPy SDF modeling, welded pole-free QuadSphere shrink-wrap, twisted braid/rope & noise suite.

Runs cleanly inside Blender's bundled Python AND system Python (zero bpy dependency).
"""
from __future__ import annotations

import math
from typing import Callable, Optional, Sequence, Tuple
import numpy as np

# ------------------------------------------------------------------ deterministic gradient noise
_rng = np.random.default_rng(2026)
_perm = _rng.permutation(256)
_perm = np.concatenate([_perm, _perm, _perm])
_grad = _rng.normal(size=(256, 3))
_grad /= np.linalg.norm(_grad, axis=1, keepdims=True)


def perlin(p: np.ndarray) -> np.ndarray:
    """Gradient 3D noise approx [-1, 1]."""
    p = np.asarray(p, np.float64)
    pi = np.floor(p).astype(np.int64)
    pf = p - pi
    pi &= 255
    u = pf * pf * pf * (pf * (pf * 6 - 15) + 10)
    X, Y, Z = pi[..., 0], pi[..., 1], pi[..., 2]
    out = np.zeros(p.shape[:-1], dtype=np.float64)
    for dx in (0, 1):
        wx = u[..., 0] if dx else 1.0 - u[..., 0]
        for dy in (0, 1):
            wy = u[..., 1] if dy else 1.0 - u[..., 1]
            for dz in (0, 1):
                wz = u[..., 2] if dz else 1.0 - u[..., 2]
                h = _perm[_perm[_perm[(X + dx) & 255] + ((Y + dy) & 255)] + ((Z + dz) & 255)] & 255
                g = _grad[h]
                d = g[..., 0] * (pf[..., 0] - dx) + g[..., 1] * (pf[..., 1] - dy) + g[..., 2] * (pf[..., 2] - dz)
                out += wx * wy * wz * d
    return out * 1.5


def fbm(p: np.ndarray, octaves: int = 4, lac: float = 2.03, gain: float = 0.5) -> np.ndarray:
    p = np.asarray(p, np.float64)
    a, s, t = 1.0, 0.0, 0.0
    for i in range(octaves):
        s = s + a * perlin(p + i * 17.3)
        t += a
        a *= gain
        p = p * lac
    return s / t


def ridged(p: np.ndarray, octaves: int = 4, lac: float = 2.05, gain: float = 0.5) -> np.ndarray:
    p = np.asarray(p, np.float64)
    a, s, t = 1.0, 0.0, 0.0
    for i in range(octaves):
        s = s + a * (1.0 - np.abs(perlin(p + i * 31.7))) ** 2
        t += a
        a *= gain
        p = p * lac
    return s / t


def sstep(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


# ------------------------------------------------------------------ welded pole-free QuadSphere
def quadsphere(n: int = 32) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Welded cube-sphere returning (V, quads F, face-corner UV) with zero polar pinching."""
    g = np.tan(np.linspace(-1.0, 1.0, n + 1) * math.pi / 4.0)
    A, B = np.meshgrid(g, g, indexing="ij")
    ONE = np.ones_like(A)
    faces = [(ONE, A, B), (-ONE, -A, B), (-A, ONE, B), (A, -ONE, B), (-B, A, ONE), (B, A, -ONE)]
    V, F, UV = [], [], []
    iu = np.linspace(0.0, 1.0, n + 1)
    U0, V0 = np.meshgrid(iu, iu, indexing="ij")
    for k, (x, y, z) in enumerate(faces):
        base = k * (n + 1) ** 2
        V.append(np.stack([x, y, z], -1).reshape(-1, 3))
        idx = np.arange((n + 1) ** 2).reshape(n + 1, n + 1) + base
        q = np.stack([idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]], -1).reshape(-1, 4)
        F.append(q)
        cu, cv = k % 3, k // 3
        m = 0.03
        uu = (cu + m + (1.0 - 2.0 * m) * U0) / 3.0
        vv = (cv + m + (1.0 - 2.0 * m) * V0) / 2.0
        uvg = np.stack([uu, vv], -1).reshape(-1, 2)
        UV.append(uvg[q - base])
    V = unit(np.concatenate(V))
    F = np.concatenate(F)
    UV = np.concatenate(UV)
    key = np.round(V * 1e6).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    V = V[first]
    F = inv[F]
    c = V[F].mean(1)
    nrm = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    flip = (nrm * c).sum(1) < 0.0
    F[flip] = F[flip][:, ::-1]
    UV[flip] = UV[flip][:, ::-1]
    return V, F, UV


def vnormals(V: np.ndarray, F: np.ndarray) -> np.ndarray:
    if F.shape[1] == 4:
        n = np.cross(V[F[:, 2]] - V[F[:, 0]], V[F[:, 3]] - V[F[:, 1]])
    else:
        n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    out = np.zeros_like(V)
    for k in range(F.shape[1]):
        np.add.at(out, F[:, k], n)
    return unit(out)


def edges_of(F: np.ndarray) -> np.ndarray:
    k = F.shape[1]
    e = np.concatenate([F[:, [i, (i + 1) % k]] for i in range(k)])
    return np.unique(np.sort(e, 1), axis=0)


def laplacian(V: np.ndarray, E: np.ndarray) -> np.ndarray:
    acc = np.zeros_like(V)
    cnt = np.zeros(len(V))
    np.add.at(acc, E[:, 0], V[E[:, 1]])
    np.add.at(acc, E[:, 1], V[E[:, 0]])
    np.add.at(cnt, E[:, 0], 1.0)
    np.add.at(cnt, E[:, 1], 1.0)
    return acc / np.maximum(cnt[:, None], 1.0) - V


# ------------------------------------------------------------------ SDF primitives & smooth booleans
SDF = Callable[[np.ndarray], np.ndarray]


def smin(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    if k <= 1e-9:
        return np.minimum(a, b)
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b + (a - b) * h - k * h * (1.0 - h)


def smax(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    return -smin(-a, -b, k)


def sd_sphere(p: np.ndarray, c: Sequence[float], r: float) -> np.ndarray:
    return np.linalg.norm(p - np.asarray(c, float), axis=-1) - float(r)


def sd_ellipsoid(p: np.ndarray, c: Sequence[float], r: Sequence[float]) -> np.ndarray:
    q = p - np.asarray(c, float)
    rv = np.asarray(r, float)
    k0 = np.linalg.norm(q / rv, axis=-1)
    k1 = np.linalg.norm(q / (rv * rv), axis=-1)
    return k0 * (k0 - 1.0) / np.maximum(k1, 1e-9)


def sd_cone_capsule(p: np.ndarray, a: Sequence[float], b: Sequence[float], ra: float, rb: float) -> np.ndarray:
    av = np.asarray(a, float)
    bv = np.asarray(b, float)
    pa = p - av
    ba = bv - av
    denom = float(ba @ ba)
    h = np.clip((pa @ ba) / max(denom, 1e-12), 0.0, 1.0)
    return np.linalg.norm(pa - h[..., None] * ba, axis=-1) - (ra + (rb - ra) * h)


def sd_rbox(p: np.ndarray, c: Sequence[float], b: Sequence[float], r: float) -> np.ndarray:
    q = np.abs(p - np.asarray(c, float)) - (np.asarray(b, float) - float(r))
    return np.linalg.norm(np.maximum(q, 0.0), axis=-1) + np.minimum(q.max(-1), 0.0) - float(r)


def sd_rcyl(p: np.ndarray, c: Sequence[float], axis: int, r: float, h: float, rr: float) -> np.ndarray:
    q = p - np.asarray(c, float)
    a = q[..., axis]
    rad = np.linalg.norm(np.delete(q, axis, -1), axis=-1)
    d = np.stack([rad - r + rr, np.abs(a) - h + rr], -1)
    return np.linalg.norm(np.maximum(d, 0.0), axis=-1) + np.minimum(d.max(-1), 0.0) - rr


def sd_torus(p: np.ndarray, c: Sequence[float], major: float, minor: float, axis: int = 2) -> np.ndarray:
    q = p - np.asarray(c, float)
    a = q[..., axis]
    rad = np.linalg.norm(np.delete(q, axis, -1), axis=-1) - major
    return np.hypot(rad, a) - minor


def sd_grad_raw(f: SDF, p: np.ndarray, e: float = 1e-4) -> np.ndarray:
    ex = np.array([e, 0.0, 0.0])
    ey = np.array([0.0, e, 0.0])
    ez = np.array([0.0, 0.0, e])
    return np.stack([f(p + ex) - f(p - ex), f(p + ey) - f(p - ey), f(p + ez) - f(p - ez)], -1) / (2.0 * e)


def sd_grad(f: SDF, p: np.ndarray, e: float = 1e-4) -> np.ndarray:
    return unit(sd_grad_raw(f, p, e))


def project_sdf(f: SDF, V: np.ndarray, it: int = 5) -> np.ndarray:
    for _ in range(it):
        g = sd_grad_raw(f, V)
        step = f(V)[..., None] * g / np.maximum((g * g).sum(-1, keepdims=True), 1e-3)
        sl = np.linalg.norm(step, axis=-1, keepdims=True)
        step = step * np.minimum(1.0, 0.05 / np.maximum(sl, 1e-9))
        V = V - step
    return V


def sdf_mesh(f: SDF, center: Sequence[float], n: int = 36, rmax: float = 0.6, relax: int = 36) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Shrink-wrap a welded QuadSphere onto an SDF with tangential relaxation -> even Catmull-Clark quads."""
    D, F, UV = quadsphere(n)
    c = np.asarray(center, float)
    ts = np.linspace(0.0, rmax, 140)
    last = np.zeros(len(D))
    for t in ts:
        ins = f(c + D * t) < 0.0
        last[ins] = t
    lo = last
    hi = last + rmax / 139.0
    for _ in range(22):
        m = 0.5 * (lo + hi)
        ins = f(c + D * m[:, None]) < 0.0
        lo = np.where(ins, m, lo)
        hi = np.where(ins, hi, m)
    V = c + D * lo[:, None]
    E = edges_of(F)
    for i in range(relax):
        L = laplacian(V, E)
        N = vnormals(V, F)
        L = L - (L * N).sum(1, keepdims=True) * N
        V = V + 0.58 * L
        if i % 4 == 3 or i == relax - 1:
            V = project_sdf(f, V, 2)
    V = project_sdf(f, V, 4)
    return V, F, UV


def ray_hit_sdf(f: SDF, origin: Sequence[float], direction: Sequence[float], tmax: float = 0.5, from_outside: bool = False) -> Tuple[np.ndarray, np.ndarray]:
    """Find exact SDF surface point + outward normal along ray."""
    o = np.asarray(origin, float)
    d = unit(np.asarray(direction, float))
    if from_outside:
        ts = np.linspace(0.0, tmax, 260)
        vals = f(o[None] + d[None] * ts[:, None])
        hits = np.where(vals < 0.0)[0]
        if len(hits) == 0:
            p = o + d * tmax
            return p, sd_grad(f, p[None])[0]
        k = int(hits[0])
        lo, hi = ts[max(0, k - 1)], ts[k]
        for _ in range(28):
            m = 0.5 * (lo + hi)
            if f((o + d * m)[None])[0] < 0.0:
                hi = m
            else:
                lo = m
        p = o + d * hi
    else:
        lo, hi = 0.0, tmax
        for _ in range(36):
            m = 0.5 * (lo + hi)
            if f((o + d * m)[None])[0] < 0.0:
                lo = m
            else:
                hi = m
        p = o + d * lo
    return p, sd_grad(f, p[None])[0]


# ------------------------------------------------------------------ braided / twisted multi-strand cord geometry
def twisted_rope_mesh(
    centerline: np.ndarray,
    *,
    rope_radius: float = 0.018,
    strands: int = 3,
    twist_turns: float = 16.0,
    cross_segs: int = 8,
    closed: bool = False,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate real braided/helical twisted multi-strand cord geometry along any 3D curve."""
    pts = np.asarray(centerline, dtype=np.float64)
    n_p = len(pts)
    tang = np.zeros_like(pts)
    if closed:
        tang = np.roll(pts, -1, axis=0) - np.roll(pts, 1, axis=0)
    else:
        tang[1:-1] = pts[2:] - pts[:-2]
        tang[0] = pts[1] - pts[0]
        tang[-1] = pts[-1] - pts[-2]
    tang = unit(tang)

    # Parallel transport frame (avoids twisting flip!)
    ref = np.array([0.0, 0.0, 1.0]) if abs(tang[0, 2]) < 0.85 else np.array([1.0, 0.0, 0.0])
    N_arr = np.zeros_like(pts)
    B_arr = np.zeros_like(pts)
    n0 = unit(np.cross(tang[0], ref))
    N_arr[0] = n0
    B_arr[0] = unit(np.cross(tang[0], n0))
    for i in range(1, n_p):
        proj = N_arr[i - 1] - float(np.dot(N_arr[i - 1], tang[i])) * tang[i]
        ln = np.linalg.norm(proj)
        if ln < 1e-6:
            proj = np.cross(tang[i], B_arr[i - 1])
        N_arr[i] = unit(proj)
        B_arr[i] = unit(np.cross(tang[i], N_arr[i]))
    # Remove parallel-transport holonomy mismatch on closed loops so the braid never pinches at the seam!
    if closed:
        end_proj = N_arr[-1] - float(np.dot(N_arr[-1], tang[0])) * tang[0]
        if np.linalg.norm(end_proj) > 1e-6:
            end_n = unit(end_proj)
            ang_err = math.atan2(float(np.dot(end_n, B_arr[0])), float(np.dot(end_n, N_arr[0])))
            corr = np.linspace(0.0, -ang_err, n_p, endpoint=False)
            cc, sc = np.cos(corr)[:, None], np.sin(corr)[:, None]
            new_N = N_arr * cc + B_arr * sc
            new_B = -N_arr * sc + B_arr * cc
            N_arr, B_arr = new_N, new_B

    u = np.linspace(0.0, 1.0, n_p, endpoint=not closed)
    sub_r = rope_radius * (0.58 if strands >= 3 else 0.72)
    off_r = rope_radius - sub_r * 0.82
    angs = np.linspace(0.0, 2.0 * math.pi, cross_segs, endpoint=False)
    ca, sa = np.cos(angs), np.sin(angs)

    all_V, all_F, all_UV = [], [], []
    v_base = 0
    for s in range(strands):
        phase = s * (2.0 * math.pi / strands)
        theta = u * twist_turns * 2.0 * math.pi + phase
        strand_c = pts + (np.cos(theta)[:, None] * N_arr + np.sin(theta)[:, None] * B_arr) * off_r
        # Local cross-section ring per spine sample
        rings = strand_c[:, None, :] + (ca[None, :, None] * N_arr[:, None, :] + sa[None, :, None] * B_arr[:, None, :]) * sub_r
        all_V.append(rings.reshape(-1, 3))
        i_max = n_p if closed else n_p - 1
        F_s = []
        UV_s = []
        for i in range(i_max):
            i2 = (i + 1) % n_p
            for j in range(cross_segs):
                j2 = (j + 1) % cross_segs
                a = v_base + i * cross_segs + j
                b = v_base + i2 * cross_segs + j
                c = v_base + i2 * cross_segs + j2
                d = v_base + i * cross_segs + j2
                F_s.append((a, b, c, d))
                v0, v1 = j / cross_segs, (j + 1) / cross_segs
                u0, u1 = u[i] * twist_turns, (u[i2] * twist_turns if i2 > i else twist_turns)
                UV_s.append([(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
        all_F.append(np.asarray(F_s, np.int32))
        all_UV.append(np.asarray(UV_s, np.float32))
        v_base += n_p * cross_segs

    return (
        np.concatenate(all_V, axis=0).astype(np.float32),
        np.concatenate(all_F, axis=0).astype(np.int32),
        np.concatenate(all_UV, axis=0).astype(np.float32),
    )
