"""Universal Natural-Language Anime Scene Compiler (`compile_scene_prompt`).

Converts ANY free-form anime prompt (no hardcoded combo tables!) into composable `MotionBrain` beats:
- Modifiers (`jumping X`, `flying X`, `aerial X`, `leaping X`) -> combinatorial `overlay` aerial synthesis!
- Locomotion modifiers (`running X`, `sprinting X`, `dashing X`, `walking X`) -> combinatorial `upper_overlay` layering!
- Style adjectives (`angry`, `proud`, `happy`, `sad`, `tired`, `active`, `feminine`, `masculine`, `chimpira`, `normal`)
- 25+ semantic action verbs grounded in 254 real studio mocap clips + analytical `wall_slide` + dynamic `roll`!
- Any unrecognized/novel clause seamlessly falls back to local **MoMask** neural text-to-motion!

Examples:
    compile_scene_prompt("sprint then vault over a barrier into a flying slash")
    compile_scene_prompt("wall slide down, roll, then high kick")
    compile_scene_prompt("dashing punch followed by stumble and proud bow")
    compile_scene_prompt("a person stretches both arms up to the sky yawning")  # -> MoMask!
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# Ordered longest/most-specific phrases first
ACTION_SYNONYMS: Tuple[Tuple[str, str], ...] = (
    ("wall slide", "wall_slide"),
    ("wall-slide", "wall_slide"),
    ("wallslide", "wall_slide"),
    ("slide down wall", "wall_slide"),
    ("combat roll", "roll"),
    ("dive roll", "roll"),
    ("tuck roll", "roll"),
    ("dodge roll", "roll"),
    ("get up", "fall"),
    ("fall down", "fall"),
    ("fall and get up", "fall"),
    ("knocked back", "stumble"),
    ("push back", "push"),
    ("sword slash", "slash"),
    ("katana slash", "slash"),
    ("high kick", "kick"),
    ("roundhouse kick", "kick"),
    ("uppercut", "punch"),
    ("strike", "punch"),
    ("punch", "punch"),
    ("slash", "slash"),
    ("sword", "slash"),
    ("kick", "kick"),
    ("fight", "fight"),
    ("duel", "fight"),
    ("spar", "fight"),
    ("brawl", "fight"),
    ("sprint", "sprint"),
    ("dash", "dash"),
    ("charge", "dash"),
    ("rush", "dash"),
    ("run", "run"),
    ("jog", "run"),
    ("walk", "walk"),
    ("sneak", "walk"),
    ("vault", "vault"),
    ("parkour", "vault"),
    ("hurdle", "vault"),
    ("climb", "obstacles"),
    ("obstacle", "obstacles"),
    ("jump", "jump"),
    ("leap", "jump"),
    ("hop", "jump"),
    ("roll", "roll"),
    ("stumble", "stumble"),
    ("stagger", "stumble"),
    ("hit reaction", "stumble"),
    ("push", "push"),
    ("shove", "push"),
    ("fall", "fall"),
    ("crouch", "ground"),
    ("duck", "ground"),
    ("kneel", "ground"),
    ("ground", "ground"),
    ("aim", "aiming"),
    ("shoot", "aiming"),
    ("bow", "bow"),
    ("wave", "bye"),
    ("goodbye", "bye"),
    ("bye", "bye"),
    ("beckon", "call"),
    ("call", "call"),
    ("guide", "guide"),
    ("point", "guide"),
    ("explain", "respond"),
    ("respond", "respond"),
    ("talk", "respond"),
    ("dance", "dance"),
)

AERIAL_MODS = ("jumping ", "flying ", "aerial ", "leaping ", "mid-air ", "midair ", "air ")
LOCO_MODS: Tuple[Tuple[str, str], ...] = (
    ("sprinting ", "sprint"),
    ("dashing ", "dash"),
    ("running ", "run"),
    ("walking ", "walk"),
)
STYLE_WORDS = (
    "active", "angry", "childish", "chimpira", "feminine",
    "giant", "happy", "masculinity", "musical", "normal",
    "old", "proud", "sad", "tired",
)
STRIKE_LIKE = {"kick", "punch", "slash", "fight", "aiming", "bye", "call", "guide", "respond"}

_CLAUSE_SPLIT = re.compile(r"(?:\b(?:then|into|followed by|after that|and then|next)\b|,|->|;)", flags=re.IGNORECASE)


def _find_action(text: str) -> Optional[str]:
    for phrase, canonical in ACTION_SYNONYMS:
        if re.search(r"\b" + re.escape(phrase) + r"\w*\b", text):
            return canonical
    return None


def _find_style(text: str) -> Optional[str]:
    if "masculine" in text:
        return "masculinity"
    for sw in STYLE_WORDS:
        if re.search(r"\b" + re.escape(sw) + r"\b", text):
            return sw
    return None


def compile_scene_prompt(
    prompt: str,
    *,
    default_duration_s: float = 1.65,
    wall: Any = None,
) -> List[Dict[str, Any]]:
    """Compile ANY free-form English anime description into composable `MotionBrain` beat dicts!"""
    raw = str(prompt or "").strip()
    if not raw:
        raise ValueError("Prompt cannot be empty")

    # Split compound scenes cleanly while keeping multi-word phrases like "fall and get up" intact!
    KEEP_PHRASES = ("fall and get up", "push and stumble", "push and fall")
    prelim = [c.strip() for c in _CLAUSE_SPLIT.split(raw) if c.strip()]
    clauses: List[str] = []
    for cl in prelim:
        cl_l = cl.lower()
        if any(kp in cl_l for kp in KEEP_PHRASES):
            clauses.append(cl)
            continue
        parts = [p.strip() for p in re.split(r"\band\b", cl, flags=re.IGNORECASE) if p.strip()]
        if len(parts) >= 2 and all(_find_action(p.lower()) is not None for p in parts):
            clauses.extend(parts)
        else:
            clauses.append(cl)

    beats: List[Dict[str, Any]] = []
    for cl in clauses:
        low = cl.lower()
        style = _find_style(low)

        # 1) Wall slide (with optional facing-wall modifier)
        if any(k in low for k in ("wall slide", "wall-slide", "wallslide", "slide down wall")):
            mode = "facing_wall" if any(k in low for k in ("facing", "palm", "front", "hands on")) else "back_brace"
            b: Dict[str, Any] = {"action": "wall_slide", "mode": mode, "duration_s": max(1.8, default_duration_s)}
            if wall is not None:
                b["wall"] = wall
            beats.append(b)
            continue

        # 2) Aerial combinatorial modifier: `jumping X`, `flying X`, `aerial X` -> jump + overlay X!
        aerial_hit = None
        for mod in AERIAL_MODS:
            if mod in low:
                tail = low.split(mod, 1)[1]
                ov = _find_action(tail)
                if ov and ov != "jump":
                    aerial_hit = ov
                    break
        if aerial_hit is not None:
            b = {"action": "jump", "overlay": aerial_hit, "duration_s": max(1.75, default_duration_s)}
            if style:
                b["style"] = style
            beats.append(b)
            continue

        # 3) Locomotion combinatorial modifier: `sprinting slash`, `dashing punch`, `running wave`!
        loco_hit = None
        for mod, base_act in LOCO_MODS:
            if mod in low:
                tail = low.split(mod, 1)[1]
                ov = _find_action(tail)
                if ov and ov in STRIKE_LIKE:
                    loco_hit = (base_act, ov)
                    break
        if loco_hit is not None:
            b = {"action": loco_hit[0], "upper_overlay": loco_hit[1], "duration_s": max(1.75, default_duration_s)}
            if style:
                b["style"] = style
            beats.append(b)
            continue

        # 4) Standard studio mocap action verb (+ optional style)
        act = _find_action(low)
        if act is not None:
            b = {"action": act, "duration_s": default_duration_s}
            if style:
                b["style"] = style
            beats.append(b)
            continue

        # 5) Open-ended novel clause -> automatic local MoMask neural text-to-motion fallback!
        beats.append({"prompt": cl, "duration_s": max(1.8, default_duration_s)})

    return beats
