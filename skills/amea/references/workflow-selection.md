# Canonical workflow selection

This is the routing authority within AMEA. Apply the user's explicit requirements and preserve existing work first. Otherwise, activate the **AMEA Studio v3 (`studio-3d`) default automatically** — the user never needs to prompt lighting, shadows, materials, camera perspectives, depth of field, motion blur, bloom, audio, or QA checks.

## Default: AMEA Studio v3 (`studio-3d`, Cycles GPU Procedural Cinema)

For **any new video or animation request that does not explicitly specify another style or medium** (for example: *"use amea skills to make 1 video of 2 fighters fighting"*, *"make a product commercial"*, *"make a short film about a robot"*), select **`workflow_id: studio-3d`** automatically:

- **Engine**: Headless Blender 5.2+ **Cycles GPU** (`OPTIX`/`CUDA`/`METAL` auto-detected) + `OPENIMAGEDENOISE` (`RGB_ALBEDO_NORMAL`, `HIGH`), `motion_blur` (`shutter=0.45–0.50`, disabled on hard-cut boundaries or rendered per shot), and real camera `DOF`.
- **Geometry**: SDF-sculpted welded QuadSphere meshes (`smin`/`smax` + Catmull-Clark Subsurf), `lathe_obj`, `bevel_box`, `tube_obj`, and `twisted_rope_mesh` braided cords — **never bare cubes or raw icospheres** for hero assets.
- **Lookdev & Lighting (automatic)**: Anti-plastic PBR (`engine/materials/pbr_library.py`: multi-scale bump, roughness breakup, AO crevice tint, velvet sheen, warm SSS, clearcoat on glass/metal only) + warm-vs-cool multi-light Area rigs (`engine/lighting/studio_rigs.py`: Key, Cool Rim, Fill, Bounce, WallWash) + soft grounded contact shadows. Choose `studio_editorial`, `noir_product`, `golden_cinema`, or `neon_cyber` from the brief's mood.
- **Cinematography (automatic)**: Multi-shot dynamic camera grammar (establishing wide → tight ECU / OTS → side-tracking or orbital action arc → dramatic low-angle impact → clean hero packshot/settle) with smooth focal shifts and subtle handheld drift.
- **Animation (automatic)**: Monotone cubic Hermite `Clip` curves (no overshoot), sub-stepped 2nd-order `spring()` follow-through on head/arms/hair/props, alive `drift()` holds, and strictly constant limb lengths.
- **QA, Finishing & Audio (automatic)**: Numerical probes (`engine/qa/scene_audit.py`: limb constancy, floor contact, framing, contrast/saturation/clipping) → visual proof-still gate before full render → 16-bit selective optical finishing (`engine/finishing/photo_grade.py`: bloom, halation, vignette, grain) → beat-synced 48 kHz stereo audio (`engine/audio/`) → FFmpeg `bt709` H.264/AAC broadcast encode (`engine/finishing/encode.py`).

Read [AMEA Studio v3 playbook](../../amea-studio/SKILL.md) as the default execution authority.

## Selection boundaries

| Request or project context | Selected route |
| --- | --- |
| Any new video/animation request with no explicit style/medium | **`studio-3d` (AMEA Studio v3 default)** — Cycles GPU, SDF/PBR, automatic lighting/shadows/cameras/DOF/finishing/audio. |
| Explicit *"2D"*, *"drawn 2D"*, *"Grease Pencil"*, *"hand-drawn anime"* | **`drawn-2d`** — constructed authored contours in Blender Grease Pencil ([drawn anime construction](drawn-anime.md), [Blender 2D execution](blender-2d.md)). |
| Explicit *"cel-shaded 3D anime"*, *"declarative JSON"*, or fast EEVEE prototype | **`anime-json`** — `runner.py` + `schema/scene.schema.json` with `engine/shaders/`, `engine/world_builder/`, `engine/vfx/`, and audible FFmpeg mux. |
| Explicit other 2D editor (e.g., Krita) | Same drawn construction/performance workflow through that editor's native tools. |
| Edit or continue existing native work | Preserve its medium, software, accepted assets, and unaffected performance unless conversion is requested. |
| Supplied raster artwork or source video | Inspect its role and preserve permitted useful material; attachment alone does not force tracing or change the default. |
| Explicit generation/AI video/tracing/cutout method | Follow that specific method only when explicitly requested and permitted; never an automatic fallback. |

Zero external generative models or downloaded textures are required for `studio-3d`, `anime-json`, or `drawn-2d`.

## One contract for the active production

Record `workflow_id` (`studio-3d`, `anime-json`, or `drawn-2d`), engine, lighting/style preset, output resolution/fps, and audio decision in the project brief. Workers and later sessions inherit that contract.

`CHATGPT-AMEA.md` is generated from the current skill sources by `tools/build_package.py`; rebuild it after editing skill docs.

Visual inspection of proof stills, consecutive action frames, and encoded output metadata remains mandatory. Passing numerical checks alone does not certify artistic quality; report real limitations honestly.
