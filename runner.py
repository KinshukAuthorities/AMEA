"""Single-command declarative anime pipeline runner for AMEA v2.

Usage (headless Blender 5.2+):
    blender -b -P runner.py -- examples/anime_demo_scene.json
    blender -b -P runner.py -- examples/anime_demo_scene.json --critic-only

Also exposes pure-Python `validate_scene_json(spec, schema_path)` so tests can validate without bpy.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent
SCHEMA_PATH = REPO_ROOT / "schema" / "scene.schema.json"


def _check_type(val: Any, expected: str) -> bool:
    if expected == "integer":
        return type(val) is int
    if expected == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if expected == "string":
        return isinstance(val, str)
    if expected == "boolean":
        return isinstance(val, bool)
    if expected == "array":
        return isinstance(val, list)
    if expected == "object":
        return isinstance(val, dict)
    return True


def _validate_node(val: Any, schema: dict, path: str, errors: List[str]) -> None:
    if "const" in schema and val != schema["const"]:
        errors.append(f"{path}: expected {schema['const']!r}, got {val!r}")
        return
    if "enum" in schema and val not in schema["enum"]:
        errors.append(f"{path}: value {val!r} not in {schema['enum']}")
        return
    t = schema.get("type")
    if t and not _check_type(val, t):
        errors.append(f"{path}: expected {t}, got {type(val).__name__}")
        return
    if t == "integer" or t == "number":
        if "minimum" in schema and val < schema["minimum"]:
            errors.append(f"{path}: {val} < minimum {schema['minimum']}")
        if "maximum" in schema and val > schema["maximum"]:
            errors.append(f"{path}: {val} > maximum {schema['maximum']}")
    elif t == "string":
        if "minLength" in schema and len(val) < schema["minLength"]:
            errors.append(f"{path}: string too short")
    elif t == "array":
        if "minItems" in schema and len(val) < schema["minItems"]:
            errors.append(f"{path}: length {len(val)} < minItems {schema['minItems']}")
        if "maxItems" in schema and len(val) > schema["maxItems"]:
            errors.append(f"{path}: length {len(val)} > maxItems {schema['maxItems']}")
        if "items" in schema:
            for i, item in enumerate(val):
                _validate_node(item, schema["items"], f"{path}[{i}]", errors)
    elif t == "object":
        for req in schema.get("required", ()):
            if req not in val:
                errors.append(f"{path}: missing required key '{req}'")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for k in val:
                if k not in props:
                    errors.append(f"{path}: unknown key '{k}'")
        for k, sub in props.items():
            if k in val:
                _validate_node(val[k], sub, f"{path}.{k}", errors)


def validate_scene_json(spec: Dict[str, Any], schema_path: Path = SCHEMA_PATH) -> List[str]:
    """Validate declarative scene JSON against scene.schema.json with zero third-party packages."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors: List[str] = []
    _validate_node(spec, schema, "$", errors)
    if not errors:
        m = spec["meta"]
        if m["frame_end"] <= m["frame_start"]:
            errors.append("$.meta.frame_end must exceed frame_start")
    return errors


