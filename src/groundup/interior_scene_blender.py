"""interior-scene kit, Blender half: build and render a walkable interior from a job folder.

    blender -b --factory-startup --python-exit-code 1 -P interior_scene_blender.py -- JOB_DIR [options]

Reads JOB_DIR/spec.json (written by ``interior_scene_kit.write_spec``): mesh objects with a
material key, a kind and a level, point lights, cameras. Builds a collection per level, saves
the .blend, renders one PNG per camera and a contact sheet. It owns no numbers.

Shell materials (``kind: shell``) turn transparent on their back faces through one shared
node group, ``ShellMode``: 0 (the default) shows a space from inside and the network from
outside as a dollhouse (floors and far walls, no roofs); 1 makes back faces solid in the
level's own colour, for a massing view. A camera picks it with ``"shell_mode"``. A camera may
carry a ``"lantern"`` (watts): a point light at the eye, for the unlit depths. ``"world"``
(strength) lights a dollhouse view from outside.

To walk it in Blender: open the .blend, look through a camera (numpad 0), then View ›
Navigation › Walk Navigation (shift-`); W A S D to move, Tab toggles gravity, E/Q up/down.

Options after JOB_DIR: --out DIR, --engine EEVEE|CYCLES, --samples N, --resolution WxH,
--cameras a,b, --threads N, --device CPU|GPU|AUTO, --no-render.

Copyright (c) 2026 NeanderthalMan. MIT License; see LICENSE.
"""
import json
import math
import os
import re
import sys
import time

import bpy
import numpy as np
from mathutils import Vector

KIT_VERSION = 1
T0 = time.time()


def die(code, msg):
    print("INTERIOR_SCENE_ERROR %d: %s" % (code, msg), file=sys.stderr, flush=True)
    sys.exit(code)


def parse_args(argv):
    if not argv or argv[0].startswith("--"):
        die(2, "usage: blender -b -P interior_scene_blender.py -- JOB_DIR [options]")
    o = {"job": os.path.abspath(argv[0]), "render": True}
    vals = {"--out", "--engine", "--samples", "--resolution", "--cameras", "--threads", "--device"}
    i = 1
    while i < len(argv):
        k = argv[i]
        if k == "--no-render":
            o["render"] = False
        elif k in vals and i + 1 < len(argv):
            o[k[2:]] = argv[i + 1]
            i += 1
        else:
            die(2, "unknown option %s" % k)
        i += 1
    if "samples" in o:
        o["samples"] = int(o["samples"])
    if "threads" in o:
        o["threads"] = int(o["threads"])
    if "resolution" in o:
        w, h = o["resolution"].lower().split("x")
        o["resolution"] = [int(w), int(h)]
    return o


ARGS = parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
JOB = os.path.realpath(ARGS["job"])
OUT = os.path.abspath(ARGS.get("out", JOB))
os.makedirs(OUT, exist_ok=True)
if os.path.exists(os.path.join(OUT, "result.json")):
    os.remove(os.path.join(OUT, "result.json"))
with open(os.path.join(JOB, "spec.json"), encoding="utf-8") as fh:
    spec = json.load(fh)
if spec.get("kit", {}).get("version") not in (None, KIT_VERSION):
    die(3, "job wants interior kit v%s, this is v%d" % (spec["kit"]["version"], KIT_VERSION))
META = spec["meta"]
ONLY = [c.strip() for c in ARGS.get("cameras", "").split(",") if c.strip()]
unknown = sorted(set(ONLY) - {c["name"] for c in spec["cameras"]})
if unknown:
    die(2, "--cameras names no camera in the spec: %s" % ", ".join(unknown))


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._") or "camera"


def hexc(h, a=1.0):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple([c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb] + [a])


# ── reset ────────────────────────────────────────────────────────────────────────────────
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"


def collection(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or scene.collection).children.link(c)
    return c


root = collection(META.get("title", META.get("place", "Interior")))
LEVEL_COLL = {}


def level_coll(level):
    key = level or "Other"
    if key not in LEVEL_COLL:
        LEVEL_COLL[key] = collection(key, root)
    return LEVEL_COLL[key]


c_cams = collection("Cameras + lights", root)

