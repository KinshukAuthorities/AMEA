<div align="center">

<img src="docs/media/banner.jpg" alt="AMEA: Animation Engineer Anything" width="100%">

<br>

[![License: MIT](https://img.shields.io/badge/code-MIT-2ea44f.svg)](LICENSE)
![Blender 5.2+](https://img.shields.io/badge/Blender-5.2%2B-E87D0D?logo=blender&logoColor=white)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![No generative video models](https://img.shields.io/badge/generative%20video%20models-none-8957e5)

**Agent skills and a procedural engine that turn a written brief into an editable, anime-styled Blender production.**

[Showcase](#showcase) · [How it works](#how-it-works) · [Quick start](#quick-start) · [Skills](#skills) · [Engine](#engine) · [Limitations](#limitations) · [License](#license-and-credits)

</div>

---

## Showcase

<div align="center">

<a href="docs/media/demo.mp4">
  <img src="docs/media/demo.webp" alt="A white-haired ninja sprints across twilight rooftops, catches a rope, charges an energy orb and blasts a crater into the city" width="90%">
</a>

<sub><b>Shinobi Apex: Crater Fall.</b> City, character, choreography, cameras and effects are assembled by Python inside Blender. <a href="docs/media/demo.mp4">Open the MP4</a> (10 s, silent).</sub>

</div>

<br>

<img src="docs/media/storyboard.jpg" alt="Eight-frame storyboard: rooftop sprint, parkour run, gap crossing, rope catch, energy charge, downward strike, shockwave, crater" width="100%">

## Why AMEA

AI video generators return pixels. AMEA has your coding agent write a **scene**: geometry, rigs, keyframes, cameras and lights that you can open, inspect and change.

| | |
| :-- | :-- |
| 🧩 **Editable output** | Productions live in native `.blend` files and readable Python or JSON, not a flattened clip. |
| 🪶 **No model weights** | The default routes load no video or image model, so there is no model VRAM budget. |
| 🎬 **Direction built in** | Skills cover lighting, materials, camera grammar, timing, effects, finishing and audio. |
| 🔍 **Proof before render** | Agents check numbers and inspect still frames before committing to a full render. |
| 🔁 **Repeatable** | Scenes are code, so they can be versioned, diffed and rebuilt. |

> Rendering still uses your hardware. Cycles picks a supported GPU when one is available and falls back to CPU, which is considerably slower.

## How it works

```mermaid
flowchart LR
    A(["📝 Your brief"]) --> B["🧠 Coding agent<br/>reads AMEA skills"]
    B --> C{"Route"}
    C -->|default| D["studio-3d<br/>Cycles cinema"]
    C -->|on request| E["drawn-2d<br/>Grease Pencil"]
    C -->|on request| F["anime-json<br/>declarative scene"]
    D --> G["⚙️ Blender +<br/>AMEA engine"]
    E --> G
    F --> G
    G --> H["🔍 Proof stills<br/>and QA probes"]
    H -->|fix| B
    H -->|pass| I["🎞️ Render, grade,<br/>encode"]
    I --> J(["📦 MP4 + editable project"])
```

## Quick start

### 1. Install

```bash
git clone https://github.com/KinshukAuthorities/AMEA.git
cd AMEA
pip install -r requirements.txt numpy
```

You also need [Blender 5.2+](https://www.blender.org/download/). [FFmpeg](https://ffmpeg.org/download.html) is required for MP4 encoding.

### 2. Direct it with an agent

Open the repository in a coding agent that can read files and run commands, then send:

```text
Read skills/amea/SKILL.md.
Use AMEA: a 10-second rooftop chase at dusk. A ninja misses a jump,
catches a rope and swings back up.
```

Using a chat assistant instead? Attach [`CHATGPT-AMEA.md`](CHATGPT-AMEA.md), a single-file bundle of the skill instructions. Building and rendering still need access to Blender and this repository.

### 3. Or drive the tools yourself

```bash
# Compile a built-in choreography and print motion diagnostics
python tools/sakuga_cli.py compile rooftop_duel

# Interactive browser-based choreography studio
python tools/motion_studio.py

# Compose motion from a text prompt, no datasets needed
python -m engine.motion_brain.cli --prompt "sprint then jumping kick, combat roll and punch"

# Build a full scene from a JSON description
blender -b -P runner.py -- examples/anime_demo_scene.json
```

<details>
<summary><b>Rebuild the showcase scene</b></summary>

<br>

```bash
# Build the .blend and proof sheets
blender -b --factory-startup --python-exit-code 1 \
  -P projects/ninja_crater/build_ninja_crater.py -- --proof

# Render the animation frames
blender -b projects/ninja_crater/ninja_crater.blend -o //render/frame_#### -a
```

Source: [`build_ninja_crater.py`](projects/ninja_crater/build_ninja_crater.py). The script builds an 11 s timeline at 24 fps. The preview above is a 10 s, 30 fps export, so expect timing differences.

</details>

## Skills

| Skill | Use it to |
| :-- | :-- |
| [`amea`](skills/amea/SKILL.md) | Route a request to the right workflow and production method |
| [`amea-studio`](skills/amea-studio/SKILL.md) | Produce cinematic 3D with the default lookdev, camera and QA playbook |
| [`amea-create`](skills/amea-create/SKILL.md) | Develop an original animation from a short brief |
| [`amea-edit`](skills/amea-edit/SKILL.md) | Change existing work while preserving what you did not ask to change |
| [`amea-recreate`](skills/amea-recreate/SKILL.md) | Reconstruct supplied footage as editable 2D drawings |

### The production loop

```mermaid
sequenceDiagram
    actor You
    participant Agent
    participant Blender
    You->>Agent: Brief
    Agent->>Agent: Plan action, shots and timing
    Agent->>Blender: Build scene from code
    Blender-->>Agent: Proof stills and measurements
    loop Until defects are resolved
        Agent->>Blender: Repair motion, framing or lighting
        Blender-->>Agent: Updated proof
    end
    Agent->>Blender: Full render and finishing
    Agent-->>You: Video, project files and known limitations
```

## Engine

| Area | Path | What it provides |
| :-- | :-- | :-- |
| Character Forge | [`engine/char_forge/`](engine/char_forge) | DNA-driven anime characters, outfits, hands, IK rig, VRM export |
| Animation | [`engine/animation/`](engine/animation) | World-space key-pose rig, IK, parkour, secondary motion |
| Motion | [`engine/motion_brain/`](engine/motion_brain), [`engine/motion_lang/`](engine/motion_lang) | Procedural motion synthesis and the SakugaScript (`.skg`) choreography language |
| Physics | [`engine/physics_opt/`](engine/physics_opt) | Optional PyTorch whole-body constraint solver |
| Camera | [`engine/camera/`](engine/camera) | Free-form multi-shot cuts, chase camera, timing curves |
| World and materials | [`engine/world_builder/`](engine/world_builder), [`engine/materials/`](engine/materials) | Procedural cities, skies, environments and PBR materials |
| Look and effects | [`engine/shaders/`](engine/shaders), [`engine/vfx/`](engine/vfx) | Cel and NPR shading, line art, trails, bursts, smears |
| Finishing and audio | [`engine/finishing/`](engine/finishing), [`engine/audio/`](engine/audio) | Optical grade, H.264 encode, synthesized effects and music |

<details>
<summary><b>Repository layout</b></summary>

<br>

```text
AMEA/
├── skills/        Agent instructions and reference guides
├── engine/        Procedural animation and cinema modules
├── tools/         CLIs: choreography, rendering, delivery checks
├── assets/        Starter motion clips, sample VRM, character specs
├── examples/      Example scenes
├── projects/      Showcase production
├── schema/        JSON scene schema
├── tests/         Unit tests and Blender verification scripts
└── runner.py      JSON-to-scene pipeline
```

</details>

## Requirements

| Dependency | Needed for |
| :-- | :-- |
| Python 3.10+, Pillow, NumPy | CLIs, motion tools and tests |
| Blender 5.2+ | Scene building, rigging and rendering |
| FFmpeg / FFprobe | Video encoding and verification |
| PyTorch *(optional)* | The whole-body physics solver and its tests |
| GPU *(recommended)* | Faster Cycles rendering |

### Tests

```bash
python -m unittest discover -s tests -p "test_*.py"
```

## Limitations

- **Complex human motion is the hard part.** Procedural motion does not match hand-drawn feature sakuga or full performance capture across open-ended action.
- **Quality depends on the agent.** A model that can look at rendered frames will catch far more defects than one that cannot.
- **Automated checks are not art direction.** Passing QA probes does not certify that a shot looks good. Watch the output.
- **Own motion data is optional.** You can supply `.bvh` files with `--mode byo_mocap --mocap-dir <folder>`; their licenses remain yours to follow.

## Contributing

Issues and pull requests are welcome. For motion or rendering changes, include a proof sheet or short clip showing the result before and after, and run the tests.

## License and credits

AMEA's authored code and documentation are released under the [MIT License](LICENSE). **Bundled third-party assets keep their own terms:**

| Asset | Source | Terms |
| :-- | :-- | :-- |
| [`assets/samples/vrm_sample.vrm`](assets/samples), the base character | © 2022 pixiv Inc. | [VRM Public License 1.0](https://vrm.dev/licenses/1.0/), with the permissions set in the file's metadata |
| [`assets/basic_motions/`](assets/basic_motions), 14 motion clips | [CMU Graphics Lab Motion Capture Database](http://mocap.cs.cmu.edu) | Free for research and commercial use; do not resell the raw data. See [attribution](assets/basic_motions/README.md) |

The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217.

Optional external datasets are covered in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

---

<div align="center">

**If AMEA helps you make something, share it and leave a ⭐**

</div>
