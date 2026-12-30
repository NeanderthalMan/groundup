"""Assemble a tangled bank in Blender from its layout; the Blender half of proclib_bank.py.

    blender -b --factory-startup -P proclib_bank_blender.py -- JOB.json

Never run by hand: ``proclib.py bank bake`` writes JOB.json (the layout from
proclib_bank.layout, the library's index and root, the output folder, the budgets) and
reads the result JSON back; ``bank sheet`` writes a sheet job instead.

A bake imports each member variant the layout uses once, then for every placed item copies its
mesh, scales, yaws and tilts it (lean toward the gap and the light), shears its crown downwind
(the shift grows with the square of the height, ``shear`` x height at the top) and, for a shrub
on the game trail, deletes the foliage below the browse line. It builds the generated parts
(deadfall, ivy cards up the shaded side of trunks, moss cushions, the trail ribbon, birds,
midges, frogs, a burrow, dung), joins everything and exports three levels of detail:

    hero  everything, as laid out (the layout already fitted it under the budget)
    mid   canopy, understorey, rocks and deadfall, collapse-decimated under mid_budget
    far   one coloured ellipsoid shell per crown and per ground-cover cluster, under far_budget

Materials are named by layer and member so the painter reads layers, not noise:
``d5a_slot0.<layer>.<key>`` (wood, stone), ``d5a_slot1.<layer>.<key>`` (foliage), and
``d5a_slot0.deadfall``, ``d5a_slot1.vine``, ``d5a_slot1.moss``, ``d5a_slot0.trail``,
``d5a_slot0.fauna.<animal>``; each carries its colour as a plain base colour. The site kit
draws them by name (site_scene_blender.state_mat). Stdlib, bpy, bmesh, numpy (Blender's own).
"""
import json
import math
import os
import re
import resource
import sys
import time

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

T0 = time.time()
FALLBACK = {"wood": (0.16, 0.13, 0.10), "foliage": (0.08, 0.17, 0.05)}
GEN_COLOURS = {
    "d5a_slot0.deadfall": (0.20, 0.17, 0.13), "d5a_slot1.vine": (0.03, 0.09, 0.03),
    "d5a_slot1.moss": (0.16, 0.24, 0.05), "d5a_slot0.trail": (0.24, 0.19, 0.13),
    "d5a_slot0.fauna.bird": (0.05, 0.05, 0.06), "d5a_slot0.fauna.insect": (0.03, 0.03, 0.03),
    "d5a_slot0.fauna.frog": (0.17, 0.18, 0.07), "d5a_slot0.fauna.burrow": (0.26, 0.20, 0.13),
    "d5a_slot0.fauna.hole": (0.02, 0.02, 0.02), "d5a_slot0.fauna.dung": (0.08, 0.06, 0.04),
}
MATS = {}


def peak_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def material(name, col):
    """The one material called ``name``; ``col`` paints it only when it is first made."""
    if name not in MATS:
        if bpy.data.materials.get(name) is not None:
            MATS[name] = bpy.data.materials[name]
            return MATS[name]
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = m.node_tree.nodes.get("Principled BSDF")
        b.inputs["Base Color"].default_value = (col[0], col[1], col[2], 1.0)
        b.inputs["Roughness"].default_value = 0.95
        MATS[name] = m
    return MATS[name]


def base_colour(m):
    if m is None or not m.use_nodes:
        return None
    b = m.node_tree.nodes.get("Principled BSDF")
    if b is None:
        return None
    c = b.inputs["Base Color"].default_value
    return (c[0], c[1], c[2])


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        bpy.ops.preferences.addon_enable(module="io_scene_gltf2")
    except Exception:
        pass