# ── the shared mode switch ───────────────────────────────────────────────────────────────
mode_group = bpy.data.node_groups.new("ShellMode", "ShaderNodeTree")
mode_group.interface.new_socket("Mode", in_out="OUTPUT", socket_type="NodeSocketFloat")
_gout = mode_group.nodes.new("NodeGroupOutput")
MODE_VALUE = mode_group.nodes.new("ShaderNodeValue")
MODE_VALUE.outputs[0].default_value = 0.0
mode_group.links.new(MODE_VALUE.outputs[0], _gout.inputs[0])

PALETTE = {k: tuple(v) for k, v in spec["palette"].items()}
MATDEF = spec.get("materials", {})
LEVEL_COLOURS = META.get("level_colours", {})
MATS = {}


def make_material(key, kind, level):
    mk = (key, kind, level if kind == "shell" else None)
    if mk in MATS:
        return MATS[mk]
    col, rough = PALETTE.get(key, ("#888888", 0.8))[:2]
    md = MATDEF.get(key, {})
    m = bpy.data.materials.new("%s · %s" % (key, kind) + (" · %s" % level if kind == "shell" and level else ""))
    m.use_nodes = True
    nt = m.node_tree
    out = nt.nodes["Material Output"]
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = hexc(col)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = md.get("metal", 0.0)
    if md.get("emit"):
        bsdf.inputs["Emission Color"].default_value = hexc(md["emit"])
        bsdf.inputs["Emission Strength"].default_value = md.get("strength", 1.0)
    if md.get("alpha", 1.0) < 1.0:
        bsdf.inputs["Alpha"].default_value = md["alpha"]
        m.blend_method = "BLEND" if hasattr(m, "blend_method") else None
    if kind == "shell":
        m.use_backface_culling = True
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        grp = nt.nodes.new("ShaderNodeGroup")
        grp.node_tree = mode_group
        # back faces: transparent in mode 0, the level's colour in mode 1
        inv = nt.nodes.new("ShaderNodeMath")
        inv.operation = "SUBTRACT"
        inv.inputs[0].default_value = 1.0
        nt.links.new(grp.outputs[0], inv.inputs[1])
        fac = nt.nodes.new("ShaderNodeMath")
        fac.operation = "MULTIPLY"
        nt.links.new(geo.outputs["Backfacing"], fac.inputs[0])
        nt.links.new(inv.outputs[0], fac.inputs[1])
        transp = nt.nodes.new("ShaderNodeBsdfTransparent")
        mass = nt.nodes.new("ShaderNodeBsdfDiffuse")
        mass.inputs["Color"].default_value = hexc(LEVEL_COLOURS.get(level, col))
        back = nt.nodes.new("ShaderNodeMath")
        back.operation = "MULTIPLY"
        nt.links.new(geo.outputs["Backfacing"], back.inputs[0])
        nt.links.new(grp.outputs[0], back.inputs[1])
        mix1 = nt.nodes.new("ShaderNodeMixShader")       # front: bsdf; back+mode1: level colour
        nt.links.new(back.outputs[0], mix1.inputs[0])
        nt.links.new(bsdf.outputs[0], mix1.inputs[1])
        nt.links.new(mass.outputs[0], mix1.inputs[2])
        mix2 = nt.nodes.new("ShaderNodeMixShader")       # back+mode0: transparent
        nt.links.new(fac.outputs[0], mix2.inputs[0])
        nt.links.new(mix1.outputs[0], mix2.inputs[1])
        nt.links.new(transp.outputs[0], mix2.inputs[2])
        nt.links.new(mix2.outputs[0], out.inputs["Surface"])
    MATS[mk] = m
    return m


# ── meshes ───────────────────────────────────────────────────────────────────────────────
COUNTS = {"objects": 0, "faces": 0}
for o in spec["objects"]:
    v = o["verts"]
    verts = [(v[i], v[i + 1], v[i + 2]) for i in range(0, len(v), 3)]
    me = bpy.data.meshes.new(o["name"])
    me.from_pydata(verts, [], o["faces"])
    me.validate(clean_customdata=False)
    me.update()
    if o["kind"] in ("prop",) and hasattr(me, "shade_smooth"):
        pass
    ob = bpy.data.objects.new(o["name"], me)
    ob.data.materials.append(make_material(o["material"], o["kind"], o["level"]))
    ob["kind"] = o["kind"]
    ob["level"] = o["level"] or ""
    for k, val in (o.get("props") or {}).items():
        ob[k] = val if isinstance(val, (int, float, str)) else json.dumps(val)
    level_coll(o["level"]).objects.link(ob)
    COUNTS["objects"] += 1
    COUNTS["faces"] += len(o["faces"])
