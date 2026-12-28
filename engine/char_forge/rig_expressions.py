"""Carry the base VRM's full humanoid rig and expressions into a forged VRM."""
import json
import struct
from pathlib import Path


def read_glb(path):
    data = Path(path).read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20:20 + n]), data[20 + n:]


def _targets(mesh):
    return (mesh.get("extras") or {}).get("targetNames") or (
        mesh["primitives"][0].get("extras") or {}).get("targetNames") or []


def enrich_vrm(vrm_path, base_vrm_path):
    out, rest = read_glb(vrm_path)
    base, _ = read_glb(base_vrm_path)
    src = base.get("extensions", {}).get("VRMC_vrm")
    if not src:  # VRM 0.x base: leave the export unchanged
        return {"bones": 0, "expressions": 0}
    dst = out["extensions"]["VRMC_vrm"]
    nodes = {n.get("name"): i for i, n in enumerate(out["nodes"])}
    bones = dst["humanoid"]["humanBones"]
    for key, ref in src["humanoid"]["humanBones"].items():
        name = base["nodes"][ref["node"]].get("name")
        if name in nodes:
            bones[key] = {"node": nodes[name]}
    morphs = {}
    for i, node in enumerate(out["nodes"]):
        if "mesh" in node:
            for j, t in enumerate(_targets(out["meshes"][node["mesh"]])):
                morphs.setdefault(t, (i, j))
    expressions, count = {}, 0
    for group, items in src.get("expressions", {}).items():
        for name, exp in items.items():
            binds = []
            for b in exp.get("morphTargetBinds", []):
                t = _targets(base["meshes"][base["nodes"][b["node"]]["mesh"]])[b["index"]]
                if t in morphs:
                    node, idx = morphs[t]
                    binds.append({"node": node, "index": idx, "weight": b["weight"]})
            keep = {k: v for k, v in exp.items() if not k.endswith("Binds")}
            expressions.setdefault(group, {})[name] = {**keep, "morphTargetBinds": binds}
            count += bool(binds)
    dst["expressions"] = expressions
    if "lookAt" in src:
        dst["lookAt"] = src["lookAt"]
    if src["meta"].get("copyrightInformation"):
        dst["meta"]["copyrightInformation"] = src["meta"]["copyrightInformation"]
    blob = json.dumps(out, separators=(",", ":")).encode()
    blob += b" " * (-len(blob) % 4)
    head = struct.pack("<4sIIII", b"glTF", 2, 20 + len(blob) + len(rest), len(blob), 0x4E4F534A)
    Path(vrm_path).write_bytes(head + blob + rest)
    return {"bones": len(bones), "expressions": count}
