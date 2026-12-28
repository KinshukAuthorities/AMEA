"""Anime-style lip sync: held mouth shapes on twos, few openness levels, snap shut on silence."""
import re
import wave

import numpy as np

CAP = {"A": 0.85, "I": 0.65, "U": 0.6, "E": 0.7, "O": 0.8}
KEY = "Face_Blendshape.Fcl_MTH_"


def lipsync_track(wav_path, text="", fps=24, hold=2):
    """Return [(frame_offset, {vowel: weight})]. 16-bit PCM WAV. Text is romanised dialogue."""
    with wave.open(str(wav_path), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("lipsync_track needs 16-bit PCM WAV")
        rate = w.getframerate()
        pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float)
        pcm = pcm.reshape(-1, w.getnchannels()).mean(axis=1)
    size = int(rate * hold / fps)
    rms = np.array([np.sqrt(np.mean(pcm[i:i + size] ** 2)) for i in range(0, len(pcm), size)])
    peak = np.percentile(rms, 95) if len(rms) else 0
    level = rms / peak if peak > 0 else rms
    voiced = [i for i, v in enumerate(level) if v >= 0.12]
    vowels = [c.upper() for c in re.findall("[aeiou]", text.lower())] or ["A"]
    shape = {i: vowels[n * len(vowels) // len(voiced)] for n, i in enumerate(voiced)}
    track = []
    for i, v in enumerate(level):
        pose = {}
        if i in shape:
            openness = 0.4 if v < 0.35 else 0.7 if v < 0.7 else 1.0
            pose[shape[i]] = round(CAP[shape[i]] * openness, 3)
        track.append((i * hold, pose))
    track.append((len(level) * hold, {}))
    return track


def _fcurves(action):
    if hasattr(action, "layers") and action.layers:
        return [f for l in action.layers for s in l.strips for b in s.channelbags for f in b.fcurves]
    return list(action.fcurves)


def apply_lipsync(face_obj, track, start_frame=1):
    keys = face_obj.data.shape_keys.key_blocks
    missing = [KEY + v for v in CAP if KEY + v not in keys]
    if missing:
        raise KeyError(f"Face is missing visemes: {missing}")
    for offset, pose in track:
        for v in CAP:
            keys[KEY + v].value = pose.get(v, 0.0)
            keys[KEY + v].keyframe_insert("value", frame=start_frame + offset)
    for fc in _fcurves(face_obj.data.shape_keys.animation_data.action):
        if KEY in fc.data_path:
            for point in fc.keyframe_points:
                point.interpolation = "CONSTANT"
