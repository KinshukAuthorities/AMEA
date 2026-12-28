"""Offline procedural Foley SFX synthesizer (pure stdlib wave/math/struct) + VSE placement."""
from .sfx_synth import place_sfx_on_vse, synth_event_wav

__all__ = ["synth_event_wav", "place_sfx_on_vse"]
