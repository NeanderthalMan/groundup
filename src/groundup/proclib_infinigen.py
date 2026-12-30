"""The Infinigen engine of proclib.py that runs inside Infinigen's own Python.

    ~/tools/venv-infinigen/bin/python proclib_infinigen.py JOB.json

Never run it by hand: proclib.py writes JOB.json and reads RESULT (the path the job
names) back. One job is one variant: generate it with Infinigen's own
``generate_individual_assets`` (no render, no ground plane), then bake it under the triangle
budget without realising what it does not keep. Pass 1 (``survey``) reads each distinct
source mesh once and counts its copies. ``plan_reduction`` splits the budget between wood
(sources placed fewer than REPEAT_MIN times: realised, then collapse-decimated) and foliage
(needles, leaves, twigs: each source simplified once, only some copies kept and grown to hold
the crown's cover). Pass 2 (``place``) keeps the chosen copies' matrices. Faces sort into two
slots (0 wood/stone, 1 foliage), fruit is dropped, and the mesh stands on z = 0 centred on
x = y = 0 in metres as a .glb. Each step's time and memory go to the result as ``stages``.

Realising every copy first is what took one pine to 16 GB and the OOM killer on 2026-12-25.

The spike's trap 2 is why ``generate()`` imports ``infinigen.assets.objects.trees.generate``
before the example module applies its gin overrides: with ``skip_unknown=True`` an override on
a module not yet imported is dropped without a word, and every tree comes out as the same
seed-0 fruit tree. The selftest holds that order with Infinigen stubbed.

A job with ``patch`` (a ground-cover carpet: proclib_patch.py) skips Infinigen's example
module: the patch module builds the mat in the scene and the bake takes it from there. A job's
``accents`` (words, from the preset's ``colors["accents"]``) give faces whose material names one
of them a material of its own after the two slots, ``d5a_slot1.<word>`` (foliage to the site
kit, which reads every d5a_slot1* name as slot 1), so the lichen, drupes and flowers in a heath
keep their colours.

A job with ``species`` (a conifer Infinigen ships no config for: proclib_species.py)
patches that module's ``random_species`` right after importing it, so TreeFactory builds the
species' skeleton with Infinigen's own twigs, needles and bark.
A job with ``bush`` (proclib_bush.py) patches that module's ``BushFactory`` the same way,
in the job's ``season``. A job with ``coconut`` (proclib_coconut.py) patches Infinigen's
``CoconutTreeFactory`` with the variant's drawn height, lean and crown, and keeps the frond and
nut sources alive (the stock factory deletes them under its own instances and segfaults the walk).

Stdlib, bpy and numpy only; numpy and bpy come from Infinigen's venv.

Memory rules (this is the engine of proclib.py's bake, which also puts the whole process under
a systemd-run memory cap, --mem-cap): a source mesh placed REPEAT_MIN (20) or more times is
foliage, fewer is wood. Wood is realised and collapse-decimated in slabs of at most WOOD_SLAB
(1 M) triangles, since a broadleaf trunk is 10.7 M and collapsing it whole took 8.4 GB. Each
foliage copy becomes clustered crossed cards or a collapsed mesh, and copies are thinned only when
MIN_TRIS (4) triangles a copy will not fit. A mesh of many separate parts that collapse cannot
reduce (a reed) is split into islands and carded. The result's `reduction` and `stages` say what
it did and what each step cost; each stage's `peak_mb` is its own peak (VmHWM, reset per stage).
A job's ``simplifier: "meshopt"`` (``bake --simplifier meshopt``) collapses with meshoptimizer
on the arrays instead, with no slabs: ten times faster on a holm oak's wood but it loses the
fine twigs, so Blender stays the default. Venv: $INFINIGEN_PY, else ~/tools/venv-infinigen.
"""
import importlib
import json
import math
import os
import sys
import time

TREES_MODULE = "infinigen.assets.objects.trees.generate"
EXAMPLE_MODULE = "infinigen_examples.generate_individual_assets"


def generate_argv(job):
    """The example module's command line for one variant: no render, no ground, saved .blend."""
    argv = ["-o", job["work_dir"], "-f", job["factory"], "-n", "1", "-D", str(job["seed"]),
            "--render", "none", "--save_blend", "--no_ground"]
    if job.get("overrides"):
        argv += ["--overrides"] + list(job["overrides"])
    return argv


def generate(job):
    """Run Infinigen for one variant in this process and return the asset's root object name.

    Imports the trees module first (trap 2), then the example module, and wraps its
    ``build_scene_asset`` so the object it makes active (the asset's root, before the example
    descends into an empty's largest child) is recorded by name."""
    if job.get("patch"):                               # a ground-cover carpet, not an Infinigen asset
        import proclib_patch
        return proclib_patch.build(job)
    trees = importlib.import_module(TREES_MODULE)      # trap 2: before any override is applied
    if job.get("species"):                             # a skeleton Infinigen has no config for
        import proclib_species
        proclib_species.patch(trees, job["species"])
    if job.get("bush"):                                # a BushFactory species
        import proclib_bush
        proclib_bush.patch(trees, job["bush"], job.get("season"))
    if job.get("coconut"):                             # CoconutTreeFactory, made bakeable
        import proclib_coconut
        proclib_coconut.patch(job["coconut"], job["seed"])
    mod = importlib.import_module(EXAMPLE_MODULE)
    import bpy
    from infinigen.core.util.math import FixedSeed

    seen = {}
    original = mod.build_scene_asset

    def recording(args, cls, idx):
        asset = original(args, cls, idx)
        root = bpy.context.view_layer.objects.active
        seen["root"] = (root or asset).name
        return asset

    mod.build_scene_asset = recording
    args = mod.get_parser().parse_args(generate_argv(job))
    args.no_mod = args.no_mod or args.fire
    args.film_transparent = args.film_transparent and not args.hdri
    with FixedSeed(1):
        mod.main(args)
    if "root" not in seen:
        raise RuntimeError("Infinigen made no asset for %s" % job["factory"])
    return seen["root"]