print("built %(objects)d objects, %(faces)d faces" % COUNTS, flush=True)

# ── lights ───────────────────────────────────────────────────────────────────────────────
for L in spec["lights"]:
    ld = bpy.data.lights.new(L["name"], "POINT")
    ld.energy = L["energy"]
    ld.color = hexc(L["color"])[:3]
    ld.shadow_soft_size = L.get("radius", 0.15)
    lo = bpy.data.objects.new(L["name"], ld)
    lo.location = L["at"]
    lo["level"] = L.get("level") or ""
    lo["render_only"] = bool(L.get("render_only"))
    c_cams.objects.link(lo)

world = bpy.data.worlds.new("World")
world.use_nodes = True
WORLD_BG = world.node_tree.nodes["Background"]
WORLD_BG.inputs["Color"].default_value = hexc(META.get("world_colour", "#0b0a09"))
WORLD_BG.inputs["Strength"].default_value = 0.0
scene.world = world

# ── cameras ──────────────────────────────────────────────────────────────────────────────
cams = []
for cs in spec["cameras"]:
    cd = bpy.data.cameras.new("CAM_" + cs["name"])
    if "ortho_scale" in cs:
        cd.type = "ORTHO"
        cd.ortho_scale = cs["ortho_scale"]
    else:
        cd.lens = cs.get("lens", 24.0)
    cd.clip_start, cd.clip_end = cs.get("clip", [0.05, 20000.0])
    co = bpy.data.objects.new("CAM_" + cs["name"], cd)
    co.location = cs["eye"]
    d = Vector(cs["target"]) - Vector(cs["eye"])
    co.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    c_cams.objects.link(co)
    lan = None
    if cs.get("lantern"):
        ld = bpy.data.lights.new("LANTERN_" + cs["name"], "POINT")
        ld.energy = cs["lantern"]
        ld.color = hexc(cs.get("lantern_colour", "#ffc27a"))[:3]
        ld.shadow_soft_size = 0.2
        lan = bpy.data.objects.new("LANTERN_" + cs["name"], ld)
        lan.location = (Vector(cs["eye"]) + Vector((0, 0, -0.35)))
        lan.hide_render = True
        c_cams.objects.link(lan)
    cams.append((co, cs, lan))

# ── render settings ──────────────────────────────────────────────────────────────────────
RS = spec.get("render", {})
engine = (ARGS.get("engine") or os.environ.get("SITE_SCENE_ENGINE") or RS.get("engine", "CYCLES")).upper()
scene.render.engine = "BLENDER_EEVEE_NEXT" if engine == "EEVEE" else "CYCLES"
res = ARGS.get("resolution") or RS.get("resolution", [1600, 900])
scene.render.resolution_x, scene.render.resolution_y = res
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.view_settings.view_transform = "AgX" if "AgX" in [i.name for i in
                                                        type(scene.view_settings).bl_rna.properties["view_transform"].enum_items] else "Filmic"
scene.view_settings.exposure = RS.get("exposure", 0.0)
DEVICE = {"device": "CPU"}
if engine == "CYCLES":
    scene.cycles.samples = ARGS.get("samples") or RS.get("samples", 48)
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = RS.get("bounces", 6)
    scene.cycles.transparent_max_bounces = 64
    if ARGS.get("threads"):
        scene.render.threads_mode = "FIXED"
        scene.render.threads = ARGS["threads"]
    want = ARGS.get("device", "CPU").upper()
    if want in ("GPU", "AUTO"):
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for api in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
            try:
                prefs.compute_device_type = api
                prefs.get_devices()
                if any(d.type != "CPU" for d in prefs.devices):
                    for d in prefs.devices:
                        d.use = d.type != "CPU"
                    scene.cycles.device = "GPU"
                    DEVICE = {"device": "GPU", "api": api}
                    break
            except Exception:
                continue
        if want == "GPU" and DEVICE["device"] != "GPU":
            die(4, "no GPU found")
