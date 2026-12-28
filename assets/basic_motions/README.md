# Basic Reusable Motions (`assets/basic_motions/`)

Optional, **free-to-use** starter library of 14 basic humanoid `.bvh` clips (`120 fps`, CMU Graphics Lab Motion Capture Database via `una-dinosauria/cmu-mocap` MotionBuilder-friendly BVH mirror).

## License & Attribution
Source: **CMU Graphics Lab Motion Capture Database** (`http://mocap.cs.cmu.edu`).
- Official terms: *"This data is free for use in research and commercial projects worldwide."* Do **not** resell the raw or directly converted `.bvh` files as a standalone asset pack.
- Requested credit: *"The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217."*

*(Tracked in Git via `!assets/basic_motions/*.bvh` in `.gitignore` so every clone includes the 14 clips; `manifest.json` keeps exact CMU IDs and source URLs.)*

## Usage Rule — Optional, Never Forced
- **Reuse** a clip here when it genuinely matches the scene beat (neutral walk, idle stance, crisp run, turn, basic jump, quick duck, ledge jump).
- **Animate manually** with `engine.core.motion_clip.Clip` + `engine.animation.keypose_rig` whenever the scene needs stylized anime timing, a different jump/arc, weapon clashes, climbs, custom poses, or context-specific motion — **the AI decides per beat, even if the user didn't explicitly ask for custom motion.**
- See `manifest.json` for exact clip names, frame counts, frame rates, CMU IDs, and URLs.
