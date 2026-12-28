"""Backwards-compatible combat facade delegating to AnimeActor + viewport-safe sakuga_vfx."""
from __future__ import annotations

from engine.animation.action_director import AnimeActor, DEFAULT_GUARD, action_strike

GUARD = dict(DEFAULT_GUARD)
BLOCK = dict(
    drop=0.14, lean=6.0, twist=-14.0, head=8.0,
    lead=(0.25, -0.06, 0.03), rear=(0.21, -0.09, -0.02),
    hand_preset_L="fist", hand_preset_R="fist",
)
LOW = dict(
    drop=0.38, lean=36.0, twist=-18.0, head=14.0,
    lead=(0.16, 0.04, -0.08), rear=(0.12, 0.04, -0.08),
    hand_preset_L="fist", hand_preset_R="fist",
)
FLUNG = dict(
    drop=0.10, lean=-22.0, twist=16.0, head=-28.0,
    lead=(0.14, 0.16, -0.14), rear=(0.06, 0.18, -0.14),
    hand_preset_L="relax", hand_preset_R="relax",
)


class Fighter(AnimeActor):
    """Drop-in Fighter wrapper preserving prior API while using v3 anatomical fists, straight wrists & safe poles."""

    def __init__(self, res: dict, x: float, facing: int, stance_width: float = 0.21):
        super().__init__(res, x=x, y=0.0, facing=facing, stance_width=stance_width)
        self.set_hands("fist", "fist")

    def face_key(self, frame: int, shout: float = 0.0, shut: float = 0.0) -> None:
        if shut >= 0.6:
            self.set_emotion(frame, "pain", weight=shut)
        elif shout >= 0.5:
            self.set_emotion(frame, "shout", weight=shout)
        else:
            self.set_emotion(frame, "determined")

    def apply_easing(self, *, step_twos: int = 2) -> None:
        self.apply_timing(step_twos=step_twos)


def strike(attacker: Fighter, defender: Fighter, contact: int, kind: str, hand: str, outcome: str, *, spawn_vfx: bool = True) -> dict:
    return action_strike(attacker, defender, contact, kind, hand, outcome, spawn_vfx=spawn_vfx)
