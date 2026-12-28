"""Headless AI Agent CLI for SakugaScript (.skg) — Compile, Inspect, Auto-Repair & Export to Cycles .blend.

Designed so an AI coding agent can iterate in <1s per pass using exact numerical diagnostics:
    python tools/sakuga_cli.py presets
    python tools/sakuga_cli.py compile <file.skg | preset_name>
    python tools/sakuga_cli.py export <file.skg | preset_name> --out assets/samples/_out_studio/scene.blend [--render-proof]
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.motion_lang.sakuga_script import compile_sakuga, generate_blender_script, get_presets


def _load_source(arg: str) -> str:
    presets = get_presets()
    if arg in presets:
        return presets[arg]
    p = Path(arg)
    if p.is_file():
        return p.read_text(encoding="utf-8")
    raise FileNotFoundError(f"Neither a preset ({', '.join(presets)}) nor an existing file: {arg}")


def _find_blender() -> str | None:
    found = shutil.which("blender")
    if found:
        return found
    for root in (Path(r"C:\Program Files\Blender Foundation"),):
        if root.is_dir():
            matches = sorted(root.glob("**/blender.exe"), reverse=True)
            if matches:
                return str(matches[0])
    return None


def _diagnose(compiled: dict) -> dict:
    """Return exact worst-frame/worst-joint diagnostics so an AI agent knows precisely what to patch."""
    diag = {}
    jnames = compiled["joint_names"]
    for an, ad in compiled["actors"].items():
        arr = np.asarray(ad["frames"], dtype=np.float64)
        rel = arr - arr[:, 0:1, :]
        disp = np.linalg.norm(np.diff(rel, axis=0), axis=-1)
        fi, ji = np.unravel_index(int(disp.argmax()), disp.shape)
        diag[an] = {
            **compiled["qa"][an],
            "worst_rel_frame": int(fi + 1),
            "worst_joint": jnames[int(ji)],
            "worst_rel_step_m": round(float(disp[fi, ji]), 4),
            "min_z_m": round(float(arr[..., 2].min()), 4),
        }
    return diag


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("presets", help="List built-in .skg presets")

    p_comp = sub.add_parser("compile", help="Compile .skg (or preset) and print exact QA diagnostics")
    p_comp.add_argument("target")
    p_comp.add_argument("--out-json", default="")

    p_exp = sub.add_parser("export", help="Compile .skg -> AMEA Studio v3 Cycles .blend (and optional proof grid)")
    p_exp.add_argument("target")
    p_exp.add_argument("--out", default="assets/samples/_out_studio/sakuga_scene.blend")
    p_exp.add_argument("--render-proof", action="store_true")

    args = ap.parse_args()
    if args.cmd == "presets":
        print(json.dumps(list(get_presets().keys()), indent=2))
        return

    src = _load_source(args.target)
    compiled = compile_sakuga(src)
    report = {
        "ok": True,
        "scene": compiled["scene"],
        "fps": compiled["fps"],
        "total_frames": compiled["total_frames"],
        "diagnostics": _diagnose(compiled),
    }

    if args.cmd == "compile":
        if args.out_json:
            Path(args.out_json).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return

    if args.cmd == "export":
        out_blend = Path(args.out).resolve()
        out_blend.parent.mkdir(parents=True, exist_ok=True)
        py_path = out_blend.with_suffix(".build.py")
        py_path.write_text(generate_blender_script(src, out_blend), encoding="utf-8")
        bexe = _find_blender()
        if not bexe:
            report["blender_error"] = "Blender executable not found"
            print(json.dumps(report, indent=2))
            return
        subprocess.run([bexe, "-b", "--factory-startup", "--python-exit-code", "1", "-P", str(py_path)], check=True)
        report["blend"] = str(out_blend)
        report["build_script"] = str(py_path)
        if args.render_proof:
            proof_png = out_blend.with_name(out_blend.stem + "_critic.png")
            expr = (
                "import bpy, sys; sys.path.insert(0, r'" + str(ROOT) + "'); "
                "from engine.critic.render_check import generate_contact_sheet; "
                f"s=bpy.context.scene; r=generate_contact_sheet(s, r'{proof_png}'); "
                "print('CRITIC_ENGINE_AFTER=', s.render.engine, 'GRID=', r['grid_path'])"
            )
            subprocess.run([bexe, "-b", str(out_blend), "--python-exit-code", "1", "--python-expr", expr], check=True)
            report["critic_png"] = str(proof_png)
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
