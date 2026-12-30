"""What one of Infinigen's scatters costs on a tangled-bank tile, in Infinigen's Python.

    ~/tools/venv-infinigen/bin/python proclib_bankcost.py SCATTER SIZE_M SEED OUT.json

Never run by hand: ``proclib.py bank-cost`` runs one scatter per process under the same
systemd-run memory cap as a bake, and gathers the JSON this writes into
``<lib>/_bankcost/costs.json``. SCATTER is a module in ``infinigen.assets.scatters`` (moss,
lichen, ivy, ground_leaves, ground_twigs, pebbles, grass, fern, ground_mushroom, chopped_trees).

The tile is a SIZE_M square of ground, gently rolled, with three upright trunks (0.25 m
cylinders, 8 m) and two boulders (squashed icospheres), standing in for the woody members of a
bank. Moss, lichen and ivy go on the trunks and boulders, everything else on the ground. The
scatter's instances are then counted as a bake would have to realise them to export one mesh
(each instance's triangles, from the evaluated depsgraph), without realising them, so peak_mb
is the instanced scene's memory, not a realised one's. Each step's wall time and the process's
peak RSS go to OUT.json.

This measures whether Infinigen's scatter
layer can make a bank's ground cover and epiphytes inside a bake's budget. Infinigen's whole
nature scene (infinigen_examples/generate_nature.py) is not measured here, because on the build host it
cannot start: its terrain extensions (terrain/lib/cpu/*.so) are not built. The bank-cost
command records that failure as its own row.
"""
import importlib
import json
import math
import resource
import sys
import time

ON_WOOD = ("moss", "lichen", "ivy")


def peak_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def tile(size, seed):
    """Ground, trunks and boulders. Returns (ground, [woody objects])."""
    import bpy
    import bmesh
    from mathutils import noise, Vector
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=64, y_subdivisions=64, size=size)
    ground = bpy.context.active_object
    ground.name = "bank_ground"
    for v in ground.data.vertices:
        v.co.z = 0.35 * noise.noise(Vector((v.co.x / 4.0, v.co.y / 4.0, seed)))
    woody = []
    for i, (x, y) in enumerate(((-0.25, -0.2), (0.2, 0.15), (-0.05, 0.3))):
        bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.25, depth=8.0,
                                            location=(x * size, y * size, 4.0))
        o = bpy.context.active_object
        o.name = "bank_trunk_%d" % i
        woody.append(o)
    for i, (x, y) in enumerate(((0.3, -0.3), (-0.3, 0.25))):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=0.8,
                                              location=(x * size, y * size, 0.3))
        o = bpy.context.active_object
        o.scale = (1.3, 1.0, 0.6)
        o.name = "bank_boulder_%d" % i
        woody.append(o)
    bm = bmesh.new()
    del bm
    return ground, woody


def realised_tris(objs):
    """Triangles of the scatter objects with every instance realised (what a bake exports)."""
    import bpy
    dg = bpy.context.evaluated_depsgraph_get()
    n = 0
    for inst in dg.object_instances:
        src = inst.object
        if src.type != "MESH":
            continue
        top = inst.parent.original if inst.is_instance and inst.parent else src.original
        if top.name not in objs:
            continue
        me = src.evaluated_get(dg).data if hasattr(src, "evaluated_get") else src.data
        me.calc_loop_triangles()
        n += len(me.loop_triangles)
    return n


def main(name, size, seed, out):
    t0 = time.time()
    row = {"scatter": name, "tile_m": size, "seed": seed, "ok": False}
    try:
        import numpy as np
        import bpy
        np.random.seed(seed)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ground, woody = tile(size, seed)
        row["setup_s"] = round(time.time() - t0, 2)
        mod = importlib.import_module("infinigen.assets.scatters." + name)
        t1 = time.time()
        made = []
        targets = woody if name in ON_WOOD else [ground]
        before = set(o.name for o in bpy.data.objects)
        for obj in targets:
            r = mod.apply(obj)
            made.append(r[0] if isinstance(r, tuple) else r)
        row["apply_s"] = round(time.time() - t1, 2)
        new = set(o.name for o in bpy.data.objects) - before
        scatter_objs = set(o.name for o in made if o is not None) | {
            n for n in new if n.startswith("scatter:")}
        t2 = time.time()
        row["tris"] = realised_tris(scatter_objs)
        row["realise_s"] = round(time.time() - t2, 2)
        area = size * size
        row["tris_per_m2"] = round(row["tris"] / area, 1)
        row["ok"] = True
    except Exception as e:                       # a failed scatter is a measurement too
        row["error"] = "%s: %s" % (type(e).__name__, str(e)[:300])
    row["wall_s"] = round(time.time() - t0, 2)
    row["peak_mb"] = round(peak_mb(), 1)
    with open(out, "w") as fh:
        json.dump(row, fh, indent=1)
    print(json.dumps(row), flush=True)
    return 0 if row["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), sys.argv[4]))
