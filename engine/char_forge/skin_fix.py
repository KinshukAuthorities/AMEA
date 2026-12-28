"""Fold constraint-driven helper bones into the bones they follow (constraints are lost on import)."""
import re

RULES = (  # helper-bone pattern -> [(target bone, share)]
    (r"J_Aim_(.)_Shoulder", (("Shoulder", 0.4), ("UpperArm", 0.6))),
    (r"J_(?:Roll|Aim)_(.)_(?:Tops)?UpperArm", (("UpperArm", 1.0),)),
    (r"J_Sec_(.)_TopsUpperArm\w*", (("UpperArm", 1.0),)),
    (r"J_(?:Roll|Aim)_(.)_UpperLeg", (("UpperLeg", 1.0),)),
    (r"J_Sec_(.)_TopsUpperLeg\w*", (("UpperLeg", 1.0),)),
)


def bake_helper_weights(meshes):
    moved = 0
    for ob in meshes:
        remap = {}
        for g in list(ob.vertex_groups):
            for pattern, targets in RULES:
                m = re.fullmatch(pattern, g.name)
                if m:
                    remap[g.index] = [(f"J_Bip_{m[1]}_{bone}", share) for bone, share in targets]
                    break
        if not remap:
            continue
        for names in remap.values():
            for name, _ in names:
                if name not in ob.vertex_groups:
                    ob.vertex_groups.new(name=name)
        for v in ob.data.vertices:
            for index, weight in [(g.group, g.weight) for g in v.groups if g.group in remap]:
                for name, share in remap[index]:
                    ob.vertex_groups[name].add([v.index], weight * share, "ADD")
                ob.vertex_groups[index].remove([v.index])
                moved += 1
    return moved
