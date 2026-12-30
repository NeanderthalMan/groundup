"""The Blender half of ``proclib.py sheet``: render each variant side-on at one scale.

    blender -b --factory-startup -P proclib_sheet_blender.py -- SPEC.json

Never run it by hand. SPEC names the .glb files, the output folder and the render size.
Every variant is rendered by the same orthographic camera, looking along +y, with z = 0 a
fixed few per cent above the frame's bottom, so heights compare directly across the row. It
writes OUT/<name>.png per variant and OUT/frame.json (pixels per metre, the base line), which
proclib.py reads back to draw the scale and compose the sheet. Cycles on the CPU, so it
runs on a headless host. With ``elevation_deg`` the camera looks down at that angle at
``target_z`` instead (a ground cover seen side-on is a line): still orthographic, so pixels per
metre hold across the frame horizontally, but heights are foreshortened.
"""
import json
import math
import os
import sys

import bpy

MARGIN = 0.04            # share of the frame under z = 0


def clear():
    bpy.ops.wm.read_homefile(use_empty=True)


def setup(spec):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = int(spec.get("samples", 24))
    sc.cycles.use_denoising = False
    sc.render.resolution_x, sc.render.resolution_y = spec["res"]
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.92, 0.92, 0.9, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.9
    sc.world = world
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3.0
    sun.rotation_euler = (math.radians(50), 0, math.radians(-35))
    sc.collection.objects.link(sun)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = spec["ortho"]
    aspect = spec["res"][1] / float(spec["res"][0])
    frame_h = spec["ortho"] if aspect >= 1 else spec["ortho"] * aspect   # ortho spans the longer side
    el = math.radians(float(spec.get("elevation_deg", 0)))
    if el:              # looking down at the frame's centre, for a mat seen from above
        tz = float(spec.get("target_z", 0.0))
        cam.location = (0.0, -200.0 * math.cos(el), tz + 200.0 * math.sin(el))
    else:
        cam.location = (0.0, -200.0, frame_h * (0.5 - MARGIN))
    cam.rotation_euler = (math.radians(90) - el, 0, 0)
    cam.data.clip_end = 1000
    sc.collection.objects.link(cam)
    sc.camera = cam
    return frame_h


def main(spec_path):
    with open(spec_path, encoding="utf-8") as fh:
        spec = json.load(fh)
    os.makedirs(spec["out"], exist_ok=True)
    frame_h = None
    for glb in spec["glbs"]:
        clear()
        frame_h = setup(spec)
        bpy.ops.import_scene.gltf(filepath=glb)
        bpy.context.scene.render.filepath = os.path.join(
            spec["out"], os.path.splitext(os.path.basename(glb))[0] + ".png")
        bpy.ops.render.render(write_still=True)
    px_per_m = spec["res"][1] / frame_h
    with open(os.path.join(spec["out"], "frame.json"), "w", encoding="utf-8") as fh:
        json.dump({"px_per_m": px_per_m, "base_px": spec["res"][1] * (1 - MARGIN),
                   "res": spec["res"], "elevation_deg": float(spec.get("elevation_deg", 0))}, fh)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1])