REPEAT_MIN = 20       # a source mesh placed this many times or more is foliage
WOOD_WORDS = ("bark", "wood")  # a material named so is wood for certain (card_slot)
MIN_TRIS = 4          # fewest triangles a foliage copy keeps (two crossed quads) before thinning
COLLAPSE_MIN = 0.25   # collapse-decimate a foliage source only when this share of it survives
CARD_SHRINK = 0.8     # a card spans this share of its group's extent: needles leave gaps
CARD_MAX_QUADS = 48   # most quads one foliage copy becomes (16 clusters of three)
CARD_SAMPLE = 20000   # foliage vertices sampled to cluster and fit a source's cards
STALL = 1.05          # collapse "stalled" when it ends above this share of its budget
WOOD_SLAB = 1000000   # most triangles handed to Blender's collapse at once (reduced_big)
ISLAND_BIG_SHARE = 0.02  # an island this share of a stalled mesh is decimated, not carded
MAX_SCALE = 2.5       # a kept copy grows at most this much to stand in for the dropped ones
FOLIAGE_SHARE = 0.6   # of the budget, what the thinned sources get when the wood needs the rest

SIMPLIFIERS = ("blender", "meshopt")
SIMPLIFIER = ["blender"]  # the job's ``simplifier`` (set by main); see reduced()

STAGES = []
PEAK = [0]            # the run's peak RSS in MB, across peak_mb()'s resets
T0 = time.time()
ACCENTS = []          # the job's accent words; slot 2 + i is accent i (set by main)


def rss_mb():
    """This process's resident memory now, in MB (None where /proc is missing)."""
    try:
        with open("/proc/self/status") as fh:
            for ln in fh:
                if ln.startswith("VmRSS:"):
                    return int(ln.split()[1]) // 1024
    except OSError:
        pass
    return None


def peak_mb(reset=True):
    """This process's peak resident memory since the last reset, in MB, then reset it: Linux
    keeps VmHWM, and writing 5 to /proc/self/clear_refs starts it again from the RSS now. So
    each stage's ``peak_mb`` is that stage's own peak, not generate()'s (None off Linux).
    The reset also resets the ru_maxrss the parent's wait4 reads, so the whole run's peak is
    kept in PEAK and handed back as the result's ``peak_rss_mb``."""
    val = None
    try:
        with open("/proc/self/status") as fh:
            for ln in fh:
                if ln.startswith("VmHWM:"):
                    val = int(ln.split()[1]) // 1024
                    PEAK[0] = max(PEAK[0], val)
        if reset:
            with open("/proc/self/clear_refs", "w") as fh:
                fh.write("5")
    except OSError:
        pass
    return val


def stage(name, **info):
    """Record (and print to the engine log) how long each step took, the memory at its end and
    its own peak (``peak_mb``, since the stage before)."""
    row = {"stage": name, "t_s": round(time.time() - T0, 1), "rss_mb": rss_mb(),
           "peak_mb": peak_mb()}
    row.update(info)
    STAGES.append(row)
    print("[stage] " + json.dumps(row), file=sys.stderr, flush=True)


def slot_of(material_name, foliage_words, drop_words, accents=None):
    """0 wood/stone, 1 foliage, None dropped (fruit), 2 + i accent i, from a material's name."""
    n = (material_name or "").lower()
    for i, w in enumerate(ACCENTS if accents is None else accents):
        if w in n:
            return 2 + i
    if any(w in n for w in drop_words):
        return None
    return 1 if any(w in n for w in foliage_words) else 0


def plan_reduction(stats, budget, share=FOLIAGE_SHARE, repeat_min=REPEAT_MIN,
                   min_tris=MIN_TRIS, max_scale=MAX_SCALE, collapse_min=COLLAPSE_MIN):
    """How to bring an asset under ``budget`` triangles without realising all of it.

    ``stats`` is {source: (triangles per copy, copies)}. A source placed fewer than
    ``repeat_min`` times is wood (trunk, branches, a rock): every copy is kept, and the realised
    wood is collapse-decimated to ``wood_budget`` afterwards. A source placed more often
    (needles, twigs, leaves, blades) is foliage, and the foliage budget is shared out evenly per
    copy, so each of a pine's 3,152 twigs gets the same few triangles. A copy's ``form`` is then
    ``full`` (the source fits as it is), ``collapse`` (the source collapse-decimated to ``tris``,
    when at least ``collapse_min`` of it survives) or ``cards`` (crossed quads over clusters of
    the source's foliage, two triangles a quad; ``card_shape`` sets how many). Only when not even
    ``min_tris`` a copy fits are
    copies dropped: ``keep`` of them stay, each grown by ``scale`` (at most ``max_scale``) to
    cover for the rest.

    Collapse-decimating a realised crown cannot do this: a twig of separate needles loses the
    needles and keeps the stem, and realising every copy first took one pine to 124 million
    triangles, 16 GB and the OOM killer on 2026-12-25. Foliage takes its ``share`` of the
    budget, or more when the wood needs less; what the foliage leaves unused goes to the wood.
    Pure: no bpy, no numpy.

    Returns (plan, wood_budget); plan[source] = {"wood", "form", "tris", "keep", "scale"}."""
    wood = {k for k, (t, c) in stats.items() if c < repeat_min}
    tot_wood = sum(t * c for k, (t, c) in stats.items() if k in wood)
    tot_fol = sum(t * c for k, (t, c) in stats.items() if k not in wood)
    plan = {}
    if tot_wood + tot_fol <= budget:
        for k, (t, c) in stats.items():
            plan[k] = {"wood": k in wood, "form": "full", "tris": t, "keep": c, "scale": 1.0}
        return plan, budget - tot_fol
    if not tot_fol:
        fol_budget = 0
    elif not tot_wood:
        fol_budget = budget
    else:
        fol_budget = max(min(tot_fol, int(budget * share)), min(tot_fol, budget - tot_wood))
    copies = sum(c for k, (t, c) in stats.items() if k not in wood)
    each = fol_budget / float(copies) if copies else 0.0
    used = 0
    for k, (t, c) in sorted(stats.items()):
        if k in wood:
            plan[k] = {"wood": True, "form": "full", "tris": t, "keep": c, "scale": 1.0}
            continue
        if t <= each:
            p = {"form": "full", "tris": t, "keep": c, "scale": 1.0}
        elif each >= min_tris:
            n = int(each)
            if n >= collapse_min * t:
                p = {"form": "collapse", "tris": n, "keep": c, "scale": 1.0}
            else:
                groups, per = card_shape(n)
                p = {"form": "cards", "tris": 2 * groups * per, "keep": c, "scale": 1.0}
        else:
            n = min(t, min_tris)
            keep = int(c * each / n)
            p = {"form": "full" if n == t else "cards", "tris": n, "keep": keep,
                 "scale": round(min(max_scale, math.sqrt(c / float(keep))), 4) if keep else 1.0}
        p["wood"] = False
        plan[k] = p
        used += p["tris"] * p["keep"]
    return plan, budget - used


