# AMEA — Animation Engineer Anything

**An open, MIT-licensed procedural cinema, anime & motion engine for Blender 5.2+ — zero external datasets or AI video models required.**

[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[Quick start](#quick-start) · [MotionBrain v5](#motionbrain-v5-zero-dataset-mit-default) · [Workflows](#workflows) · [Requirements](#requirements) · [License](#license)

AMEA combines a **100% MIT zero-dataset biomechanical motion engine (`engine/motion_brain/`)**, a **declarative anime JSON pipeline (`runner.py`)**, a **procedural `.vrm` character builder (`engine/char_forge/`)**, **Cycles GPU Studio v3 lookdev/QA/finishing (`skills/amea-studio/`)**, and the **native Grease Pencil drawn-2D skill workflow (`skills/amea*`)**.

---

## Quick start

```bash
git clone https://github.com/KinshukAuthorities/AMEA.git
cd AMEA
pip install -r requirements.txt
pip install numpy
```

### Run the unit tests

```bash
python -m unittest discover -s tests -p "test_*.py"
```

### MotionBrain v5 (Zero-Dataset MIT Default)

`MotionBrain()` defaults to **`license_mode="zero_dataset"`** — works immediately on a fresh clone with **zero downloaded `.bvh` files, zero model weights, and zero non-commercial dependencies**:

```bash
# Pure MIT biomechanical physics + context-aware target/wall/obstacle IK
python -m engine.motion_brain.cli --prompt "sprint then jumping kick, combat roll and punch"

# Bring Your Own Mocap (user-supplied BVH folder, commercial-safe MIT fallback)
python -m engine.motion_brain.cli --mode byo_mocap --mocap-dir path/to/your_bvh --prompt "sprint then vault"
```

In Python (or inside headless Blender):

```python
from engine.motion_brain import MotionBrain, compile_scene_prompt

brain = MotionBrain(fps=24.0)  # license_mode="zero_dataset" (100% MIT)
beats = compile_scene_prompt("sprint then jumping kick, parkour slide and punch")
seq = brain.compose(beats)
print(seq.critic["grade"], seq.critic["reasons"])
```

- Pass `"target_pos": (x, y, z)` on `punch` / `kick` / `slash` beats to strike exact world coordinates via kinetic-chain IK.
- Pass `"wall": BoxSDF(...)` on `wall_slide` beats (`mode="back_brace"` or `"facing_wall"`).
- Run the 12-scene zero-dataset Blender verification sheet:

```bash
blender -b --factory-startup --python tests/verify_zero_dataset.py
```

---

## Workflows

| Workflow | Entry Point | Description |
| --- | --- | --- |
| **MotionBrain v5** | `engine/motion_brain/` · `cli.py` | Zero-dataset MIT biomechanical gaits, jumps, 360° rolls, slides, wall-slides, exact-target strikes, aerial/upper-body layering, critically-damped inertialization, anti-flip foot-lock IK, obstacle-aware camera & realism critic. |
| **Camera & World Primitives** | `engine/camera/anime_director.py` · `world_builder/` · `animation/parkour.py` | General free-form camera cutter (`build_custom_camera_cuts`: any position/target/lens/roll per beat with hard-cut protection) plus optional angle shortcuts, `chase_cam.py`, procedural worlds/skies (`sky_dome.py`, `env_architect.py`, `open_world.py`, `skyscraper_window_mat`), dynamic ropes, grounded strides/pendulum helpers & `char_forge/reuse.py`. |
| **Basic Motions (Optional)** | `assets/basic_motions/` · `engine/animation/basic_motions.py` | Optional starter pack of 14 free-to-use CMU BVH clips tracked in Git (`idle`, `walk`, `run`, `jump`, turns, duck, ledge jump). Use `list_basic_motions()` / `load_basic_motion(name)` when a clip fits; otherwise animate manually with `Clip` + `keypose_rig`. Attribution in `assets/basic_motions/README.md`. |
| **Key-Pose Rig (Default)** | `engine/animation/keypose_rig.py` · `engine/vfx/keypose_fx.py` | **Default character animation stack:** gimbal-free world-space torso/IK solver, exact rest-rig & held-weapon measurement, yaw-aware knee/elbow poles, `0.1 mm`-accurate weapon-clash locking, ShapeKey baking, feathered translucent trails, shockwave/spark bursts & automated pose QA. |
| **AMEA Studio v3** | `engine/core/studio_defaults.py` · [skills/amea-studio/SKILL.md](skills/amea-studio/SKILL.md) | Cycles GPU (`OPTIX`/`CUDA` + OIDN + `AgX - Medium High Contrast`, `exposure=-0.32`, `shutter=0.38`), PBR materials, `shinkai_twilight`/studio lighting, `Clip` splines + springs, optical `photo_grade.py` & FFmpeg encode. |
| **Anime JSON Pipeline** | `runner.py` · `schema/scene.schema.json` | Single-command headless Blender build (**Cycles GPU `OPTIX`/`OIDN` + `studio_pbr` + `photo_grade.py` by default**; `EEVEE`/`cel` opt-in) + 4×4 contact sheet (restores `CYCLES`) + H.264/AAC encode. |
| **SakugaScript & Studio** | `engine/motion_lang/sakuga_script.py` · `tools/sakuga_cli.py` · `tools/motion_studio.py` | Compact `.skg` choreography/blocking language with inline `key` joint overrides, spike auto-repair, arena containment & multi-actor separation, headless agent diagnostics CLI, and offline interactive 3D browser studio. |
| **Physics Constraint Solver** | `engine/physics_opt/whole_body_opt.py` | Zero-preset PyTorch rigid-bone optimizer (`0.000%` stretch, 9-sample `BoxSDF` clearance, 3D sagittal knee hinge, zero-slip contacts, exact reach goals, ballistic free-fall). |
| **Character Forge** | `engine/char_forge/` | Parametric DNA-driven anime character builder & `.vrm` 1.0 exporter — defaults to fitted `shinobi_tracksuit` (`cloth_physics=False`) for clean readable limb motion, calibrated IK rig & hand presets. |
| **Drawn-2D Grease Pencil** | [skills/amea/SKILL.md](skills/amea/SKILL.md) · `tools/blender_2d.py` | Native authored 2D animation workflow, planning references, review & repair guidance. |

---

## Requirements

- **Blender 5.2+** (for rendering, `.vrm`/rig baking, `runner.py`, and Studio v3 scenes)
- **Python 3.10+** with [`requirements.txt`](requirements.txt) (`Pillow>=10`) plus `numpy` for standalone `MotionBrain` / `motion_lang` CLI & unit tests
- **FFmpeg / FFprobe** (optional, for MP4 encoding & audio muxing)

Editor binaries, motion-capture datasets, and optional model weights are **not bundled**.

---

## Limitations & Transparency

- **What code-only AMEA excels at:** stylized 3D/2D cinema, product/launch films, environments, dynamic cameras, Cycles GPU PBR lookdev, optical finishing (`photo_grade.py`), VFX, and automated QA/render pipelines.
- **Honest limit on arbitrary human martial-arts motion:** Zero-dataset procedural math (`MotionBrain(license_mode="zero_dataset")`, `SakugaScript` verb grammar, and `whole_body_opt.py`) **cannot** match feature-film hand-drawn sakuga or full human performance capture across arbitrary open-ended moves.
- **Recommended external backends (not bundled):**
  - Arbitrary text+keyframe humanoid motion (commercial-safe): **NVIDIA `Kimodo`** (`nv-tlabs/kimodo`, Apache 2.0 code + NVIDIA Open Model License weights; requires WSL2/Docker + gated Llama-3 HuggingFace token).
  - Full forward rigid-body torque & contact simulation: **MuJoCo / MJX / Brax** (Apache 2.0, `pip install mujoco`).
  - User-supplied `.bvh` / Cascadeur / phone video-to-mocap clips plug directly into `MotionBrain(license_mode="byo_mocap")`.
- Optional `license_mode="research"` uses locally cached non-commercial research datasets and is never the default or bundled in this MIT repository.

---

## License

**[MIT](LICENSE)** — applies strictly to AMEA's authored code and documentation.

See **[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)** for full licensing boundaries regarding optional external BVH datasets (such as CMU or 100STYLE CC BY 4.0) and optional non-commercial research opt-ins (LAFAN1, Bandai Namco Motiondataset-1, MoMask/HumanML3D — **not bundled, not downloaded, and disabled by default**).
