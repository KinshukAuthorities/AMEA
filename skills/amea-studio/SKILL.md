---
name: amea-studio
description: Production playbook for Kling/Higgsfield/Pixar-grade procedural Blender 5.2+ films using AMEA Studio v3 (SDF modeling, anti-plastic PBR, lighting contrast, spline+spring animation, automated QA probes, optical finishing, and stereo sound).
---

# AMEA Studio v3 Playbook (Default Code-Only Cinema & Action)

> **DEFAULT MODE (`workflow_id: studio-3d`).** Apply every section below **automatically** on any new video request — even a minimal one-liner like *"use amea skills to make 1 video of 2 fighters fighting"*. Do **not** wait for the user to ask for ambient lighting, contact shadows, dynamic camera perspectives, depth of field, motion blur, materials, bloom, sound, or QA verification.

## 0. Automatic Production Defaults (Zero Prompt Engineering Needed)
When the user gives only a brief subject/action, automatically apply:
1. **Render & Color**: Use `bootstrap_studio_scene()` (`engine/core/studio_defaults.py`): Cycles GPU (`OPTIX`/`CUDA`/`METAL` auto-detected) + `OPENIMAGEDENOISE` (`RGB_ALBEDO_NORMAL`, `HIGH`), `motion_blur` (`shutter=0.38`, **smooth continuous 24 fps curves** — never `CONSTANT` stepping with motion blur), `AgX - Medium High Contrast` (`exposure=-0.32`), lights hidden from camera (`visible_camera=False`). Always pass **absolute paths** to `scene.render.filepath`.
2. **Characters & Default Outfits**: `build_custom_character()` defaults to fitted `shinobi_tracksuit` with `cloth_physics=False` so legs, hips, knees, and arms stay cleanly readable in action shots.
3. **VFX & Trails**: Use `engine.vfx.keypose_fx` (`spawn_weapon_trail` UV-feathered translucent tip trails, `spawn_clash_burst` translucent shock ring + ballistic 3D sparks, `spawn_ambient_embers`) — never opaque polygon slabs blocking characters' faces.
4. **Scene-Driven Camera Direction (No Fixed Templates)**: Decide each camera cut from the scene's own emotion, speed, and geography — close-up, front, back, side, angled, low, high, wide, or moving — never lock one static angle unless asked. Use `engine.camera.anime_director.build_custom_camera_cuts()` for arbitrary AI-chosen positions/targets/lenses/rolls with automatic per-shot Euler unwrapping and `CONSTANT` hard-cut keys (`build_anime_shot_sequence()` and `build_third_person_chase_cam()` are optional helpers only).
5. **Lighting & Grounding**: `shinkai_twilight` (default) or `engine.lighting.studio_rigs` presets (`studio_editorial`, `golden_cinema`, `noir_product`, `neon_cyber`) with calibrated rim energy (`KeyRim_Cool` high enough to avoid blown floor spots).
6. **Audio**: Synthesize and mux real audible 48 kHz stereo audio (`engine/audio/` + `engine/finishing/encode.py`) unless the user explicitly asks for silent video (`-an`).

## 1. Modeling Rules (Anti-Blocky Geometry)
- **Never ship bare cubes or raw icospheres** for hero assets.
- Use `engine.core.sdf_geo.sdf_mesh` with smooth CSG (`smin`, `smax`) + Catmull-Clark Subsurf for organic characters, visors, hands, shoes, and tactile vinyl forms.
- Use `engine.core.lathe_obj`, `bevel_box`, `tube_obj`, and `twisted_rope_mesh` for ceramics, architecture, trim piping, lamps, cables, and woven cords.
- Anchor seams/piping directly to curved SDF surfaces via `ray_hit_sdf` so trim never floats or clips.

## 2. Anti-Plastic Lookdev & Lighting
- **Color Separation**: Contrast warm hero colors against cool backgrounds (or vice versa). Never place cream on cream or gray on gray.
- **Material Response**: Always include micro-roughness variation and multi-scale bump (broad undulation + fine grain). Add `Ambient Occlusion` darkening into crevices, velvet sheen on matte vinyl/fabric, clearcoat only on glass/lacquer/metal, and warm subsurface scattering on skin/clay/leaves.
- **View Transform**: Use `AgX` with `AgX - Medium High Contrast` for Cycles PBR (watch orange/red desaturation — if hero brand color washes out, switch to `Standard` + `Medium High Contrast`). Avoid heavy global mist haze washing out hero silhouettes.
- **Lighting Hierarchy**: Key (large soft warm Area) → Cool Rim (separates silhouette sharply) → Restrained Fill → Subtle Bounce → Optional background wall wash. Restrict emissive accent lights via `apply_light_linking`.

## 3. Acting & Constant-Length Motion (Default: `keypose_rig` + `Clip`)
- Use `engine.animation.keypose_rig` (`measure_char_rig`, `bake_keypose_character`, `solve_hand_for_weapon`, `segment_closest_dist`, `bake_shape_key_curve`, `hemisphere_quat_array`, `unwrap_euler_deg`) for all `char_forge` / VRM character animation.
- Build animation curves with `Clip.c()` (monotone cubic Hermite — never overshoots) rather than raw stepped keyframes for smooth Cycles motion blur.
- Layer **2nd-order damped springs (`Clip.spring`)** with staggered frame delays (`Clip.delay`) on chest twist, torso pitch, head, hair, capes, and antennae for alive overlap and follow-through.
- Add `Clip.drift()` across holds so characters breathe subtly and never freeze dead.
- Always measure `foot_rest_z`, `sole_offset`, `leg_len`, `arm_len`, and weapon vectors straight from the forged rig, clamp reach (`<=0.965` leg, `<=0.92..0.985` arm), and check `min_sole_z`, `back_knee_frames`, actor separation (`>=0.8 m` on pass-throughs), and exact blade-to-blade clash distance (`<0.02 m`).

## 4. Six Verification Gates
1. **Tool & GPU check**: Confirm OptiX/CUDA + OIDN + FFmpeg + disk space.
2. **Numerical QA probes (`engine/qa/scene_audit.py`)**: Limb constancy, floor contact Z, camera frustum framing bounds.
3. **Proof stills (`--proof`)**: Render 6 hero beats spanning every shot + `audit_image_stats` (contrast, saturation, clipping). Inspect images visually and iterate until crisp!
4. **Consecutive motion check**: Inspect adjacent frames across the fastest action beat (no flips, pops, or broken wrists). On multi-shot films with centered `motion_blur`, render each shot separately or disable motion blur on hard-cut boundary frames so cameras never smear across cuts.
5. **Full render + optical finishing**: 16-bit PNGs -> `photo_grade.py` (selective bloom, subtle halation, vignette, fine grain).
6. **Master encode & playback verify**: `encode_mp4_from_frames` with `bt709` H.264 + 48 kHz stereo AAC, then verify stream metadata & audible audio bitrate with `ffprobe`.