def _walk(root_name):
    """Every mesh instance the asset renders, as (pointer key, depsgraph instance)."""
    import bpy
    root = bpy.data.objects[root_name]
    members = {root.name} | {o.name for o in root.children_recursive}
    dg = bpy.context.evaluated_depsgraph_get()
    for inst in dg.object_instances:
        src = inst.object
        owner = inst.parent.original if inst.is_instance and inst.parent else src.original
        if owner.name not in members or src.type != "MESH":
            continue
        if not inst.is_instance and src.original.hide_render:
            continue
        data = src.data
        yield ("m%x" % data.as_pointer()) if data is not None else ("o" + src.name), inst


def _mesh_arrays(src, foliage_words, drop_words):
    """(verts (N,3) f32 local, tris (M,3) i32, slot (M,) i32, names per slot, faces dropped) of
    one evaluated source, fruit faces removed, or None when it has no triangles left."""
    import numpy as np
    me = src.to_mesh()
    try:
        me.calc_loop_triangles()
        nv, nt = len(me.vertices), len(me.loop_triangles)
        if not nt:
            return None
        co = np.empty(nv * 3, np.float32)
        me.vertices.foreach_get("co", co)
        tri = np.empty(nt * 3, np.int32)
        me.loop_triangles.foreach_get("vertices", tri)
        mi = np.empty(nt, np.int32)
        me.loop_triangles.foreach_get("material_index", mi)
        mats = [m.name if m else "" for m in me.materials] or [""]
    finally:
        src.to_mesh_clear()
    names = {0: set(), 1: set(), None: set()}
    lut = []
    for nm in mats:
        s = slot_of(nm, foliage_words, drop_words)
        names.setdefault(s, set()).add(nm)            # an accent is slot 2 + i
        lut.append(-1 if s is None else s)
    slot = np.array(lut, np.int32)[np.clip(mi, 0, len(lut) - 1)]
    keep = slot >= 0
    if not keep.any():
        return None
    return co.reshape(-1, 3), tri.reshape(-1, 3)[keep], slot[keep], names, int((~keep).sum())


def _signature(arr):
    import hashlib
    v, t, s = arr[0], arr[1], arr[2]
    h = hashlib.blake2b(digest_size=12)
    for a in (v, t, s):
        h.update(a.tobytes())
    return "%d.%d.%s" % (len(v), len(t), h.hexdigest())


def survey(root_name, foliage_words, drop_words):
    """Pass 1: each distinct source mesh once, and how many copies of it the asset places.

    Sources are told apart by the content of their local mesh, so the count holds whether
    Blender hands every copy the same mesh pointer or a fresh one. Nothing is placed here: the
    memory is the distinct meshes, not their copies. Also returned: each source's slot-0
    material names, which ``card_slot`` reads to tell bare wood from a broadleaf's leaves."""
    sources, counts, key_sig, drops, wood_names = {}, {}, {}, {}, {}
    names = {0: set(), 1: set(), None: set()}
    for key, inst in _walk(root_name):
        sig = key_sig.get(key, False)
        if sig is False:
            arr = _mesh_arrays(inst.object, foliage_words, drop_words)
            sig = _signature(arr) if arr is not None else None
            key_sig[key] = sig
            if sig is not None and sig not in sources:
                sources[sig] = arr[:3]
                drops[sig] = arr[4]
                wood_names[sig] = sorted(arr[3].get(0, ()))
                for s, ns in arr[3].items():
                    names.setdefault(s, set()).update(ns)
        if sig is None:
            continue
        counts[sig] = counts.get(sig, 0) + 1
    if not sources:
        raise RuntimeError("the asset %s has no triangles" % root_name)
    dropped = sum(drops[s] * counts[s] for s in counts)
    return (sources, counts, key_sig, {k: sorted(v) for k, v in names.items() if v},
            len(key_sig), dropped, wood_names)


def place(root_name, plan, key_sig, counts, seed, foliage_words, drop_words):
    """Pass 2: the world matrix of every copy the plan keeps, per source. Which foliage copies
    are kept is drawn once from the variant's seed, so a variant bakes the same way twice."""
    import numpy as np
    rng = np.random.default_rng(int(seed))
    chosen = {}
    for sig in sorted(plan):
        p = plan[sig]
        if not p["wood"] and p["keep"] < counts[sig]:
            chosen[sig] = set(rng.choice(counts[sig], p["keep"], replace=False).tolist())
    seen = {sig: 0 for sig in counts}
    mats = {sig: [] for sig in counts}
    for key, inst in _walk(root_name):
        sig = key_sig.get(key, False)
        if sig is False:                                # a pointer pass 1 never met: hash it
            arr = _mesh_arrays(inst.object, foliage_words, drop_words)
            sig = _signature(arr) if arr is not None else None
            key_sig[key] = sig
        if sig is None or sig not in seen:
            continue
        i = seen[sig]
        seen[sig] = i + 1
        if sig in chosen and i not in chosen[sig]:
            continue
        if plan[sig]["keep"] == 0:
            continue
        mats[sig].append(np.array(inst.matrix_world, np.float32))
    return mats


