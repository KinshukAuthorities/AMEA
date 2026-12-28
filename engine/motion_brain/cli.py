"""One-command CLI for AMEA MotionBrain v5 (studio mocap + inertialization + foot-lock + critic -> .blend).

Usage:
    python -m engine.motion_brain.cli --actions sprint jump dash kick --out out.blend
    python -m engine.motion_brain.cli --reindex
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .director import compile_scene_prompt
from .engine_v5 import MotionBrain
from .mocap_bank import build_mocap_index, query_mocap


def main() -> None:
    ap = argparse.ArgumentParser(description="AMEA MotionBrain v5 universal motion engine CLI.")
    ap.add_argument("--reindex", action="store_true", help="Rebuild optional mocap index")
    ap.add_argument("--mode", choices=("zero_dataset", "byo_mocap", "research"), default="zero_dataset", help="Default 'zero_dataset' is 100% MIT pure procedural physics (zero external datasets).")
    ap.add_argument("--mocap-dir", type=str, default="", help="User-supplied BVH directory for --mode byo_mocap")
    ap.add_argument("--query", type=str, default="", help="Inspect top-5 clips matching action (mocap modes)")
    ap.add_argument("--style", type=str, default="")
    ap.add_argument("--actions", nargs="+", default=[], help="Sequence of actions to compose (e.g. sprint jump kick)")
    ap.add_argument("--prompt", type=str, default="", help="Free-form English anime scene prompt (universal compiler!)")
    ap.add_argument("--duration", type=float, default=1.8, help="Per-beat duration (seconds)")
    ap.add_argument("--out-json", type=str, default="", help="Save composed critic QA JSON")
    args = ap.parse_args()

    if args.reindex:
        idx = build_mocap_index(cmu_dir=Path(args.mocap_dir or "assets/mocap"), include_default_sources=(args.mode == "research"))
        print(json.dumps({"total_clips": idx["total_clips"], "total_windows": idx["total_windows"]}, indent=2))
        return

    brain = MotionBrain(license_mode=args.mode, mocap_dir=args.mocap_dir or None)
    if args.query:
        hits = query_mocap(args.query, style=args.style or None, index=brain.index, top_k=5)
        print(json.dumps(hits, indent=2))
        return

    beats = []
    if args.prompt:
        beats = compile_scene_prompt(args.prompt, default_duration_s=args.duration)
    elif args.actions:
        beats = [{"action": a, "duration_s": args.duration} for a in args.actions]

    if beats:
        seq = brain.compose(beats)
        report = {"beats": [{k: v for k, v in b.items() if k != "wall"} for b in beats], "beat_ranges": seq.beat_ranges, "beat_sources": seq.beat_sources, "critic": seq.critic}
        if args.out_json:
            Path(args.out_json).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
