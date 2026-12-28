---
name: amea-procedural-engine
description: General scene-agnostic Blender 5.2+ procedural animation & cinema engine (Cycles GPU OPTIX/OIDN + AgX, world-space key-pose IK & contact math, monotone Hermite Clip + springs, general camera cutter with hard-cut protection, feathered VFX, PBR materials, proof-first QA).
---

# AMEA Studio v3 — General Code-Only Blender Engine

Zero external models. Zero downloaded textures. Zero manual UI keyframing. **Works for any setting, story, genre, or camera style** (interior, forest, ocean, desert, temple, sci-fi, city, dialogue, chase, combat, product, abstract) using composable primitives — never hardcoded shot templates.

## General Directing Principles (Decide Per Scene!)
1. **Build the world the story needs (never default to one tiny flat box):** Give every scene foreground, midground traversal/grounding, and far horizon/sky depth matching the actual setting requested. Reuse existing procedural materials (`engine.materials.pbr_library`), sky/atmosphere (`engine.world_builder.sky_dome`), SDF/lathe/bevel geometry (`engine.core.sdf_geo`, `blender_utils`), and optional domain builders (`env_architect`, `open_world`) only when they fit that scene.
2. **Choose camera framing per story beat (never copy a fixed preset list):** Let the scene's emotion, speed, and geography dictate each cut — close-ups when expression matters, wide shots for scale/geography, side profiles for silhouette clarity, trailing/over-shoulder for traversal/pursuit, frontal/low/high/angled cuts for tension or impact. Use `engine.camera.anime_director.build_custom_camera_cuts()` for completely free-form camera motion with automatic per-shot Euler unwrapping and `CONSTANT` hard-cut keys (`build_anime_shot_sequence()` / `build_third_person_chase_cam()` exist only as optional shortcuts).
3. **Animate from general kinematics & physics, not hardcoded clips:**
   - Use **`Clip`** (`engine/core/motion_clip.py`): `Clip.c()` monotone Hermite splines (never overshoots), `Clip.spring()` 2nd-order damped follow-through, and `Clip.drift()` subtle alive holds — baked continuously at 24 fps so Cycles `motion_blur` stays silk-smooth (avoid `CONSTANT` stepping combined with motion blur).
   - Use **`engine/animation/keypose_rig.py`**: gimbal-free world-space bone deltas (`body_frame_q`, `set_hips_world`), auto rig/prop measurement (`measure_char_rig`), reach clamping (`clamp_leg_reach`, `clamp_arm_reach`), yaw-aware pole solvers, segment-to-segment contact/clash math (`solve_hand_for_weapon`, `segment_closest_dist`), safe `ShapeKey` baking (`bake_shape_key_curve`), hemisphere-continuous quaternions (`hemisphere_quat_array`), and pose auditing (`min_sole_z`, `max_leg_ext`, `back_knee_frames`).
   - Optional reusable starter library: **`assets/basic_motions/`** (14 free-to-use CMU BVH clips tracked in Git: idle, walk, brisk walk, turns, run, run-stop, jump, forward jump, high jump, run-leap, duck-dodge, ledge jump). Access via `engine.animation.basic_motions` (`list_basic_motions()`, `load_basic_motion(name, target_fps=24.0)` → canonical `(T, 21, 3)` meters). **Never forced:** reuse a clip only when it genuinely fits the beat; whenever a scene needs a different jump, stylized timing, clash, climb, or custom action (even if not explicitly requested), animate manually via `Clip` + `keypose_rig`.
   - Optional domain helpers (`parkour.py` stride/pendulum math, `open_world.py` city/tether curves, `whole_body_opt.py` PyTorch constraint solver, `MotionBrain` blocking) are building blocks to combine or replace per scene.
4. **Render, Lookdev & VFX defaults (`engine.core.studio_defaults.bootstrap_studio_scene`):**
   - Cycles GPU (`OPTIX`/`CUDA` + `OIDN`), `AgX - Medium High Contrast`, `exposure=-0.32`, `shutter=0.38`, Fog Glow compositor, camera-hidden lights (`visible_camera=False`), and **always pass absolute paths** (`str(Path(...).resolve())`) to `scene.render.filepath`.
   - Default character DNA (`engine.char_forge.dna_schema.DEFAULT_DNA`) uses fitted `shinobi_tracksuit` with `cloth_physics=False` for readable limbs (override outfit/style/physics freely per character!). Use `engine.char_forge.reuse` (`append_character_from_blend`, `holster_weapon_to_back`) to reuse existing `.blend` characters and re-attach props cleanly.
   - Use `engine.vfx.keypose_fx` for Slotted-Action-safe visibility keying (`key_visibility`), feathered translucent motion trails (`spawn_weapon_trail` — never opaque slabs covering faces), impact bursts (`spawn_clash_burst`), and drifting depth particles (`spawn_ambient_embers`).
5. **Proof Before Full Render (Never Blindly Ship):**
   - Render a fast contact sheet (`proof_4x4.png`) + print geometric QA stats (`min_sole_z`, limb extension, intersections/contacts, framing). Inspect visually, fix root causes, then render/deliver (`.blend`-only if requested, or `photo_grade.py` → `encode.py` → `ffprobe` + final MP4 sheet check).

## Module Map
| Layer | Path | General Role |
| --- | --- | --- |
| Core & Defaults | `engine/core/` | `bootstrap_studio_scene`, Cycles/OIDN setup, `NT` node DSL, SDF/lathe/bevel geometry, `Clip` splines/springs/drift & Slotted-Action `bake` |
| Camera | `engine/camera/` | `build_custom_camera_cuts` (free-form AI-directed cuts + hard-cut safety), optional `anime_director` shorthand, `chase_cam`, `cine_cam` |
| Character & Reuse | `engine/char_forge/` | Parametric DNA `.vrm` builder, IK rig, hand presets, `reuse.py` (append `.blend` character, re-weight held props) |
| Motion & Physics | `engine/animation/`, `engine/physics_opt/`, `engine/motion_brain/` | `keypose_rig.py` (world-space IK, contacts, ShapeKeys, QA), `ik_solver.py`, `combat_engine.py`, optional `parkour.py` (stride/pendulum), PyTorch `whole_body_opt.py` |
| World & Materials | `engine/world_builder/`, `engine/materials/` | Procedural PBR (`wet_concrete`, `weathered_concrete`, `lacquer_wood`, `botanical_leaf`, `skyscraper_window_mat`, etc.), sky/atmosphere (`sky_dome.py`), optional `env_architect` / `open_world` / dynamic curve ropes |
| VFX, Finishing & Audio | `engine/vfx/`, `engine/finishing/`, `engine/audio/` | Feathered trails/bursts/embers, `photo_grade.py`, `encode.py` (`bt709` H.264/AAC or `-an`), `sfx_synth.py`, `music_bed.py` |

See [skills/amea-studio/SKILL.md](skills/amea-studio/SKILL.md) for lookdev, lighting, and verification notes.
