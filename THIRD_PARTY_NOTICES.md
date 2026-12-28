# Third-Party Notices & Dataset Licensing

AMEA's **authored Python/Blender source code** (`engine/`, `schema/`, `runner.py`, `tests/`, `skills/`) is licensed under the **[MIT License](LICENSE)** and **ships zero third-party motion capture files, model weights, or copyrighted character assets**.

## Default Mode (`license_mode="zero_dataset"`)

The default `MotionBrain()` configuration is **100% MIT, zero-dataset**:
- All motion is synthesized mathematically via analytical 2-bone IK, ZMP/ballistic curves, contact-constrained wall/floor/obstacle solvers, and anime anticipation/snap/follow-through timing (`engine/motion_brain/physics_motion.py`, `composer.py`, `anime_polish.py`).
- No external `.bvh` dataset or AI model weights are bundled, downloaded, or loaded in default mode.

## Bring Your Own Mocap (`license_mode="byo_mocap"`)

Users may supply their own licensed `.bvh` files via `MotionBrain(license_mode="byo_mocap", mocap_dir="path/to/bvh")`.
Those files remain subject to their respective licenses. Common permissive external options (not bundled):

- **CMU Graphics Lab Motion Capture Database** (`http://mocap.cs.cmu.edu`): freely usable including commercial work (do not resell raw standalone data). Attribution requested: *"The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217."*
- **100STYLE** (Ian Mason, Sebastian Starke, Taku Komura; Zenodo `6803734`): **CC BY 4.0** (attribution required).

## Optional Research-Only Opt-In (`license_mode="research"`)

These external sources are **NOT bundled**, **NOT downloaded automatically**, and **disabled by default**. Enabling `license_mode="research"` (or CLI `--mode research`) is strictly for personal/academic non-commercial experimentation:

- **Ubisoft LAFAN1**: **CC BY-NC-ND 4.0** (Non-Commercial, No-Derivatives).
- **Bandai Namco Research Motiondataset-1**: **CC BY-NC 4.0** (Non-Commercial).
- **SFU Motion Capture Database**: Research / Non-Commercial only.
- **MoMask (`EricGuo5513/momask-codes`)**: code is MIT-licensed, but published HumanML3D checkpoints are trained on AMASS/HumanML3D data carrying non-commercial research restrictions.

Users are responsible for complying with the license terms of any optional external data, model weights, or character `.vrm` models they choose to load.
