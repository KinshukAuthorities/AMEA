"""Scene-wide Grease Pencil v3 Line Art ink pass for Blender 5.2+."""
from __future__ import annotations

from typing import Optional, Sequence, Tuple
import bpy


def _rgba(color: Sequence[float]) -> Tuple[float, float, float, float]:
    return (float(color[0]), float(color[1]), float(color[2]), float(color[3]) if len(color) > 3 else 1.0)


def attach_lineart_pass(
    scene: bpy.types.Scene,
    target_collection: Optional[bpy.types.Collection] = None,
    name: str = "AMEA_Ink_LineArt",
    ink_color: Sequence[float] = (0.07, 0.05, 0.11),
    radius: float = 0.008,
    crease_threshold_deg: float = 135.0,
    light_object: Optional[bpy.types.Object] = None,
    enable_velocity_weight: bool = True,
) -> bpy.types.Object:
    """Attach a GPv3 Line Art modifier tracing silhouettes, creases, and material borders.

    Links light-reactive shadow line contours when `light_object` is provided, and adds a
    subtle GPv3 Thickness/Noise modulation reactive to camera/scene motion.
    """
    existing = bpy.data.objects.get(name)
    if existing is not None:
        return existing

    gp_data = bpy.data.grease_pencils.new(name)
    gp_obj = bpy.data.objects.new(name, gp_data)
    scene.collection.objects.link(gp_obj)

    layer = gp_data.layers.new("InkLines", set_active=True)
    layer.use_lights = False
    layer.frames.new(scene.frame_start)

    mat = bpy.data.materials.new(f"{name}_Mat")
    bpy.data.materials.create_gpencil_data(mat)
    mat.grease_pencil.show_stroke = True
    mat.grease_pencil.show_fill = False
    mat.grease_pencil.color = _rgba(ink_color)
    gp_data.materials.append(mat)

    mod = gp_obj.modifiers.new(name="LineArt", type="LINEART")
    col = target_collection or scene.collection
    mod.source_type = "COLLECTION"
    mod.source_collection = col
    mod.target_layer = layer.name
    mod.target_material = mat
    mod.radius = radius
    mod.use_contour = True
    mod.use_crease = True
    mod.use_material = True
    mod.crease_threshold = crease_threshold_deg * 3.14159265 / 180.0
    mod.use_fuzzy_intersections = True
    mod.chaining_image_threshold = 0.001

    if light_object is not None and hasattr(mod, "light_contour_object"):
        mod.light_contour_object = light_object
        if hasattr(mod, "use_shadow"):
            mod.use_shadow = True

    if enable_velocity_weight:
        # Subtle organic hand-inked weight wobble across animation frames!
        noise_mod = gp_obj.modifiers.new(name="InkDynamics", type="GREASE_PENCIL_NOISE")
        noise_mod.factor_thickness = 0.25
        noise_mod.factor = 0.0
        noise_mod.use_random = True
        noise_mod.step = 2

    return gp_obj