if RS.get("stamp", True):
    scene.render.use_stamp = True
    for k in ("date", "time", "render_time", "frame", "memory", "camera", "lens", "scene", "filename",
              "marker", "sequencer_strip", "hostname", "frame_range", "time"):
        if hasattr(scene.render, "use_stamp_" + k):
            setattr(scene.render, "use_stamp_" + k, False)
    scene.render.use_stamp_note = True
    scene.render.stamp_font_size = 18

blend = os.path.join(OUT, META.get("blend", "interior.blend"))
bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True)
print("saved", blend, flush=True)


def contact_sheet(paths, thumb_w=800):
    ims = []
    for p in paths:
        im = bpy.data.images.load(p)
        w, h = im.size
        px = np.empty(w * h * 4, np.float32)
        im.pixels.foreach_get(px)
        px = px.reshape(h, w, 4)
        step = max(1, int(round(w / float(thumb_w))))
        ims.append(px[::step, ::step])
        bpy.data.images.remove(im)
    th, tw = ims[0].shape[0], ims[0].shape[1]
    cols, gap = 2, 6
    rows = (len(ims) + cols - 1) // cols
    W, Hh = cols * tw + (cols + 1) * gap, rows * th + (rows + 1) * gap
    sheet = np.zeros((Hh, W, 4), np.float32)
    sheet[..., :3] = 0.09
    sheet[..., 3] = 1.0
    for i, px in enumerate(ims):
        r_, c_ = i // cols, i % cols
        y0 = Hh - gap - (r_ + 1) * th - r_ * gap
        x0 = gap + c_ * (tw + gap)
        sheet[y0:y0 + px.shape[0], x0:x0 + px.shape[1]] = px[:th, :tw]
    out = bpy.data.images.new("contact_sheet", W, Hh, alpha=False)
    out.pixels.foreach_set(sheet.ravel())
    path = os.path.join(OUT, "contact_sheet.png")
    out.filepath_raw = path
    out.file_format = "PNG"
    out.save()
    return path


T_BUILT = time.time()
shots, sheet = [], None
render_only = [ob for ob in scene.objects if ob.get("render_only")]
if ARGS["render"]:
    for co, cs, lan in cams:
        if ONLY and cs["name"] not in ONLY:
            continue
        scene.camera = co
        MODE_VALUE.outputs[0].default_value = float(cs.get("shell_mode", 0))
        WORLD_BG.inputs["Strength"].default_value = cs.get("world", 0.0)
        scene.view_settings.exposure = cs.get("exposure", RS.get("exposure", 0.0))
        for _c, _s, other in cams:
            if other is not None:
                other.hide_render = other is not lan
        hide = tuple(cs.get("hide", ()))
        for ob in scene.objects:
            if ob.type == "MESH":
                ob.hide_render = bool(hide) and (ob.name.startswith(hide) or ob.get("level", "") in hide)
        scene.render.stamp_note_text = cs.get("caption", cs["name"])
        path = os.path.join(OUT, "render_%s.png" % safe_name(cs["name"]))
        scene.render.filepath = path
        t = time.time()
        bpy.ops.render.render(write_still=True)
        shots.append(path)
        print("rendered %s in %.0fs" % (path, time.time() - t), flush=True)
    if RS.get("contact_sheet", True) and shots:
        sheet = contact_sheet(shots)
        print("contact sheet:", sheet, flush=True)
    MODE_VALUE.outputs[0].default_value = 0.0
    bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True)

rel = lambda p: os.path.relpath(p, OUT).replace(os.sep, "/")
result = {"status": "ok", "kit_version": KIT_VERSION, "blender": bpy.app.version_string,
          "place": META.get("place"), "commit": META.get("commit"), "engine": scene.render.engine,
          "resolution": res, "blend": rel(blend), "renders": [rel(p) for p in shots],
          "contact_sheet": rel(sheet) if sheet else None, "counts": COUNTS,
          "seconds": {"build": round(T_BUILT - T0, 1), "render": round(time.time() - T_BUILT, 1)}}
result.update(DEVICE)
with open(os.path.join(OUT, "result.json"), "w", encoding="utf-8") as fh:
    json.dump(result, fh, indent=2)
print("RESULT", json.dumps(result), flush=True)