def import_glb(path):
    """The glb's meshes joined into one object, world transforms applied. Hidden."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    for o in meshes:
        o.data.transform(o.matrix_world)
        o.parent = None
        o.matrix_world = Matrix()
    for o in new:
        if o.type != "MESH":
            bpy.data.objects.remove(o)
    o = meshes[0]
    if len(meshes) > 1:
        with bpy.context.temp_override(active_object=o, selected_editable_objects=meshes):
            bpy.ops.object.join()
    return o


def proto(job, lib_key, vi, layer, key, colours):
    """A member variant as a hidden object whose materials are renamed by layer and member."""
    v = job["index"]["presets"][lib_key][vi]
    o = import_glb(os.path.join(job["lib"], v["glb"]))
    o.name = "proto %s#%d" % (lib_key, vi)
    col = colours.get(key) or {}
    mats = list(o.data.materials)
    keep_mi = np.empty(len(o.data.polygons), np.int32)
    o.data.polygons.foreach_get("material_index", keep_mi)       # clear() zeroes them
    o.data.materials.clear()
    for m in mats:
        n = re.sub(r"\.\d{3}$", "", m.name) if m else ""      # Blender's de-duplicating suffix
        if n.startswith("d5a_slot1"):
            acc = n.split(".", 1)[1] if "." in n else ""
            nm = "d5a_slot1.%s.%s%s" % (layer, key, ("." + acc) if acc else "")
            c = (col.get("accents") or {}).get(acc) if acc else col.get("foliage")
        elif n.startswith("d5a_slot0_upper"):
            nm, c = "d5a_slot0.%s.%s.upper" % (layer, key), col.get("upper")
        elif n.startswith("d5a_slot0_twig"):
            nm, c = "d5a_slot1.%s.%s.twig" % (layer, key), col.get("twigs")
        else:
            nm = "d5a_slot0.%s.%s" % (layer, key)
            c = col.get("wood") if layer != "rock" else None
        c = c or base_colour(m) or (FALLBACK["foliage"] if nm.startswith("d5a_slot1") else FALLBACK["wood"])
        o.data.materials.append(material(nm, c))
    o.data.polygons.foreach_set("material_index", keep_mi)
    o.data.update()
    o.hide_render = o.hide_viewport = True
    return o


def foliage_mask(me):
    """Per-face bool: the face's material is foliage (slot 1)."""
    mi = np.zeros(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", mi)
    fol = np.array([bool(m and m.name.startswith("d5a_slot1")) for m in me.materials] or [False])
    return fol[np.clip(mi, 0, len(fol) - 1)]


def place_member(it, src):
    """A world-space copy of ``src`` placed as layout item ``it``."""
    me = src.data.copy()
    S = Matrix.Diagonal((it["scale"],) * 3).to_4x4()
    R = Matrix.Rotation(it["yaw"], 4, "Z")
    ax = Vector((-math.sin(it["lean_az"]), math.cos(it["lean_az"]), 0.0))
    if it["layer"] == "rock" or it["layer"] == "ground":          # tilted with the slope plane (+x falls)
        ax = Vector((0.0, -1.0, 0.0)) if it["tilt"] else ax
    Tl = Matrix.Rotation(it["tilt"], 4, ax) if it["tilt"] else Matrix()
    me.transform(Matrix.Translation((it["x"], it["y"], it["z"])) @ Tl @ R @ S)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    h = max(float(it.get("h") or 1.0), 0.1)
    sh = it.get("shear") or [0, 0]
    if sh[0] or sh[1]:
        f = np.clip((co[:, 2] - it["z"]) / h, 0.0, 1.2) ** 2 * h
        co[:, 0] += sh[0] * f
        co[:, 1] += sh[1] * f
        me.vertices.foreach_set("co", co.ravel())
    me.update()
    if it.get("browse_m"):
        bm = bmesh.new()
        bm.from_mesh(me)
        fol = set(i for i, m in enumerate(me.materials) if m and m.name.startswith("d5a_slot1"))
        cut = it["z"] + it["browse_m"]
        dead = [f for f in bm.faces if f.material_index in fol and max(v.co.z for v in f.verts) < cut]
        bmesh.ops.delete(bm, geom=dead, context="FACES")
        bm.to_mesh(me)
        bm.free()
    o = bpy.data.objects.new("%s %s" % (it["layer"], it["key"]), me)
    bpy.context.scene.collection.objects.link(o)
    return o


def mesh_obj(name, verts, faces, mat_name):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.materials.append(material(mat_name, GEN_COLOURS.get(mat_name, (0.3, 0.3, 0.3))))
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def blob(name, centre, radii, mat_name, subdiv=2, yaw=0.0):
    """A squashed icosphere (moss cushion, frog, dung pellet, far shell)."""
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.transform(Matrix.Translation(centre) @ Matrix.Rotation(yaw, 4, "Z") @ Matrix.Diagonal(radii).to_4x4())
    me.materials.append(material(mat_name, GEN_COLOURS.get(mat_name, (0.3, 0.3, 0.3))))
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def log_obj(it):
    """A fallen trunk on the slope plane, tapering, half-buried, with two snapped limbs."""
    L, r, seg = it["length"], it["radius"], 10
    verts, faces = [], []
    rings = 6
    for i in range(rings):
        t = i / (rings - 1)
        rr = r * (1.0 - 0.35 * t)
        for k in range(seg):
            a = 2 * math.pi * k / seg
            verts.append((t * L - L / 2, rr * math.cos(a), rr * math.sin(a)))
    for i in range(rings - 1):
        for k in range(seg):
            a, b = i * seg + k, i * seg + (k + 1) % seg
            faces.append((a, b, b + seg, a + seg))
    faces.append(tuple(range(seg))[::-1])
    faces.append(tuple(range((rings - 1) * seg, rings * seg)))
    for s, along in ((1, 0.2), (-1, -0.15)):                      # snapped limbs, short stubs
        base = len(verts)
        for k in range(4):
            a = 2 * math.pi * k / 4
            verts.append((along * L + 0.08 * math.cos(a), s * r * 0.8, 0.08 * math.sin(a)))
            verts.append((along * L + 0.08 * math.cos(a) + 0.3, s * (r + 0.9), 0.4 + 0.06 * math.sin(a)))
        for k in range(4):
            a0, a1 = base + 2 * k, base + 2 * ((k + 1) % 4)
            faces.append((a0, a1, a1 + 1, a0 + 1))
    o = mesh_obj("deadfall", verts, faces, "d5a_slot0.deadfall")
    pitch = math.atan(it["slope"] * math.cos(it["yaw"]))           # follow the plane down +x
    o.data.transform(Matrix.Translation((it["x"], it["y"], it["z"] + 0.45 * r))
                     @ Matrix.Rotation(it["yaw"], 4, "Z") @ Matrix.Rotation(pitch, 4, "Y"))
    return o


def trunk_axis(host_obj, z0, h):
    """(x, y, radius) of the host's trunk at heights z0..z0+h, from its wood vertices."""
    me = host_obj.data
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    fol = foliage_mask(me)
    wood_v = np.zeros(len(me.vertices), bool)
    if len(me.polygons):
        loops = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", loops)
        starts = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get("loop_start", starts)
        tot = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get("loop_total", tot)
        for fi in np.nonzero(~fol)[0][:200000]:
            wood_v[loops[starts[fi]:starts[fi] + tot[fi]]] = True
    out = []
    for k in range(8):
        zz = z0 + h * (k + 0.5) / 8
        sel = wood_v & (np.abs(co[:, 2] - zz) < 0.25)
        if sel.sum() < 6:
            out.append(None)
            continue
        c = co[sel]
        cx, cy = np.median(c[:, 0]), np.median(c[:, 1])
        d = np.hypot(c[:, 0] - cx, c[:, 1] - cy)
        out.append((float(cx), float(cy), float(np.percentile(d, 50))))
    return out


def vine_obj(it, host_obj):
    """Ivy: leaf cards climbing the shaded side of the host trunk, wandering a little."""
    rings = trunk_axis(host_obj, it["z"], it["height"])
    verts, faces = [], []
    n = max(8, int(it["height"] / 0.12))
    for i in range(n):
        t = i / n
        ring = rings[min(7, int(t * 8))]
        if ring is None:
            continue
        cx, cy, r = ring
        r = min(max(r, 0.12), 0.6)
        for spread in (-0.45, 0.0, 0.45):
            a = it["side"] + spread + 0.25 * math.sin(9 * t + spread * 3)
            px, py, pz = cx + (r + 0.02) * math.cos(a), cy + (r + 0.02) * math.sin(a), it["z"] + t * it["height"]
            ox, oy = math.cos(a), math.sin(a)
            s = 0.08 * (1.0 - 0.4 * t)
            tx, ty = -oy * s, ox * s
            b = len(verts)
            verts += [(px - tx, py - ty, pz - s), (px + tx, py + ty, pz - s),
                      (px + tx + ox * s, py + ty + oy * s, pz + s), (px - tx + ox * s, py - ty + oy * s, pz + s)]
            faces.append((b, b + 1, b + 2, b + 3))
    return mesh_obj("vine", verts, faces, "d5a_slot1.vine") if faces else None


def bird_obj(it):
    s = it["size"]
    v = [(s * 0.5, 0, 0), (-s * 0.3, 0, 0), (0, s * 0.18, 0), (0, -s * 0.18, 0), (0, 0, s * 0.22),
         (0, 0, -s * 0.12), (-s * 0.75, 0, s * 0.05)]
    f = [(0, 2, 4), (0, 4, 3), (0, 3, 5), (0, 5, 2), (1, 4, 2), (1, 3, 4), (1, 5, 3), (1, 2, 5),
         (1, 6, 4), (1, 5, 6)]
    o = mesh_obj("bird", v, f, "d5a_slot0.fauna.bird")
    o.data.transform(Matrix.Translation((it["x"], it["y"], it["z"])) @ Matrix.Rotation(it["yaw"], 4, "Z"))
    return o


def insects_obj(it, rnd):
    verts, faces = [], []
    for _ in range(it["n"]):
        a, b = rnd.uniform(0, 2 * math.pi), math.acos(rnd.uniform(-1, 1))
        d = it["r"] * rnd.random() ** 0.5
        cx = it["x"] + d * math.sin(b) * math.cos(a)
        cy = it["y"] + d * math.sin(b) * math.sin(a)
        cz = it["z"] + d * math.cos(b) * 0.6
        s = 0.012
        k = len(verts)
        verts += [(cx + s, cy, cz), (cx - s, cy + s, cz), (cx - s, cy - s, cz), (cx, cy, cz + s)]
        faces += [(k, k + 1, k + 2), (k, k + 1, k + 3), (k + 1, k + 2, k + 3), (k + 2, k, k + 3)]
    return mesh_obj("midges", verts, faces, "d5a_slot0.fauna.insect")


def trail_obj(it):
    pts = it["points"]
    w = it["width"] / 2
    verts, faces = [], []
    for i, (x, y, z) in enumerate(pts):
        a = pts[min(i + 1, len(pts) - 1)]
        b = pts[max(i - 1, 0)]
        dx, dy = a[0] - b[0], a[1] - b[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d, dx / d
        verts += [(x + nx * w, y + ny * w, z), (x - nx * w, y - ny * w, z)]
        if i:
            k = 2 * i
            faces.append((k - 2, k - 1, k + 1, k))
    return mesh_obj("trail", verts, faces, "d5a_slot0.trail")


def tris_of(objs):
    n = 0
    for o in objs:
        o.data.calc_loop_triangles()
        n += len(o.data.loop_triangles)
    return n


def join(objs, name):
    """One new object holding every mesh in ``objs`` (world space), materials merged by name.
    Built with foreach_set rather than bpy.ops.object.join, which in a background run joined
    nothing for some object sets and said nothing."""
    objs = [o for o in objs if o is not None]
    vs, loops, starts, totals, mats_idx, names = [], [], [], [], [], []
    vbase = lbase = 0
    for o in objs:
        me = o.data
        n_v, n_l, n_p = len(me.vertices), len(me.loops), len(me.polygons)
        co = np.empty(n_v * 3, np.float32)
        me.vertices.foreach_get("co", co)
        if o.matrix_world != Matrix():
            M = np.array(o.matrix_world, np.float32)
            c3 = co.reshape(-1, 3)
            co = (c3 @ M[:3, :3].T + M[:3, 3]).ravel()
        vi = np.empty(n_l, np.int32)
        me.loops.foreach_get("vertex_index", vi)
        ls = np.empty(n_p, np.int32)
        me.polygons.foreach_get("loop_start", ls)
        lt = np.empty(n_p, np.int32)
        me.polygons.foreach_get("loop_total", lt)
        mi = np.empty(n_p, np.int32)
        me.polygons.foreach_get("material_index", mi)
        remap = []
        for m in me.materials:
            nm = m.name if m else "d5a_slot0.unnamed"
            if nm not in names:
                names.append(nm)
            remap.append(names.index(nm))
        remap = np.array(remap or [0], np.int32)
        vs.append(co)
        loops.append(vi + vbase)
        starts.append(ls + lbase)
        totals.append(lt)
        mats_idx.append(remap[np.clip(mi, 0, len(remap) - 1)])
        vbase += n_v
        lbase += n_l
    me = bpy.data.meshes.new(name)
    co = np.concatenate(vs)
    me.vertices.add(len(co) // 3)
    me.vertices.foreach_set("co", co)
    lp = np.concatenate(loops)
    me.loops.add(len(lp))
    me.loops.foreach_set("vertex_index", lp)
    st = np.concatenate(starts)
    me.polygons.add(len(st))
    me.polygons.foreach_set("loop_start", st)
    me.polygons.foreach_set("loop_total", np.concatenate(totals))
    me.polygons.foreach_set("material_index", np.concatenate(mats_idx))
    for nm in names:
        me.materials.append(bpy.data.materials.get(nm) or material(nm, (0.3, 0.3, 0.3)))
    me.update(calc_edges=True)
    me.validate(clean_customdata=False)
    keep = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(keep)
    for o in objs:
        bpy.data.objects.remove(o)
    return keep


def export(o, path):
    for x in bpy.context.view_layer.objects:
        x.select_set(False)
    o.hide_viewport = o.hide_render = False
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True,
                              export_materials="EXPORT", export_normals=True,
                              export_texcoords=False, export_apply=True)


def duplicate(objs, name):
    out = []
    for o in objs:
        c = o.copy()
        c.data = o.data.copy()
        bpy.context.scene.collection.objects.link(c)
        out.append(c)
    return join(out, name)


def decimate(o, budget):
    """Collapse-decimate ``o`` in place until it is under ``budget`` triangles (a few passes)."""
    for _ in range(4):
        t = tris_of([o])
        if t <= budget:
            return
        md = o.modifiers.new("decimate", "DECIMATE")
        md.decimate_type = "COLLAPSE"
        md.ratio = max(0.005, budget / t * 0.95)
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
        o.modifiers.remove(md)
        old = o.data
        o.data = me
        bpy.data.meshes.remove(old)


def shells(placed, ground_items, colours_by_mat):
    """The far level: an ellipsoid per crown (from its foliage's extent) and per ground cluster."""
    out = []
    for it, o in placed:
        if it["layer"] not in ("canopy", "understorey"):
            continue
        me = o.data
        fol = foliage_mask(me)
        if not fol.any():
            continue
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        idx = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", idx)
        starts = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get("loop_start", starts)
        sel = co[np.unique(idx[starts[fol]])]
        lo, hi = np.percentile(sel, 3, axis=0), np.percentile(sel, 97, axis=0)
        c, r = (lo + hi) / 2, np.maximum((hi - lo) / 2, 0.2)
        mi = int(np.bincount(np.array([p.material_index for p in me.polygons])[fol]).argmax())
        name = me.materials[mi].name
        sh = blob("shell", tuple(c), tuple(r * 0.95), name, subdiv=2)
        sh.data.materials.clear()
        sh.data.materials.append(bpy.data.materials[name])
        out.append(sh)
    # ground cover: one flat cushion per 4 m cell that holds three or more plants
    cells = {}
    for it in ground_items:
        cells.setdefault((int(math.floor(it["x"] / 4)), int(math.floor(it["y"] / 4))), []).append(it)
    for cell, its in cells.items():
        if len(its) < 3:
            continue
        xs = [i["x"] for i in its]
        ys = [i["y"] for i in its]
        zs = [i["z"] for i in its]
        hs = sorted(i["h"] for i in its)
        keys = {}
        for i in its:
            keys[i["key"]] = keys.get(i["key"], 0) + 1
        k = max(keys, key=keys.get)
        name = "d5a_slot1.ground.%s" % k
        mat_ = bpy.data.materials.get(name)
        sh = blob("shell ground", ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, sum(zs) / len(zs)),
                  (max(0.8, (max(xs) - min(xs)) / 2 + 0.5), max(0.8, (max(ys) - min(ys)) / 2 + 0.5),
                   max(0.2, hs[len(hs) // 2] * 0.6)), name if mat_ else "d5a_slot1.moss", subdiv=2)
        if mat_:
            sh.data.materials.clear()
            sh.data.materials.append(mat_)
        out.append(sh)
    return out


def bake(job):
    import random
    clear()
    L = job["layout"]
    rnd = random.Random(L["seed"])
    colours = job.get("colours") or {}
    protos = {}
    placed = []
    stages = {}
    for it in L["items"]:
        if it["type"] != "member":
            continue
        k = (it["lib"], it["variant"])
        if k not in protos:
            protos[k] = proto(job, it["lib"], it["variant"], it["layer"], it["key"], colours)
        placed.append((it, place_member(it, protos[k])))
    stages["members_s"] = round(time.time() - T0, 1)
    host = {id(it): o for it, o in placed}
    gen = []
    for it in L["items"]:
        t = it["type"]
        if t == "log":
            gen.append(("log", log_obj(it)))
        elif t == "vine":
            h = L["items"][it["host"]]
            o = host.get(id(h))
            if o is not None:
                gen.append(("vine", vine_obj(it, o)))
        elif t == "moss":
            r = it["r"]
            gen.append(("moss", blob("moss", (it["x"], it["y"], it["z"]), (r, r * 0.8, r * 0.28),
                                     "d5a_slot1.moss", yaw=rnd.uniform(0, 3))))
        elif t == "bird":
            gen.append(("fauna", bird_obj(it)))
        elif t == "insects":
            gen.append(("fauna", insects_obj(it, rnd)))
        elif t == "frog":
            s = it["size"]
            gen.append(("fauna", blob("frog", (it["x"], it["y"], it["z"] + s * 0.4), (s, s * 0.7, s * 0.45),
                                      "d5a_slot0.fauna.frog", yaw=it["yaw"])))
        elif t == "burrow":
            r = it["r"]
            gen.append(("fauna", blob("spoil", (it["x"] + r * 1.4, it["y"], it["z"]), (r * 2.2, r * 1.6, r * 0.5),
                                      "d5a_slot0.fauna.burrow")))
            gen.append(("fauna", blob("hole", (it["x"], it["y"], it["z"] + r * 0.35), (0.06, r * 0.8, r * 0.6),
                                      "d5a_slot0.fauna.hole")))
        elif t == "trail":
            gen.append(("trail", trail_obj(it)))
        elif t == "dropping":
            for _ in range(it["n"]):
                gen.append(("fauna", blob("dung", (it["x"] + rnd.uniform(-0.1, 0.1), it["y"] + rnd.uniform(-0.1, 0.1),
                                                   it["z"] + 0.02), (0.035, 0.03, 0.025),
                                          "d5a_slot0.fauna.dung", subdiv=1)))
    gen = [(k, o) for k, o in gen if o is not None]
    stages["generated_s"] = round(time.time() - T0, 1)
    member_objs = [o for _it, o in placed]
    by_layer = {}
    for it, o in placed:
        by_layer[it["layer"]] = by_layer.get(it["layer"], 0) + tris_of([o])
    for k, o in gen:
        by_layer[k] = by_layer.get(k, 0) + tris_of([o])
    far = shells(placed, [it for it, _o in placed if it["layer"] == "ground"], {})
    print("bank: %d far shells, %s" % (len(far), [len(o.data.polygons) for o in far]), flush=True)
    mid_src = [o for it, o in placed if it["layer"] in ("canopy", "understorey", "rock")] + \
              [o for k, o in gen if k in ("log",)]
    mid = duplicate(mid_src, "bank mid")
    hero = join(member_objs + [o for _k, o in gen], "bank hero")
    far_o = join(far, "bank far")
    hero_tris = tris_of([hero])
    decimate(mid, job["mid_budget"])
    decimate(far_o, job["far_budget"])
    stages["joined_s"] = round(time.time() - T0, 1)
    # frame: extent of the hero about the patch centre
    co = np.empty(len(hero.data.vertices) * 3, np.float32)
    hero.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    lo, hi = co.min(0), co.max(0)
    out = {}
    for lod, o in (("hero", hero), ("mid", mid), ("far", far_o)):
        fn = job["name"] + ("" if lod == "hero" else "." + lod) + ".glb"
        p = os.path.join(job["out_dir"], fn)
        export(o, p)
        import hashlib
        with open(p, "rb") as fh:
            sha = hashlib.sha256(fh.read()).hexdigest()
        out[lod] = {"glb": fn, "tris": tris_of([o]) if lod != "hero" else hero_tris, "sha256": sha,
                    "bytes": os.path.getsize(p)}
    stages["exported_s"] = round(time.time() - T0, 1)
    return {"ok": True, "lods": out, "tris_by_layer": by_layer, "frame_m": [float(x) for x in (hi - lo)],
            "bbox_m": [[float(x) for x in lo], [float(x) for x in hi]],
            "materials": sorted(m.name for m in hero.data.materials if m),
            "stages": stages, "blender": bpy.app.version_string, "peak_mb_blender": round(peak_mb(), 1)}


# ── the sheet ───────────────────────────────────────────────────────────────────────────────
def sheet(job):
    """Render each variant's three levels from a 35-degree oblique and the hero from above."""
    clear()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = job["samples"]
    sc.render.resolution_x = sc.render.resolution_y = 520
    sc.world = bpy.data.worlds.new("w")
    sc.world.use_nodes = True
    sc.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.75, 0.78, 0.8, 1)
    sc.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.8
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3.5
    sun.rotation_euler = (math.radians(40), 0, math.radians(-60))
    sc.collection.objects.link(sun)
    R = job["radius_m"]
    bpy.ops.mesh.primitive_plane_add(size=R * 3.2)
    ground = bpy.context.active_object
    ground.data.materials.append(material("ground", (0.32, 0.28, 0.2)))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    shots = []
    for vi, trio in enumerate(job["glbs"]):
        ground.rotation_euler = (0.0, math.atan((job.get("slopes") or [0.0] * len(job["glbs"]))[vi]), 0.0)
        for li, path in enumerate(trio):
            o = import_glb(path)
            o.hide_render = o.hide_viewport = False
            for m in o.data.materials:                      # draw by the name's colour, plainly
                if m and m.name in MATS:
                    continue
            views = [("oblique", 35.0)] + ([("top", 89.0)] if li == 0 else [])
            for vname, el in views:
                d = R * 5.5
                e = math.radians(el)
                cam.location = (d * math.cos(e) * math.cos(math.radians(-60)),
                                d * math.cos(e) * math.sin(math.radians(-60)), d * math.sin(e) + 2)
                direction = Vector((0, 0, 5)) - cam.location
                cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
                cam.data.lens = 35
                fn = os.path.join(job["work"], "v%d_%s_%s.png" % (vi, ("hero", "mid", "far")[li], vname))
                sc.render.filepath = fn
                bpy.ops.render.render(write_still=True)
                shots.append(fn)
            bpy.data.objects.remove(o)
    with open(os.path.join(job["work"], "shots.json"), "w") as fh:
        json.dump(shots, fh)
    return {"ok": True, "shots": shots}


def main():
    jp = sys.argv[sys.argv.index("--") + 1]
    with open(jp) as fh:
        job = json.load(fh)
    try:
        res = sheet(job) if job.get("sheet") else bake(job)
    except Exception as e:
        import traceback
        traceback.print_exc()
        res = {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:400])}
    res["wall_s_blender"] = round(time.time() - T0, 1)
    if not job.get("sheet"):
        with open(job["result"], "w") as fh:
            json.dump(res, fh, indent=1)
    print("bank result:", json.dumps({k: v for k, v in res.items() if k != "materials"})[:800], flush=True)
    sys.exit(0 if res.get("ok") else 1)


main()
