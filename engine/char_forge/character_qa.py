"""Automated 3D character geometry, rigging, bounds & VRM health auditor for AMEA Character Forge."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional
import bpy

from engine.assets.character_loader import read_vrm_metadata
from .collision_fit import detect_spike_outliers, measure_penetrations


def audit_character(
    meshes: List[bpy.types.Object],
    arm: bpy.types.Object,
    bone_map: Dict[str, str],
    *,
    body_obj: Optional[bpy.types.Object] = None,
    outer_garments: Optional[List[bpy.types.Object]] = None,
    vrm_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run comprehensive automated rest-space QA across all character meshes, skin weights & VRM output."""
    spikes: Dict[str, Any] = {}
    weight_issues: Dict[str, Dict[str, int]] = {}
    for mo in meshes:
        sp = detect_spike_outliers(mo, edge_ratio_limit=6.5, abs_edge_limit_m=0.30)
        if sp["count"] > 0:
            spikes[mo.name] = sp
        unweighted = 0
        bad_norm = 0
        for v in mo.data.vertices:
            if not v.groups:
                unweighted += 1
            else:
                tot = sum(g.weight for g in v.groups)
                if tot < 0.85 or tot > 1.15:
                    bad_norm += 1
        if unweighted > 0 or bad_norm > 0:
            weight_issues[mo.name] = {"unweighted": unweighted, "unnormalized": bad_norm}

    garment_cols: Dict[str, Any] = {}
    if body_obj is not None and outer_garments:
        for go in outer_garments:
            garment_cols[go.name] = measure_penetrations(go, body_obj, min_clearance=0.004, check_z_min=0.40)

    # Bounding box check (height, grounding, width)
    dg = bpy.context.evaluated_depsgraph_get()
    zs = []
    xs = []
    for mo in (body_obj,) if body_obj else meshes:
        me_ev = mo.evaluated_get(dg).to_mesh()
        for v in me_ev.vertices:
            wc = mo.matrix_world @ v.co
            zs.append(wc.z)
            xs.append(wc.x)
        mo.evaluated_get(dg).to_mesh_clear()

    vrm_ok = None
    if vrm_path and Path(vrm_path).is_file():
        meta = read_vrm_metadata(vrm_path)
        vrm_ok = {
            "spec": meta.get("spec"),
            "human_bones": len(meta.get("humanBones", {})),
            "bytes": Path(vrm_path).stat().st_size,
        }

    ok = (len(spikes) == 0) and (len(weight_issues) == 0) and all(c["inside"] <= 6 for c in garment_cols.values())
    return {
        "ok": ok,
        "height_m": round(max(zs) - min(zs), 3) if zs else 0.0,
        "z_min_m": round(min(zs), 4) if zs else 0.0,
        "bone_count": len(bone_map),
        "spike_outliers": spikes,
        "weight_issues": weight_issues,
        "garment_collisions": garment_cols,
        "vrm": vrm_ok,
    }