def build_and_run(scene_path: Path, critic_only: bool = False) -> dict:
    import bpy

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    from engine.audio import place_sfx_on_vse
    from engine.camera import (
        apply_camera_preset,
        create_cine_camera,
        set_character_stepped_timing,
        set_smooth_camera_timing,
    )
    from engine.characters import (
        apply_expression,
        apply_pose_preset,
        build_anime_character,
        load_pose_library,
    )
    from engine.compositor import build_compositor_pipeline
    from engine.core.studio_defaults import bootstrap_studio_scene
    from engine.critic import generate_contact_sheet
    from engine.matte_baker import bake_environment_matte
    from engine.shaders import attach_lineart_pass
    from engine.vfx import (
        add_camera_shake,
        apply_velocity_smear,
        build_elemental_effect,
        create_impact_flash,
        create_radial_speed_lines,
    )
    from engine.world_builder import build_anime_cityscape, svg_paths_to_grease_pencil

    scene_path = scene_path.resolve()
    spec = json.loads(scene_path.read_text(encoding="utf-8-sig"))
    errors = validate_scene_json(spec)
    if errors:
        raise ValueError("Invalid scene JSON:\n  - " + "\n  - ".join(errors))

    meta = spec["meta"]
    out_dir = (scene_path.parent / spec["output"]["dir"]).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    env_spec = spec["environment"]
    comp_spec = spec.get("compositor", {})
    out_spec = spec["output"]
    render_style = env_spec.get("render_style", "studio_pbr")
    engine_choice = out_spec.get("engine", "CYCLES")
    finish_grade = bool(out_spec.get("finish_grade", engine_choice.upper() == "CYCLES"))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = meta["title"]
    scene.frame_start = meta["frame_start"]
    scene.frame_end = meta["frame_end"]

    # 1. Studio v3 Realism Defaults (Cycles GPU OPTIX/OIDN, AgX, motion blur, sky/lights & compositor!)
    boot = bootstrap_studio_scene(
        scene,
        engine=engine_choice,
        width=meta["width"],
        height=meta["height"],
        fps=meta["fps"],
        samples=int(out_spec.get("samples", 24)),
        motion_blur=(engine_choice.upper() == "CYCLES"),
        shutter=0.45,
        view_transform=comp_spec.get("view_transform", "AgX"),
        look=comp_spec.get("look", "AgX - Medium High Contrast"),
        exposure=float(comp_spec.get("exposure", -0.10)),
        lighting_preset=env_spec.get("lighting_preset", "shinkai_twilight"),
        target=spec["camera"].get("target", [0.0, 0.0, 1.15]),
        sun_elevation_deg=env_spec.get("sun_elevation_deg", 16.0),
        sun_azimuth_deg=env_spec.get("sun_azimuth_deg", -35.0),
        zenith_color=env_spec.get("zenith_color", [0.06, 0.09, 0.28]),
        horizon_color=env_spec.get("horizon_color", [0.95, 0.42, 0.36]),
        enable_compositor=True,
        bloom_strength=float(comp_spec.get("bloom_strength", 0.26)),
        chromatic_aberration=float(comp_spec.get("chromatic_aberration", 0.003)),
        mist_strength=float(comp_spec.get("mist_strength", 0.18)),
        enable_defocus=bool(comp_spec.get("enable_defocus", False)),
    )
    sun_obj = boot.get("sun_obj")
    world = build_anime_cityscape(scene, seed=env_spec["seed"], theme=env_spec["theme"], render_style=render_style)
    if env_spec.get("magic_circle_svg"):
        mc = svg_paths_to_grease_pencil("Magic_Circle_Decal", env_spec["magic_circle_svg"], scale=0.015, collection=world["collection"])
        mc.location = (0.0, 0.0, 0.08)
        mc.rotation_euler = (1.5707963, 0.0, 0.0)

    # 2. Cine Camera Rig
    cam_spec = spec["camera"]
    cam = create_cine_camera(scene, lens_mm=float(cam_spec.get("lens_mm", 35.0)))
    apply_camera_preset(
        cam,
        preset=cam_spec["preset"],
        frame_start=meta["frame_start"],
        frame_end=meta["frame_end"],
        target=cam_spec["target"],
        distance=float(cam_spec["distance"]),
        height=float(cam_spec["height"]),
        lens_mm=cam_spec.get("lens_mm"),
        roll_deg=float(cam_spec.get("roll_deg", 0.0)),
    )
    set_smooth_camera_timing(cam)

    # 3. Optional 2.5D Matte Baking Cache (renders heavy env once to curved card!)
    matte_info = None
    if env_spec.get("bake_matte", False):
        matte_info = bake_environment_matte(scene, world["collection"], out_dir / "env_matte.png")

    # 4. Characters + Quaternion Poses + Expressions + Stepped Anime Timing!
    pose_lib = load_pose_library()
    step_n = int(meta.get("step_twos", 2))
    chars: Dict[str, dict] = {}
    char_col = bpy.data.collections.new("Characters")
    scene.collection.children.link(char_col)
    for cspec in spec["characters"]:
        ch = build_anime_character(
            name=cspec["name"],
            location=tuple(cspec["location"]),
            rotation_z_deg=float(cspec.get("rotation_z_deg", 0.0)),
            palette=cspec.get("palette"),
            weapon=cspec.get("weapon", "katana"),
            collection=char_col,
            render_style=render_style,
        )
        for act in cspec["actions"]:
            f = int(act["frame"])
            apply_pose_preset(ch["rig"], act["pose"], f, pose_lib)
            if act.get("expr"):
                apply_expression(ch["body"], act["expr"], f, pose_lib)
            if act.get("location"):
                ch["rig"].location = tuple(act["location"])
                ch["rig"].keyframe_insert("location", frame=f)
        set_character_stepped_timing(ch["rig"], on_frames=step_n)
        set_character_stepped_timing(ch["body"], on_frames=step_n)
        chars[cspec["name"]] = ch

    # 5. Scene-wide GPv3 Line Art Ink Pass
    attach_lineart_pass(
        scene,
        target_collection=char_col,
        radius=float(env_spec.get("lineart_radius", 0.008)),
        light_object=sun_obj,
    )

    # 6. Procedural Sakuga VFX
    for idx, v in enumerate(spec.get("vfx", ())):
        vt = v["type"]
        vf = int(v["frame"])
        ve = int(v.get("frame_end", vf + 18))
        if vt in ("fire", "lightning", "water", "aura"):
            build_elemental_effect(
                f"VFX_{vt}_{idx}",
                element=vt,
                location=tuple(v.get("location", [0.0, 0.0, 1.2])),
                radius=float(v.get("radius", 0.65)),
                frame_start=vf,
                frame_end=ve,
            )
        elif vt == "impact_flash":
            create_impact_flash(scene, frame=vf, duration=2)
        elif vt == "speed_lines":
            create_radial_speed_lines(scene, frame_start=vf, frame_end=ve)
        elif vt == "camera_shake":
            add_camera_shake(cam, impact_frame=vf, amplitude=float(v.get("amplitude", 0.14)))
        elif vt == "smear":
            ch = chars.get(v.get("character", ""))
            if ch:
                apply_velocity_smear(ch["body"], vertex_group=v.get("vertex_group", "forearm.R"), peak_frame=vf)

    # 7. Compositor Post-FX Pipeline (re-linked cleanly after VFX & characters)
    build_compositor_pipeline(
        scene,
        view_transform=comp_spec.get("view_transform", "AgX"),
        look=comp_spec.get("look", "AgX - Medium High Contrast"),
        exposure=float(comp_spec.get("exposure", -0.10)),
        bloom_strength=float(comp_spec.get("bloom_strength", 0.26)),
        chromatic_aberration=float(comp_spec.get("chromatic_aberration", 0.003)),
        mist_strength=float(comp_spec.get("mist_strength", 0.18)),
        enable_defocus=bool(comp_spec.get("enable_defocus", False)),
    )

    # 8. Procedural Foley Audio -> VSE Timeline
    audio_files = place_sfx_on_vse(scene, spec.get("audio", ()), out_dir / "audio")

    # 9. Save editable native .blend!
    blend_path = out_dir / f"{meta['title'].lower().replace(' ', '_')}.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

    # 10. Visual Critic Contact Sheet (16 frames @ 360p 4x4 PNG!)
    critic_report = None
    if spec["output"].get("run_critic", True):
        critic_report = generate_contact_sheet(scene, out_dir / "critic_grid.png")

    # 11. Final H.264/AAC MP4 render (Studio v3 optical photo_grade -> bt709 H.264 default on Cycles!)
    mp4_path = None
    if out_spec["encode_mp4"] and not critic_only:
        mp4_path = out_dir / f"{meta['title'].lower().replace(' ', '_')}.mp4"
        if finish_grade:
            import subprocess
            raw_dir = out_dir / "frames_raw"
            graded_dir = out_dir / "frames_graded"
            raw_dir.mkdir(parents=True, exist_ok=True)
            graded_dir.mkdir(parents=True, exist_ok=True)
            if hasattr(scene.render.image_settings, "media_type"):
                scene.render.image_settings.media_type = "IMAGE"
            scene.render.image_settings.file_format = "PNG"
            scene.render.image_settings.color_mode = "RGB"
            scene.render.filepath = str(raw_dir / "frame_")
            scene.render.use_sequencer = False
            bpy.ops.render.render(animation=True)
            encode_dir = raw_dir
            try:
                subprocess.run(
                    [sys.executable, "-m", "engine.finishing.photo_grade", str(raw_dir), str(graded_dir)],
                    cwd=str(REPO_ROOT),
                    check=True,
                )
                encode_dir = graded_dir
            except Exception:
                try:
                    import shutil
                    py_sys = shutil.which("python")
                    if py_sys:
                        subprocess.run(
                            [py_sys, "-m", "engine.finishing.photo_grade", str(raw_dir), str(graded_dir)],
                            cwd=str(REPO_ROOT),
                            check=True,
                        )
                        encode_dir = graded_dir
                except Exception as exc:
                    print(f"[AMEA WARNING] photo_grade skipped, encoding raw frames: {exc}", file=sys.stderr)
            from engine.finishing import encode_mp4_from_frames, mix_audio_cues_to_wav
            mix_wav = None
            if audio_files:
                dur_s = (meta["frame_end"] - meta["frame_start"] + 1) / float(meta["fps"])
                cues = []
                for wav_fp, acue in zip(audio_files, spec.get("audio", ())):
                    t0 = max(0.0, (int(acue.get("frame", 1)) - meta["frame_start"]) / float(meta["fps"]))
                    cues.append((wav_fp, t0, float(acue.get("volume", 0.85))))
                mix_wav = mix_audio_cues_to_wav(cues, out_dir / "audio" / "master_mix.wav", dur_s)
            encode_mp4_from_frames(str(encode_dir / "frame_%04d.png"), mp4_path, fps=int(meta["fps"]), audio_wav=mix_wav)
        else:
            if hasattr(scene.render.image_settings, "media_type"):
                scene.render.image_settings.media_type = "VIDEO"
            scene.render.image_settings.file_format = "FFMPEG"
            scene.render.ffmpeg.format = "MPEG4"
            scene.render.ffmpeg.codec = "H264"
            scene.render.ffmpeg.constant_rate_factor = "HIGH"
            scene.render.ffmpeg.audio_codec = "NONE"
            scene.render.use_sequencer = False
            scene.render.filepath = str(mp4_path)
            bpy.ops.render.render(animation=True)
            if audio_files:
                try:
                    from engine.finishing import mix_audio_cues_to_wav, mux_audio_into_mp4
                    dur_s = (meta["frame_end"] - meta["frame_start"] + 1) / float(meta["fps"])
                    cues = []
                    for wav_fp, acue in zip(audio_files, spec.get("audio", ())):
                        t0 = max(0.0, (int(acue.get("frame", 1)) - meta["frame_start"]) / float(meta["fps"]))
                        cues.append((wav_fp, t0, float(acue.get("volume", 0.85))))
                    mix_wav = mix_audio_cues_to_wav(cues, out_dir / "audio" / "master_mix.wav", dur_s)
                    mux_audio_into_mp4(mp4_path, mix_wav)
                except Exception as exc:
                    print(f"[AMEA WARNING] FFmpeg audio mux skipped: {exc}", file=sys.stderr)

    report = {
        "schema_valid": True,
        "engine": scene.render.engine,
        "backend": boot["backend"],
        "render_style": render_style,
        "finish_grade": finish_grade,
        "blend": str(blend_path),
        "matte_bake": matte_info,
        "characters": list(chars.keys()),
        "audio_cues_placed": len(audio_files),
        "critic": critic_report,
        "mp4": str(mp4_path) if mp4_path else None,
    }
    (out_dir / "pipeline_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return report


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene_json", type=Path)
    parser.add_argument("--critic-only", action="store_true")
    args = parser.parse_args(argv)
    build_and_run(args.scene_json, critic_only=args.critic_only)


if __name__ == "__main__":
    main()