def arrays_of(obj):
    """(verts, tris, slot) of a mesh object's own data, triangulated."""
    import numpy as np
    me = obj.data
    me.calc_loop_triangles()
    nv, nt = len(me.vertices), len(me.loop_triangles)
    co = np.empty(nv * 3, np.float32)
    me.vertices.foreach_get("co", co)
    tri = np.empty(nt * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", tri)
    mi = np.empty(nt, np.int32)
    me.loop_triangles.foreach_get("material_index", mi)
    return co.reshape(-1, 3), tri.reshape(-1, 3), mi


def twig_slot():
    """The slot of bare twig cards when the preset names a ``twigs`` colour: after the accents,
    material d5a_slot0_twig (wood to the site kit, which reads every name but d5a_slot1* as
    slot 0, and out of reach of the upper-bark mask, which moves slot 0 alone)."""
    return 2 + len(ACCENTS)


def build_mesh(name, verts, tris, slot):
    """A Blender mesh from triangle arrays, with two material slots named d5a_slot0/1, the
    accents', and d5a_slot0_twig when a face is in ``twig_slot()``."""
    import bpy
    import numpy as np

    me = bpy.data.meshes.new(name)
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", verts.ravel())
    me.loops.add(len(tris) * 3)
    me.loops.foreach_set("vertex_index", tris.ravel())
    me.polygons.add(len(tris))
    me.polygons.foreach_set("loop_start", np.arange(0, len(tris) * 3, 3, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(tris), 3, np.int32))
    me.polygons.foreach_set("material_index", slot.astype(np.int32))
    me.update(calc_edges=True)
    me.validate(clean_customdata=False)
    for s in (0, 1):
        m = bpy.data.materials.get("d5a_slot%d" % s) or bpy.data.materials.new("d5a_slot%d" % s)
        m.diffuse_color = (0.35, 0.25, 0.15, 1) if s == 0 else (0.25, 0.4, 0.2, 1)
        me.materials.append(m)
    for w in ACCENTS:                                  # slot 2 + i, foliage to the site kit
        nm = "d5a_slot1.%s" % w
        me.materials.append(bpy.data.materials.get(nm) or bpy.data.materials.new(nm))
    if (slot == twig_slot()).any():
        nm = "d5a_slot0_twig"
        me.materials.append(bpy.data.materials.get(nm) or bpy.data.materials.new(nm))
    return me


def tri_count(obj):
    import bpy
    dg = bpy.context.evaluated_depsgraph_get()
    e = obj.evaluated_get(dg)
    me = e.to_mesh()
    try:
        me.calc_loop_triangles()
        return len(me.loop_triangles)
    finally:
        e.to_mesh_clear()


def decimate(obj, budget, passes=4):
    """Collapse-decimate ``obj`` in place until it is at or under ``budget`` triangles, at most
    ``passes`` rounds (a round can land above its ratio, since small islands collapse badly).
    Returns the triangle count after."""
    import bpy
    n = tri_count(obj)
    for _ in range(passes):
        if n <= budget:
            break
        md = obj.modifiers.new("gu_decimate", "DECIMATE")
        md.decimate_type = "COLLAPSE"
        md.ratio = max(1e-4, budget / n * 0.97)
        md.use_collapse_triangulate = True
        dg = bpy.context.evaluated_depsgraph_get()
        new = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
        obj.modifiers.remove(md)
        old = obj.data
        obj.data = new
        bpy.data.meshes.remove(old)
        n = tri_count(obj)
    return n


def reduced(name, arr, budget):
    """``arr`` (verts, tris, slot) collapse-decimated to ``budget`` triangles, as arrays: by
    Blender's collapse modifier, or by meshoptimizer when the job's ``simplifier`` says so."""
    import bpy
    if len(arr[1]) <= budget:
        return arr
    if SIMPLIFIER[0] == "meshopt":
        return reduced_meshopt(arr, budget)
    obj = bpy.data.objects.new(name, build_mesh(name, arr[0], arr[1], arr[2]))
    bpy.context.scene.collection.objects.link(obj)
    decimate(obj, int(budget))
    out = arrays_of(obj)
    me = obj.data
    bpy.data.objects.remove(obj)
    bpy.data.meshes.remove(me)
    return out


def reduced_meshopt(arr, budget):
    """``reduced`` by meshoptimizer's quadric simplifier (``meshopt_simplify``, MIT), on the
    arrays themselves: no Blender mesh is built, so nothing is cut into slabs.
    Each slot is simplified apart to its share of ``budget``, since the simplifier keeps the
    vertex buffer but makes new triangles, which would lose their slot. No error limit (target
    error 1.0, the mesh's own extent): like Blender's collapse it stops at the count. Where it
    stalls, the caller's STALL test sends the mesh to island_reduce as before. Needs the
    ``meshoptimizer`` Python package importable in the engine's Python."""
    import numpy as np
    import meshoptimizer as mo
    v, t, s = arr
    n = float(len(t))
    pos = np.ascontiguousarray(v, dtype=np.float32)
    parts = []
    for sl in np.unique(s):
        m = s == sl
        target = max(4, int(budget * m.sum() / n))
        idx = np.ascontiguousarray(t[m], dtype=np.uint32).ravel()
        if len(idx) // 3 <= target:
            parts.append(submesh(arr, m))
            continue
        dest = np.empty_like(idx)
        k = mo.simplify(dest, idx, pos, target_index_count=3 * target, target_error=1.0)
        tri = dest[:k].reshape(-1, 3).astype(np.int32)
        parts.append(submesh((v, tri, np.full(len(tri), sl, s.dtype)), np.ones(len(tri), bool)))
    return join(parts)


def slabs(arr, size):
    """``arr`` cut into pieces of at most ``size`` triangles, by where each triangle's centre
    lies along the mesh's longest axis, as a list of submeshes."""
    import numpy as np
    v, t, _s = arr
    if len(t) <= size:
        return [arr]
    cen = v[t].mean(1)
    axis = int(np.argmax(cen.max(0) - cen.min(0)))
    order = np.argsort(cen[:, axis], kind="stable")
    out = []
    for chunk in np.array_split(order, -(-len(t) // size)):
        mask = np.zeros(len(t), bool)
        mask[chunk] = True
        out.append(submesh(arr, mask))
    return out


def reduced_big(name, arr, budget, size=WOOD_SLAB):
    """``reduced`` for a mesh too big to hand Blender's collapse whole: a broadleaf's trunk is
    10.7 M triangles, and collapsing it in one piece took 8.4 GB and the memory cap on
    2026-12-26. Slabs of at most ``size`` triangles are collapse-decimated one at a time to
    their share of ``budget`` and joined; a seam between slabs is two boundaries collapse keeps.
    (Vertex clustering first was tried and dropped: its non-manifold result made collapse
    overshoot, leaving that trunk at 1,180 triangles of a 39,000 budget.)"""
    if SIMPLIFIER[0] == "meshopt":                     # no Blender mesh, so no slabs needed
        return reduced(name, arr, budget)              # (per slab it lost the twigs too)
    pieces = slabs(arr, size)
    if len(pieces) == 1:
        return reduced(name, arr, budget)
    n = float(len(arr[1]))
    return join([reduced(name, p, max(4, int(budget * len(p[1]) / n))) for p in pieces])


def islands(verts, tris):
    """The connected part each triangle belongs to, vertices welded by position first (a
    realised Infinigen mesh is often a soup of separate leaves and grains). A label per
    triangle."""
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    scale = max(float(np.abs(verts).max()), 1e-9)
    q = np.round(verts.astype(np.float64) / scale * 1e6).astype(np.int64)
    uniq, inv = np.unique(q, axis=0, return_inverse=True)
    tt = inv.reshape(-1)[tris]
    rows = np.concatenate([tt[:, 0], tt[:, 1]])
    cols = np.concatenate([tt[:, 1], tt[:, 2]])
    g = coo_matrix((np.ones(len(rows), np.int8), (rows, cols)), shape=(len(uniq), len(uniq)))
    _n, lab = connected_components(g, directed=False)
    return lab[tt[:, 0]]


def submesh(arr, mask):
    """The faces of ``arr`` where ``mask`` holds, with only the vertices they use."""
    import numpy as np
    v, t, s = arr
    t2 = t[mask]
    used, inv = np.unique(t2, return_inverse=True)
    return v[used], inv.reshape(-1, 3).astype(np.int32), s[mask]


def island_reduce(arr, budget, big_share=ISLAND_BIG_SHARE):
    """``arr`` under ``budget`` when collapse decimation stalls on it, as it does on a mesh of
    many separate parts (a reed's head of grains, a bush's realised leaves): the few big islands
    (each at least ``big_share`` of the triangles, at most 20) are collapse-decimated together,
    and every other island becomes one card, or a cross when it is not flat, largest first,
    until the budget is spent. Returns (arrays, islands carded, islands left out)."""
    import numpy as np
    v, t, s = arr
    lab = islands(v, t)
    ids, counts = np.unique(lab, return_counts=True)
    order = np.argsort(-counts)
    big = [int(ids[i]) for i in order[:20] if counts[i] >= big_share * len(t)]
    parts, used = [], 0
    if big:
        sel = np.isin(lab, big)
        share = float(sel.sum()) / len(t)
        b_big = budget if len(big) == len(ids) else int(budget * min(0.7, share))
        sub = submesh(arr, sel)
        part = reduced_big("islands", sub, b_big)
        if len(part[1]) > STALL * b_big:              # the big parts stall too (non-manifold)
            per_slot = []                              # each slot carded apart: blades stay green
            for sl in (0, 1):
                m = sub[2] == sl
                if m.any():
                    k = max(1, min(200, int(b_big * m.mean()) // 6))
                    per_slot.append(cards(submesh(sub, m), k, 3, 1.0, slot=sl))
            part = join(per_slot)
        parts.append(part)
        used = len(part[1])
    rest = np.nonzero(~np.isin(lab, big))[0] if big else np.arange(len(t))
    srt = rest[np.argsort(lab[rest], kind="stable")]
    cuts = np.nonzero(np.diff(lab[srt]))[0] + 1
    groups = np.split(srt, cuts) if len(srt) else []
    sized = []
    for g in groups:
        pts = v[np.unique(t[g])].astype(np.float64)
        if len(pts) < 3:
            continue
        sized.append((float(np.linalg.norm(pts.max(0) - pts.min(0))), g, pts))
    sized.sort(key=lambda x: -x[0])
    V, T, S, carded = [], [], [], 0
    for _d, g, pts in sized:
        quads = _cross(pts, 2, 1.0)
        if used + 2 * len(quads) > budget:
            break
        slot = 1 if (s[g] == 1).mean() >= 0.5 else 0
        for quad in quads:
            i = len(V)
            V += quad
            T += [[i, i + 1, i + 2], [i, i + 2, i + 3]]
            S += [slot, slot]
        used += 2 * len(quads)
        carded += 1
    if V:
        parts.append((np.array(V, np.float32), np.array(T, np.int32), np.array(S, np.int32)))
    return join(parts), carded, len(sized) - carded


def card_shape(n):
    """(clusters, quads per cluster) for ``n`` triangles a copy: up to three crossed quads per
    cluster, as many clusters as fit, at most CARD_MAX_QUADS quads in all."""
    q = max(1, min(CARD_MAX_QUADS, n // 2))
    k = max(1, q // 3)
    return k, (min(3, q) if k == 1 else 3)


def _cluster(pts, k, iters=10):
    """``pts`` split into at most ``k`` groups by a seeded k-means (farthest-point start), as a
    list of index arrays; empty groups are dropped. Deterministic for the same points."""
    import numpy as np
    if k <= 1 or len(pts) <= k:
        return [np.arange(len(pts))]
    centres = [pts[0]]
    d = ((pts - pts[0]) ** 2).sum(1)
    for _ in range(k - 1):
        centres.append(pts[int(d.argmax())])
        d = np.minimum(d, ((pts - centres[-1]) ** 2).sum(1))
    C = np.array(centres)
    for _ in range(iters):
        lab = ((pts[:, None, :] - C[None]) ** 2).sum(2).argmin(1)
        C = np.array([pts[lab == j].mean(0) if (lab == j).any() else C[j] for j in range(len(C))])
    lab = ((pts[:, None, :] - C[None]) ** 2).sum(2).argmin(1)
    return [np.nonzero(lab == j)[0] for j in range(len(C)) if (lab == j).sum() >= 3]


def _cross(pts, quads, shrink):
    """Crossed quads on the principal planes of ``pts``, through the middle of their extent: the
    two longest axes first, then the longest and shortest, then the two shortest. A flat group
    (shortest extent under 15% of the middle one) gets one quad: a cross on a leaf only adds an
    edge. Returns a list of 4-corner quads."""
    import numpy as np
    c = pts.mean(0)
    _u, _sv, axes = np.linalg.svd(pts - c, full_matrices=False)
    if len(axes) < 3:
        axes = np.vstack([axes, np.eye(3)])[:3]
    pr = (pts - c) @ axes.T
    lo, hi = pr.min(0), pr.max(0)
    mid = c + ((lo + hi) / 2) @ axes
    half = (hi - lo) / 2 * shrink
    planes = [(0, 1), (0, 2), (1, 2)][:max(1, min(3, quads))]
    if half[2] < 0.15 * max(half[1], 1e-9):
        planes = planes[:1]
    out = []
    for a, b in planes:
        ea, eb = axes[a] * half[a], axes[b] * half[b]
        out.append([mid - ea - eb, mid + ea - eb, mid + ea + eb, mid - ea + eb])
    return out


def cards(arr, clusters, quads=3, shrink=CARD_SHRINK, sample=CARD_SAMPLE, slot=1):
    """Crossed cards standing in for a foliage source (a twig of needles, a spray of leaves),
    all in ``slot``, two triangles a quad. The source's foliage vertices (its slot-1 faces, or
    all of it when it has none; a seeded sample of at most ``sample``) are split into
    ``clusters`` groups, and each group gets up to ``quads`` crossed quads over its own extent,
    so a big leafy twig keeps its lobes instead of becoming one box."""
    import numpy as np
    v, t, s = arr
    f = t[s == slot] if (s == slot).any() else t
    pts = v[np.unique(f)].astype(np.float64)
    if len(pts) > sample:
        pts = pts[np.random.default_rng(0).choice(len(pts), sample, replace=False)]
    V, T = [], []
    for idx in _cluster(pts, clusters):
        for quad in _cross(pts[idx], quads, shrink):
            i = len(V)
            V += quad
            T += [[i, i + 1, i + 2], [i, i + 2, i + 3]]
    return (np.array(V, np.float32).reshape(-1, 3), np.array(T, np.int32).reshape(-1, 3),
            np.full(len(T), slot, np.int32))


def card_slot(arr, names=None):
    """The slot a repeated source's cards go in: 0 when every face is slot 0 AND ``names``, the
    source's slot-0 material names, are all bark or wood; else 1 (foliage, as before; an
    accent-only source keeps that too). A winter larch's twigs are bare (no needles): carded as foliage they would be painted the needle colour, so bare wood cards
    stay wood. Slot 0 alone does not prove wood: a broadleaf's leaves are Infinigen's
    ``shader_material``, with no foliage word in it, so they are slot 0 too, and carded as wood
    a summer birch came out bark-white. Without names, foliage."""
    if not (len(arr[2]) and (arr[2] == 0).all()):
        return 1
    named = [n.lower() for n in (names or ()) if n]
    return 0 if named and all(any(w in n for w in WOOD_WORDS) for n in named) else 1


def stamp(arr, mats, scale=1.0):
    """Every copy of ``arr`` (local verts) placed by the (k, 4, 4) matrices, as arrays."""
    import numpy as np
    v, t, s = arr
    M = np.stack(mats).astype(np.float32)
    lv = v * np.float32(scale)
    V = np.einsum("kij,nj->kni", M[:, :3, :3], lv) + M[:, None, :3, 3]
    k = len(M)
    T = (t[None, :, :] + (np.arange(k, dtype=np.int32) * len(v))[:, None, None]).reshape(-1, 3)
    return V.reshape(-1, 3), T, np.tile(s, k)


def join(parts):
    import numpy as np
    parts = [p for p in parts if len(p[1])]
    if not parts:
        raise RuntimeError("nothing left to export")
    V, T, S, base = [], [], [], 0
    for v, t, s in parts:
        V.append(v)
        T.append(t + base)
        S.append(s)
        base += len(v)
    return np.concatenate(V), np.concatenate(T), np.concatenate(S)


def upper_mask(centroid_z, slot, upper_from):
    """Which faces are upper bark: slot 0 (wood) faces whose centroid stands above
    ``upper_from`` of the mesh's height. numpy arrays in, a bool array out."""
    lo, hi = float(centroid_z.min()), float(centroid_z.max())
    return (slot == 0) & (centroid_z >= lo + upper_from * (hi - lo))


def paint(obj, colors):
    """Give the two slot materials a preset's colours and, when it names ``upper``, move the
    upper bark to a third material, d5a_slot0_upper (still wood to the site kit, which reads
    every name but d5a_slot1* as slot 0). Returns how many faces moved."""
    if not colors:
        return 0
    import bpy
    import numpy as np
    me = obj.data
    for s, key in ((0, "wood"), (1, "foliage")):
        if key in colors and s < len(me.materials):
            me.materials[s].diffuse_color = tuple(colors[key]) + (1.0,)
    for i, w in enumerate(ACCENTS):
        rgb = (colors.get("accents") or {}).get(w)
        if rgb and 2 + i < len(me.materials):
            me.materials[2 + i].diffuse_color = tuple(rgb) + (1.0,)
    for m in me.materials:                             # bare twig cards (twig_slot)
        if m and m.name.startswith("d5a_slot0_twig") and "twigs" in colors:
            m.diffuse_color = tuple(colors["twigs"]) + (1.0,)
    if "upper" not in colors:
        return 0
    n = len(me.polygons)
    mi = np.empty(n, np.int32)
    me.polygons.foreach_get("material_index", mi)
    cz = np.empty(n * 3, np.float32)
    me.polygons.foreach_get("center", cz)
    mask = upper_mask(cz.reshape(-1, 3)[:, 2], mi, float(colors["upper_from"]))
    m = bpy.data.materials.get("d5a_slot0_upper") or bpy.data.materials.new("d5a_slot0_upper")
    m.diffuse_color = tuple(colors["upper"]) + (1.0,)
    me.materials.append(m)
    mi[mask] = len(me.materials) - 1
    me.polygons.foreach_set("material_index", mi)
    me.update()
    return int(mask.sum())


def stand(obj):
    """Centre on x = y = 0, base on z = 0, in metres. Returns the size (x, y, z)."""
    import numpy as np
    co = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    lo, hi = co.min(0), co.max(0)
    co -= np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]], np.float32)
    obj.data.vertices.foreach_set("co", co.ravel())
    obj.data.update()
    return [float(x) for x in (hi - lo)]


def export_glb(obj, path):
    import bpy
    try:
        bpy.ops.preferences.addon_enable(module="io_scene_gltf2")
    except Exception:
        pass
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True,
                              export_materials="EXPORT", export_normals=True,
                              export_texcoords=False, export_apply=False)


def bake(job, root_name):
    """Survey, plan, place, then build the reduced mesh, stand it and export the .glb."""
    import bpy
    t = time.time()
    fw, dw = job["foliage_words"], job["drop_words"]
    sources, counts, key_sig, names, n_keys, dropped, wood_names = survey(root_name, fw, dw)
    stats = {sig: (len(sources[sig][1]), counts[sig]) for sig in sources}
    before = sum(tc * c for tc, c in stats.values())
    plan, wood_budget = plan_reduction(stats, int(job["budget"]))
    stage("survey", sources=len(sources), pointer_keys=n_keys, copies=sum(counts.values()),
          tris_realised=before, wood_budget=wood_budget)
    mats = place(root_name, plan, key_sig, counts, job["seed"], fw, dw)
    kept = sum(len(m) for m in mats.values())
    stage("place", copies_kept=kept)
    bpy.ops.wm.read_homefile(use_empty=True)           # drop Infinigen's scene: memory, speed
    stage("scene-dropped")
    wood = [stamp(sources[s], mats[s]) for s in sorted(mats) if plan[s]["wood"] and mats[s]]
    parts, carded, left = [], 0, 0
    roots_spec = roots_spec_of(job)                     # a banyan's aerial roots
    reserve = 0
    if roots_spec:
        import proclib_species
        reserve = min(proclib_species.roots_max_tris(roots_spec), wood_budget // 3)
    roots_info = None
    up = upscale_of(job)                                # a tree built small (build_scale)
    if wood:
        whole = join(wood)
        if os.environ.get("GROUNDUP_DUMP_WOOD"):             # offline simplifier trials
            import numpy as np
            np.savez(os.environ["GROUNDUP_DUMP_WOOD"], v=whole[0], t=whole[1], s=whole[2],
                     budget=wood_budget - reserve)
        w = reduced_big("wood", whole, wood_budget - reserve)
        if len(w[1]) > STALL * (wood_budget - reserve):  # many separate parts: collapse stalls
            w, carded, left = island_reduce(whole, wood_budget - reserve)
        if up != 1.0:                                   # to life size before roots are drawn
            w = (w[0] * w[0].dtype.type(up), w[1], w[2])
        parts = [w]
        del whole
        if roots_spec:
            import numpy as np
            rv, rt, roots_info = proclib_species.aerial_roots(
                w[0], roots_spec, np.random.default_rng(int(job["seed"]) * 7919 + 17))
            if len(rt):
                parts.append((rv, rt, np.zeros(len(rt), dtype=w[2].dtype)))
    stage("wood", tris=int(sum(len(p[1]) for p in parts)), islands_carded=carded,
          islands_left=left, aerial_roots=roots_info)
    fol_tris = 0
    twigs = "twigs" in (job.get("colors") or {})      # bare twig cards get their own colour
    for s in sorted(mats):
        p = plan[s]
        if p["wood"] or not mats[s]:
            continue
        if p["form"] == "cards":
            cs = card_slot(sources[s], wood_names.get(s))
            if job.get("twig_cards") == "foliage":     # an evergreen crown (the mangrove)
                cs = 1
            src = cards(sources[s], *card_shape(p["tris"]),
                        slot=twig_slot() if cs == 0 and twigs else cs)
        elif p["form"] == "collapse":
            src = reduced("foliage", sources[s], p["tris"])
        else:
            src = sources[s]
        part = stamp(src, mats[s], p["scale"])
        if up != 1.0:
            part = (part[0] * part[0].dtype.type(up), part[1], part[2])
        fol_tris += len(part[1])
        parts.append(part)
    stage("foliage", tris=int(fol_tris))
    verts, tris, slot = join(parts)
    del parts, sources
    obj = bpy.data.objects.new(job["name"], build_mesh(job["name"], verts, tris, slot))
    bpy.context.scene.collection.objects.link(obj)
    del verts, tris, slot
    after = decimate(obj, int(job["budget"]))         # a net: the plan should already be under
    upper = paint(obj, job.get("colors"))
    size = stand(obj)
    os.makedirs(os.path.dirname(job["out_glb"]), exist_ok=True)
    export_glb(obj, job["out_glb"])
    stage("exported", tris=int(after))
    import numpy as np
    mi = np.empty(len(obj.data.polygons), np.int32)
    obj.data.polygons.foreach_get("material_index", mi)
    fol = [p for p in plan.values() if not p["wood"]]
    return {"tris_before": int(before), "tris_after": int(after), "size_m": size,
            "foliage_share": round(float(((mi >= 1) & (mi < 2 + len(ACCENTS))).mean())
                                   if len(mi) else 0.0, 3),
            "materials": {str(k): v for k, v in names.items()},
            "faces_dropped": int(dropped), "upper_faces": int(upper),
            "aerial_roots": roots_info,
            "reduction": {"sources": len(plan), "foliage_sources": len(fol),
                          "copies": int(sum(counts.values())), "copies_kept": int(kept),
                          "wood_budget": int(wood_budget),
                          "islands_carded": int(carded), "islands_left": int(left),
                          "forms": {f: sum(1 for p in fol if p["form"] == f)
                                    for f in sorted({p["form"] for p in fol})},
                          "max_scale": max([p["scale"] for p in fol] or [1.0])},
            "bake_s": round(time.time() - t, 1)}


def upscale_of(job):
    """What the reduced mesh is multiplied by: 1 / the species' ``build_scale`` (the
    dipterocarp is built at a fraction of life size), else 1."""
    if not job.get("species"):
        return 1.0
    import proclib_species
    return 1.0 / proclib_species.build_scale_of(job["species"])


def roots_spec_of(job):
    """The job's species' ``aerial_roots``, or None (only the banyan has them)."""
    if not job.get("species"):
        return None
    import proclib_species
    return proclib_species.PARAMS.get(job["species"], {}).get("aerial_roots")


def apply_stone(root_name):
    """Infinigen's Stone surface on a bare rock (the spike: BlenderRockFactory has none)."""
    import bpy
    from infinigen.assets.materials.terrain.stone import Stone
    Stone().apply(bpy.data.objects[root_name])


def world_bbox():
    """(min xyz, max xyz) over every evaluated mesh instance in the scene, in metres."""
    import bpy
    from mathutils import Vector
    dg = bpy.context.evaluated_depsgraph_get()
    lo, hi = [1e18] * 3, [-1e18] * 3
    for inst in dg.object_instances:
        ob = inst.object
        if ob.type != "MESH":
            continue
        mw = inst.matrix_world
        for c in ob.bound_box:
            w = mw @ Vector(c)
            for i in range(3):
                lo[i], hi[i] = min(lo[i], w[i]), max(hi[i], w[i])
    return lo, hi


def reference(job, root_name):
    """The photoreal arm of the look sheet: the same variant, regenerated, with
    Infinigen's own materials, rendered in Cycles from the camera the look stage uses.

    Nothing is reduced or exported, so the tree is never realised (realising is what costs the
    memory). Two more passes come from the same render: diffuse colour and object index,
    with each object's pass index set by the bake's own slot rule. Their per-slot median is the
    variant's BASE-COLOUR HINT, the one thing about Infinigen's photoreal shader the bake does
    not carry, and the look stage nudges each slot's house pigment toward it."""
    import bpy
    import numpy as np
    from mathutils import Vector
    fw, dw = job["foliage_words"], job["drop_words"]
    sc = bpy.context.scene
    for ob in list(sc.objects):
        if ob.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(ob, do_unlink=True)
    lo, hi = world_bbox()
    off = Vector((-(lo[0] + hi[0]) / 2.0, -(lo[1] + hi[1]) / 2.0, -lo[2]))
    for ob in sc.objects:
        if ob.parent is None:
            ob.location = ob.location + off
    size = [round(hi[i] - lo[i], 3) for i in range(3)]
    # Which slot each source lands in, by the BAKE's rule, not by material name alone: the
    # bake puts a source placed REPEAT_MIN times or more in slot 1 whatever its material is
    # called (a broadleaf's leaves are `shader_material`, no foliage word in it). So the object
    # index is 2 for a repeated source or one whose materials are all foliage-named, 3 for
    # fruit, 1 for the rest (trunk, rock), 0 for the ground.
    from collections import Counter
    dg = bpy.context.evaluated_depsgraph_get()
    copies = Counter(i.object.original.name for i in dg.object_instances if i.object.type == "MESH")
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        slots = [slot_of(m.name if m else "", fw, dw) for m in ob.data.materials] or [0]
        if all(s is None for s in slots):
            ob.pass_index = 3
        elif copies.get(ob.name, 0) >= REPEAT_MIN or all(s == 1 for s in slots if s is not None):
            ob.pass_index = 2
        else:
            ob.pass_index = 1
    cam = job["camera"]
    cd = bpy.data.cameras.new("REF_CAM")
    cd.lens, cd.sensor_width = cam["lens"], cam["sensor"]
    cd.clip_end = 1000.0
    co = bpy.data.objects.new("REF_CAM", cd)
    sc.collection.objects.link(co)
    co.location = Vector(cam["location"])
    co.rotation_euler = (Vector(cam["target"]) - co.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = co
    ld = bpy.data.lights.new("REF_SUN", "SUN")
    ld.energy, ld.angle = 4.0, math.radians(1.5)
    lo_ = bpy.data.objects.new("REF_SUN", ld)
    sc.collection.objects.link(lo_)
    lo_.rotation_euler = Vector(job["sun"]).to_track_quat("Z", "Y").to_euler()
    r = max(size) * 2.5 + 2.0
    bpy.ops.mesh.primitive_plane_add(size=2.0 * r, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    gm = bpy.data.materials.new("REF_GROUND")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.18, 0.17, 0.15, 1)
    ground.pass_index = 0
    ground.data.materials.append(gm)
    w = sc.world or bpy.data.worlds.new("REF_WORLD")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    bg.inputs[0].default_value = (0.55, 0.65, 0.80, 1.0)
    bg.inputs[1].default_value = 0.9
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = int(job.get("samples", 64))
    try:
        sc.cycles.use_denoising = True
    except Exception:
        pass
    sc.render.resolution_x = sc.render.resolution_y = int(job.get("res", 768))
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    vl = sc.view_layers[0]
    vl.use_pass_diffuse_color = True
    vl.use_pass_object_index = True
    out_dir = os.path.dirname(job["out_png"])
    os.makedirs(out_dir, exist_ok=True)
    sc.use_nodes = True
    tree = sc.node_tree
    for nd in list(tree.nodes):
        tree.nodes.remove(nd)
    rl = tree.nodes.new("CompositorNodeRLayers")
    comp = tree.nodes.new("CompositorNodeComposite")
    tree.links.new(rl.outputs["Image"], comp.inputs["Image"])
    fo = tree.nodes.new("CompositorNodeOutputFile")
    fo.base_path = out_dir
    fo.format.file_format = "PNG"
    fo.format.color_depth = "16"
    fo.file_slots.clear()
    fo.file_slots.new("diffcol_")
    fo.file_slots.new("index_")
    div = tree.nodes.new("CompositorNodeMath")
    div.operation = "DIVIDE"
    div.inputs[1].default_value = 4.0
    tree.links.new(rl.outputs["DiffCol"], fo.inputs[0])
    tree.links.new(rl.outputs["IndexOB"], div.inputs[0])
    tree.links.new(div.outputs[0], fo.inputs[1])
    sc.frame_set(1)
    sc.render.filepath = job["out_png"]
    stage("reference-setup", size_m=size)
    bpy.ops.render.render(write_still=True)
    stage("reference-rendered")

    def load(stem):
        path = os.path.join(out_dir, "%s0001.png" % stem)
        im = bpy.data.images.load(path)
        im.colorspace_settings.name = "Non-Color"      # the stored (display) values, as written
        px = np.array(im.pixels[:], dtype=np.float32).reshape(-1, im.channels)
        return px, path

    dc, dc_path = load("diffcol_")
    ix, ix_path = load("index_")
    idx = np.rint(ix[:, 0] * 4.0).astype(int)
    hint, cover = {}, {}
    for s in (0, 1):
        sel = idx == s + 1
        cover[str(s)] = int(sel.sum())
        if sel.sum() >= 50:
            rgb = np.median(dc[sel, :3], axis=0)
            hint[str(s)] = "%02X%02X%02X" % tuple(int(round(float(c) * 255)) for c in np.clip(rgb, 0, 1))
    return {"ref_png": job["out_png"], "diffcol_png": dc_path, "index_png": ix_path,
            "hint": hint, "hint_pixels": cover, "size_m": size}


def main(job_path):
    with open(job_path, encoding="utf-8") as fh:
        job = json.load(fh)
    res = {"ok": False}
    ACCENTS[:] = list(job.get("accents") or [])
    SIMPLIFIER[0] = job.get("simplifier") or "blender"
    try:
        if SIMPLIFIER[0] not in SIMPLIFIERS:
            raise ValueError("simplifier %r is not one of %s" % (SIMPLIFIER[0], SIMPLIFIERS))
        if SIMPLIFIER[0] == "meshopt":                  # say so before ten minutes of generate
            import meshoptimizer  # noqa: F401
        t = time.time()
        root = generate(job)
        if job.get("stone"):
            apply_stone(root)
        if job.get("patch"):                           # the drawn parameters, for the sidecar
            import proclib_patch
            res["patch_params"] = proclib_patch.LAST.get("params")
        if job.get("coconut"):
            import proclib_coconut
            res["coconut_params"] = proclib_coconut.LAST.get("params")
        res["generate_s"] = round(time.time() - t, 1)
        stage("generated", root=root)
        res["root"] = root
        res.update(reference(job, root) if job.get("mode") == "reference" else bake(job, root))
        res["ok"] = True
    except Exception as ex:                            # reported, not raised: the caller reads it
        import traceback
        res["error"] = "%s: %s" % (type(ex).__name__, ex)
        res["traceback"] = traceback.format_exc()[-4000:]
    res["stages"] = STAGES
    peak_mb(reset=False)
    res["peak_rss_mb"] = PEAK[0] or None
    with open(job["result"], "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    code = main(sys.argv[-1])
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)          # bpy-as-a-module segfaults in its own teardown; the result is written
